"""Devices that open TFS: Tailscale visits, the ones the computer removed, and their names."""

import sqlite3
from collections.abc import Callable
from contextlib import closing, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, StringConstraints

from tfs.cli import _tailscale
from tfs.connectors.core.contract import to_utc_text
from tfs.persistence.sqlite import connect, transaction
from tfs.web.proposals import Done

# How long one Tailscale lookup and its saved visit stand for an address.
RECHECK_AFTER = timedelta(minutes=1)


class Devices:
    """Note each Tailscale device that opens TFS. The computer can remove one for good."""

    def __init__(
        self,
        db: Path,
        *,
        whois: Callable[[str], tuple[str, str, str | None] | None] = _tailscale.whois,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._db = db
        self._whois = whois
        self._now = now
        self._lock = Lock()
        self._checked: dict[str, tuple[datetime, bool]] = {}

    def removed(self, address: str) -> bool:
        """Note a visit from this tailnet address. Say whether the computer removed its device."""
        now = self._now()
        with self._lock:
            checked = self._checked.get(address)
        if checked and now - checked[0] < RECHECK_AFTER:
            return checked[1]
        device = self._whois(address)
        with closing(connect(self._db)) as conn:
            if device:
                node_id, name, os = device
                # A page never waits for a sync or an update to finish saving. The next visit is noted.
                conn.execute("PRAGMA busy_timeout=0")
                with suppress(sqlite3.OperationalError), transaction(conn):
                    conn.execute(
                        "INSERT INTO tailscale_devices (node_id, name, os, address, last_seen_at)"
                        " VALUES (?, ?, ?, ?, ?) ON CONFLICT (node_id) DO UPDATE SET"
                        " name = excluded.name, os = excluded.os, address = excluded.address,"
                        " last_seen_at = excluded.last_seen_at",
                        (node_id, name, os, address, to_utc_text(now)),
                    )
                row = conn.execute(
                    "SELECT removed_at FROM tailscale_devices WHERE node_id = ?", (node_id,)
                ).fetchone()
            else:
                # Tailscale could not name the caller, so the last device seen at this address decides.
                row = conn.execute(
                    "SELECT removed_at FROM tailscale_devices WHERE address = ?"
                    " ORDER BY last_seen_at DESC LIMIT 1",
                    (address,),
                ).fetchone()
        removed = bool(row and row[0])
        with self._lock:
            self._checked[address] = (now, removed)
        return removed

    def remove(self, node_id: str) -> bool:
        """Keep this device out of TFS. Return False when TFS never saw it or already removed it."""
        with closing(connect(self._db)) as conn, transaction(conn):
            changed = conn.execute(
                "UPDATE tailscale_devices SET removed_at = ? WHERE node_id = ? AND removed_at IS NULL",
                (to_utc_text(self._now()), node_id),
            ).rowcount
        with self._lock:
            self._checked.clear()
        return changed == 1


class DeviceName(BaseModel):
    """A new name. An empty one brings back the device's own."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]


def rename_router(db: Path) -> APIRouter:
    """Routes to rename a device, from the computer or a phone."""
    router = APIRouter()

    async def save(sql: str, key: str | int, new: DeviceName) -> Done:
        def write() -> int:
            with closing(connect(db, "save")) as conn:
                return conn.execute(sql, (new.name or None, key)).rowcount

        if not await run_in_threadpool(write):
            raise HTTPException(404, "TFS has not seen that device.")
        return Done(ok=True)

    @router.post("/api/devices/{node_id}/rename")
    async def rename_device(node_id: str, new: DeviceName) -> Done:
        return await save(
            "UPDATE tailscale_devices SET given_name = ? WHERE node_id = ?", node_id, new
        )

    @router.post("/api/phones/{phone_id}/rename")
    async def rename_phone(phone_id: int, new: DeviceName) -> Done:
        return await save("UPDATE phone_pairings SET given_name = ? WHERE rowid = ?", phone_id, new)

    return router
