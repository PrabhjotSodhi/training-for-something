"""The first-run welcome: the person saves a goal on screen, then the AI tool plans a first week."""

import re
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from tfs.persistence.sqlite import connect
from tfs.proposals import apply, journal
from tfs.web.catalogue import DEFAULT_CARDS

PLATE_ROWS = ("readiness", "sleep_asleep", "resting_hr", "hrv_sdnn")


class GoalForm(BaseModel):
    type: str = Field(pattern=r"\S", max_length=40)
    name: str = Field(pattern=r"\S", max_length=80)
    date: str
    colour: Literal["orange", "blue", "green", "purple"]
    value: float | None = None
    unit: str | None = Field(default=None, max_length=20)


class Done(BaseModel):
    ok: bool


def save_goal(db_path: Path, form: GoalForm, now: datetime) -> None:
    """Save the goal and a plate in its colour as one screen approval. A bad date raises ValueError."""
    name = form.name.strip()
    goal_id = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "goal"
    target: dict = {"description": name}
    if form.value is not None and form.unit and form.unit.strip():
        target |= {"value": form.value, "unit": form.unit.strip()}
    with closing(connect(db_path, "read_only")) as conn:
        version = journal.version(conn)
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


def welcome_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """Routes for the welcome steps. `now` gives the person's local time."""
    router = APIRouter()

    @router.post("/api/welcome/goal")
    async def post_goal(form: GoalForm) -> Done:
        try:
            await run_in_threadpool(save_goal, db_path, form, now())
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return Done(ok=True)

    return router
