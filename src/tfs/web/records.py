"""Personal records: the heaviest set of each main lift, the fastest runs and the longest one."""

from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel

LIFTS = 4
RANK_DAYS = 90
# A run counts for a distance when it is that long, or up to 5% longer.
_DISTANCES = ((5, "Fastest 5 km"), (10, "Fastest 10 km"), (21.0975, "Fastest half marathon"),
              (42.195, "Fastest marathon"))  # fmt: skip
_LONGER = 1.05
# Above 10 reps the estimate drifts, so those sets show no estimate.
_MOST_REPS = 10


class Record(BaseModel):
    """One best. A lift has kg, reps and maybe an estimated one rep max. A run has km and minutes."""

    kind: Literal["lift", "run"]
    name: str
    date: str
    workout_id: str
    kg: float | None = None
    reps: int | None = None
    max_kg: float | None = None
    km: float | None = None
    minutes: float | None = None
    longest: bool = False


def _one_rep_max(kg: float, reps: int) -> float:
    """Epley's estimate."""
    return kg if reps == 1 else kg * (1 + reps / 30)


def _lifts(connection, today: date) -> list[Record]:
    sets: dict[str, list[tuple]] = {}
    counts: dict[str, int] = {}
    since = (today - timedelta(days=RANK_DAYS - 1)).isoformat()
    for exercise, *row in connection.execute(
        "SELECT exercise_template_id, parts.label, weight_kg, reps, local_date, workout_id"
        " FROM coach_v1_workouts JOIN coach_v1_workout_parts parts USING (workout_id)"
        " WHERE part_kind = 'set' AND coalesce(set_type, '') != 'warmup'"
        " AND exercise_template_id != '' AND weight_kg > 0 AND reps > 0 AND local_date <= ?"
        " ORDER BY local_date, start_utc",
        (today.isoformat(),),
    ):
        sets.setdefault(exercise, []).append(tuple(row))
        counts[exercise] = counts.get(exercise, 0) + (row[3] >= since)
    records = []
    for exercise in sorted((e for e in sets if counts[e]), key=lambda e: -counts[e])[:LIFTS]:
        # The first day it was lifted keeps the record.
        label, kg, reps, day, workout = max(sets[exercise], key=lambda s: (s[1], s[2]))
        estimates = [_one_rep_max(s[1], s[2]) for s in sets[exercise] if s[2] <= _MOST_REPS]
        records.append(
            Record(
                kind="lift",
                name=label or exercise,
                date=day,
                workout_id=workout,
                kg=kg,
                reps=reps,
                max_kg=round(max(estimates), 1) if estimates else None,
            )
        )
    return records


def _runs(connection, today: date) -> list[Record]:
    runs = connection.execute(
        "SELECT distance_km, duration_min, local_date, workout_id FROM coach_v1_workouts"
        " WHERE family = 'run' AND distance_km > 0 AND duration_min > 0 AND local_date <= ?"
        " ORDER BY start_utc",
        (today.isoformat(),),
    ).fetchall()
    if not runs:
        return []

    def record(name: str, run: tuple, longest: bool = False) -> Record:
        km, minutes, day, workout = run
        return Record(
            kind="run",
            name=name,
            date=day,
            workout_id=workout,
            km=km,
            minutes=minutes,
            longest=longest,
        )

    records = [
        record(name, min(near, key=lambda run: run[1]))
        for distance, name in _DISTANCES
        # Watches round, so 4.99 km is a 5 km run.
        if (near := [r for r in runs if distance * 0.995 <= r[0] <= distance * _LONGER])
    ]
    return [*records, record("Longest run", max(runs, key=lambda run: run[0]), longest=True)]


def read_records(connection, today: date) -> list[Record]:
    """Bests over every workout TFS has. A run is judged whole, never by a part of it."""
    return [*_lifts(connection, today), *_runs(connection, today)]
