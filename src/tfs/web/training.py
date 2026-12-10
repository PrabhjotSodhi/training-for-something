"""The Training page's own cards, and with a period, its lift, sets and load cards over it."""

from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tfs.mcp.tool_access import open_reader
from tfs.web.overview import (
    LiftData,
    MuscleSets,
    SetsByMuscleData,
    TrendData,
    _lift_data,
    _trend_data,
)

WEEKS = 12
LATEST = 10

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
            "SELECT local_date, family, label, duration_min, distance_km FROM coach_v1_workouts"
            " WHERE local_date BETWEEN ? AND ? ORDER BY start_utc DESC LIMIT ?",
            (
                start.isoformat() if start else "0000",
                end.isoformat(),
                LATEST,
            ),
        ).fetchall()
        lift = sets = load = None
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
                date=day, family=family or "other", label=label, minutes=minutes, km=distance
            )
            for day, family, label, minutes, distance in latest
        ],
        lift=lift,
        sets=sets,
        load=load,
    )


def training_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """Training routes. `now` gives the person's local time."""
    router = APIRouter(prefix="/api/training")

    @router.get("")
    def training(start: date | None = None, end: date | None = None) -> Training:
        return read_training(db_path, now().date(), start, end)

    return router
