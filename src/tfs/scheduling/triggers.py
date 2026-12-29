"""Look at the day once each morning, and ask the coach about the plan when something stands out."""

import json
import logging
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path

from tfs.connectors.core.contract import parse_iso_time, to_utc_text
from tfs.persistence.sqlite import connect, transaction
from tfs.proposals import apply
from tfs.providers import claude_code
from tfs.scheduling import signals
from tfs.scheduling.signals import Missed, Signals

# The check waits for last night's sleep to arrive, then goes ahead without it.
_FROM_HOUR, _WITHOUT_SLEEP_HOUR = 6, 9
_ACTIONS = ("move_session", "change_session", "remove_session", "add_session")
_UNMATCHED = """
    SELECT p.id, p.version, p.local_date, p.family, p.label FROM plan_items p
    WHERE p.status IN ('saved', 'sent') AND p.family != 'rest' AND p.local_date < :today
      AND p.local_date >= date(:today, '-7 days')
      AND NOT EXISTS (SELECT 1 FROM plan_matches WHERE item_id = p.id)
      AND NOT EXISTS (SELECT 1 FROM rebuild_dates WHERE local_date = p.local_date)
      AND NOT EXISTS (SELECT 1 FROM source_records WHERE local_date = p.local_date
                      AND kind = 'session' AND family IS NULL AND deleted_at IS NULL)
    ORDER BY p.local_date, p.id
"""
_LOOK_FOR = {
    "bad_night": "Sleep, HRV or resting heart rate is well outside normal. Make today easier or move the hard session.",
    "missed": "A planned session has no workout. Move it or drop it.",
    "hard_session": "Yesterday's session ended early or ran far above its planned heart rate. Ease the next hard one.",
    "load": "Training load has climbed well above normal. Lighten the rest of the week.",
    "fresh": "Sleep and load both look good. Keep the plan, or add a little.",
}


def _synced(conn: sqlite3.Connection, item: sqlite3.Row, tz: tzinfo | None) -> bool:
    rows = conn.execute(
        """
        SELECT max(r.family IS :family) AS same_sport, s.last_contact_at,
               EXISTS (SELECT 1 FROM files f WHERE f.connector = s.connector
                       AND f.status IN ('new', 'reading')) AS importing
        FROM source_records r JOIN sources s ON s.connector = r.connector
        WHERE s.enabled = 1 AND r.kind = 'session' AND r.deleted_at IS NULL
          AND r.local_date >= date(:local_date, '-30 days') AND r.local_date < :local_date
        GROUP BY s.connector
        """,
        dict(item),
    ).fetchall()
    counting = [row for row in rows if row["same_sport"]] or rows
    return bool(counting) and all(
        not row["importing"]
        and row["last_contact_at"]
        and parse_iso_time(row["last_contact_at"]).astimezone(tz).date().isoformat()
        > item["local_date"]
        for row in counting
    )


def _missed(conn: sqlite3.Connection, today: str, tz: tzinfo | None) -> list[Missed]:
    """Planned sessions with no workout, once the apps that record them have checked in since."""
    return [
        Missed(
            item=row["id"],
            version=row["version"],
            label=row["label"],
            family=row["family"],
            date=row["local_date"],
        )
        for row in conn.execute(_UNMATCHED, {"today": today}).fetchall()
        if _synced(conn, row, tz)
    ]


def _store_proposal(
    conn: sqlite3.Connection, db_path: Path, run_id: int, answer: str, now: datetime
) -> None:
    blocks = re.findall(r"^```(?:json)?[ \t]*\r?\n(.*?)^```[ \t]*\r?$", answer, re.M | re.S | re.I)
    if len(blocks) != 1:
        return
    try:
        proposal = json.loads(blocks[0])
        if not isinstance(proposal, dict):
            return
        preview = apply.preview(db_path, proposal, now=now)
    except (ValueError, RecursionError):
        return
    monday = now.date() - timedelta(days=now.weekday())
    start, end = monday.isoformat(), _last_day(now.date()).isoformat()
    for action in proposal["actions"]:
        if action["action"] not in _ACTIONS:
            return
        if action["action"] != "add_session":
            original = conn.execute(
                "SELECT local_date FROM plan_items WHERE id=?", (action["item"],)
            ).fetchone()
            if original and not start <= original[0] <= end:
                return
        if any(not start <= action[key] <= end for key in ("to", "date") if key in action):
            return
    proposal["delivery_targets"] = preview["delivery_targets"]
    conn.execute(
        "INSERT INTO pending_proposals (coach_run_id, proposal_json, preview_json, created_at)"
        " SELECT id, ?, ?, finished_at FROM coach_runs WHERE id=? AND status='done'",
        (json.dumps(proposal), json.dumps(preview), run_id),
    )


