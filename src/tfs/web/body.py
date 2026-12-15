"""The Body tab: every body metric TFS stores, and the full chart behind each tile."""

import json
from collections import defaultdict
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from tfs.connectors.core.contract import METRICS, SLEEP_STAGES
from tfs.mcp.tool_access import open_reader
from tfs.persistence.sqlite import connect
from tfs.scores.readiness import normal_band
from tfs.web.overview import _state

# Food has its own tab. Sleep stages ride inside the Time asleep tile.
SHOWN = [
    metric
    for metric in METRICS
    if metric not in ("dietary_energy", "protein", "carbohydrates", "fat", *SLEEP_STAGES)
]
BANDED = {
    "respiratory_rate",
    "blood_oxygen",
    "wrist_temperature",
    "resting_hr",
    "hrv_sdnn",
    "hrv_rmssd",
    "vo2_max",
    "weight",
    "body_fat",
    "lean_body_mass",
    "bmi",
    "waist",
    "blood_glucose",
}
# 6M and Y show one point a week, so 26 and 52 points.
RANGES = {"W": 7, "M": 30, "6M": 182, "Y": 364}
# Metrics with a By weekday card, and how many days back each day's value belongs.
# A night is dated by the morning, so it counts toward the evening before.
WEEKDAY_SHIFT = {"sleep_asleep": 1, "steps": 0, "active_energy": 0}
NIGHT_VITALS = (
    "hrv_sdnn",
    "hrv_rmssd",
    "resting_hr",
    "respiratory_rate",
    "wrist_temperature",
    "blood_oxygen",
    "breathing_disturbances",
)

# Use the index that holds the extracted reading. Otherwise SQLite picks the general
# metric index and reads and parses the JSON again for every sample in the range.
_HEART_DAYS = """
SELECT local_date, min(value), max(value), avg(value) FROM (
  SELECT local_date, json_extract(values_json, '$.value') AS value FROM source_records INDEXED BY heart_rate_by_day
  WHERE kind = 'measurement' AND metric = 'heart_rate' AND deleted_at IS NULL AND local_date >= ?
) WHERE value > 0 GROUP BY local_date
"""
_HEART_LATEST = """
SELECT local_date, json_extract(values_json, '$.value') FROM source_records INDEXED BY heart_rate_by_day
WHERE kind = 'measurement' AND metric = 'heart_rate' AND deleted_at IS NULL
  AND json_extract(values_json, '$.value') > 0
ORDER BY local_date DESC, start_utc DESC LIMIT 1
"""
# The oldest heart rate day, and the newest one on or before a date. Each walks the
# heart rate index from one end and stops at the first reading, so neither reads them all.
_HEART_READING = """
SELECT local_date FROM source_records INDEXED BY heart_rate_by_day
WHERE kind = 'measurement' AND metric = 'heart_rate' AND deleted_at IS NULL
  AND json_extract(values_json, '$.value') > 0 AND local_date <= ?
"""
_HEART_SPAN = f"""
SELECT ({_HEART_READING} ORDER BY local_date LIMIT 1), ({_HEART_READING} ORDER BY local_date DESC LIMIT 1)
"""


class BodyPoint(BaseModel):
    date: str
    value: float | None
    low: float | None = None
    high: float | None = None
    stages: dict[str, float] | None = None


class Normal(BaseModel):
    low: float
    high: float
    state: str


class NightVital(BaseModel):
    value: float
    normal: Normal | None
    past: list[float]
    past_dates: list[str]


class BodyMetric(BaseModel):
    key: str
    unit: str
    latest: BodyPoint
    normal: Normal | None
    points: list[BodyPoint]
    average: BodyPoint | None = None


class Body(BaseModel):
    today: str
    metrics: list[BodyMetric]


class BodyChart(BodyMetric):
    today: str
    start: str
    end: str
    first: str
    average: BodyPoint
    previous: BodyPoint
    weekdays: list[float | None] | None = None
    night: dict[str, NightVital] | None = None


