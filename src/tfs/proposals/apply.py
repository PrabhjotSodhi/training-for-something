"""Preview and atomically save local plan, goal and limit proposals."""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from tfs.connectors.core.contract import to_utc_text
from tfs.persistence.sqlite import connect, save_intent, transaction
from tfs.proposals import actions, journal, matching, targets
from tfs.scheduling import jobs


def preview(db_path: Path, proposal: dict, *, now: datetime) -> dict:
    """Return validated resulting items without changing stored state."""
    to_utc_text(now)
    journal.encode(proposal)
    with closing(connect(db_path, "read_only")) as conn:
        conn.execute("BEGIN")
        _, items = actions.prepare(conn, proposal, now.date())
        delivery, labels = jobs.destinations(conn, items["items"])
        jobs.prepare(conn, items["items"], delivery, to_utc_text(now))
        titles = {
            item: {
                name: conn.execute(
                    "SELECT (SELECT title FROM app_targets WHERE connector = ? AND remote_id = ?)",
                    (name, remote_id),
                ).fetchone()[0]
                for name, remote_id in state["send_into"].items()
            }
            for item, state in items["items"].items()
            if state["send_into"]
        }
    result = _summary(proposal["plan_version"], items, delivery, labels)
    result["send_into_titles"] = titles
    result["creates_new_copies"] = [
        action["item"]
        for action in proposal["actions"]
        if action["action"] == "restore_session" and action["item"] in delivery
    ]
    return result


def _summary(version: int, states: dict, delivery: dict, labels: dict) -> dict:
    result = {
        "plan_version": version,
        "delivery_targets": delivery,
        "delivery_apps": labels,
        **{name: list(states[name].values()) for name in ("items", "goals", "limits")},
    }
    if states.get("forecasts"):
        result["forecasts"] = list(states["forecasts"].values())
    if "overview" in states:
        result["overview"] = states["overview"]
    if states.get("exclusions"):
        result["match_exclusions"] = [
            {"item": item, "record_ids": ids} for item, ids in states["exclusions"].items()
        ]
    return result


def _write(conn: sqlite3.Connection, state: dict, version: int) -> None:
    row = {
        **state,
        "plan_version": version,
        "goal_ids_json": journal.encode(state["goal_ids"]),
        "sources_json": journal.encode(state["sources"]),
        "send_into_json": journal.encode(state["send_into"]),
    }
    conn.execute(
        "INSERT INTO plan_items"
        " (id, version, plan_version, local_date, start_hint, family, label,"
        " goal_ids_json, why, sources_json, send_into_json, status)"
        " VALUES (:id, :version, :plan_version, :local_date, :start_hint, :family, :label,"
        " :goal_ids_json, :why, :sources_json, :send_into_json, :status)"
        " ON CONFLICT(id) DO UPDATE SET version=excluded.version,"
        " plan_version=excluded.plan_version, local_date=excluded.local_date,"
        " start_hint=excluded.start_hint, label=excluded.label, why=excluded.why, sources_json=excluded.sources_json,"
        " send_into_json=excluded.send_into_json, status=excluded.status",
        row,
    )
    conn.execute("DELETE FROM session_parts WHERE plan_item_id = ?", (state["id"],))
    for seq, part in enumerate(state["parts"], 1):
        conn.execute(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, label,"
            " duration_s, distance_m, reps, weight_kg, avg_hr, extras_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                state["id"],
                seq,
                part["part_kind"],
                part.get("label"),
                part.get("duration_s"),
                part.get("distance_m"),
                part.get("reps"),
                part.get("weight_kg"),
                part.get("avg_hr"),
                part.get("extras_json"),
            ),
        )


def _write_forecasts(conn: sqlite3.Connection, forecasts: dict) -> None:
    for state in forecasts.values():
        conn.execute(
            "INSERT OR REPLACE INTO coach_forecasts"
            " (goal_id, low, high, unit, method, sources_json, local_date)"
            " VALUES (:goal_id, :low, :high, :unit, :method, :sources_json, :local_date)",
            {**state, "sources_json": journal.encode(state["sources"])},
        )


def _write_overview(conn: sqlite3.Connection, states: dict) -> None:
    if "overview" not in states:
        return
    conn.execute("DELETE FROM overview_layout")
    if states["overview"] is not None:
        conn.execute(
            "INSERT INTO overview_layout (id, layout_json) VALUES (1, ?)",
            (journal.encode(states["overview"]),),
        )


def _prepare_change(
    conn: sqlite3.Connection, proposal: dict, now: datetime
) -> tuple[dict, dict, dict]:
    saved_at = to_utc_text(now)
    before, items = actions.prepare(conn, proposal, now.date())
    delivery, _ = jobs.destinations(conn, items["items"])
    if proposal.get("delivery_targets", {}) != delivery:
        raise ValueError("Delivery targets changed or need approval. Preview again before saving.")
    job_before, job_after = jobs.prepare(conn, items["items"], delivery, saved_at)
    if job_before:
        before["jobs"] = job_before
    return before, items, job_after


def _save(
    db_path: Path,
    proposal: dict,
    *,
    request_id: str,
    approved_by: str,
    now: datetime,
) -> dict:
    saved_at = to_utc_text(now)
    if not isinstance(request_id, str) or not request_id.strip():
        raise ValueError("A save needs a request ID.")
    if approved_by not in ("chat", "screen"):
        raise ValueError("Unknown approval route.")
    if not db_path.exists():
        raise ValueError(
            "TFS has no data yet. Run python -m tfs import or python -m tfs start first."
        )
    encoded = journal.encode(proposal)
    with save_intent(db_path), closing(connect(db_path, "save")) as conn, transaction(conn):
        previous = journal.receipt(conn, request_id, encoded)
        if previous is not None:
            return previous
        before, items, job_after = _prepare_change(conn, proposal, now)
        version = journal.append(conn, request_id, encoded, before, approved_by, saved_at)
        targets.write(conn, items)
        _write_forecasts(conn, items.get("forecasts", {}))
        _write_overview(conn, items)
        for state in items["items"].values():
            _write(conn, state, version)
        jobs.write(conn, job_after, version, saved_at)
        matching.write_exclusions(conn, items.get("exclusions", {}))
        if items["items"] or items.get("exclusions"):
            matching.rebuild(conn)
    return {"request_id": request_id, "plan_version": version}


def save(
    db_path: Path,
    proposal: dict,
    *,
    request_id: str,
    approved_by: str,
    now: datetime,
) -> dict:
    """Apply an approved batch once, or roll back every change on failure."""
    return _save(db_path, proposal, request_id=request_id, approved_by=approved_by, now=now)