def _last_day(today: date) -> date:
    """The last day a morning suggestion may touch: this Sunday, or tomorrow when today is Sunday."""
    return today + timedelta(days=max(6 - today.weekday(), 1))


def _question(found: Signals, today: date) -> str:
    looks = " ".join(_LOOK_FOR[name] for name in found.fired)
    return (
        f"This is the morning check for {today}. {looks}\n"
        f"Numbers: {found.model_dump_json(exclude={'fired'}, exclude_none=True)}\n"
        f"Review the plan from today to {_last_day(today)}. If it should stay as it is, answer the"
        " person in one or two short sentences, at most 30 words, and nothing else.\n"
        "Otherwise write one yes or no question of at most 14 words that names the change, then one"
        " proposal in a fenced JSON block with plan_version (read coach_v1_plan_state), why, sources"
        " and actions. why is one or two short, plain sentences to the person that say what happened"
        " and what changes, with times written like 5 h 40. sources is [] unless you read a web page."
        f" Use only {', '.join(_ACTIONS)} on those days. Every action has"
        ' "action" and "item" (the plan item id, or a new id for add_session). A move also has "to"'
        ' (YYYY-MM-DD). A change also has "label", "parts" or "why", and its parts replace all the old'
        ' ones. An add also has "date" (YYYY-MM-DD), "family", "label", "parts" and "why". Each part'
        ' has "part_kind" and any of "duration_s", "distance_m", "reps", "weight_kg", "avg_hr", in'
        " seconds, metres, kg and bpm. Use no other keys."
    )


def _look(conn: sqlite3.Connection, db_path: Path, today: date, tz: tzinfo | None) -> Signals:
    """Read this morning's numbers, leaving out what an earlier check already raised."""
    earlier = [
        Signals.model_validate_json(found)
        for (found,) in conn.execute(
            "SELECT signals_json FROM morning_checks WHERE local_date >= date(?, '-7 days')",
            (today.isoformat(),),
        )
    ]
    # Reviews from before the morning check named their session on the run.
    raised = {(each.item, each.version) for found in earlier for each in found.missed} | {
        tuple(row)
        for row in conn.execute(
            "SELECT item_id, item_version FROM coach_runs WHERE item_id IS NOT NULL"
        )
    }
    missed = [
        each
        for each in _missed(conn, today.isoformat(), tz)
        if (each.item, each.version) not in raised
    ]
    return signals.read(db_path, today, missed, {name for found in earlier for name in found.fired})


def _due(conn: sqlite3.Connection, local_now: datetime) -> bool:
    today = local_now.date().isoformat()
    if (
        local_now.hour < _FROM_HOUR
        or conn.execute("SELECT 1 FROM morning_checks WHERE local_date=?", (today,)).fetchone()
        or conn.execute("SELECT 1 FROM files WHERE status IN ('new', 'reading')").fetchone()
    ):
        return False
    return local_now.hour >= _WITHOUT_SLEEP_HOUR or bool(
        conn.execute(
            "SELECT 1 FROM day_facts WHERE metric='sleep_asleep' AND local_date=?", (today,)
        ).fetchone()
    )


def claim(db_path: Path, now: datetime, *, tz: tzinfo | None = None) -> Callable[[], None] | None:
    """Make today's check once, and return the coach's review for a background worker if one is due."""
    local_now = now.astimezone(tz)
    today = local_now.date().isoformat()
    with closing(connect(db_path)) as conn:
        if not _due(conn, local_now):
            return None
        found = _look(conn, db_path, local_now.date(), tz)
        # An empty week means the apps have not synced, so a later look may know more.
        if not (found.fired or found.night or any(part.percent > -100 for part in found.load)):
            return None
        question = _question(found, local_now.date())
        run_id = None
        with transaction(conn):
            if found.fired:
                run_id = conn.execute(
                    "INSERT INTO coach_runs(question, tool, status, started_at)"
                    " VALUES (?, ?, 'running', ?) RETURNING id",
                    (question, claude_code.COMMAND, to_utc_text(now)),
                ).fetchone()[0]
            conn.execute(
                "INSERT INTO morning_checks (local_date, created_at, signals_json, coach_run_id)"
                " VALUES (?, ?, ?, ?)",
                (today, to_utc_text(now), found.model_dump_json(), run_id),
            )
    if run_id is None:
        return None

    def store(conn: sqlite3.Connection, answer: str) -> None:
        # A workout that arrived during the review settles a check that was only about the miss.
        if found.fired == ["missed"]:
            still = {(each.item, each.version) for each in _missed(conn, today, tz)}
            if not any((each.item, each.version) in still for each in found.missed):
                return
        _store_proposal(conn, db_path, run_id, answer, local_now)

    def review() -> None:
        try:
            claude_code.finish_run(db_path, run_id, question, local_now.date(), on_answer=store)
        except (OSError, sqlite3.Error):
            logging.getLogger(__name__).error("TFS could not finish the morning check.")

    return review
