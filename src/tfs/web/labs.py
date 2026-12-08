"""Lab reports reviewed by the person and the results printed on each page."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator

from tfs.connectors.core.contract import to_utc_text
from tfs.mcp.tool_access import open_reader
from tfs.persistence.sqlite import connect, transaction
from tfs.web import uploads

Text = Annotated[str, Field(min_length=1)]


class Marker(BaseModel):
    """One result, with its printed text kept alongside its numeric fields."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Text
    panel: Text | None
    value: FiniteFloat | None
    value_text: Text
    unit: Text | None
    range_low: FiniteFloat | None
    range_high: FiniteFloat | None
    range_text: Text | None
    page: Annotated[int, Field(ge=1)]
    unsure: bool


class Report(BaseModel):
    """The report header and its markers in printed order."""

    model_config = ConfigDict(extra="forbid")
    collected_on: date | None
    lab_name: str | None
    markers: Annotated[list[Marker], Field(min_length=1)]


EXTRACTION = uploads.Extraction(
    "Copy every marker in this report in printed order, including repeated markers."
    " Copy names, panels, result text, units and reference range text exactly as printed."
    " Give the collection date in YYYY-MM-DD and the lab name only when stated."
    " Use null for missing fields. Use a numeric value only for an exact numeric result."
    " Keep words and qualifiers such as < in value_text. Copy numeric bounds only when"
    " unambiguous for this result. Give the page number starting at 1. Mark unsure if"
    " anything is unclear. Do not interpret, convert units, invent ranges or give advice.",
    Report,
    web_search=False,
)


class ReviewedReport(Report):
    """The person's corrected rows and the upload they came from."""

    upload: int
    collected_on: date | None = None

    @field_validator("collected_on", mode="before")
    @classmethod
    def _empty_date(cls, value: object) -> object:
        return None if value == "" else value


class Saved(BaseModel):
    """The saved report's identifier."""

    id: str


