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
from tfs.web.overview import _text

STALE = "Your plan changed since this suggestion. Ask your coach again."
PASSED = "This suggestion uses a day that has passed. Ask your coach again."
GONE = "This suggestion is no longer open."
EMPTY = "Keep at least one change to save."
UNKNOWN = "This suggestion has no such change."


class Source(BaseModel):
    url: str
    type: str


class Change(BaseModel):
    """One row of a suggestion: what it adds, removes, moves or changes, and on which day.

    A saved goal's new forecast holds its range in `day`, so the screen shows it like a day.
    """

    kind: Literal["goal", "add", "remove", "move", "change"]
    label: str
    day: str
    was_label: str | None = None
    was_day: str | None = None
    family: str | None = None
    distance_m: float | None = None
    was_distance_m: float | None = None
    duration_s: float | None = None
    was_duration_s: float | None = None
    sets: int | None = None
    was_sets: int | None = None
    apps: list[str] = []


class Suggestion(BaseModel):
    id: int
    created_at: str
    why: str
    changes: list[Change]
    apps: list[str]
    sources: list[Source]


class Done(BaseModel):
    ok: bool


class SaveBody(BaseModel):
    """The changes the person dropped, as indexes into the suggestion's changes."""

    drop: list[int] = []


def _day(value: str) -> str:
    day = date.fromisoformat(value)
    return f"{day:%a} {day.day} {day:%b}"


def _totals(parts) -> dict:
    """Total distance, time and working sets over a session's parts, or None where no part has one."""
    totals = {
        key: sum(values) if (values := [part[key] for part in parts if part.get(key)]) else None
        for key in ("distance_m", "duration_s")
    }
    sets = sum(part["part_kind"] in ("set", "normal", "dropset", "failure") for part in parts)
    return {**totals, "sets": sets or None}


def _details(
    conn: sqlite3.Connection, action: dict, item: dict, preview: dict, parts: dict
) -> dict:
    """This change's own numbers. `parts` holds each session's parts as the earlier changes left them."""
    key = action["item"]
    if key not in parts:
        query = "SELECT part_kind, distance_m, duration_s FROM session_parts WHERE plan_item_id=?"
        parts[key] = [dict(row) for row in conn.execute(query, (key,))]
    before = parts[key]
    parts[key] = action.get("parts") or before
    was = {f"was_{name}": value for name, value in _totals(before).items()}
    if action["action"] == "add_session":
        was = {}
    names = preview["delivery_targets"].get(key, [])
    return {
        "family": item["family"],
        **_totals(parts[key]),
        **was,
        "apps": [preview["delivery_apps"][name] for name in names],
    }


def _listed(actions: list[dict]) -> list[int]:
    """The index of each action the screen lists as a change, in order.

    A later action on a session or goal added in the same suggestion, such as the goal's
    forecast, folds into that session's Add line or the goal's line.
    """
    added: set[str] = set()
    listed = []
    for index, action in enumerate(actions):
        if action["action"] == "set_overview" or action.get("item") in added:
            continue
        if action["action"] in ("add_session", "set_goal"):
            added.add(action["item"])
        listed.append(index)
    return listed


def _range(forecast) -> str:
    unit = forecast["unit"]
    text = f"{_text(forecast['low'], unit)} to {_text(forecast['high'], unit)}"
    return text if unit == "minutes" else f"{text} {unit}"


def _forecast(conn: sqlite3.Connection, action: dict) -> Change:
    """A saved goal's new forecast range in place of the day, with the old range struck."""
    goal = conn.execute("SELECT target_json FROM goals WHERE id=?", (action["item"],)).fetchone()
    old = conn.execute(
        "SELECT low, high, unit FROM coach_forecasts WHERE goal_id=?", (action["item"],)
    ).fetchone()
    new, was = _range(action), old and _range(old)
    return Change(
        kind="goal",
        label=json.loads(goal[0])["description"],
        day=new,
        was_label=was if was != new else None,
    )


