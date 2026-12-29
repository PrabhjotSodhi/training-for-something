"""The Body tab: every body metric TFS stores, and the full chart behind each tile."""

import json
from collections import defaultdict
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean, pstdev
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from tfs.connectors.core.contract import METRICS, SLEEP_STAGES
from tfs.mcp.tool_access import open_reader
from tfs.persistence.sqlite import connect
from tfs.scores import vo2
from tfs.scores.readiness import band_state, normal_band
from tfs.scores.sleep_need import SleepNeed, tonight
from tfs.web.catalogue import LEAST_SPREAD
from tfs.web.profile import read_profile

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
    "sleep_asleep",
    "walking_speed",
    "walking_step_length",
}
# Stored units that read better another way: (unit shown, stored value times this).
DISPLAY = {
    "walking_running_distance": ("km", 1 / 1000),
    "exercise_time": ("min", 1 / 60),
    "stand_time": ("min", 1 / 60),
    "time_in_daylight": ("min", 1 / 60),
    "walking_speed": ("km/h", 3.6),
}
# 6M and Y show one point a week, so 26 and 52 points.
RANGES = {"W": 7, "M": 30, "6M": 182, "Y": 364}
# How far back an app's sheet in Settings looks for what the app sends.
APP_DAYS = 90
# Metrics with a By weekday card, and how many days back each day's value belongs.
# A night is dated by the morning, so it counts toward the evening before.
WEEKDAY_SHIFT = {
    "sleep_asleep": 1,
    **dict.fromkeys(
        (
            "steps",
            "active_energy",
            "resting_energy",
            "walking_running_distance",
            "flights_climbed",
            "exercise_time",
            "stand_time",
            "stand_hours",
            "time_in_daylight",
            "hrv_sdnn",
            "hrv_rmssd",
        ),
        0,
    ),
}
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
    need: SleepNeed | None = None
    for_age: vo2.ForAge | None = None
    needs_birth_year: bool = False


def _days(db_path: Path, since: date | None) -> dict[str, dict[date, dict]]:
    """Each metric's days. heart_rate days start at `since`, and without it are not read.
    Other metrics hold every day."""
    days: dict[str, dict[date, dict]] = defaultdict(dict)
    with closing(open_reader(db_path)) as reader:
        for day, metric, value, _, source in reader.execute(
            "SELECT local_date, metric, value, unit, source FROM coach_v1_day_facts"
        ):
            scale = DISPLAY.get(metric, (None, 1))[1]
            days[metric][date.fromisoformat(day)] = {"value": value * scale, "source": source}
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
        unit=DISPLAY[metric][0] if metric in DISPLAY else METRICS[metric].unit,
        latest=latest,
        normal=normal_of(metric, days, day),
        points=_points(days, end, length),
    )


def normal_of(metric: str, days: dict[date, dict], day: date) -> Normal | None:
    if metric not in BANDED:
        return None
    history = {d: (entry["value"], entry["source"]) for d, entry in days.items()}
    band = normal_band(history[day][1], history, day, LEAST_SPREAD.get(metric, 0))
    if isinstance(band, str):
        return None
    low, high = round(band[0] - band[1], 1), round(band[0] + band[1], 1)
    return Normal(low=low, high=high, state=band_state(days[day]["value"], low, high))


def _weekdays(days: dict[date, dict], shift: int) -> list[float | None]:
    """The mean of each weekday, Monday first."""
    groups: list[list[float]] = [[] for _ in range(7)]
    for day, entry in days.items():
        groups[(day - timedelta(days=shift)).weekday()].append(entry["value"])
    return [round(mean(group), 2) if group else None for group in groups]


