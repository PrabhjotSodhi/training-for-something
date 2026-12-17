"""Stores what a reader returns: a newer version replaces the old one and a delete hides it."""

import json
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import tzinfo
from itertools import batched
from typing import NamedTuple

from tfs.connectors.core.contract import (
    RecordError,
    parse_iso_time,
    record_id,
    to_revision_text,
    validate_record,
)
from tfs.persistence.sqlite import transaction, wait_for_saves

REASON_LENGTH = 60

# Fields copied from the record as they are.
_RECORD_FIELDS = (
    "stream",
    "key",
    "kind",
    "start_utc",
    "end_utc",
    "utc_offset_min",
    "label",
    "family",
    "metric",
    "origin_app",
    "origin_device",
    "plan_ref",
)
# A reread that makes these again leaves the row, and its indexes, unwritten.
_COMPARED = (*_RECORD_FIELDS, "file_sha256", "deleted_at", "local_date", "values_json")
_PART_FIELDS = (
    "seq",
    "part_kind",
    "label",
    "duration_s",
    "distance_m",
    "reps",
    "weight_kg",
    "avg_hr",
)

_INSERT = """
INSERT INTO source_records (id, connector, stream, key, kind, revision_at, arrival_seq,
  file_sha256, reader_version, start_utc, end_utc, utc_offset_min, local_date, label, family,
  metric, values_json, origin_app, origin_device, plan_ref, deleted_at)
VALUES (:id, :connector, :stream, :key, :kind, :revision_at, :arrival_seq, :file_sha256,
  :reader_version, :start_utc, :end_utc, :utc_offset_min, :local_date, :label, :family,
  :metric, :values_json, :origin_app, :origin_device, :plan_ref, :deleted_at)
"""
# With foreign keys on, an upsert costs about four plain inserts, so a new row skips it.
_UPSERT = f"""{_INSERT}ON CONFLICT (id) DO UPDATE SET
  kind = excluded.kind, revision_at = excluded.revision_at, arrival_seq = excluded.arrival_seq,
  file_sha256 = excluded.file_sha256, reader_version = excluded.reader_version,
  start_utc = excluded.start_utc, end_utc = excluded.end_utc,
  utc_offset_min = excluded.utc_offset_min, local_date = excluded.local_date,
  label = excluded.label, family = excluded.family, metric = excluded.metric,
  values_json = excluded.values_json, origin_app = excluded.origin_app,
  origin_device = excluded.origin_device, plan_ref = excluded.plan_ref,
  deleted_at = excluded.deleted_at
"""
_INSERT_PART = """
INSERT INTO session_parts (record_id, seq, part_kind, label, duration_s, distance_m, reps,
  weight_kg, avg_hr, extras_json)
VALUES (:record_id, :seq, :part_kind, :label, :duration_s, :distance_m, :reps, :weight_kg,
  :avg_hr, :extras_json)
"""


@dataclass
class StoreResult:
    """What one call to store did, with the reasons for rejected records."""

    inserted: int = 0
    replaced: int = 0
    unchanged: int = 0
    deleted: int = 0
    rejected: Counter[str] = field(default_factory=Counter)

    def __iadd__(self, other: "StoreResult") -> "StoreResult":
        self.inserted += other.inserted
        self.replaced += other.replaced
        self.unchanged += other.unchanged
        self.deleted += other.deleted
        self.rejected.update(other.rejected)
        return self


