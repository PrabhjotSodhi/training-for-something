"""The first-run welcome: the person says what they train for, then their AI tool plans it."""

import json
import logging
import re
import sqlite3
import threading
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from tfs import providers
from tfs.connectors.core.contract import FAMILIES, load_manifests, to_utc_text
from tfs.mcp.tool_access import open_reader
from tfs.persistence.sqlite import connect, transaction
from tfs.proposals import apply
from tfs.providers import claude_code
from tfs.web.catalogue import DEFAULT_CARDS

PLATE_ROWS = ("readiness", "sleep_asleep", "resting_hr", "hrv_sdnn")
NO_TOOL = "Connect an AI tool first."
UNCHECKED = "Your AI tool answered, but its plan did not pass the TFS checks."


class PlanRequest(BaseModel):
    type: str = Field(pattern=r"\S", max_length=40)
    sentence: str = Field(default="", max_length=200)
    colour: Literal["orange", "blue", "green", "purple"]
    wait_for_data: bool = True
    days: list[
        Literal["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    ] = Field(default_factory=list, max_length=7)


class Welcome(BaseModel):
    plan_message: str
    planner: str | None


class PlanStarted(BaseModel):
    run: int | None
    waiting_for: list[str]


class Session(BaseModel):
    date: str
    label: str
    family: str
    minutes: int


class FirstPlan(BaseModel):
    why: str
    goal: str | None
    goal_date: str | None
    sessions: list[Session]


class PlanRun(BaseModel):
    status: Literal["running", "ready", "failed"]
    message: str | None
    plan: FirstPlan | None = None


def _planner_connected() -> bool:
    planner = next(tool for tool in providers.PROVIDERS if tool.label == claude_code.LABEL)
    program = providers.find(planner)
    return bool(program and providers.is_connected(program, planner, Path.home()))


def _in_background(job: Callable[[], None]) -> None:
    threading.Thread(target=job, name="tfs-first-plan", daemon=True).start()


def _store_first_plan(
    conn: sqlite3.Connection, db_path: Path, run_id: int, answer: str, colour: str, now: datetime
) -> None:
    blocks = re.findall(r"^```(?:json)?[ \t]*\r?\n(.*?)^```[ \t]*\r?$", answer, re.M | re.S | re.I)
    if len(blocks) != 1:
        return
    try:
        proposal = json.loads(blocks[0])
        if not isinstance(proposal, dict) or not isinstance(proposal.get("actions"), list):
            return
        first, last = now.date().isoformat(), (now.date() + timedelta(days=6)).isoformat()
        actions = proposal["actions"]
        goals = actions[:1] if actions and actions[0].get("action") == "set_goal" else []
        forecasts = [
            action
            for action in actions[1:2]
            if goals
            and action.get("action") == "set_forecast"
            and action.get("item") == goals[0].get("item")
        ]
        sessions = actions[len(goals) + len(forecasts) :]
        if not sessions or any(
            action.get("action") != "add_session" or not first <= action.get("date", "") <= last
            for action in sessions
        ):
            return
        if goals:
            plate = {"goal_id": goals[0]["item"], "colour": colour, "rows": list(PLATE_ROWS)}
            layout = {"plate": plate, "cards": list(DEFAULT_CARDS)}
            actions.append({"action": "set_overview", "item": "overview", "layout": layout})
        preview = apply.preview(db_path, proposal, now=now)
    except (ValueError, RecursionError, AttributeError, KeyError, TypeError):
        return
    proposal["delivery_targets"] = preview["delivery_targets"]
    conn.execute(
        "INSERT INTO pending_proposals (coach_run_id, proposal_json, preview_json, created_at)"
        " SELECT id, ?, ?, finished_at FROM coach_runs WHERE id=? AND status='done'",
        (json.dumps(proposal), json.dumps(preview), run_id),
    )


def _labels(db_path: Path, *, waiting: bool) -> list[str]:
    with closing(connect(db_path, "read_only")) as conn:
        names = [
            row[0]
            for row in conn.execute(
                "SELECT connector FROM sources WHERE enabled = 1"
                " AND (? = 0 OR last_received_at IS NULL) ORDER BY connector",
                (waiting,),
            )
        ]
    manifests = load_manifests()
    return [manifests[name]["label"] for name in names if name in manifests]


def waiting_for(db_path: Path) -> list[str]:
    """Name the connected apps that have sent no data yet."""
    return _labels(db_path, waiting=True)


def connected_apps(db_path: Path) -> list[str]:
    """Name every connected app."""
    return _labels(db_path, waiting=False)


def _recent_pattern(db_path: Path, today: date) -> str:
    # Six full weeks give each weekday the same number of chances. Today is incomplete.
    with closing(open_reader(db_path)) as conn:
        rows = conn.execute(
            "SELECT local_date, duration_min FROM coach_v1_workouts"
            " WHERE local_date >= ? AND local_date < ?",
            ((today - timedelta(weeks=6)).isoformat(), today.isoformat()),
        ).fetchall()
    if not rows:
        return " No recent workouts recorded. Keep the draft flexible and avoid assuming a routine."
    days = {date.fromisoformat(day) for day, _ in rows}
    counts = Counter(day.weekday() for day in days)
    names = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    pattern = ", ".join(f"{names[i]}: {counts[i]}" for i in sorted(counts))
    minutes = [n for _, n in rows if n and n > 0]
    duration = f", median session {median(minutes):g} min" if minutes else ""
    return f" Recorded training days in the past six weeks ({pattern}){duration}."


def start_plan(
    db_path: Path, request: PlanRequest, clock: Callable[[], datetime]
) -> tuple[int, Callable[[], None] | None]:
    """Claim the first-plan run and return its ID with the job to run, or no job when one runs already."""
    now = clock()
    first, last = now.date(), now.date() + timedelta(days=6)
    apps = ", ".join(connected_apps(db_path)) or "none yet"
    preferred = f" Preferred training days: {', '.join(request.days)}." if request.days else ""
    question = (
        f"I am training for: {request.type}. In my words: {json.dumps(request.sentence.strip())}."
        f"{preferred} My connected apps: {apps}."
        f"{_recent_pattern(db_path, first)}"
        " My stated availability, time limits and saved limits take priority over history."
        " Keep unavailable days free. Check existing sessions across the seven dates before adding any."
        " Use repeated training days only to break ties between suitable days. Never infer"
        " availability or rest from missing workouts. Keep sparse history tentative."
        " For a named event, verify the date against the official schedule for that year."
        " Include its URL in sources and do not guess a date. Flag conflicts with a saved goal"
        " in why without changing that goal. Plan my first week of"
        " training. Return one proposal in a fenced JSON block with plan_version (read"
        " coach_v1_plan_state), why, sources and actions. If I have no goal yet, start with one"
        ' set_goal action: "action", "item" (a new id), "type", "date" (a future YYYY-MM-DD) and'
        ' "target" ({"description"}, plus "value" and "unit" when there is a clear number). Follow'
        ' it with one set_forecast action for that goal: "action", "item" (the goal id), "low"'
        ' and "high" (your estimated range), "unit" and "method" (how you estimated it). Then'
        f" use only add_session, dated {first} to {last}. An add_session action has"
        ' "action", "item" (a new id), "date" (YYYY-MM-DD), "family"'
        f' (one of {", ".join(FAMILIES)}, or rest with empty "parts" for a day you mean as rest),'
        ' "label", "parts" (each with "part_kind" and any of'
        ' "duration_s", "distance_m", "reps", "weight_kg", "avg_hr"), "goal_ids" and "why"'
        " (one or two short sentences: how the session should feel and what it is for)."
        " A run has one part for each step: warmup, run, recovery or cooldown, each with"
        " duration_s and distance_m, and avg_hr as its target when my heart rate history supports one."
    )
    with closing(connect(db_path)) as conn, transaction(conn):
        running = conn.execute(
            "SELECT id FROM coach_runs WHERE question=? AND status='running'", (question,)
        ).fetchone()
        if running:
            return running[0], None
        # Same goal and apps, an open plan and no data since it started: show that plan again.
        kept = conn.execute(
            "SELECT c.id FROM coach_runs c JOIN pending_proposals p ON p.coach_run_id = c.id"
            " WHERE c.question=? AND c.status='done' AND p.resolution IS NULL AND NOT EXISTS"
            " (SELECT 1 FROM sources WHERE enabled = 1 AND last_received_at > c.started_at)"
            " ORDER BY c.id DESC",
            (question,),
        ).fetchone()
        if kept:
            return kept[0], None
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
                on_answer=lambda conn, answer: _store_first_plan(
                    conn, db_path, run_id, answer, request.colour, clock()
                ),
            )
        except (OSError, sqlite3.Error):
            logging.getLogger(__name__).error("TFS could not finish the first plan.")

    return run_id, plan


def _first_plan(proposal: dict) -> FirstPlan:
    goal = next((a for a in proposal["actions"] if a["action"] == "set_goal"), None)
    return FirstPlan(
        why=proposal["why"],
        goal=goal and goal["target"]["description"],
        goal_date=goal and goal["date"],
        sessions=[
            Session(
                date=action["date"],
                label=action["label"],
                family=action["family"],
                minutes=round(sum(part.get("duration_s", 0) for part in action["parts"]) / 60),
            )
            for action in proposal["actions"]
            if action["action"] == "add_session"
        ],
    )


def plan_status(db_path: Path, run_id: int) -> PlanRun:
    """Say whether the first-plan run is still going, left a plan to look at, or failed and why."""
    with closing(connect(db_path, "read_only")) as conn:
        row = conn.execute(
            "SELECT c.status, c.error_message, p.proposal_json FROM coach_runs c"
            " LEFT JOIN pending_proposals p ON p.coach_run_id = c.id WHERE c.id=?",
            (run_id,),
        ).fetchone()
    if row is None:
        raise LookupError("No such plan run.")
    status, message, proposal = row
    if status == "running":
        return PlanRun(status="running", message=None)
    if proposal:
        return PlanRun(status="ready", message=None, plan=_first_plan(json.loads(proposal)))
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
            planner=claude_code.LABEL if connected else None,
        )

    @router.post("/api/welcome/plan")
    async def post_plan(request: PlanRequest) -> PlanStarted:
        if request.wait_for_data:
            waiting = await run_in_threadpool(waiting_for, db_path)
            if waiting:
                return PlanStarted(run=None, waiting_for=waiting)
        if not await run_in_threadpool(planner_connected):
            raise HTTPException(409, NO_TOOL)
        run_id, plan = await run_in_threadpool(start_plan, db_path, request, now)
        if plan:
            start(plan)
        return PlanStarted(run=run_id, waiting_for=[])

    @router.get("/api/welcome/plan/{run_id}")
    async def get_plan(run_id: int) -> PlanRun:
        try:
            return await run_in_threadpool(plan_status, db_path, run_id)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error

    return router