def vitals_of(
    days: dict[str, dict[date, dict]], day: date, since: date | None = None
) -> dict[str, NightVital]:
    """The vitals of one night, their normal and the 7 nights before it, oldest first.
    With `since`, the nights from there to `day`: their mean and one dot per night.
    Wrist temp is the change from the 30 nights before it."""
    night = {}
    first = since or day
    window = [first + timedelta(days=offset) for offset in range((day - first).days + 1)]
    past = window if since else [day - timedelta(days=offset) for offset in range(7, 0, -1)]
    for metric in NIGHT_VITALS:
        readings = days.get(metric, {})
        dates = [d for d in past if d in readings]
        if not dates if since else day not in readings:
            continue
        value = mean(readings[d]["value"] for d in dates) if since else readings[day]["value"]
        night[metric] = NightVital(
            value=round(value, 2) if since else value,
            normal=normal_of(metric, days[metric], day),
            past=[readings[d]["value"] for d in dates],
            past_dates=[d.isoformat() for d in dates],
        )
    if "hrv_sdnn" in night:
        night.pop("hrv_rmssd", None)
    if "wrist_temperature" in night:
        before = [
            entry["value"]
            for d, entry in days["wrist_temperature"].items()
            if first - timedelta(days=30) <= d < first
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
    picked = start is not None and length > 1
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
        night=vitals_of(days, date.fromisoformat(chart.latest.date), start if picked else None)
        if metric == "sleep_asleep"
        else None,
        **_extras(db_path, metric, own, today, end),
    )


def _extras(
    db_path: Path, metric: str, days: dict[date, dict], today: date, end: date
) -> dict[str, SleepNeed | vo2.ForAge | bool | None]:
    """What one metric shows besides its chart: tonight's sleep need, or VO2 max for the person's age."""
    if metric == "sleep_asleep" and end == today:
        with closing(open_reader(db_path)) as reader:
            row = reader.execute("SELECT layout_json FROM coach_v1_overview").fetchone()
        cards = json.loads(row[0])["cards"] if row else []
        target = next((card.get("target_h") for card in cards if card["type"] == "sleep"), None)
        return {"need": tonight({d: e["value"] for d, e in days.items()}, target, today)}
    if metric == "vo2_max":
        profile = read_profile(db_path)
        if profile.birth_year is None:
            return {"needs_birth_year": True}
        day = max(d for d in days if d <= end)
        age = day.year - profile.birth_year
        return {"for_age": vo2.for_age(days[day]["value"], age, profile.reference_sex)}
    return {}


# The sleep records of the nights in a range, flagged when a summary, with the source each came
# from. A summary's stages span the whole night too, so they are left out.
_STRETCHES = """
SELECT local_date, metric, start_utc, end_utc, coalesce(utc_offset_min, 0),
  json_extract(values_json, '$.sleep_summary') IS NOT NULL,
  connector || '/' || stream || '/' || coalesce(origin_app, '-') || '/' || coalesce(origin_device, '-')
FROM source_records
WHERE kind = 'measurement' AND deleted_at IS NULL AND local_date BETWEEN :first AND :last
  AND metric IN ('sleep_asleep', 'sleep_awake', 'sleep_rem', 'sleep_core', 'sleep_deep')
  AND end_utc IS NOT NULL AND json_extract(values_json, '$.sleep_summary_key') IS NULL
ORDER BY start_utc
"""
# Heart rate and breathing readings taken between bedtime and wake, from any source. Each night
# is [night, bedtime date, bedtime utc, wake utc].
_ASLEEP_VITALS = """
WITH night AS (
  SELECT value ->> 0 AS day, value ->> 1 AS first, value ->> 2 AS start, value ->> 3 AS end
  FROM json_each(:nights)
), reading AS (
  SELECT night.day, metric, json_extract(values_json, '$.value') AS value,
    coalesce(json_extract(values_json, '$.min'), json_extract(values_json, '$.value')) AS low
  FROM night CROSS JOIN source_records INDEXED BY heart_rate_by_day
    ON local_date IN (night.first, night.day) AND start_utc >= night.start AND start_utc < night.end
  WHERE kind = 'measurement' AND metric = 'heart_rate' AND deleted_at IS NULL
  UNION ALL
  SELECT night.day, metric, json_extract(values_json, '$.value'), NULL
  FROM night CROSS JOIN source_records INDEXED BY source_records_metric_day
    ON metric = 'respiratory_rate' AND local_date IN (night.first, night.day)
    AND start_utc >= night.start AND start_utc < night.end
  WHERE kind = 'measurement' AND deleted_at IS NULL
)
SELECT day, metric, avg(value), min(low) FROM reading WHERE value > 0 GROUP BY day, metric
"""