def store(
    conn: sqlite3.Connection,
    *,
    connector: str,
    file_sha256: str,
    arrival_seq: int,
    received_at: str,
    reader_version: str,
    records: Iterable[dict],
    tz: tzinfo | None = None,
    batch_size: int = 500,
    before_batch: Callable[[], None] | None = None,
) -> StoreResult:
    """Store a reader's records, commit every batch_size records and return what changed.

    A record with no local_date gets one from start_utc in tz, or in the computer's zone
    when tz is None. A deleted record hides the stored record unless the record is newer,
    whichever arrives first. before_batch runs before each batch's transaction opens.
    While a reread holds temp.reread_seen, rows kept as they are go into it, so the reread can
    tell them from rows the new reader no longer makes.
    """
    arrival_revision = to_revision_text(parse_iso_time(received_at))
    result = StoreResult()
    source = _File(connector, file_sha256, arrival_seq, reader_version)
    rereading = (
        conn.execute("SELECT 1 FROM temp.sqlite_master WHERE name = 'reread_seen'").fetchone()
        is not None
    )
    for batch in batched(records, batch_size):
        if before_batch is not None:
            before_batch()
        wait_for_saves(conn)
        with transaction(conn):
            changed_dates: set[str] = set()
            valid = []
            for rec in batch:
                try:
                    validate_record(rec)
                except RecordError as error:
                    result.rejected[str(error)[:REASON_LENGTH]] += 1
                    continue
                valid.append(rec)
            rids = [record_id(connector, rec["stream"], rec["key"]) for rec in valid]
            live = [rid for rid, rec in zip(rids, valid, strict=True) if rec["kind"] != "deleted"]
            known = _known(conn, live)
            repeated = {rid for rid, count in Counter(live).items() if count > 1}
            # Most apps never send deletes, so skip a lookup per record when none can apply.
            deletes = any(rec["kind"] == "deleted" for rec in valid) or (
                conn.execute(
                    "SELECT 1 FROM source_deletes WHERE connector = ? LIMIT 1", (connector,)
                ).fetchone()
                is not None
            )
            kept: list[tuple[int]] = []
            for rid, rec in zip(rids, valid, strict=True):
                revision = rec.get("revision_at") or arrival_revision
                if rec["kind"] == "deleted":
                    _store_delete(
                        conn,
                        rec,
                        connector=connector,
                        arrival_seq=arrival_seq,
                        revision=revision,
                        result=result,
                        changed_dates=changed_dates,
                    )
                    continue
                # A key seen twice in one batch is read again after its first write.
                rowid = _store_one(
                    conn,
                    rec,
                    rid,
                    _row(conn, rid) if rid in repeated else known.get(rid),
                    source,
                    revision=revision,
                    tz=tz,
                    deletes=deletes,
                    result=result,
                    changed_dates=changed_dates,
                )
                if rowid is not None:
                    kept.append((rowid,))
            conn.executemany(
                "INSERT OR IGNORE INTO rebuild_dates (local_date) VALUES (?)",
                [(date,) for date in sorted(changed_dates)],
            )
            if rereading:
                conn.executemany("INSERT OR IGNORE INTO temp.reread_seen VALUES (?)", kept)
    return result


class _File(NamedTuple):
    connector: str
    sha256: str
    arrival_seq: int
    reader_version: str


_STORED = (
    "SELECT rowid, id, revision_at, arrival_seq, reader_version, local_date, file_sha256,"  # noqa: S608
    f" deleted_at, values_json, {', '.join(_RECORD_FIELDS)} FROM source_records"
)


def _known(conn: sqlite3.Connection, ids: list[str]) -> dict[str, sqlite3.Row]:
    """Read the stored rows for a batch in one query instead of one query per record."""
    if not ids:
        return {}
    marks = ", ".join("?" * len(ids))
    rows = conn.execute(f"{_STORED} WHERE id IN ({marks})", ids)
    return {row["id"]: row for row in rows}


def _row(conn: sqlite3.Connection, rid: str) -> sqlite3.Row | None:
    return conn.execute(f"{_STORED} WHERE id = ?", (rid,)).fetchone()


def _stored_delete(conn: sqlite3.Connection, connector: str, rec: dict) -> tuple[str, int] | None:
    found = conn.execute(
        "SELECT revision_at, arrival_seq FROM source_deletes"
        " WHERE connector = ? AND stream = ? AND key = ?",
        (connector, rec["stream"], rec["key"]),
    ).fetchone()
    return None if found is None else (found[0], found[1])


