"""The Training page's own cards, and with a period, its lift, sets and load cards over it.
Each workout also has its own page of totals, readings, route and splits."""

import json
from bisect import bisect_left
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tfs.mcp.tool_access import WORKOUT_PARTS_FROM, open_reader
from tfs.scores.readiness import band_state, middle_and_spread
from tfs.web.overview import (
    LiftData,
    MuscleSets,
    PlanExercise,
    SetsByMuscleData,
    TrendData,
    WeekData,
    _lift_data,
    _trend_data,
    _week_data,
    fold_sets,
)
from tfs.web.records import Record, read_records

WEEKS = 12
LATEST = 10
POINTS = 120
ROUTE_POINTS = 400
FORM_SOURCES = {"garmin", "polar", "coros", "health_auto_export"}
# Where zones 2 to 5 start, as shares of heart rate reserve. Zone 1 is everything below.
ZONE_STARTS = (0.6, 0.7, 0.8, 0.9)
# A gap between readings longer than this counts as no reading.
READING_GAP_S = 60
# A workout's heart rate and pace are compared with the latest of the same name, once there are enough.
LIKE_IT, NEEDED = 20, 5
_EXTRAS = """
SELECT json_extract(chosen_json, '$.effort_rating.value'),
  json_extract(chosen_json, '$.effort_estimate.value'), json_extract(chosen_json, '$.ascent_m.value'),
  json_extract(chosen_json, '$.temperature_c.value'), json_extract(chosen_json, '$.humidity_pct.value'),
  json_extract(chosen_json, '$.hr_recovery_bpm.value'),
  json_extract(chosen_json, '$.total_energy_kcal.value'),
  json_extract(chosen_json, '$.duration_s.value'),
  unixepoch(r.end_utc) - unixepoch(r.start_utc)
FROM session_groups g LEFT JOIN source_records r
  ON r.id = json_extract(g.chosen_json, '$.duration_s.record_id') AND r.deleted_at IS NULL
WHERE g.id = ?
"""

# Running form some apps send as measurements, not with the workout: stream name and factor.
FORM_MEASUREMENTS = {
    "running_power": ("power", 1),
    "running_vertical_oscillation": ("vertical_oscillation", 10),
    "running_ground_contact_time": ("ground_contact", 1),
    "running_stride_length": ("stride_length", 1),
}
MEASURED_STREAMS = {**FORM_MEASUREMENTS, "heart_rate": ("heart_rate", 1)}
_FORM = """
SELECT metric, start_utc, json_extract(values_json, '$.value') FROM main.source_records
WHERE kind = 'measurement' AND deleted_at IS NULL AND start_utc BETWEEN ? AND ?
  AND metric IN ('running_power', 'running_vertical_oscillation', 'running_ground_contact_time',
    'running_stride_length')
ORDER BY start_utc
"""

# Watch readings taken during a workout whose app recorded no heart rate, as with a logged lift.
_HEART = """
SELECT 'heart_rate', start_utc, json_extract(values_json, '$.value')
FROM main.source_records INDEXED BY heart_rate_by_day
WHERE kind = 'measurement' AND metric = 'heart_rate' AND deleted_at IS NULL
  AND local_date BETWEEN ? AND ? AND start_utc BETWEEN ? AND ?
  AND json_extract(values_json, '$.value') > 0
ORDER BY start_utc
"""
# Each earlier workout's average heart rate, from the watch readings during it when no app sent one,
# and its seconds a km.
_BEFORE = """
SELECT coalesce(avg_hr, (
  SELECT avg(json_extract(r.values_json, '$.value'))
  FROM main.source_records r INDEXED BY heart_rate_by_day
  WHERE r.kind = 'measurement' AND r.metric = 'heart_rate' AND r.deleted_at IS NULL
    AND r.local_date IN (w.local_date, date(w.local_date, '+1 day'))
    AND r.start_utc BETWEEN w.start_utc
      AND strftime('%Y-%m-%dT%H:%M:%SZ', w.start_utc, '+' || w.duration_min || ' minutes')
    AND json_extract(r.values_json, '$.value') > 0
)), duration_min * 60 / nullif(distance_km, 0)
FROM coach_v1_workouts w WHERE family IS ? AND label IS ? AND start_utc < ?
ORDER BY start_utc DESC LIMIT ?
"""
# Readings under half the workout give zones that look complete but are not.
HEART_COVERAGE = 0.5