def _days(db_path: Path, since: date | None) -> dict[str, dict[date, dict]]:
    """Each metric's days. heart_rate days start at `since`, and without it are not read.
    Other metrics hold every day."""
    days: dict[str, dict[date, dict]] = defaultdict(dict)
    with closing(open_reader(db_path)) as reader:
        for day, metric, value, _, source in reader.execute(
            "SELECT local_date, metric, value, unit, source FROM coach_v1_day_facts"
        ):
            days[metric][date.fromisoformat(day)] = {"value": value, "source": source}
    for day, entry in days["sleep_asleep"].items():
        entry["stages"] = {
            stage.removeprefix("sleep_"): days[stage][day]["value"]
            for stage in SLEEP_STAGES
            if day in days[stage]
        }
    if since is None:
        return days
    with closing(connect(db_path, "read_only")) as conn:
        for day, low, high, value in conn.execute(_HEART_DAYS, (since.isoformat(),)):
            days["heart_rate"][date.fromisoformat(day)] = {"value": value, "low": low, "high": high}
        latest = conn.execute(_HEART_LATEST).fetchone()
    if latest:
        day = date.fromisoformat(latest[0])
        # The latest reading stands for its day, which may be older than `since`.
        days["heart_rate"][day] = {
            **days["heart_rate"].get(day, dict.fromkeys(("value", "low", "high"), latest[1])),
            "latest": latest[1],
        }
    return days


def _merge(first: date, found: list[dict]) -> BodyPoint:
    """One chart point from the days it covers: the mean, the lowest low, the highest high."""
    if not found:
        return BodyPoint(date=first.isoformat(), value=None)
    point = BodyPoint(date=first.isoformat(), value=round(mean(f["value"] for f in found), 2))
    if "low" in found[0]:
        point.low = round(min(f["low"] for f in found))
        point.high = round(max(f["high"] for f in found))
    nights = [f["stages"] for f in found if f.get("stages")]
    if nights:
        names = {name for night in nights for name in night}
        point.stages = {name: round(mean(n.get(name, 0) for n in nights), 2) for name in names}
    return point