def _store_delete(
    conn: sqlite3.Connection,
    rec: dict,
    *,
    connector: str,
    arrival_seq: int,
    revision: str,
    result: StoreResult,
    changed_dates: set[str],
) -> None:
    order = (revision, arrival_seq)
    known = _stored_delete(conn, connector, rec)
    if known is not None and order <= known:
        result.unchanged += 1
        return
    conn.execute(
        "INSERT INTO source_deletes (connector, stream, key, revision_at, arrival_seq)"
        " VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT (connector, stream, key) DO UPDATE SET"
        " revision_at = excluded.revision_at, arrival_seq = excluded.arrival_seq",
        (connector, rec["stream"], rec["key"], revision, arrival_seq),
    )
    rid = record_id(connector, rec["stream"], rec["key"])
    stored = conn.execute(
        "SELECT revision_at, arrival_seq, local_date, deleted_at FROM source_records"
        " WHERE id = ?",
        (rid,),
    ).fetchone()
    if stored is None or order < (stored[0], stored[1]):
        return
    conn.execute("UPDATE source_records SET deleted_at = ? WHERE id = ?", (revision, rid))
    changed_dates.add(stored[2])
    if stored[3] is None:
        result.deleted += 1


def _store_one(
    conn: sqlite3.Connection,
    rec: dict,
    rid: str,
    stored: sqlite3.Row | None,
    source: _File,
    *,
    revision: str,
    tz: tzinfo | None,
    deletes: bool,
    result: StoreResult,
    changed_dates: set[str],
) -> int | None:
    """Store one record. Return the row's rowid when it was kept as it is."""
    connector, file_sha256, arrival_seq, reader_version = source
    delete = _stored_delete(conn, connector, rec) if deletes else None
    hidden = delete is not None and delete >= (revision, arrival_seq)
    local_date = rec.get("local_date") or (
        parse_iso_time(rec["start_utc"]).astimezone(tz).date().isoformat()
    )
    row = {
        **{name: rec.get(name) for name in _RECORD_FIELDS},
        "id": rid,
        "connector": connector,
        "revision_at": revision,
        "arrival_seq": arrival_seq,
        "file_sha256": file_sha256,
        "reader_version": reader_version,
        "deleted_at": delete[0] if hidden else None,
        "local_date": local_date,
        "values_json": json.dumps(rec.get("values") or {}, sort_keys=True),
    }
    if stored is not None:
        order, stored_order = (
            (revision, arrival_seq),
            (stored["revision_at"], stored["arrival_seq"]),
        )
        # A session's parts live in other tables, so only a measurement is compared field by field.
        same = order == stored_order and (
            reader_version == stored["reader_version"]
            or (rec["kind"] != "session" and all(row[name] == stored[name] for name in _COMPARED))
        )
        if order < stored_order or same:
            result.unchanged += 1
            return stored["rowid"]
        changed_dates.add(stored["local_date"])
        # Updating in place keeps the group links, which INSERT OR REPLACE would cascade away.
        conn.execute("DELETE FROM session_parts WHERE record_id = ?", (rid,))
        conn.execute("DELETE FROM session_streams WHERE record_id = ?", (rid,))
        result.replaced += 1
    else:
        result.inserted += 1
    conn.execute(_INSERT if stored is None else _UPSERT, row)
    changed_dates.add(local_date)
    if rec["kind"] == "session":
        conn.executemany(_INSERT_PART, [_part_row(rid, part) for part in rec.get("parts", [])])
        conn.executemany(
            "INSERT INTO session_streams (record_id, metric, data_json) VALUES (?, ?, ?)",
            [
                (rid, metric, json.dumps(data, separators=(",", ":")))
                for metric, data in rec.get("streams", {}).items()
            ],
        )
    return None


def _part_row(rid: str, part: dict) -> dict:
    extras = part.get("extras")
    return {
        **{name: part.get(name) for name in _PART_FIELDS},
        "record_id": rid,
        "extras_json": None if extras is None else json.dumps(extras, sort_keys=True),
    }