class SleepSegment(BaseModel):
    stage: Literal["awake", "rem", "core", "deep", "asleep"]
    start: str
    end: str


class SleepNight(BaseModel):
    date: str
    segments: list[SleepSegment]
    bedtime: str | None = None
    wake: str | None = None
    awakenings: int | None = None
    awake_minutes: int | None = None
    heart_rate_average: float | None = None
    heart_rate_lowest: float | None = None
    respiratory_rate_average: float | None = None


class SleepNights(BaseModel):
    start: str
    end: str
    nights: list[SleepNight]
    # The standard deviation of bedtimes and of wake times, in minutes. Needs two nights.
    bedtime_spread: int | None
    wake_spread: int | None


def read_night(db_path: Path, day: date | None) -> SleepNight:
    """One night, with no day the latest night TFS has."""
    with closing(connect(db_path, "read_only")) as conn:
        row = conn.execute(
            "SELECT local_date FROM day_facts WHERE metric = 'sleep_asleep'"
            " AND (? IS NULL OR local_date = ?) ORDER BY local_date DESC LIMIT 1",
            (day and day.isoformat(),) * 2,
        ).fetchone()
        if row is None:
            raise HTTPException(404, "TFS has no sleep for this night.")
        return _sleep_nights(conn, row[0], row[0])[0]


def read_nights(
    db_path: Path, today: date, start: date | None = None, end: date | None = None
) -> SleepNights:
    """The nights from start to end, the 7 nights up to end without a start, and how much
    their bedtimes and wake times vary."""
    end = min(end or today, today)
    start = start or end - timedelta(days=RANGES["W"] - 1)
    if start > end:
        raise HTTPException(422, "The start date is after the end date.")
    with closing(connect(db_path, "read_only")) as conn:
        nights = _sleep_nights(conn, start.isoformat(), end.isoformat())
    return SleepNights(
        start=start.isoformat(),
        end=end.isoformat(),
        nights=nights,
        bedtime_spread=_spread([(n.date, n.bedtime) for n in nights if n.bedtime]),
        wake_spread=_spread([(n.date, n.wake) for n in nights if n.wake]),
    )


def _sleep_nights(conn, first: str, last: str) -> list[SleepNight]:
    """Each night from the source that gave it its total, with its stretches in local time.
    Bedtime is the start of the first stretch asleep and wake the end of the last. Awake stretches
    before bedtime or after wake are not awakenings. A night sent only as a summary takes bedtime
    and wake from it and has no stretches or awakenings."""
    sources = {
        night: source.split(" + ")
        for night, source in conn.execute(
            "SELECT local_date, source FROM day_facts WHERE metric = 'sleep_asleep'"
            " AND local_date BETWEEN ? AND ? ORDER BY local_date",
            (first, last),
        )
    }
    # A staged stretch is also stored as asleep. Keep its stage; plain asleep has no stage.
    stretches: dict[str, dict[tuple[str, str], tuple[str, int]]] = {night: {} for night in sources}
    summaries: dict[str, tuple[str, str, int]] = {}
    for night, metric, start, end, offset, summary, source in conn.execute(
        _STRETCHES, {"first": first, "last": last}
    ):
        if source not in sources.get(night, ()):
            continue
        if summary:
            summaries[night] = (start, end, offset)
        elif metric != "sleep_asleep" or (start, end) not in stretches[night]:
            stretches[night][start, end] = (metric.removeprefix("sleep_"), offset)
    nights, windows = {}, []
    for night, own in stretches.items():
        sleep = nights[night] = SleepNight(
            date=night,
            segments=[
                SleepSegment(stage=stage, start=_local(start, offset), end=_local(end, offset))
                for (start, end), (stage, offset) in own.items()
            ],
        )
        asleep = [(start, end) for (start, end), (stage, _) in own.items() if stage != "awake"]
        if asleep:
            first_stretch, last_stretch = min(asleep), max(asleep, key=lambda stretch: stretch[1])
            bed, wake = first_stretch[0], last_stretch[1]
            sleep.bedtime = _local(bed, own[first_stretch][1])
            sleep.wake = _local(wake, own[last_stretch][1])
            awake = [
                _utc(end) - _utc(start)
                for (start, end), (stage, _) in own.items()
                if stage == "awake" and bed <= start and end <= wake
            ]
            sleep.awakenings = len(awake)
            sleep.awake_minutes = round(sum(awake, timedelta()).total_seconds() / 60)
        elif night in summaries:
            bed, wake, offset = summaries[night]
            sleep.bedtime, sleep.wake = _local(bed, offset), _local(wake, offset)
        else:
            continue
        windows.append([night, sleep.bedtime[:10], bed, wake])
    for night, metric, average, low in conn.execute(
        _ASLEEP_VITALS, {"nights": json.dumps(windows)}
    ):
        sleep = nights[night]
        if metric == "heart_rate":
            sleep.heart_rate_average, sleep.heart_rate_lowest = round(average, 1), round(low)
        else:
            sleep.respiratory_rate_average = round(average, 1)
    return list(nights.values())


