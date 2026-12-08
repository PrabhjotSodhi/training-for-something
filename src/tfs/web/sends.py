"""Send one planned session into an app target, such as a Hevy routine, from the dashboard."""

import uuid
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from tfs.connectors.core.contract import load_manifests
from tfs.persistence.sqlite import connect
from tfs.proposals import apply, journal

WHY = "Sent from the dashboard."


class Target(BaseModel):
    id: str
    title: str


class SendBody(BaseModel):
    target: str


class Done(BaseModel):
    ok: bool


def targets(db_path: Path, app: str) -> list[Target]:
    """The app's targets from its last sync, by title."""
    with closing(connect(db_path, "read_only")) as conn:
        rows = conn.execute(
            "SELECT remote_id, title FROM app_targets WHERE connector = ? ORDER BY title",
            (app,),
        ).fetchall()
    return [Target(id=remote_id, title=title) for remote_id, title in rows]


def send(db_path: Path, item: str, app: str, target: str, now: datetime) -> None:
    """Point the session at the target and queue it, as a screen approval."""
    with closing(connect(db_path, "read_only")) as conn:
        row = conn.execute("SELECT family FROM plan_items WHERE id = ?", (item,)).fetchone()
        version = journal.version(conn)
        known = conn.execute(
            "SELECT 1 FROM app_targets WHERE connector = ? AND remote_id = ?", (app, target)
        ).fetchone()
    if row is None:
        raise LookupError("This session is no longer in your plan.")
    if known is None:
        raise PermissionError("Pick a routine from the list. Sync the app if it is missing.")
    manifest = load_manifests().get(app)
    if manifest is None or row[0] not in manifest["sends"]:
        raise PermissionError("This app does not take this kind of session.")
    proposal = {
        "plan_version": version,
        "why": WHY,
        "sources": [],
        "actions": [{"action": "change_session", "item": item, "send_into": {app: target}}],
    }
    preview = apply.preview(db_path, proposal, now=now)
    if app not in preview["delivery_targets"].get(item, []):
        raise PermissionError(f"Connect {manifest['label']} before sending to it.")
    proposal["delivery_targets"] = preview["delivery_targets"]
    apply.save(db_path, proposal, request_id=f"send-{uuid.uuid4()}", approved_by="screen", now=now)


def sends_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """Routes behind Send to an app on a planned session."""
    router = APIRouter()

    @router.get("/api/apps/{app}/targets")
    async def list_targets(app: str) -> list[Target]:
        return await run_in_threadpool(targets, db_path, app)

    @router.post("/api/plan/{item}/send/{app}")
    async def send_route(item: str, app: str, body: SendBody) -> Done:
        try:
            await run_in_threadpool(send, db_path, item, app, body.target, now())
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        except PermissionError as error:
            raise HTTPException(400, str(error)) from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        return Done(ok=True)

    return router