def _changes(conn: sqlite3.Connection, proposal: dict, preview: dict) -> list[Change]:
    after = {item["id"]: item for item in preview["items"]}
    parts: dict[str, list] = {}
    rows = []
    for index in _listed(proposal["actions"]):
        action = proposal["actions"][index]
        if action["action"] == "set_goal":
            rows.append(
                Change(kind="goal", label=action["target"]["description"], day=_day(action["date"]))
            )
            continue
        if action["action"] == "set_forecast":
            rows.append(_forecast(conn, action))
            continue
        item = after[action["item"]]
        label, day = item["label"], _day(item["local_date"])
        more = _details(conn, action, item, preview, parts)
        if action["action"] == "add_session":
            rows.append(Change(kind="add", label=label, day=day, **more))
            continue
        before = conn.execute(
            "SELECT label, local_date FROM plan_items WHERE id=?", (action["item"],)
        ).fetchone()
        old_label, old_day = before
        if action["action"] == "move_session":
            rows.append(
                Change(kind="move", label=old_label, day=day, was_day=_day(old_day), **more)
            )
        elif action["action"] == "remove_session":
            rows.append(Change(kind="remove", label=old_label, day=day, **more))
        else:
            was = old_label if label != old_label else None
            rows.append(Change(kind="change", label=label, day=day, was_label=was, **more))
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


def _plate_goal(action: dict) -> str | None:
    return ((action.get("layout") or {}).get("plate") or {}).get("goal_id")


def _unlink(action: dict, goals: set[str]) -> dict:
    """The action without links to dropped goals."""
    if not goals or "goal_ids" not in action:
        return action
    return {**action, "goal_ids": [g for g in action["goal_ids"] if g not in goals]}


def _keep(proposal: dict, drop: frozenset[int]) -> dict:
    """The proposal without the dropped changes. Change n is the nth action the screen lists."""
    listed = _listed(proposal["actions"])
    if not drop <= set(range(len(listed))):
        raise ValueError(UNKNOWN)
    if len(drop) == len(listed):
        raise ValueError(EMPTY)
    dropped = {listed[n] for n in drop}
    # Dropping an Add or a goal also drops the later actions folded into its line.
    gone = {
        proposal["actions"][i]["item"]
        for i in dropped
        if proposal["actions"][i]["action"] in ("add_session", "set_goal")
    }
    goals = {
        proposal["actions"][i]["item"]
        for i in dropped
        if proposal["actions"][i]["action"] == "set_goal"
    }
    actions = [
        _unlink(action, goals)
        for i, action in enumerate(proposal["actions"])
        if i not in dropped
        and action.get("item") not in gone
        and not (action["action"] == "set_overview" and _plate_goal(action) in goals)
    ]
    items = {action.get("item") for action in actions}
    targets = proposal.get("delivery_targets", {})
    return {
        **proposal,
        "actions": actions,
        "delivery_targets": {item: names for item, names in targets.items() if item in items},
    }


def save(db_path: Path, suggestion: int, now: datetime, drop: frozenset[int] = frozenset()) -> None:
    """Apply one open suggestion, less any dropped changes, as a screen approval.

    A plan that moved on marks it stale.
    """
    with closing(connect(db_path, "read_only")) as conn:
        row = conn.execute(
            "SELECT proposal_json FROM pending_proposals WHERE coach_run_id=? AND resolution IS NULL",
            (suggestion,),
        ).fetchone()
    if row is None:
        raise LookupError(GONE)
    proposal = _keep(json.loads(row[0]), drop)
    request_id = f"suggestion-{suggestion}"
    try:
        apply.save(db_path, proposal, request_id=request_id, approved_by="screen", now=now)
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
    async def save_route(suggestion: int, body: SaveBody | None = None) -> Done:
        drop = frozenset(body.drop) if body else frozenset()
        return await act(lambda path, run, at: save(path, run, at, drop), suggestion)

    @router.post("/api/proposals/{suggestion}/dismiss")
    async def dismiss_route(suggestion: int) -> Done:
        return await act(dismiss, suggestion)

    return router
