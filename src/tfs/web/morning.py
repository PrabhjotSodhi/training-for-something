"""The morning check on the dashboard: today's numbers, the coach's note and its suggestion."""

import json
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool

from tfs.persistence.sqlite import connect
from tfs.scheduling.signals import Signals
from tfs.web.proposals import Suggestion, list_open


class MorningCheck(Signals):
    """`note` is the coach's own words. `problem` says why the coach could not answer."""

    date: str
    note: str | None = None
    problem: str | None = None
    suggestion: Suggestion | None = None


def read_morning(db_path: Path, now: datetime) -> MorningCheck | None:
    """Return today's check, or None until the coach has finished looking."""
    with closing(connect(db_path, "read_only")) as conn:
        row = conn.execute(
            "SELECT m.local_date, m.signals_json, m.coach_run_id, c.status, c.answer,"
            " c.error_message, p.proposal_json FROM morning_checks m"
            " LEFT JOIN coach_runs c ON c.id = m.coach_run_id"
            " LEFT JOIN pending_proposals p ON p.coach_run_id = m.coach_run_id"
            " WHERE m.local_date = ? AND c.status IS NOT 'running'",
            (now.date().isoformat(),),
        ).fetchone()
    if row is None:
        return None
    note = None
    if row["proposal_json"]:
        note = json.loads(row["proposal_json"])["why"]
    elif row["status"] == "done" and "```" not in row["answer"]:
        note = row["answer"].strip()
    problem = row["error_message"] if row["status"] == "failed" else None
    if row["status"] == "done" and note is None:
        problem = "Your coach suggested a change that did not fit your plan, so nothing changed."
    return MorningCheck(
        **json.loads(row["signals_json"]),
        date=row["local_date"],
        note=note,
        problem=problem,
        suggestion=next(
            (each for each in list_open(db_path) if each.id == row["coach_run_id"]), None
        ),
    )


def morning_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """The route the morning sheet reads. `now` gives the person's local time."""
    router = APIRouter()

    @router.get("/api/morning")
    async def morning() -> MorningCheck | None:
        return await run_in_threadpool(read_morning, db_path, now())

    return router
