"""Read-only connection details for the Settings page."""

from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Literal

from pydantic import BaseModel

from tfs import __version__, providers, sign_in_start
from tfs.config import auto_enabled
from tfs.connectors.core.contract import load_manifests
from tfs.diagnostics import quiet_sources
from tfs.persistence.sqlite import connect
from tfs.web.file_import import FileImport, FileImports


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
    file_import: FileImport | None = None


class ToolStatus(BaseModel):
    label: str
    status: Literal["Connected", "Found, not connected", "Not installed"] | None


class PairedPhone(BaseModel):
    id: int
    name: str | None
    device: str | None
    paired_at: str | None


class TailscaleDevice(BaseModel):
    node_id: str
    name: str
    os: str | None
    last_seen_at: str


class Settings(BaseModel):
    apps: list[AppStatus]
    tools: list[ToolStatus]
    phones: list[PairedPhone]
    devices: list[TailscaleDevice]
    version: str
    auto_update: bool = True
    start_at_sign_in: bool | None = None


def _way(manifest: dict) -> str:
    if "sign_in" in manifest:
        return "sign_in"
    if manifest["routes"]["push"]:
        return "phone"
    return "file" if manifest["routes"]["files"] else "key"


class ToolChecks:
    """The last known state of each AI tool, checked again after a minute."""

    def __init__(self) -> None:
        self.latest = [ToolStatus(label=tool.label, status=None) for tool in providers.ALL_TOOLS]
        self._expires = 0.0
        self._lock = Lock()

    def check(self) -> list[ToolStatus]:
        """Return each tool's state, asking the tools when the last answer is over a minute old."""
        with self._lock:
            if monotonic() >= self._expires:
                programs, connected = providers.detect(Path.home())
                self.latest = [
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
                self._expires = monotonic() + 60
            return self.latest

    def connect(self, connect_tool: Callable[[str], str | None], label: str) -> str | None:
        """Connect one tool and remember its new state. Return the problem, if any."""
        problem = connect_tool(label)
        # A check that began before the connection holds the lock, so its older answer cannot land last.
        with self._lock:
            self._expires = 0.0
            if problem is None:
                self.latest = [
                    ToolStatus(label=label, status="Connected") if tool.label == label else tool
                    for tool in self.latest
                ]
        return problem


def settings_reader(
    db: Path, tools: ToolChecks | None = None, files: FileImports | None = None
) -> Callable[[bool], Settings]:
    """Read the Settings page. Without tool checks, it holds each tool's last known state."""
    checks = tools or ToolChecks()

    def read(check_tools: bool = True) -> Settings:
        tool_states = checks.check() if check_tools else checks.latest
        with closing(connect(db, "read_only")) as conn:
            enabled = dict(
                conn.execute("SELECT connector, last_received_at FROM sources WHERE enabled = 1")
            )
            quiet = quiet_sources(conn, datetime.now(UTC).isoformat())
            phones = [
                PairedPhone(id=id, name=name, device=device, paired_at=paired_at)
                for id, name, device, paired_at in conn.execute(
                    "SELECT rowid, given_name, device, paired_at FROM phone_pairings"
                    " WHERE code_expires_at IS NULL ORDER BY paired_at DESC, rowid"
                )
            ]
            devices = [
                TailscaleDevice(node_id=node_id, name=name, os=os, last_seen_at=seen)
                for node_id, name, os, seen in conn.execute(
                    "SELECT node_id, coalesce(given_name, name), os, last_seen_at"
                    " FROM tailscale_devices"
                    " WHERE removed_at IS NULL ORDER BY last_seen_at DESC, 2"
                )
            ]
            manifests = load_manifests()
            imports = {
                name: files.state(conn, name)
                for name, manifest in manifests.items()
                if files and manifest["routes"]["files"]
            }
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
                file_import=imports.get(name),
            )
            for name, manifest in manifests.items()
        ]
        return Settings(
            apps=apps,
            tools=tool_states,
            phones=phones,
            devices=devices,
            version=__version__,
            auto_update=auto_enabled(db.parent),
            start_at_sign_in=sign_in_start.is_on(),
        )

    return read