def confirm(db_path: Path, report: ReviewedReport, now: datetime) -> Saved:
    """Save the reviewed report and close its upload together."""
    if report.collected_on is None:
        raise HTTPException(400, "Enter the collection date before saving.")
    if any(
        m.range_low is not None and m.range_high is not None and m.range_low > m.range_high
        for m in report.markers
    ):
        raise HTTPException(400, "Check the low and high ends of the printed range.")
    report_id = uuid4().hex
    with closing(connect(db_path, "save")) as conn, transaction(conn):
        row = conn.execute(
            "SELECT kind, path, result_json FROM uploads WHERE id=?", (report.upload,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, uploads.GONE)
        if row["kind"] != "lab" or row["path"] is None:
            raise HTTPException(400, "Choose a lab PDF or photo.")
        if row["result_json"] is None or not uploads.close(conn, report.upload, "confirmed", now):
            raise HTTPException(409, "This report is still being read or is already closed.")
        conn.execute(
            "INSERT INTO lab_reports (id, upload_id, collected_on, lab_name, saved_at) VALUES (?, ?, ?, ?, ?)",
            (
                report_id,
                report.upload,
                report.collected_on.isoformat(),
                report.lab_name,
                to_utc_text(now),
            ),
        )
        conn.executemany(
            "INSERT INTO lab_results (report_id, seq, marker, panel, value, value_text, unit,"
            " range_low, range_high, range_text, page) VALUES (:report_id,:seq,:name,:panel,"
            " :value,:value_text,:unit,:range_low,:range_high,:range_text,:page)",
            (
                {**marker.model_dump(), "report_id": report_id, "seq": seq}
                for seq, marker in enumerate(report.markers)
            ),
        )
    return Saved(id=report_id)


Status = Literal["Below range", "In range", "Above range"]


class Result(BaseModel):
    """A saved reading with its source page and its own reference range."""

    report_id: str
    collected_on: str
    lab_name: str | None
    upload_id: int
    seq: int
    marker: str
    panel: str | None
    value: float | None
    value_text: str
    unit: str | None
    range_low: float | None
    range_high: float | None
    range_text: str | None
    page: int
    status: Status | None
    different_unit: bool = False


class Markers(BaseModel):
    """The most recent result for each marker and the newest report's date.

    history holds each marker's numeric values, oldest first, in its latest unit.
    """

    collected_on: str | None
    markers: list[Result]
    history: dict[str, list[float]]


class History(BaseModel):
    """All readings for one marker, newest first."""

    results: list[Result]


class Summary(BaseModel):
    """Out-of-range readings from the latest saved report."""

    collected_on: str
    outside: list[Result]
    all_in_range: bool


def _status(row: sqlite3.Row) -> Status | None:
    value, low, high = row["value"], row["range_low"], row["range_high"]
    if value is None or (low is None and high is None):
        return None
    printed = (row["range_text"] or "").strip()
    if low is not None and (
        value < low or (value == low and printed.startswith(">") and not printed.startswith(">="))
    ):
        return "Below range"
    if high is not None and (
        value > high or (value == high and printed.startswith("<") and not printed.startswith("<="))
    ):
        return "Above range"
    return "In range"


def _result(row: sqlite3.Row) -> Result:
    return Result(**dict(row), status=_status(row))


def _outside(result: Result) -> bool:
    return result.status in ("Below range", "Above range")


def summary(reader: sqlite3.Connection) -> Summary | None:
    """Read only the latest report, even when an older one has other markers."""
    rows = reader.execute(
        "SELECT * FROM coach_v1_lab_results WHERE report_id = (SELECT report_id FROM"
        " coach_v1_lab_results ORDER BY collected_on DESC, saved_at DESC, upload_id DESC LIMIT 1)"
        " ORDER BY seq"
    )
    results = [_result(row) for row in rows]
    if not results:
        return None
    return Summary(
        collected_on=results[0].collected_on,
        outside=[r for r in results if _outside(r)],
        all_in_range=all(r.status == "In range" for r in results),
    )


def _markers(reader: sqlite3.Connection) -> Markers:
    rows = reader.execute(
        "SELECT * FROM (SELECT *, row_number() OVER (PARTITION BY marker ORDER BY collected_on DESC,"
        " saved_at DESC, upload_id DESC, seq DESC) AS position FROM coach_v1_lab_results)"
        " WHERE position=1"
    )
    markers = [_result(row) for row in rows]
    markers.sort(
        key=lambda r: (not _outside(r), (r.panel or "Other").casefold(), r.marker.casefold())
    )
    units = {r.marker: r.unit for r in markers}
    history: dict[str, list[float]] = {r.marker: [] for r in markers}
    for row in reader.execute(
        "SELECT marker, unit, value FROM coach_v1_lab_results WHERE value IS NOT NULL"
        " ORDER BY collected_on, saved_at, upload_id, seq"
    ):
        if row["unit"] == units[row["marker"]]:
            history[row["marker"]].append(row["value"])
    return Markers(
        collected_on=max((r.collected_on for r in markers), default=None),
        markers=markers,
        history=history,
    )


def history(reader: sqlite3.Connection, name: str) -> History | None:
    results = [
        _result(row)
        for row in reader.execute(
            "SELECT * FROM coach_v1_lab_results WHERE marker=?"
            " ORDER BY collected_on DESC, saved_at DESC, upload_id DESC, seq DESC",
            (name,),
        )
    ]
    if not results:
        return None
    for result in results:
        result.different_unit = result.unit != results[0].unit
    return History(results=results)


def names(reader: sqlite3.Connection) -> list[str]:
    return [
        row[0]
        for row in reader.execute(
            "SELECT DISTINCT marker FROM coach_v1_lab_results ORDER BY marker COLLATE NOCASE"
        )
    ]


def delete(db_path: Path, report_id: str, now: datetime) -> bool:
    with closing(connect(db_path, "save")) as conn, transaction(conn):
        return bool(
            conn.execute(
                "UPDATE lab_reports SET deleted_at=? WHERE id=? AND deleted_at IS NULL",
                (to_utc_text(now), report_id),
            ).rowcount
        )


def labs_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """Read confirmed results and accept explicit report saves and deletions."""
    router = APIRouter(prefix="/api/labs")

    @router.get("")
    def markers() -> Markers:
        with closing(open_reader(db_path)) as reader:
            return _markers(reader)

    @router.get("/marker")
    def marker(name: str) -> History:
        with closing(open_reader(db_path)) as reader:
            found = history(reader, name)
        if found is None:
            raise HTTPException(404, "TFS has no saved result for this marker.")
        return found

    @router.get("/names")
    def marker_names() -> list[str]:
        with closing(open_reader(db_path)) as reader:
            return names(reader)

    @router.post("/reports")
    def save(report: ReviewedReport) -> Saved:
        return confirm(db_path, report, now())

    @router.post("/reports/{report_id}/delete")
    def remove(report_id: str) -> uploads.Done:
        if not delete(db_path, report_id, now()):
            raise HTTPException(404, "TFS has no saved report with this number.")
        return uploads.Done(ok=True)

    return router
