"""Review a missed session once the apps that record it have checked in."""

import json
import logging
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timedelta, tzinfo
from pathlib import Path

from tfs.connectors.core.contract import parse_iso_time, to_utc_text
from tfs.persistence.sqlite import connect, transaction
from tfs.proposals import apply
from tfs.providers import claude_code

_ACTIONS = ("move_session", "change_session", "remove_session", "add_session")
_UNMATCHED = """
    SELECT p.id, p.version, p.local_date, p.family FROM plan_items p
    LEFT JOIN coach_runs c ON c.item_id = p.id AND c.item_version = p.version
    WHERE p.status IN ('saved', 'sent') AND p.family != 'rest' AND p.local_date < :today
      AND p.local_date >= date(:today, '-7 days')
      AND c.id IS :run_id
      AND NOT EXISTS (SELECT 1 FROM plan_matches WHERE item_id = p.id)
      AND NOT EXISTS (SELECT 1 FROM rebuild_dates WHERE local_date = p.local_date)
      AND NOT EXISTS (SELECT 1 FROM source_records WHERE local_date = p.local_date
                      AND kind = 'session' AND family IS NULL AND deleted_at IS NULL)
    ORDER BY p.local_date, p.id
"""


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


def _store_proposal(
    conn: sqlite3.Connection,
    db_path: Path,
    item: sqlite3.Row,
    run_id: int,
    answer: str,
    now: datetime,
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
    start, end = monday.isoformat(), (monday + timedelta(days=7)).isoformat()
    for action in proposal["actions"]:
        if action["action"] not in _ACTIONS:
            return
        if action["action"] != "add_session":
            original = conn.execute(
                "SELECT local_date FROM plan_items WHERE id=?", (action["item"],)
            ).fetchone()
            if original and not start <= original[0] < end:
                return
        if any(not start <= action[key] < end for key in ("to", "date") if key in action):
            return
    proposal["delivery_targets"] = preview["delivery_targets"]
    conn.execute(
        "INSERT INTO pending_proposals (item_id, item_version, coach_run_id, proposal_json, preview_json, created_at)"
        " SELECT ?, ?, id, ?, ?, finished_at FROM coach_runs WHERE id=? AND status='done'",
        (item["id"], item["version"], json.dumps(proposal), json.dumps(preview), run_id),
    )


def claim(db_path: Path, now: datetime, *, tz: tzinfo | None = None) -> Callable[[], None] | None:
    """Claim one missed item and return its review for a background worker."""
    local_now = now.astimezone(tz)
    params = {"today": local_now.date().isoformat()}
    with closing(connect(db_path)) as conn, transaction(conn):
        if conn.execute(
            "SELECT 1 FROM coach_runs WHERE item_id IS NOT NULL AND status='running' LIMIT 1"
        ).fetchone():
            return None
        with closing(conn.execute(_UNMATCHED, params | {"run_id": None})) as candidates:
            item = next((row for row in candidates if _synced(conn, row, tz)), None)
        if item is None:
            return None
        question = (
            f"Session {json.dumps(item['id'])} on {item['local_date']} was missed. "
            "Review the rest of this week. Return one proposal in a fenced JSON block "
            "with plan_version (read coach_v1_plan_state), why, sources and actions. "
            f"Use only {', '.join(_ACTIONS)} within the current Monday to Sunday week. "
            'For example, a move action has "action", "item" and "to" (YYYY-MM-DD).'
        )
        run_id = conn.execute(
            "INSERT INTO coach_runs(question, tool, status, item_id, item_version, started_at)"
            " VALUES (?, ?, 'running', ?, ?, ?) RETURNING id",
            (question, claude_code.COMMAND, item["id"], item["version"], to_utc_text(now)),
        ).fetchone()[0]

    def store_if_still_missed(conn: sqlite3.Connection, answer: str) -> None:
        current = conn.execute(_UNMATCHED, params | {"run_id": run_id}).fetchone()
        if current and _synced(conn, current, tz):
            _store_proposal(conn, db_path, current, run_id, answer, local_now)

    def review() -> None:
        try:
            claude_code.finish_run(
                db_path, run_id, question, local_now.date(), on_answer=store_if_still_missed
            )
        except (OSError, sqlite3.Error):
            logging.getLogger(__name__).error("TFS could not finish the missed session review.")

    return review
