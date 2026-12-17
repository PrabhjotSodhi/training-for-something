"""One import run: read a saved file, store its records and rebuild the dates it changed."""

import fnmatch
import json
import logging
import sqlite3
import tempfile
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import tzinfo
from importlib.util import find_spec
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from types import TracebackType
from typing import BinaryIO

from tfs import browser_sign_in, password_store, scores
from tfs.connectors.core import runner
from tfs.connectors.core.contract import load_manifest, load_manifests
from tfs.duplicates import workouts
from tfs.importer import records
from tfs.importer.raw_store import FileConflictError, SavedFile, save_raw
from tfs.persistence.sqlite import transaction, wait_for_saves
from tfs.proposals import matching
from tfs.source_priority import daily_totals

logger = logging.getLogger(__name__)

_READER_STATUSES = ("ok", "partial", "unreadable")
_FETCH_TIMEOUT_S = 600
_FETCH_ERRORS = (
    runner.RunnerTimeoutError,
    runner.RunnerFailedError,
    runner.ConnectorUserError,
    password_store.PasswordStoreError,
    FileConflictError,
    OSError,
    ValueError,
    sqlite3.Error,
)


@dataclass(frozen=True)
class ImportResult:
    """What reading one file did. skipped means the file was already read or another process holds it."""

    sha256: str
    connector: str
    status: str
    message: str | None
    inserted: int = 0
    replaced: int = 0
    unchanged: int = 0
    deleted: int = 0
    rejected: dict[str, int] = field(default_factory=dict)
    skipped: bool = False


@dataclass(frozen=True)
class SyncResult:
    """What one sync did. needs_you is a message when the user must act. summary is the line to show."""

    connector: str
    files_saved: int
    needs_you: str | None
    results: list[ImportResult]
    summary: str


class NoReaderError(Exception):
    """No connector reads a file with this name."""


class AmbiguousRouteError(Exception):
    """More than one connector reads a file with this name."""


class _Failure:
    """Swallow any error raised in the block and keep only its type name.

    An error's message or traceback can quote the file's contents, so neither is kept.
    """

    error_name: str | None = None

    def __enter__(self) -> "_Failure":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        if exc_type is None or not issubclass(exc_type, Exception):
            return False
        self.error_name = exc_type.__name__
        return True


def route_file(name: str, manifests: dict) -> tuple[str, str, str]:
    """Return the connector, format and extension for a file name, matching routes.files without regard to case."""
    folded = name.lower()
    matches = sorted(
        connector
        for connector, manifest in manifests.items()
        if any(
            fnmatch.fnmatchcase(folded, pattern.lower()) for pattern in manifest["routes"]["files"]
        )
    )
    if not matches:
        raise NoReaderError(f"No connector reads {name}.")
    if len(matches) > 1:
        raise AmbiguousRouteError(
            f"More than one connector reads {name}: {' and '.join(matches)}. "
            "Choose one with --connector."
        )
    return matches[0], "file", Path(folded).suffix.removeprefix(".")


def import_file(
    conn: sqlite3.Connection,
    data_dir: Path,
    path: Path,
    *,
    now: str,
    connector: str | None = None,
    tz: tzinfo | None = None,
) -> ImportResult:
    """Save one file under the connector that reads it, read every pending file and return the result for this one."""
    path = path.resolve()
    if connector is None:
        connector, fmt, ext = route_file(path.name, load_manifests())
    else:
        manifest = load_manifests().get(connector)
        if manifest is None or not manifest["routes"]["files"]:
            raise NoReaderError(f"No connector named {connector} reads files.")
        fmt, ext = "file", path.suffix.lower().removeprefix(".")
    with path.open("rb") as source:
        saved = save_raw(conn, data_dir, connector, fmt, ext, source, now=now)
    results = process_pending(conn, data_dir, tz=tz, retry_failed=True)
    return next((r for r in results if r.sha256 == saved.sha256), None) or read_file(
        conn, data_dir, saved.sha256, tz=tz
    )