# One connector per day, the one with the most readings, as the daily mean rule picks.
_HEART_SAMPLES = """
SELECT start_utc, coalesce(utc_offset_min, 0), json_extract(values_json, '$.value'),
  coalesce(json_extract(values_json, '$.min'), json_extract(values_json, '$.value')),
  coalesce(json_extract(values_json, '$.max'), json_extract(values_json, '$.value'))
FROM source_records INDEXED BY heart_rate_by_day
WHERE kind = 'measurement' AND metric = 'heart_rate' AND deleted_at IS NULL AND local_date = :day
  AND json_extract(values_json, '$.value') > 0 AND connector = (
    SELECT connector FROM source_records INDEXED BY heart_rate_by_day
    WHERE kind = 'measurement' AND metric = 'heart_rate' AND deleted_at IS NULL
      AND local_date = :day AND json_extract(values_json, '$.value') > 0
    GROUP BY connector ORDER BY count(*) DESC, connector LIMIT 1)
"""
# Readings come every few minutes at rest, so 10 minutes holds two or more and keeps a real range.
BUCKET_MIN = 10


class HeartBucket(BaseModel):
    minute: int
    average: float
    low: float
    high: float


class HeartWorkout(BaseModel):
    label: str | None
    start: str
    end: str


class HeartDay(BaseModel):
    date: str
    buckets: list[HeartBucket]
    low: float | None
    high: float | None
    resting: float | None
    workouts: list[HeartWorkout]


