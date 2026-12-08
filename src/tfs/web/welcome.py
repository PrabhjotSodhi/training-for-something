"""The first-run welcome: the person saves a goal on screen, then the AI tool plans a first week."""

import json
import logging
import re
import sqlite3
import threading
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from tfs import providers
from tfs.cli import terminal_command
from tfs.connectors.core.contract import FAMILIES, to_utc_text
from tfs.persistence.sqlite import connect, transaction
from tfs.proposals import apply, journal
from tfs.providers import claude_code
from tfs.web.catalogue import DEFAULT_CARDS

PLATE_ROWS = ("readiness", "sleep_asleep", "resting_hr", "hrv_sdnn")
NO_TOOL = "Connect an AI tool first. Run python -m tfs setup on this computer."
NO_GOAL = "Save a goal first."
UNCHECKED = "Your AI tool answered, but its plan did not pass the TFS checks."


class GoalForm(BaseModel):
    type: str = Field(pattern=r"\S", max_length=40)
    name: str = Field(pattern=r"\S", max_length=80)
    date: str
    colour: Literal["orange", "blue", "green", "purple"]
    value: float | None = None
    unit: str | None = Field(default=None, max_length=20)


class Done(BaseModel):
    ok: bool


class Welcome(BaseModel):
    plan_message: str
    setup_command: str
    planner: str | None


class PlanStarted(BaseModel):
    run: int


class PlanRun(BaseModel):
    status: Literal["running", "ready", "failed"]
    message: str | None


def save_goal(db_path: Path, form: GoalForm, now: datetime) -> None:
    """Save the goal and a plate in its colour as one screen approval. A bad date raises ValueError."""
    name = form.name.strip()
    target: dict = {"description": name}
    if form.value is not None and form.unit and form.unit.strip():
        target |= {"value": form.value, "unit": form.unit.strip()}
    with closing(connect(db_path, "read_only")) as conn:
        version = journal.version(conn)
        # Going Back and saving again edits the goal already on the plate.
        (on_plate,) = conn.execute(
            "SELECT max(json_extract(layout_json, '$.plate.goal_id')) FROM overview_layout"
        ).fetchone()
    goal_id = on_plate or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "goal"
    plate = {"goal_id": goal_id, "colour": form.colour, "rows": list(PLATE_ROWS)}
    proposal = {
        "plan_version": version,
        "why": "Set on the welcome screen.",
        "sources": [],
        "actions": [
            {
                "action": "set_goal",
                "item": goal_id,
                "type": form.type.strip(),
                "date": form.date,
                "target": target,
            },
            {
                "action": "set_overview",
                "item": "overview",
                "layout": {"plate": plate, "cards": list(DEFAULT_CARDS)},
            },
        ],
    }
    proposal["delivery_targets"] = apply.preview(db_path, proposal, now=now)["delivery_targets"]
    apply.save(
        db_path, proposal, request_id=f"welcome-goal-{version}", approved_by="screen", now=now
    )


def _planner_connected() -> bool:
    _, connected = providers.detect(Path.home())
    return any(tool.label == claude_code.LABEL for tool in connected)


def _in_background(job: Callable[[], None]) -> None:
    threading.Thread(target=job, name="tfs-first-week", daemon=True).start()