def sync(
    conn: sqlite3.Connection,
    data_dir: Path,
    connector: str,
    *,
    now: str,
    tz: tzinfo | None = None,
    module: str | None = None,
) -> SyncResult:
    """Fetch from one app, save every page, move the cursor with the last page and read what is new."""
    if module is None:
        manifest = load_manifests().get(connector)
        if manifest is None:
            raise ValueError(f"No connector named {connector}.")
    else:
        manifest = load_manifest(_module_folder(module) / "manifest.json")
    label = manifest["label"]
    if not manifest["routes"]["fetch"]:
        raise ValueError(f"{label} does not fetch.")
    with transaction(conn):
        conn.execute(
            "INSERT INTO sources (connector, last_attempt_at) VALUES (?, ?)"
            " ON CONFLICT (connector) DO UPDATE SET last_attempt_at = excluded.last_attempt_at",
            (connector, now),
        )
    saved: list[SavedFile] = []
    needs_you = None
    disable_source = False
    try:
        last_error = _fetch_and_save(conn, data_dir, connector, manifest, now, module, saved)
    except _FETCH_ERRORS as error:
        last_error, needs_you = str(error), f"{label}: {error}"
    else:
        disable_source = last_error == "disable_source"
        if disable_source or last_error == "auth_failed":
            needs_you = f"Reconnect {label}: python -m tfs connect {connector}"
    with transaction(conn):
        conn.execute(
            "UPDATE sources SET last_error = ?, enabled = CASE WHEN ? THEN 0 ELSE enabled END"
            " WHERE connector = ?",
            (needs_you if disable_source else last_error, disable_source, connector),
        )
    results = process_pending(conn, data_dir, tz=tz, retry_failed=True, module=module)
    stored = sum(
        result.inserted + result.replaced + result.unchanged
        for result in results
        if result.connector == connector
    )
    summary = needs_you or (
        f"{label}: {last_error}"
        if last_error
        else f"{label}: {_count(len(saved), 'file')}, {_count(stored, 'record')} stored."
    )
    return SyncResult(connector, len(saved), needs_you, results, summary)


def read_file(
    conn: sqlite3.Connection,
    data_dir: Path,
    sha256: str,
    *,
    tz: tzinfo | None = None,
    timeout_s: float = 3600,
    module: str | None = None,
) -> ImportResult:
    """Read one registered file, store its records and set its status last."""
    row = _file_row(conn, sha256)
    # Only the process that moves the row to reading may read the file.
    with transaction(conn):
        claimed = conn.execute(
            "UPDATE files SET status = 'reading' WHERE sha256 = ? AND status IN ('new', 'failed')",
            (sha256,),
        ).rowcount
    if not claimed:
        current = _file_row(conn, sha256)
        return ImportResult(
            sha256, current["connector"], current["status"], current["message"], skipped=True
        )
    path = data_dir / "raw" / row["connector"] / row["format"] / f"{sha256}.{row['ext']}"
    with _Failure() as failure, tempfile.TemporaryDirectory() as workdir:
        version = _reader_version(row["connector"], module)
        out_path = Path(workdir) / "records.jsonl"
        out_path.touch()
        payload = {"path": str(path), "fmt": row["format"], "out_path": str(out_path)}
        # Records are stored while the reader is still writing them, so the two overlap.
        with ThreadPoolExecutor(max_workers=1) as pool, out_path.open("rb") as lines:
            reading = pool.submit(
                runner.run, row["connector"], "read", payload, timeout_s=timeout_s, module=module
            )
            stored = records.StoreResult()
            for number, part in enumerate(_parts(_decode(_follow(lines, reading)))):
                if number:
                    rebuild_pending(conn, tz=tz)
                stored += records.store(
                    conn,
                    connector=row["connector"],
                    file_sha256=sha256,
                    arrival_seq=row["arrival_seq"],
                    received_at=row["received_at"],
                    reader_version=version,
                    records=part,
                    tz=tz,
                )
        try:
            reply = reading.result()
        except (
            runner.RunnerTimeoutError,
            runner.RunnerFailedError,
            runner.ConnectorUserError,
        ) as error:
            return _finish(conn, row, "failed", f"Reader failed: {error}")
        status = reply.get("status")
        if status not in _READER_STATUSES:
            return _finish(conn, row, "failed", "Reader failed: it returned no usable status.")
        if status == "unreadable":
            return _finish(conn, row, "unreadable", reply.get("message"), version=version)
        messages = [reply.get("message"), _rejected_message(stored.rejected)]
        return _finish(
            conn,
            row,
            "partial" if status == "partial" or stored.rejected else "ok",
            " ".join(message for message in messages if message) or None,
            version=version,
            stored=stored,
        )
    logger.error("file processing failed %s %s", sha256, failure.error_name)
    return _finish(conn, row, "failed", f"Reader failed: {failure.error_name}")