# The same app's streams that coach_v1_workout_minutes reads.
_STREAMS = """
SELECT metric, data_json FROM main.session_streams WHERE record_id = (
  SELECT m.record_id FROM main.session_group_members m
  JOIN main.source_records live ON live.id = m.record_id AND live.deleted_at IS NULL
  JOIN main.session_streams t ON t.record_id = m.record_id AND t.metric = 'time'
  WHERE m.group_id = ? ORDER BY m.record_id LIMIT 1)
"""

# coach_v1_sets_by_muscle counts by week. A period counts its own days, so it reads the view's tables.
_SETS = """
SELECT coalesce(m.muscle, 'other') AS muscle, count(*) AS sets
FROM main.session_groups g
JOIN temp.coach_v1_workout_parts p ON p.workout_id = g.id
LEFT JOIN main.exercise_muscles m ON m.connector = p.source AND m.template_id = p.exercise_template_id
WHERE p.part_kind = 'set' AND coalesce(p.set_type, '') != 'warmup' AND g.local_date BETWEEN ? AND ?
GROUP BY 1 ORDER BY 2 DESC, 1
"""


class RecentWorkout(BaseModel):
    """One workout as the list shows it. Minutes and km are missing when the app sent none."""

    id: str
    date: str
    family: str
    label: str | None
    minutes: float | None
    km: float | None


class Training(BaseModel):
    """Monday dates with the km run each week, oldest first, and the latest workouts, newest first.

    With a period, the weeks and workouts cover it, and lift, sets and load hold its cards' data.
    """

    today: str
    weeks: list[str]
    run_km: list[float]
    workouts: list[RecentWorkout]
    lift: LiftData | None = None
    sets: SetsByMuscleData | None = None
    load: TrendData | None = None
    records: list[Record] = []


class RecapLift(BaseModel):
    """An exercise and how many workouts had it in each month."""

    name: str
    months: list[int]


class RecapChange(BaseModel):
    """A metric's average in its first and last month with readings, as YYYY-MM months."""

    first_month: str
    last_month: str
    start: float
    end: float


class Recap(BaseModel):
    """Calendar year totals. Months start in January and weekdays start on Monday.

    Heartbeats add up average heart rate times minutes over the workouts that have both.
    """

    through: date
    workouts: int
    minutes: int | None
    weekdays: list[int]
    runs: int
    run_km: list[float]
    longest_km: float | None
    sets: list[int]
    weighted_sets: int
    volume_kg: float
    ascent_m: float | None
    heartbeats: int | None
    top_lifts: list[RecapLift]
    resting_hr: RecapChange | None
    vo2_max: RecapChange | None


def _change(rows: list) -> RecapChange | None:
    """Rows are (YYYY-MM, average). A change needs two months with at least one between."""
    if len(rows) < 2 or int(rows[-1][0][5:]) - int(rows[0][0][5:]) < 2:
        return None
    (first, start), (last, end) = rows[0], rows[-1]
    return RecapChange(first_month=first, last_month=last, start=round(start, 1), end=round(end, 1))