def read_heart_day(db_path: Path, today: date, day: date | None) -> HeartDay:
    """One day's readings in 10 minute buckets of local time, its low, high and resting heart
    rate, and its workouts. With no day, the latest day with readings."""
    with closing(connect(db_path, "read_only")) as conn:
        if day is None:
            row = conn.execute(
                f"{_HEART_READING} ORDER BY local_date DESC LIMIT 1", (today.isoformat(),)
            ).fetchone()
            if row is None:
                raise HTTPException(404, "TFS has no heart rate readings.")
            day = date.fromisoformat(row[0])
        samples = conn.execute(_HEART_SAMPLES, {"day": day.isoformat()}).fetchall()
        resting = conn.execute(
            "SELECT value FROM day_facts WHERE metric = 'resting_hr' AND local_date = ? LIMIT 1",
            (day.isoformat(),),
        ).fetchone()
    midnight = datetime.combine(day, datetime.min.time())
    readings: dict[int, list[tuple[float, float, float]]] = defaultdict(list)
    for start, offset, value, low, high in samples:
        minute = int((_utc(start).replace(tzinfo=None) - midnight).total_seconds() // 60) + offset
        if 0 <= minute < 1440:
            readings[minute - minute % BUCKET_MIN].append((value, low, high))
    buckets = [
        HeartBucket(
            minute=minute,
            average=round(mean(reading[0] for reading in bucket), 1),
            low=min(reading[1] for reading in bucket),
            high=max(reading[2] for reading in bucket),
        )
        for minute, bucket in sorted(readings.items())
    ]
    # A workout app that sends no offset is read in the watch's.
    fallback = samples[0][1] if samples else 0
    workouts = []
    with closing(open_reader(db_path)) as reader:
        for label, start, offset, minutes in reader.execute(
            "SELECT label, start_utc, utc_offset_min, duration_min FROM coach_v1_workouts"
            " WHERE local_date = ? AND duration_min > 0 ORDER BY start_utc",
            (day.isoformat(),),
        ):
            shift = fallback if offset is None else offset
            begin = _utc(start).replace(tzinfo=None) + timedelta(minutes=shift)
            finish = begin + timedelta(minutes=minutes)
            workouts.append(
                HeartWorkout(
                    label=label,
                    start=begin.isoformat(timespec="minutes"),
                    end=finish.isoformat(timespec="minutes"),
                )
            )
    return HeartDay(
        date=day.isoformat(),
        buckets=buckets,
        low=min((bucket.low for bucket in buckets), default=None),
        high=max((bucket.high for bucket in buckets), default=None),
        resting=resting[0] if resting else None,
        workouts=workouts,
    )


def _spread(times: list[tuple[str, str]]) -> int | None:
    """The standard deviation of local times, each counted in minutes from 18:00 the evening
    before its night, so times either side of midnight stay close."""
    if len(times) < 2:
        return None
    minutes = [
        (datetime.fromisoformat(time) - datetime.fromisoformat(night)).total_seconds() / 60 + 360
        for night, time in times
    ]
    return round(pstdev(minutes))


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _local(utc: str, offset: int) -> str:
    moment = _utc(utc) + timedelta(minutes=offset)
    return moment.replace(tzinfo=None).isoformat(timespec="minutes")


def read_app_data(db_path: Path, name: str, today: date) -> dict[str, str]:
    """The last day an app sent each daily metric, and workouts, over the past APP_DAYS days."""
    # Metrics without a daily value, such as heart rate, hold too many readings to search quickly.
    daily = [metric for metric, info in METRICS.items() if info.daily != "none"]
    since = (today - timedelta(days=APP_DAYS)).isoformat()
    with closing(connect(db_path, "read_only")) as conn:
        rows = conn.execute(
            "SELECT value, (SELECT local_date FROM source_records WHERE metric = value"
            " AND local_date >= :since AND connector = :name AND deleted_at IS NULL"
            " ORDER BY local_date DESC LIMIT 1) FROM json_each(:metrics)"
            " UNION ALL SELECT 'workouts', (SELECT local_date FROM source_records"
            # The + keeps SQLite off the index by app, which would read the app's whole history.
            " WHERE kind = 'session' AND local_date >= :since AND +connector = :name"
            " AND deleted_at IS NULL ORDER BY local_date DESC LIMIT 1)",
            {"name": name, "since": since, "metrics": json.dumps(daily)},
        ).fetchall()
    return {metric: day for metric, day in rows if day}


def body_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """Body routes. `now` gives the person's local time."""
    router = APIRouter(prefix="/api/body")

    @router.get("")
    def tiles(start: date | None = None, end: date | None = None) -> Body:
        return read_body(db_path, now().date(), start, end)

    @router.get("/sleep_asleep/night")
    def night(day: Annotated[date | None, Query(alias="date")] = None) -> SleepNight:
        return read_night(db_path, day)

    @router.get("/heart_rate/day")
    def heart_day(day: Annotated[date | None, Query(alias="date")] = None) -> HeartDay:
        return read_heart_day(db_path, now().date(), day)

    @router.get("/sleep_asleep/nights")
    def nights(start: date | None = None, end: date | None = None) -> SleepNights:
        return read_nights(db_path, now().date(), start, end)

    @router.get("/apps/{name}")
    def app_data(name: str) -> dict[str, str]:
        return read_app_data(db_path, name, now().date())

    @router.get("/{metric}")
    def chart(
        metric: str,
        span: Annotated[Literal["W", "M", "6M", "Y"], Query(alias="range")] = "W",
        end: date | None = None,
        start: date | None = None,
    ) -> BodyChart:
        return read_chart(db_path, metric, span, now().date(), end, start)

    return router