def process_pending(
    conn: sqlite3.Connection,
    data_dir: Path,
    *,
    tz: tzinfo | None = None,
    retry_failed: bool = False,
    module: str | None = None,
) -> list[ImportResult]:
    """Read every new file in arrival order, then rebuild the dates they changed.

    A connector with a file read by an older reader version is reset first, so its present files
    are read again. A file that fails never stops the others. With retry_failed, failed files are
    read again.
    """
    older = _connectors_with_older_reads(conn, module)
    if older:
        conn.execute("CREATE TEMP TABLE IF NOT EXISTS reread_seen (id INTEGER PRIMARY KEY)")
        conn.execute("DELETE FROM temp.reread_seen")
    for connector in older:
        _reset_connector(conn, connector)
    pending = conn.execute(
        "SELECT sha256 FROM files WHERE status = 'new' OR (status = 'failed' AND ?)"
        " ORDER BY arrival_seq",
        (retry_failed,),
    ).fetchall()
    results = []
    for (sha256,) in pending:
        results.append(read_file(conn, data_dir, sha256, tz=tz, module=module))
    for connector in older:
        _drop_unmade(conn, connector, _reader_version(connector, module))
    if older:
        conn.execute("DROP TABLE temp.reread_seen")
    rebuilt = rebuild_pending(conn, tz=tz)
    if pending or rebuilt:
        wait_for_saves(conn)
        conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
        # A Save can append during the bulk copy. Trim its tail without waiting on readers.
        wait_for_saves(conn)
        timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        conn.execute("PRAGMA busy_timeout=0")
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.execute(f"PRAGMA busy_timeout={timeout}")
    return results


def rebuild_all(conn: sqlite3.Connection, data_dir: Path, *, tz: tzinfo | None = None) -> int:
    """Clear everything made from raw files, read every file again in arrival order and return how many.

    Files keep their hash, arrival number and received time, and sources keep their cursors.
    A missing file stays missing and adds nothing.
    """
    with transaction(conn):
        conn.execute("DELETE FROM source_records")
        conn.execute("DELETE FROM session_groups")
        conn.execute("DELETE FROM source_deletes")
        conn.execute("DELETE FROM day_facts")
        conn.execute("DELETE FROM rebuild_dates")
        conn.execute("UPDATE files SET status = 'new' WHERE status != 'missing'")
    return len(process_pending(conn, data_dir, tz=tz))


def rebuild_pending(conn: sqlite3.Connection, *, tz: tzinfo | None = None) -> int:
    """Rebuild the dates in rebuild_dates and those with partial day facts, one month per transaction, and return how many."""
    conn.execute(
        "INSERT OR IGNORE INTO rebuild_dates"
        " SELECT local_date FROM day_facts WHERE coverage = 'partial'"
    )
    months = conn.execute(
        "SELECT DISTINCT substr(local_date, 1, 7) FROM rebuild_dates ORDER BY 1 DESC"
    ).fetchall()
    rebuilt = 0
    for (month,) in months:
        wait_for_saves(conn)
        with transaction(conn):
            dates = conn.execute(
                "SELECT local_date FROM rebuild_dates WHERE substr(local_date, 1, 7) = ?", (month,)
            ).fetchall()
            changed = {date for (date,) in dates}
            workouts.update(conn, changed)
            daily_totals.rebuild(conn, changed, tz=tz)
            rebuilt += conn.execute(
                "DELETE FROM rebuild_dates WHERE substr(local_date, 1, 7) = ?", (month,)
            ).rowcount
            matching.rebuild(conn, tz=tz)
    if rebuilt:
        with transaction(conn):
            scores.rebuild(conn)
    return rebuilt