def read_recap(db_path: Path, today: date, year: int) -> Recap:
    """Count recorded workouts through the local day without returning individual records."""
    if not 1 <= year <= today.year:
        raise HTTPException(422, "Choose this year or an earlier year.")
    through = min(date(year, 12, 31), today)
    bounds = (date(year, 1, 1).isoformat(), through.isoformat())
    with closing(open_reader(db_path)) as connection:
        days = connection.execute(
            "SELECT local_date, count(*), count(duration_min), sum(duration_min),"
            " count(*) FILTER (WHERE family = 'run'),"
            " sum(distance_km) FILTER (WHERE family = 'run'),"
            " max(distance_km) FILTER (WHERE family = 'run'),"
            " sum(avg_hr * duration_min)"
            " FROM coach_v1_workouts WHERE local_date BETWEEN ? AND ? GROUP BY local_date",
            bounds,
        ).fetchall()
        exercises = connection.execute(
            "SELECT coalesce(nullif(p.exercise_template_id, ''), p.label), max(p.label),"
            " substr(local_date, 6, 2), count(DISTINCT workout_id)"
            " FROM coach_v1_workouts JOIN coach_v1_workout_parts p USING (workout_id)"
            " WHERE local_date BETWEEN ? AND ? AND p.part_kind = 'set' AND p.label IS NOT NULL"
            " AND coalesce(p.set_type, '') != 'warmup' GROUP BY 1, 3",
            bounds,
        ).fetchall()
        changes = {
            metric: _change(
                connection.execute(
                    "SELECT substr(local_date, 1, 7), avg(value) FROM coach_v1_day_facts"
                    " WHERE metric = ? AND local_date BETWEEN ? AND ? GROUP BY 1 ORDER BY 1",
                    (metric, *bounds),
                ).fetchall()
            )
            for metric in ("resting_hr", "vo2_max")
        }
        # Climb is not in the coach views, so read it like the workout page does.
        connection.set_authorizer(None)
        (ascent,) = connection.execute(
            "SELECT sum(json_extract(g.chosen_json, '$.ascent_m.value')) FROM coach_v1_workouts w"
            " JOIN main.session_groups g ON g.id = w.workout_id WHERE w.local_date BETWEEN ? AND ?",
            bounds,
        ).fetchone()
        # Joining parts into the first query would multiply a workout by its number of sets.
        lifts = connection.execute(
            "SELECT substr(w.local_date, 6, 2), count(*),"
            " count(*) FILTER (WHERE p.weight_kg > 0 AND p.reps > 0),"
            " sum(p.weight_kg * p.reps) FILTER (WHERE p.weight_kg > 0 AND p.reps > 0)"
            " FROM coach_v1_workouts w JOIN coach_v1_workout_parts p USING (workout_id)"
            " WHERE w.local_date BETWEEN ? AND ? AND p.part_kind = 'set'"
            " AND coalesce(p.set_type, '') != 'warmup' GROUP BY 1",
            bounds,
        ).fetchall()

    weekdays = [0] * 7
    distances = [0.0] * through.month
    sets = [0] * through.month
    for day, _, _, _, _, km, _, _ in days:
        recorded = date.fromisoformat(day)
        weekdays[recorded.weekday()] += 1
        distances[recorded.month - 1] += km or 0
    for month, count, _, _ in lifts:
        sets[int(month) - 1] = count
    lifted: dict[str, RecapLift] = {}
    for key, name, month, workouts in exercises:
        lift = lifted.setdefault(key, RecapLift(name=name, months=[0] * through.month))
        lift.months[int(month) - 1] = workouts
    top = sorted(lifted.values(), key=lambda lift: (-sum(lift.months), lift.name.casefold()))
    beats = [row[7] for row in days if row[7] is not None]
    complete = days and all(row[1] == row[2] for row in days)
    return Recap(
        through=through,
        workouts=sum(row[1] for row in days),
        minutes=round(sum(row[3] for row in days)) if complete else None,
        weekdays=weekdays,
        runs=sum(row[4] for row in days),
        run_km=[round(km, 2) for km in distances],
        longest_km=max((row[6] for row in days if row[6] is not None), default=None),
        sets=sets,
        weighted_sets=sum(row[2] for row in lifts),
        volume_kg=round(sum(row[3] or 0 for row in lifts), 1),
        ascent_m=round(ascent) if ascent is not None else None,
        heartbeats=round(sum(beats)) if beats else None,
        top_lifts=top[:2],
        **changes,
    )