def _store_first_week(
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
    first, last = now.date().isoformat(), (now.date() + timedelta(days=6)).isoformat()
    if not proposal["actions"] or any(
        action["action"] != "add_session" or not first <= action["date"] <= last
        for action in proposal["actions"]
    ):
        return
    proposal["delivery_targets"] = preview["delivery_targets"]
    conn.execute(
        "INSERT INTO pending_proposals (coach_run_id, proposal_json, preview_json, created_at)"
        " SELECT id, ?, ?, finished_at FROM coach_runs WHERE id=? AND status='done'",
        (json.dumps(proposal), json.dumps(preview), run_id),
    )


def start_plan(
    db_path: Path, clock: Callable[[], datetime]
) -> tuple[int, Callable[[], None] | None]:
    """Claim the first-week run and return its ID with the job to run, or no job when one runs already."""
    now = clock()
    with closing(connect(db_path)) as conn, transaction(conn):
        goal = conn.execute(
            "SELECT id, type, local_date, target_json FROM goals ORDER BY local_date LIMIT 1"
        ).fetchone()
        if goal is None:
            raise LookupError(NO_GOAL)
        first, last = now.date(), now.date() + timedelta(days=6)
        question = (
            f"Plan my first week of training for my goal {json.dumps(dict(goal))}. "
            "Return one proposal in a fenced JSON block with plan_version (read coach_v1_plan_state),"
            f" why, sources and actions. Use only add_session, dated {first} to {last}. An"
            ' add_session action has "action", "item" (a new id), "date" (YYYY-MM-DD), "family"'
            f' (one of {", ".join(FAMILIES)}), "label", "parts" (each with "part_kind" and any of'
            ' "duration_s", "distance_m", "reps", "weight_kg") and "goal_ids".'
        )
        running = conn.execute(
            "SELECT id FROM coach_runs WHERE question=? AND status='running'", (question,)
        ).fetchone()
        if running:
            return running[0], None
        run_id = conn.execute(
            "INSERT INTO coach_runs(question, tool, status, started_at)"
            " VALUES (?, ?, 'running', ?) RETURNING id",
            (question, claude_code.COMMAND, to_utc_text(now)),
        ).fetchone()[0]

    def plan() -> None:
        try:
            claude_code.finish_run(
                db_path,
                run_id,
                question,
                now.date(),
                on_answer=lambda conn, answer: _store_first_week(
                    conn, db_path, run_id, answer, clock()
                ),
            )
        except (OSError, sqlite3.Error):
            logging.getLogger(__name__).error("TFS could not finish the first-week plan.")

    return run_id, plan


def plan_status(db_path: Path, run_id: int) -> PlanRun:
    """Say whether the first-week run is still going, left a suggestion, or failed and why."""
    with closing(connect(db_path, "read_only")) as conn:
        row = conn.execute(
            "SELECT c.status, c.error_message, p.coach_run_id IS NOT NULL FROM coach_runs c"
            " LEFT JOIN pending_proposals p ON p.coach_run_id = c.id WHERE c.id=?",
            (run_id,),
        ).fetchone()
    if row is None:
        raise LookupError("No such plan run.")
    status, message, stored = row
    if status == "running":
        return PlanRun(status="running", message=None)
    if stored:
        return PlanRun(status="ready", message=None)
    return PlanRun(status="failed", message=message or UNCHECKED)


def welcome_router(
    db_path: Path,
    now: Callable[[], datetime],
    *,
    planner_connected: Callable[[], bool] = _planner_connected,
    start: Callable[[Callable[[], None]], None] = _in_background,
) -> APIRouter:
    """Routes for the welcome steps. `now` gives the person's local time."""
    router = APIRouter()

    @router.get("/api/welcome")
    async def get_welcome() -> Welcome:
        connected = await run_in_threadpool(planner_connected)
        return Welcome(
            plan_message=providers.PLAN_MESSAGE,
            setup_command=terminal_command("setup"),
            planner=claude_code.LABEL if connected else None,
        )

    @router.post("/api/welcome/plan")
    async def post_plan() -> PlanStarted:
        if not await run_in_threadpool(planner_connected):
            raise HTTPException(409, NO_TOOL)
        try:
            run_id, plan = await run_in_threadpool(start_plan, db_path, now)
        except LookupError as error:
            raise HTTPException(409, str(error)) from error
        if plan:
            start(plan)
        return PlanStarted(run=run_id)

    @router.get("/api/welcome/plan/{run_id}")
    async def get_plan(run_id: int) -> PlanRun:
        try:
            return await run_in_threadpool(plan_status, db_path, run_id)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error

    @router.post("/api/welcome/goal")
    async def post_goal(form: GoalForm) -> Done:
        try:
            await run_in_threadpool(save_goal, db_path, form, now())
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return Done(ok=True)

    return router