def _connectors_with_older_reads(conn: sqlite3.Connection, module: str | None) -> set[str]:
    found = conn.execute(
        "SELECT DISTINCT connector, reader_version FROM files"
        " WHERE reader_version IS NOT NULL AND status != 'missing'"
    ).fetchall()
    older: set[str] = set()
    for connector, version in found:
        try:
            current = _reader_version(connector, module)
        except ValueError:
            # A connector that is gone has no reader to read with. Its files keep their records.
            continue
        if version != current:
            older.add(connector)
    return older


def _reset_connector(conn: sqlite3.Connection, connector: str) -> None:
    """Queue the connector's present files to be read again.

    Their records stay on screen until the reread replaces them or _drop_unmade removes them.
    """
    with transaction(conn):
        conn.execute("DELETE FROM source_deletes WHERE connector = ?", (connector,))
        conn.execute(
            "UPDATE files SET status = 'new' WHERE connector = ? AND status != 'missing'",
            (connector,),
        )


def _drop_unmade(conn: sqlite3.Connection, connector: str, version: str) -> None:
    """Delete rows from present files that an older reader made and the reread did not.

    Members of a group go with their records, so a group left empty is deleted here.
    """
    unmade = (
        " FROM source_records WHERE connector = ? AND reader_version != ?"
        " AND rowid NOT IN (SELECT id FROM temp.reread_seen)"
        " AND file_sha256 IN (SELECT sha256 FROM files WHERE connector = ? AND status != 'missing')"
    )
    with transaction(conn):
        conn.execute(
            f"INSERT OR IGNORE INTO rebuild_dates SELECT DISTINCT local_date{unmade}",
            (connector, version, connector),
        )
        conn.execute(f"DELETE{unmade}", (connector, version, connector))
        conn.execute(
            "DELETE FROM session_groups WHERE id NOT IN (SELECT group_id FROM session_group_members)"
        )