def read_training(
    db_path: Path, today: date, start: date | None = None, end: date | None = None
) -> Training:
    end = min(end or today, today)
    if start and start > end:
        raise HTTPException(422, "The start date is after the end date.")
    monday = end - timedelta(days=end.weekday())
    first = (
        start - timedelta(days=start.weekday()) if start else monday - timedelta(weeks=WEEKS - 1)
    )
    weeks = [first + timedelta(weeks=i) for i in range((monday - first).days // 7 + 1)]
    period = start or weeks[0]
    with closing(open_reader(db_path)) as connection:
        runs = connection.execute(
            "SELECT local_date, distance_km FROM coach_v1_workouts"
            " WHERE family = 'run' AND distance_km IS NOT NULL AND local_date BETWEEN ? AND ?",
            (period.isoformat(), end.isoformat()),
        ).fetchall()
        latest = connection.execute(
            "SELECT workout_id, local_date, family, label, duration_min, distance_km"
            " FROM coach_v1_workouts"
            " WHERE local_date BETWEEN ? AND ? ORDER BY start_utc DESC LIMIT ?",
            (
                start.isoformat() if start else "0000",
                end.isoformat(),
                LATEST,
            ),
        ).fetchall()
        lift = sets = load = None
        # Records are all time, so a picked period shows none.
        records = [] if start else read_records(connection, today)
        if start:
            lift = _lift_data(connection, None, end, start)
            load = _trend_data(connection, {"metric": "training_load"}, end, start)
            connection.set_authorizer(None)
            muscles = connection.execute(_SETS, (start.isoformat(), end.isoformat())).fetchall()
            sets = SetsByMuscleData(muscles=[MuscleSets(name=m, sets=n) for m, n in muscles])
    km = dict.fromkeys(weeks, 0.0)
    for day, distance in runs:
        start = date.fromisoformat(day)
        week = start - timedelta(days=start.weekday())
        if week in km:
            km[week] += distance
    return Training(
        today=today.isoformat(),
        weeks=[week.isoformat() for week in weeks],
        run_km=[round(total, 1) for total in km.values()],
        workouts=[
            RecentWorkout(
                id=workout_id,
                date=day,
                family=family or "other",
                label=label,
                minutes=minutes,
                km=distance,
            )
            for workout_id, day, family, label, minutes, distance in latest
        ],
        lift=lift,
        sets=sets,
        load=load,
        records=records,
    )


class Split(BaseModel):
    """One whole km: its time in seconds and average heart rate."""

    km: int
    seconds: float
    hr: float | None


class Zone(BaseModel):
    """Seconds spent in one heart rate zone, from low bpm up to the next zone's low."""

    zone: int
    low: int | None
    high: int | None
    seconds: float


class Usual(BaseModel):
    """Where most earlier workouts of the same name sit, and where this one does."""

    low: float
    high: float
    state: Literal["Below normal", "Normal", "Above normal"]


class WorkoutDetail(BaseModel):
    """A workout's totals and its readings, thinned to about 120 points each on a shared time list.

    route holds [lat, lon] pairs. Streams, route and splits are empty when no app sent readings.
    locked names what a not yet connected app would add: sets from a lifting app, running form from a watch.
    zones use the resting and max heart rate that day's cardio load used, and are empty without them.
    hr_normal and pace_normal compare avg_hr and the seconds a km with the workouts of the same name before it.
    They are empty with under 5.
    effort is the person's rating, else the app's estimate. hr_recovery_bpm is the fall in the minute after.
    """

    label: str | None
    family: str
    start_utc: str
    utc_offset_min: int | None
    minutes: float | None
    km: float | None
    kcal: float | None
    total_kcal: float | None
    elapsed_s: int | None
    avg_hr: float | None
    max_hr: float | None
    hr_normal: Usual | None
    pace_normal: Usual | None
    effort: float | None
    hr_recovery_bpm: float | None
    temperature_c: float | None
    humidity_pct: float | None
    ascent_m: float | None
    zones: list[Zone]
    streams: dict[str, list[float | None]]
    route: list[tuple[float, float]]
    splits: list[Split]
    exercises: list[PlanExercise]
    locked: list[Literal["sets", "form"]]


def read_workout(db_path: Path, workout_id: str) -> WorkoutDetail:
    with closing(open_reader(db_path)) as connection:
        connection.set_authorizer(None)
        # A second app's copy can change the workout's id, so an old link finds it by any copy.
        found = connection.execute(
            "SELECT group_id FROM main.session_group_members WHERE record_id = ?", (workout_id,)
        ).fetchone()
        workout_id = found[0] if found else workout_id
        row = connection.execute(
            "SELECT label, family, start_utc, utc_offset_min, distance_km,"
            " active_energy_kcal, avg_hr, max_hr, local_date FROM coach_v1_workouts"
            " WHERE workout_id = ?",
            (workout_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "TFS has no workout with this ID.")
        apps = {name for (name,) in connection.execute("SELECT connector FROM coach_v1_sources")}
        sets = connection.execute(
            "SELECT p.label, json_extract(p.extras_json, '$.set_type'), p.reps, p.weight_kg,"
            " p.duration_s / 60.0, p.distance_m / 1000.0, json_extract(p.extras_json, '$.rpe') "
            + WORKOUT_PARTS_FROM
            + " WHERE g.id = ? AND p.part_kind = 'set' AND p.label IS NOT NULL"
            " ORDER BY p.seq",
            (workout_id,),
        ).fetchall()
        streams = {
            metric: json.loads(data) for metric, data in connection.execute(_STREAMS, (workout_id,))
        }
        rating, estimate, ascent, temperature, humidity, recovery, total, duration, elapsed = (
            connection.execute(_EXTRAS, (workout_id,)).fetchone()
        )
        if elapsed is not None and elapsed < max(1, round(duration or 0)):
            elapsed = None
        begin = datetime.fromisoformat(row[2])
        end = begin + timedelta(seconds=elapsed or duration or 0)
        until = end.strftime("%Y-%m-%dT%H:%M:%SZ")
        form = connection.execute(_FORM, (row[2], until)).fetchall()
        day = date.fromisoformat(row[-1])
        heart = (
            []
            if streams.get("heart_rate")
            else connection.execute(
                _HEART, (day.isoformat(), (day + timedelta(days=1)).isoformat(), row[2], until)
            ).fetchall()
        )
        cardio = connection.execute(
            "SELECT inputs_json FROM scores WHERE score = 'load_cardio' AND local_date = ?",
            (row[-1],),
        ).fetchone()
        before = connection.execute(_BEFORE, (row[1], row[0], row[2], LIKE_IT)).fetchall()
    label, family, start_utc, offset, km, kcal, avg_hr, max_hr, _ = row
    _add_form(
        streams,
        [(m, (datetime.fromisoformat(t) - begin).total_seconds(), v) for m, t, v in form + heart],
    )
    if heart and avg_hr is None:
        avg_hr = sum(v for _, _, v in heart) / len(heart)
        max_hr = max(v for _, _, v in heart)
    zones = _zones(streams, json.loads(cardio[0]) if cardio else {})
    if (
        heart
        and sum(zone.seconds for zone in zones) < HEART_COVERAGE * (end - begin).total_seconds()
    ):
        zones = []
    thin = _thin(streams)
    route = [
        (lat, lon)
        for lat, lon in zip(streams.get("lat", []), streams.get("lon", []), strict=True)
        if lat is not None and lon is not None
    ]
    altitude = [value for value in thin.get("altitude", []) if value is not None]
    return WorkoutDetail(
        label=label,
        family=family or "other",
        start_utc=start_utc,
        utc_offset_min=offset,
        minutes=duration / 60 if duration is not None else None,
        km=km,
        kcal=kcal,
        total_kcal=total,
        elapsed_s=elapsed,
        avg_hr=avg_hr,
        max_hr=max_hr,
        hr_normal=_usual(avg_hr, [bpm for bpm, _ in before]),
        pace_normal=_usual(
            duration / km if duration and km else None, [pace for _, pace in before]
        ),
        effort=estimate if rating is None else rating,
        hr_recovery_bpm=recovery,
        temperature_c=temperature,
        humidity_pct=humidity,
        ascent_m=ascent
        if ascent is not None or not altitude
        else sum(max(0, b - a) for a, b in pairwise(altitude)),
        zones=zones,
        streams={metric: data for metric, data in thin.items() if metric not in ("lat", "lon")},
        route=route[:: max(1, -(-len(route) // ROUTE_POINTS))],
        splits=_splits(streams),
        exercises=fold_sets(sets),
        locked=_locked(family, bool(sets), streams, apps),
    )


def _usual(value: float | None, before: list[float | None]) -> Usual | None:
    known = [each for each in before if each is not None]
    if value is None or len(known) < NEEDED:
        return None
    middle, spread = middle_and_spread(known)
    if not spread:
        return None
    low, high = round(middle - spread), round(middle + spread)
    return Usual(low=low, high=high, state=band_state(round(value), low, high))


def _locked(family: str | None, sets: bool, streams: dict, apps: set[str]) -> list:
    """What this workout could show once a fitting app is connected."""
    locked = []
    if family == "strength" and not sets and "hevy" not in apps:
        locked.append("sets")
    form = ("power", "vertical_oscillation", "ground_contact", "stride_length")
    if family == "run" and not any(m in streams for m in form) and not apps & FORM_SOURCES:
        locked.append("form")
    return locked


def _add_form(streams: dict[str, list], readings: list[tuple[str, float, float]]) -> None:
    """Put each measured reading (running form, watch heart rate) at the nearest second on the time list.

    Streams the workout already has win. Without a time list, the readings' own seconds become it.
    """
    readings = [
        (MEASURED_STREAMS[metric], second, value)
        for metric, second, value in readings
        if MEASURED_STREAMS[metric][0] not in streams
    ]
    if not readings:
        return
    if not streams.get("time"):
        streams["time"] = sorted({round(second) for _, second, _ in readings})
    time = streams["time"]
    for (name, factor), second, value in readings:
        column = streams.setdefault(name, [None] * len(time))
        at = min(bisect_left(time, second), len(time) - 1)
        if at and second - time[at - 1] < time[at] - second:
            at -= 1
        column[at] = round(value * factor, 3)


def _zones(streams: dict[str, list], bounds: dict) -> list[Zone]:
    """Seconds in each zone. Each reading lasts until the next one, up to READING_GAP_S."""
    resting, top = bounds.get("resting_hr"), bounds.get("max_hr")
    readings = [
        (second, bpm)
        for second, bpm in zip(streams.get("time", []), streams.get("heart_rate", []), strict=False)
        if bpm is not None
    ]
    if resting is None or top is None or len(readings) < 2:
        return []
    starts = [round(resting + share * (top - resting)) for share in ZONE_STARTS]
    seconds = [0.0] * (len(starts) + 1)
    for (second, bpm), (after, _) in pairwise(readings):
        if after - second <= READING_GAP_S:
            seconds[sum(bpm >= start for start in starts)] += after - second
    lows, highs = [None, *starts], [*starts, None]
    return [
        Zone(zone=index + 1, low=lows[index], high=highs[index], seconds=seconds[index])
        for index in range(len(seconds))
    ]


def _thin(streams: dict[str, list]) -> dict[str, list]:
    """Average each stream over POINTS equal runs of readings. time keeps each run's first second."""
    time = streams.get("time", [])
    size = max(1, -(-len(time) // POINTS))
    thin = {}
    for metric, data in streams.items():
        runs = [data[at : at + size] for at in range(0, len(data), size)]
        if metric == "time":
            thin[metric] = [run[0] for run in runs]
        else:
            kept = [[value for value in run if value is not None] for run in runs]
            thin[metric] = [round(sum(run) / len(run), 3) if run else None for run in kept]
    return thin


def _splits(streams: dict[str, list]) -> list[Split]:
    """Each whole km from speed over time, with its average heart rate."""
    time, speed = streams.get("time", []), streams.get("speed")
    if not speed:
        return []
    heart = streams.get("heart_rate") or [None] * len(time)
    splits, metres, began, beats = [], 0.0, 0.0, []
    for index in range(1, len(time)):
        metres += (speed[index] or 0) * (time[index] - time[index - 1])
        if heart[index] is not None:
            beats.append(heart[index])
        if metres >= 1000 * (len(splits) + 1):
            hr = round(sum(beats) / len(beats)) if beats else None
            splits.append(Split(km=len(splits) + 1, seconds=time[index] - began, hr=hr))
            began, beats = time[index], []
    return splits


def training_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """Training routes. `now` gives the person's local time."""
    router = APIRouter(prefix="/api/training")

    @router.get("")
    def training(start: date | None = None, end: date | None = None) -> Training:
        return read_training(db_path, now().date(), start, end)

    @router.get("/recap")
    def recap(year: int) -> Recap:
        """Return the selected year's training summary."""
        return read_recap(db_path, now().date(), year)

    @router.get("/week", response_model_exclude_unset=True)
    def week(day: date) -> WeekData:
        """Return the week that holds the day, for the arrows on the week card."""
        with closing(open_reader(db_path)) as connection:
            return _week_data(connection, now(), day)

    @router.get("/workouts/{workout_id}")
    def workout(workout_id: str) -> WorkoutDetail:
        return read_workout(db_path, workout_id)

    return router
