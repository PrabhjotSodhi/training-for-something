"""Read-only connection details for the Settings page."""

from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Literal

from pydantic import BaseModel

from tfs import __version__, providers
from tfs.config import auto_enabled
from tfs.connectors.core.contract import load_manifests
from tfs.diagnostics import quiet_sources
from tfs.persistence.sqlite import connect


class Ask(BaseModel):
    key: str
    label: str
    secret: bool


class AppStatus(BaseModel):
    name: str
    label: str
    connected: bool
    last_received_at: str | None
    quiet: bool = False
    way: Literal["key", "sign_in", "phone", "file"]
    asks: list[Ask]
    opens: str | None
    steps: list[str]


class ToolStatus(BaseModel):
    label: str
    status: Literal["Connected", "Found, not connected", "Not installed"] | None


class PairedPhone(BaseModel):
    device: str | None
    paired_at: str | None


class TailscaleDevice(BaseModel):
    node_id: str
    name: str
    os: str | None
    last_seen_at: str
    removed: bool


class Settings(BaseModel):
    apps: list[AppStatus]
    tools: list[ToolStatus]
    phones: list[PairedPhone]
    devices: list[TailscaleDevice]
    version: str
    auto_update: bool = True


def _way(manifest: dict) -> str:
    if "sign_in" in manifest:
        return "sign_in"
    if manifest["routes"]["push"]:
        return "phone"
    return "file" if manifest["routes"]["files"] else "key"


def settings_reader(db: Path) -> Callable[[bool], Settings]:
    """Share one minute of tool checks across both screen listeners."""
    lock = Lock()
    expires = 0.0
    cached: list[ToolStatus] = []

    def read(check_tools: bool = True) -> Settings:
        nonlocal cached, expires
        if check_tools:
            with lock:
                if monotonic() >= expires:
                    programs, connected = providers.detect(Path.home())
                    cached = [
                        ToolStatus(
                            label=tool.label,
                            status="Connected"
                            if tool in connected
                            else "Found, not connected"
                            if program
                            else "Not installed",
                        )
                        for tool, program in programs.items()
                    ]
                    expires = monotonic() + 60
                tools = cached
        else:
            tools = [ToolStatus(label=tool.label, status=None) for tool in providers.ALL_TOOLS]
        with closing(connect(db, "read_only")) as conn:
            enabled = dict(
                conn.execute("SELECT connector, last_received_at FROM sources WHERE enabled = 1")
            )
            quiet = quiet_sources(conn, datetime.now(UTC).isoformat())
            phones = [
                PairedPhone(device=device, paired_at=paired_at)
                for device, paired_at in conn.execute(
                    "SELECT device, paired_at FROM phone_pairings WHERE code_expires_at IS NULL"
                    " ORDER BY paired_at DESC, rowid"
                )
            ]
            devices = [
                TailscaleDevice(
                    node_id=node_id, name=name, os=os, last_seen_at=seen, removed=bool(removed)
                )
                for node_id, name, os, seen, removed in conn.execute(
                    "SELECT node_id, name, os, last_seen_at, removed_at IS NOT NULL"
                    " FROM tailscale_devices ORDER BY last_seen_at DESC, name"
                )
            ]
        apps = [
            AppStatus(
                name=name,
                label=manifest["label"],
                connected=name in enabled,
                last_received_at=enabled.get(name),
                quiet=name in quiet,
                way=_way(manifest),
                asks=manifest["asks"],
                opens=manifest.get("setup", {}).get("opens"),
                steps=manifest.get("setup", {}).get("steps", []),
            )
            for name, manifest in load_manifests().items()
        ]
        return Settings(
            apps=apps,
            tools=tools,
            phones=phones,
            devices=devices,
            version=__version__,
            auto_update=auto_enabled(db.parent),
        )

    return read