def _file_row(conn: sqlite3.Connection, sha256: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM files WHERE sha256 = ?", (sha256,)).fetchone()
    if row is None:
        raise ValueError(f"No file is registered under {sha256}.")
    return row


def _fetch_and_save(
    conn: sqlite3.Connection,
    data_dir: Path,
    connector: str,
    manifest: dict,
    now: str,
    module: str | None,
    saved: list[SavedFile],
) -> str | None:
    """Fetch and save the pages. Return None, "auth_failed", "disable_source" or a wait."""
    row = conn.execute(
        "SELECT cursor_json FROM sources WHERE connector = ?", (connector,)
    ).fetchone()
    cursor = None if row["cursor_json"] is None else json.loads(row["cursor_json"])
    # Each fetch gets a new folder, so pages a failed run left behind are never saved later.
    with tempfile.TemporaryDirectory() as out_dir:
        payload = {"cursor": cursor, "out_dir": out_dir, "now": now}
        reply = _fetch(connector, manifest, payload, module)
        if reply["auth_failed"]:
            return "disable_source" if reply.get("disable_source") else "auth_failed"
        if reply["wait_until"]:
            return f"try again after {reply['wait_until']}."
        next_cursor = None if reply["cursor"] is None else json.dumps(reply["cursor"])
        if "targets" in reply:
            _replace_targets(conn, connector, reply["targets"])
        if "muscles" in reply:
            _replace_muscles(conn, connector, reply["muscles"])
        files = reply["files"]
        for number, file in enumerate(files, start=1):
            with Path(file["path"]).open("rb") as source:
                saved.append(
                    save_raw(
                        conn,
                        data_dir,
                        connector,
                        file["fmt"],
                        file["ext"],
                        source,
                        now=now,
                        cursor_json=next_cursor if number == len(files) else None,
                    )
                )
    if not files:
        with transaction(conn):
            conn.execute(
                "UPDATE sources SET cursor_json = COALESCE(?, cursor_json), last_contact_at = ?"
                " WHERE connector = ?",
                (next_cursor, now, connector),
            )
    return None


def _fetch(connector: str, manifest: dict, payload: dict, module: str | None) -> dict:
    def download(secrets: dict) -> dict:
        return runner.run(
            connector,
            "fetch",
            payload | {"secrets": secrets},
            timeout_s=_FETCH_TIMEOUT_S,
            module=module,
        )

    if "sign_in" not in manifest:
        secrets = {
            ask["key"]: password_store.get(f"{connector}:{ask['key']}")
            for ask in manifest["asks"]
            if ask["secret"]
        }
        return {"auth_failed": True} if None in secrets.values() else download(secrets)

    rejected = None
    for _attempt in range(2):
        try:
            token = browser_sign_in.access_token(
                connector, manifest["sign_in"], payload["now"], rejected
            )
        except browser_sign_in.ReconnectError:
            break
        reply = download({"access_token": token})
        if not reply["auth_failed"] or reply.get("disable_source"):
            return reply
        rejected = token
    return {"auth_failed": True, "disable_source": True}


def _replace_targets(conn: sqlite3.Connection, connector: str, targets: list[dict]) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM app_targets WHERE connector = ?", (connector,))
        conn.executemany(
            "INSERT INTO app_targets (connector, remote_id, title, folder, remote_version)"
            " VALUES (?, ?, ?, ?, ?)",
            [
                (connector, t["remote_id"], t["title"], t["folder"], t["remote_version"])
                for t in targets
            ],
        )


def _replace_muscles(conn: sqlite3.Connection, connector: str, muscles: dict[str, str]) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM exercise_muscles WHERE connector = ?", (connector,))
        conn.executemany(
            "INSERT INTO exercise_muscles (connector, template_id, muscle) VALUES (?, ?, ?)",
            [(connector, template_id, muscle) for template_id, muscle in muscles.items()],
        )


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _module_folder(module: str) -> Path:
    spec = find_spec(module)
    if spec is None or spec.origin is None:
        raise ValueError(f"The connector module {module} cannot be found.")
    return Path(spec.origin).parent


def _reader_version(connector: str, module: str | None) -> str:
    if module is None:
        return runner.reader_version(connector)
    return runner.reader_version(folder=_module_folder(module))


def _follow(lines: BinaryIO, reading: Future) -> Iterator[bytes]:
    """Yield each whole line the reader writes, until it has exited and every line is read.

    Bytes are split before decoding, so a character the reader is halfway through writing waits.
    """
    pending = b""
    while True:
        chunk = lines.read(1 << 20)
        if not chunk:
            if not reading.done():
                wait([reading], timeout=0.05)
                continue
            # The reader can write its last lines between the empty read and its exit.
            chunk = lines.read()
            if not chunk:
                break
        *whole, pending = (pending + chunk).split(b"\n")
        yield from whole
    if pending:
        yield pending


def _decode(lines: Iterator[bytes]) -> Iterator[dict]:
    for line in lines:
        if line.strip():
            yield json.loads(line)


def _parts(recs: Iterator[dict]) -> Iterator[Iterator[dict]]:
    """Split records where they reach a month older than any before. Use each part up in turn.

    A reader that writes its newest month first gets one part per month, so the dashboard
    shows each month before the next older one is stored. Records in date order stay whole.
    """
    part, oldest = 0, None

    def numbered() -> Iterator[tuple[int, dict]]:
        nonlocal part, oldest
        for rec in recs:
            month = (rec.get("local_date") or rec.get("start_utc") or "")[:7]
            if month and oldest and month < oldest:
                part += 1
            if month and (oldest is None or month < oldest):
                oldest = month
            yield part, rec

    for _, group in groupby(numbered(), key=itemgetter(0)):
        yield (rec for _, rec in group)


def _rejected_message(rejected: Counter[str]) -> str | None:
    total = sum(rejected.values())
    if total == 0:
        return None
    noun = "record" if total == 1 else "records"
    return f"{total} {noun} rejected: " + "; ".join(reason for reason, _ in rejected.most_common())


def _finish(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    status: str,
    message: str | None,
    *,
    version: str | None = None,
    stored: records.StoreResult | None = None,
) -> ImportResult:
    with transaction(conn):
        conn.execute(
            "UPDATE files SET status = ?, message = ?, reader_version = ? WHERE sha256 = ?",
            (status, message, version, row["sha256"]),
        )
    counts = (
        {}
        if stored is None
        else {
            "inserted": stored.inserted,
            "replaced": stored.replaced,
            "unchanged": stored.unchanged,
            "deleted": stored.deleted,
            "rejected": dict(stored.rejected),
        }
    )
    return ImportResult(row["sha256"], row["connector"], status, message, **counts)
