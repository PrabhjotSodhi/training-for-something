"""The Training page's own cards: kilometres run each week and the latest workouts."""

from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel

from tfs.mcp.tool_access import open_reader

WEEKS = 12


class RecentWorkout(BaseModel):
    """One workout as the list shows it. Minutes and km are missing when the app sent none."""

    date: str
    family: str
    label: str | None
    minutes: float | None
    km: float | None


class Training(BaseModel):
    """Monday dates with the km run each week, oldest first, and the latest workouts, newest first."""

    weeks: list[str]
    run_km: list[float]
    workouts: list[RecentWorkout]


def read_training(db_path: Path, today: date) -> Training:
    monday = today - timedelta(days=today.weekday())
    weeks = [monday - timedelta(weeks=back) for back in range(WEEKS - 1, -1, -1)]
    with closing(open_reader(db_path)) as connection:
        runs = connection.execute(
            "SELECT local_date, distance_km FROM coach_v1_workouts"
            " WHERE family = 'run' AND distance_km IS NOT NULL AND local_date BETWEEN ? AND ?",
            (weeks[0].isoformat(), today.isoformat()),
        ).fetchall()
        latest = connection.execute(
            "SELECT local_date, family, label, duration_min, distance_km FROM coach_v1_workouts"
            " WHERE local_date <= ? ORDER BY start_utc DESC LIMIT 10",
            (today.isoformat(),),
        ).fetchall()
    km = dict.fromkeys(weeks, 0.0)
    for day, distance in runs:
        start = date.fromisoformat(day)
        week = start - timedelta(days=start.weekday())
        if week in km:
            km[week] += distance
    return Training(
        weeks=[week.isoformat() for week in weeks],
        run_km=[round(total, 1) for total in km.values()],
        workouts=[
            RecentWorkout(
                date=day, family=family or "other", label=label, minutes=minutes, km=distance
            )
            for day, family, label, minutes, distance in latest
        ],
    )


def training_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """Training routes. `now` gives the person's local time."""
    router = APIRouter(prefix="/api/training")

    @router.get("")
    def training() -> Training:
        return read_training(db_path, now().date())

    return router