def _points(days: dict[date, dict], end: date, length: int) -> list[BodyPoint]:
    """Daily points up to 30 days, else weeks counted back from `end`, so only the oldest is short."""
    step = 1 if length <= 30 else 7
    start = end - timedelta(days=length - 1)
    points = []
    for back in range((length - 1) // step, -1, -1):
        last = end - timedelta(days=back * step)
        first = max(start, last - timedelta(days=step - 1))
        covered = (first + timedelta(days=k) for k in range((last - first).days + 1))
        points.append(_merge(first, [days[d] for d in covered if d in days]))
    return points


def _metric(metric: str, days: dict[date, dict], end: date, length: int) -> BodyMetric:
    day = max(d for d in days if d <= end)
    latest = _merge(day, [days[day]])
    if "latest" in days[day]:
        latest.value = days[day]["latest"]
    return BodyMetric(
        key=metric,
        unit=METRICS[metric].unit,
        latest=latest,
        normal=_normal(metric, days, day),
        points=_points(days, end, length),
    )


def _normal(metric: str, days: dict[date, dict], day: date) -> Normal | None:
    if metric not in BANDED:
        return None
    history = {d: (entry["value"], entry["source"]) for d, entry in days.items()}
    band = normal_band(history[day][1], history, day)
    if isinstance(band, str):
        return None
    low, high = round(band[0] - band[1], 1), round(band[0] + band[1], 1)
    return Normal(low=low, high=high, state=_state(days[day]["value"], low, high))


def _weekdays(days: dict[date, dict], shift: int) -> list[float | None]:
    """The mean of each weekday, Monday first."""
    groups: list[list[float]] = [[] for _ in range(7)]
    for day, entry in days.items():
        groups[(day - timedelta(days=shift)).weekday()].append(entry["value"])
    return [round(mean(group), 2) if group else None for group in groups]


def _night(days: dict[str, dict[date, dict]], day: date) -> dict[str, NightVital]:
    """The vitals of one night, their normal and the 7 nights before it, oldest first.
    Wrist temp is the change from the 30 nights before it."""
    night = {}
    past = [day - timedelta(days=offset) for offset in range(7, 0, -1)]
    for metric in NIGHT_VITALS:
        readings = days.get(metric, {})
        if day not in readings:
            continue
        dates = [d for d in past if d in readings]
        night[metric] = NightVital(
            value=readings[day]["value"],
            normal=_normal(metric, days[metric], day),
            past=[readings[d]["value"] for d in dates],
            past_dates=[d.isoformat() for d in dates],
        )
    if "hrv_sdnn" in night:
        night.pop("hrv_rmssd", None)
    if "wrist_temperature" in night:
        before = [
            entry["value"]
            for d, entry in days["wrist_temperature"].items()
            if day - timedelta(days=30) <= d < day
        ]
        # Like the watch, wait five nights before calling anything normal.
        if len(before) >= 5:
            shift = mean(before)
            wrist = night["wrist_temperature"]
            wrist.value = round(wrist.value - shift, 2)
            wrist.past = [round(value - shift, 2) for value in wrist.past]
            if wrist.normal:
                wrist.normal.low = round(wrist.normal.low - shift, 2)
                wrist.normal.high = round(wrist.normal.high - shift, 2)
        else:
            del night["wrist_temperature"]
    return night


def read_body(
    db_path: Path, today: date, start: date | None = None, end: date | None = None
) -> Body:
    """Every shown metric that has data. HRV RMSSD shows only when HRV SDNN has none.

    Without a start each tile shows its latest reading over the last 7 days. With one, its points
    cover start to end (today by default) and its average is the mean of those days.
    """
    end = min(end or today, today)
    length = (end - start).days + 1 if start else RANGES["W"]
    if length < 1:
        raise HTTPException(422, "The start date is after the end date.")
    first = end - timedelta(days=length - 1)
    days = _days(db_path, first)
    if start:
        # A period shows only metrics with days inside it, each with their average.
        days = defaultdict(
            dict,
            {m: {d: e for d, e in own.items() if first <= d <= end} for m, own in days.items()},
        )
    shown = [m for m in SHOWN if days.get(m) and not (m == "hrv_rmssd" and days.get("hrv_sdnn"))]
    metrics = []
    for m in shown:
        if min(days[m]) > end:
            continue
        metric = _metric(m, days[m], end, length)
        if start:
            metric.average = _merge(first, list(days[m].values()))
        metrics.append(metric)
    return Body(today=today.isoformat(), metrics=metrics)


def read_chart(
    db_path: Path,
    metric: str,
    span: str,
    today: date,
    end: date | None = None,
    start: date | None = None,
) -> BodyChart:
    """A range that ends at `end`, or the dates from `start` to `end`, and the range before it."""
    end = min(end or today, today)
    length = (end - start).days + 1 if start else RANGES[span]
    if length < 1:
        raise HTTPException(422, "The start date is after the end date.")
    start = end - timedelta(days=length - 1)
    before = start - timedelta(days=length)
    oldest = shown = None
    if metric == "heart_rate":
        # Heart rate days load from a date, so reach back to the last reading in or before the range.
        with closing(connect(db_path, "read_only")) as conn:
            oldest, shown = conn.execute(_HEART_SPAN, ("9999", end.isoformat())).fetchone()
    # Raw heart rate readings are many, so only the heart rate chart reads them.
    since = min(before, date.fromisoformat(shown)) if shown else before
    days = _days(db_path, since if metric == "heart_rate" else None)
    if metric not in SHOWN or not days.get(metric):
        raise HTTPException(404, "TFS has no data for this metric.")
    own = days[metric]
    first = date.fromisoformat(oldest) if oldest else min(own)
    if first > end:
        raise HTTPException(404, "TFS has no data before this date.")
    period = {d: entry for d, entry in own.items() if start <= d <= end}
    chart = _metric(metric, own, end, length)
    shift = WEEKDAY_SHIFT.get(metric)
    return BodyChart(
        **chart.model_dump(exclude={"average"}),
        today=today.isoformat(),
        start=start.isoformat(),
        end=end.isoformat(),
        first=first.isoformat(),
        average=_merge(start, list(period.values())),
        previous=_merge(before, [e for d, e in own.items() if before <= d < start]),
        weekdays=None if shift is None else _weekdays(period, shift),
        night=_night(days, date.fromisoformat(chart.latest.date))
        if metric == "sleep_asleep"
        else None,
    )


# The stretches of a night. A summary and its stages span the whole night, so they are left out.
_STRETCHES = """
SELECT metric, start_utc, end_utc, coalesce(utc_offset_min, 0) FROM source_records
WHERE kind = 'measurement' AND deleted_at IS NULL AND local_date = :day AND end_utc IS NOT NULL
  AND metric IN ('sleep_asleep', 'sleep_awake', 'sleep_rem', 'sleep_core', 'sleep_deep')
  AND json_extract(values_json, '$.sleep_summary') IS NULL
  AND json_extract(values_json, '$.sleep_summary_key') IS NULL
  AND connector || '/' || stream || '/' || coalesce(origin_app, '-') || '/'
    || coalesce(origin_device, '-') IN (SELECT value FROM json_each(:sources))
ORDER BY start_utc
"""


class SleepSegment(BaseModel):
    stage: Literal["awake", "rem", "core", "deep", "asleep"]
    start: str
    end: str


class SleepNight(BaseModel):
    date: str
    segments: list[SleepSegment]


def read_night(db_path: Path, day: date | None) -> SleepNight:
    """The stretches of one night in local time, in order, from the source that gave that night
    its total. Empty when that source sent only a summary. With no day, the latest night TFS has."""
    with closing(connect(db_path, "read_only")) as conn:
        row = conn.execute(
            "SELECT local_date, source FROM day_facts WHERE metric = 'sleep_asleep'"
            " AND (? IS NULL OR local_date = ?) ORDER BY local_date DESC LIMIT 1",
            (day and day.isoformat(),) * 2,
        ).fetchone()
        if row is None:
            raise HTTPException(404, "TFS has no sleep for this night.")
        night, source = row
        rows = conn.execute(_STRETCHES, {"day": night, "sources": json.dumps(source.split(" + "))})
        # A staged stretch is also stored as asleep. Keep its stage; plain asleep has no stage.
        stretches: dict[tuple[str, str], tuple[str, int]] = {}
        for metric, start, end, offset in rows:
            if metric != "sleep_asleep" or (start, end) not in stretches:
                stretches[start, end] = (metric.removeprefix("sleep_"), offset)
    segments = [
        SleepSegment(stage=stage, start=_local(start, offset), end=_local(end, offset))
        for (start, end), (stage, offset) in stretches.items()
    ]
    return SleepNight(date=night, segments=segments)


def _local(utc: str, offset: int) -> str:
    moment = datetime.fromisoformat(utc.replace("Z", "+00:00")) + timedelta(minutes=offset)
    return moment.replace(tzinfo=None).isoformat(timespec="minutes")


def body_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """Body routes. `now` gives the person's local time."""
    router = APIRouter(prefix="/api/body")

    @router.get("")
    def tiles(start: date | None = None, end: date | None = None) -> Body:
        return read_body(db_path, now().date(), start, end)

    @router.get("/sleep_asleep/night")
    def night(day: Annotated[date | None, Query(alias="date")] = None) -> SleepNight:
        return read_night(db_path, day)

    @router.get("/{metric}")
    def chart(
        metric: str,
        span: Annotated[Literal["W", "M", "6M", "Y"], Query(alias="range")] = "W",
        end: date | None = None,
        start: date | None = None,
    ) -> BodyChart:
        return read_chart(db_path, metric, span, now().date(), end, start)

    return router
