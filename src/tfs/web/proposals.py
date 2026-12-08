"""Coach suggestions on the dashboard: list the open ones, then save or dismiss each."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from tfs.connectors.core.contract import to_utc_text
from tfs.persistence.sqlite import connect, transaction
from tfs.proposals import apply
from tfs.proposals.actions import PAST_DATE

STALE = "Your plan changed since this suggestion. Ask your coach again."
PASSED = "This suggestion uses a day that has passed. Ask your coach again."
GONE = "This suggestion is no longer open."


class Source(BaseModel):
    url: str
    type: str


class Change(BaseModel):
    """One row of a suggestion: what it adds, removes, moves or changes, and on which day."""

    kind: Literal["goal", "add", "remove", "move", "change"]
    label: str
    day: str
    was_label: str | None = None
    was_day: str | None = None


class Suggestion(BaseModel):
    id: int
    created_at: str
    why: str
    changes: list[Change]
    apps: list[str]
    sources: list[Source]


class Done(BaseModel):
    ok: bool


def _day(value: str) -> str:
    day = date.fromisoformat(value)
    return f"{day:%a} {day.day} {day:%b}"


def _changes(conn: sqlite3.Connection, proposal: dict, preview: dict) -> list[Change]:
    after = {item["id"]: item for item in preview["items"]}
    rows = []
    for action in proposal["actions"]:
        if action["action"] == "set_goal":
            rows.append(
                Change(kind="goal", label=action["target"]["description"], day=_day(action["date"]))
            )
            continue
        if action["action"] == "set_overview":
            continue
        item = after[action["item"]]
        label, day = item["label"], _day(item["local_date"])
        if action["action"] == "add_session":
            rows.append(Change(kind="add", label=label, day=day))
            continue
        before = conn.execute(
            "SELECT label, local_date FROM plan_items WHERE id=?", (action["item"],)
        ).fetchone()
        if before is None:
            continue  # Added earlier in this suggestion, so its Add line already shows the result.
        old_label, old_day = before
        if action["action"] == "move_session":
            rows.append(Change(kind="move", label=old_label, day=day, was_day=_day(old_day)))
        elif action["action"] == "remove_session":
            rows.append(Change(kind="remove", label=old_label, day=day))
        else:
            was = old_label if label != old_label else None
            rows.append(Change(kind="change", label=label, day=day, was_label=was))
    return rows


def list_open(db_path: Path) -> list[Suggestion]:
    """Return the suggestions nobody has saved or dismissed yet, newest first."""
    with closing(connect(db_path, "read_only")) as conn:
        rows = conn.execute(
            "SELECT coach_run_id, created_at, proposal_json, preview_json FROM pending_proposals"
            " WHERE resolution IS NULL ORDER BY created_at DESC, coach_run_id DESC"
        ).fetchall()
        result = []
        for row in rows:
            proposal, preview = json.loads(row["proposal_json"]), json.loads(row["preview_json"])
            result.append(
                Suggestion(
                    id=row["coach_run_id"],
                    created_at=row["created_at"],
                    why=proposal["why"],
                    changes=_changes(conn, proposal, preview),
                    apps=sorted(preview["delivery_apps"].values()),
                    sources=proposal["sources"],
                )
            )
    return result


def _resolve(
    db_path: Path, suggestion: int, resolution: str, now: datetime, *, force: bool
) -> bool:
    with closing(connect(db_path, "save")) as conn, transaction(conn):
        changed = conn.execute(
            "UPDATE pending_proposals SET resolution=?, resolved_at=?"
            " WHERE coach_run_id=? AND (resolution IS NULL OR ?)",
            (resolution, to_utc_text(now), suggestion, force),
        ).rowcount
    return changed == 1


def save(db_path: Path, suggestion: int, now: datetime) -> None:
    """Apply one open suggestion as a screen approval. A plan that moved on marks it stale."""
    with closing(connect(db_path, "read_only")) as conn:
        row = conn.execute(
            "SELECT proposal_json FROM pending_proposals WHERE coach_run_id=? AND resolution IS NULL",
            (suggestion,),
        ).fetchone()
    if row is None:
        raise LookupError(GONE)
    request_id = f"suggestion-{suggestion}"
    try:
        apply.save(
            db_path, json.loads(row[0]), request_id=request_id, approved_by="screen", now=now
        )
    except ValueError as error:
        _resolve(db_path, suggestion, "stale", now, force=False)
        raise ValueError(PASSED if str(error) == PAST_DATE else STALE) from error
    # The plan changed, so the row says saved even if a dismiss landed in between.
    _resolve(db_path, suggestion, "saved", now, force=True)


def dismiss(db_path: Path, suggestion: int, now: datetime) -> None:
    """Drop one open suggestion without changing the plan."""
    if not _resolve(db_path, suggestion, "dismissed", now, force=False):
        raise LookupError(GONE)


def proposals_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """Routes for the Overview suggestion card. `now` gives the person's local time."""
    router = APIRouter()

    @router.get("/api/proposals")
    async def proposals() -> list[Suggestion]:
        return await run_in_threadpool(list_open, db_path)

    async def act(action: Callable[[Path, int, datetime], None], suggestion: int) -> Done:
        try:
            await run_in_threadpool(action, db_path, suggestion, now())
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        return Done(ok=True)

    @router.post("/api/proposals/{suggestion}/save")
    async def save_route(suggestion: int) -> Done:
        return await act(save, suggestion)

    @router.post("/api/proposals/{suggestion}/dismiss")
    async def dismiss_route(suggestion: int) -> Done:
        return await act(dismiss, suggestion)

    return router
