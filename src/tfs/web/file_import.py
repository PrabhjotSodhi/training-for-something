"""Take an app's export file from the dashboard. `tfs import` saves and reads files the same way."""

import shutil
import sqlite3
import zipfile
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from fnmatch import fnmatch
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel

from tfs.connectors.core.contract import load_manifests, to_utc_text
from tfs.connectors.core.runner import ConnectorUserError
from tfs.importer.raw_store import CHUNK_BYTES, save_raw
from tfs.importer.session import ImportResult
from tfs.persistence.sqlite import connect

# server reads this module's FileImport through settings.
if TYPE_CHECKING:
    from tfs.web.server import Body


class FileImport(BaseModel):
    """How far an app's newest export file got. month is the month being read, newest first."""

    state: Literal["copying", "reading", "done", "failed"]
    percent: int | None = None
    month: str | None = None
    stored: int | None = None
    rejected: int = 0
    message: str | None = None


class FileImports:
    """Save export files for the engine to read, one at a time per app."""

    def __init__(self, data_dir: Path, on_saved: Callable[[], None]) -> None:
        self._data_dir = data_dir
        self._on_saved = on_saved
        self._copying: dict[str, Body] = {}
        self._problems: dict[str, str] = {}
        self._months: dict[str, str] = {}
        self._results: dict[str, ImportResult] = {}
        self._unfinished: set[str] = set()

    def receive(self, name: str, file_name: str, body: "Body") -> str | None:
        """Save one export file and queue its read. Return the problem, or None when it is saved."""
        problem = None
        if self._copying.setdefault(name, body) is not body:
            problem = "Another file is still importing."
        else:
            self._problems.pop(name, None)
            try:
                self._save(name, file_name, body)
            except ConnectorUserError as error:
                self._problems[name] = problem = str(error)
            finally:
                del self._copying[name]
        # A browser shows a refusal only after it has sent the whole file.
        while problem and body.read(CHUNK_BYTES):
            pass
        return problem

    def _save(self, name: str, file_name: str, body: "Body") -> None:
        manifest = load_manifests().get(name)
        if manifest is None or not manifest["routes"]["files"]:
            raise ConnectorUserError("TFS has no app by that name.")
        ext = Path(file_name).suffix.lower().removeprefix(".")
        if ext != "zip":
            _find_export([file_name], manifest, file_name)
        if shutil.disk_usage(self._data_dir).free < body.max_body:
            raise ConnectorUserError(
                f"Your disk is full. This file needs {body.max_body / 1e9:.1f} GB."
            )
        check = partial(_check_zip, manifest, file_name) if ext == "zip" else None
        now = to_utc_text(datetime.now(UTC))
        with closing(connect(self._data_dir / "tfs.db", "save")) as conn:
            if _reading(conn, name):
                raise ConnectorUserError("Another file is still importing.")
            try:
                saved = save_raw(
                    conn, self._data_dir, name, "file", ext, body, now=now, check=check
                )
            except OSError as error:
                raise ConnectorUserError(
                    f"TFS could not save {file_name}: {error.strerror}."
                ) from error
            status, message = conn.execute(
                "SELECT status, message FROM files WHERE sha256 = ?", (saved.sha256,)
            ).fetchone()
            if not saved.is_new and status == "unreadable":
                raise ConnectorUserError(message)
            if not saved.is_new and status in ("ok", "partial"):
                raise ConnectorUserError(f"{file_name} was already imported.")
        self._months.pop(name, None)
        self._results.pop(name, None)
        self._unfinished.add(name)
        self._on_saved()

    def finished(self, results: list[ImportResult]) -> None:
        """Keep what each read stored, so the dashboard can show it."""
        for result in results:
            self._results[result.connector] = result
            self._problems.pop(result.connector, None)
        self._unfinished.clear()

    def state(self, conn: sqlite3.Connection, name: str) -> FileImport | None:
        """Say how far the newest file got. None when nothing was added since TFS started."""
        if body := self._copying.get(name):
            return FileImport(state="copying", percent=body.received * 100 // (body.max_body or 1))
        # A file's row says it is read before its last days are rebuilt.
        if name in self._unfinished or _reading(conn, name):
            # The dates waiting for a rebuild are the ones the reader just stored.
            (day,) = conn.execute("SELECT MIN(local_date) FROM rebuild_dates").fetchone()
            if day:
                self._months[name] = day[:7]
            return FileImport(state="reading", month=self._months.get(name))
        if problem := self._problems.get(name):
            return FileImport(state="failed", message=problem)
        result = self._results.get(name)
        if result is None:
            return None
        if result.status not in ("ok", "partial"):
            return FileImport(state="failed", message=result.message)
        return FileImport(
            state="done",
            stored=result.inserted + result.replaced + result.unchanged,
            rejected=sum(result.rejected.values()),
        )


def _find_export(names: list[str], manifest: dict, file_name: str) -> None:
    patterns = manifest["routes"]["files"]
    if not any(fnmatch(Path(name).name.lower(), pattern) for name in names for pattern in patterns):
        raise ConnectorUserError(f"TFS found no {manifest['label']} in {file_name}.")


def _check_zip(manifest: dict, file_name: str, path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile as error:
        raise ConnectorUserError(f"{file_name} is incomplete or damaged.") from error
    _find_export(names, manifest, file_name)


def _reading(conn: sqlite3.Connection, name: str) -> bool:
    found = "SELECT 1 FROM files WHERE connector = ? AND status IN ('new', 'reading')"
    return conn.execute(found, (name,)).fetchone() is not None
