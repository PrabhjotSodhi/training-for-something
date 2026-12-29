"""What stands out this morning: the night, yesterday's session and training load. No AI is used."""

from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from tfs.mcp.tool_access import open_reader
from tfs.scores.readiness import normal_band
from tfs.web.catalogue import LOAD_BAND
from tfs.web.overview import _load_parts

Trigger = Literal["bad_night", "missed", "hard_session", "load", "fresh"]

# Which way is good: more sleep and HRV, a lower resting heart rate.
_NIGHT = {"sleep_asleep": 1, "hrv_sdnn": 1, "resting_hr": -1}
# Readings that only ever warn, so they show when they leave the normal band: a raised breathing
# rate or wrist temperature, or low blood oxygen.
_WARNINGS = {"respiratory_rate": -1, "blood_oxygen": 1, "wrist_temperature": -1}
# The least spread to assume, so a very steady person is not flagged for one beat.
_LEAST = {
    "sleep_asleep": 0.5,
    "hrv_sdnn": 3,
    "resting_hr": 2.5,
    "respiratory_rate": 0.5,
    "blood_oxygen": 1,
    "wrist_temperature": 0.2,
}
# Distance from normal, in the person's usual spread. One is the edge of the band the dashboard shows.
_SLIGHT, _FAR = 1, 2
_FAR_LOAD = 1.3
_SHORT = 0.7
_HIGH_BPM = 10


class Reading(BaseModel):
    """One number from last night beside the person's normal."""

    metric: Literal[
        "sleep_asleep",
        "hrv_sdnn",
        "resting_hr",
        "respiratory_rate",
        "blood_oxygen",
        "wrist_temperature",
    ]
    value: float
    unit: str
    usual: float | None


class SessionResult(BaseModel):
    """Yesterday's planned session that ended early or ran hot. Only the numbers the plan held are set."""

    label: str
    family: str
    minutes: float | None = None
    planned_minutes: float | None = None
    km: float | None = None
    planned_km: float | None = None
    avg_hr: float | None = None
    planned_hr: float | None = None


class LoadPart(BaseModel):
    """The last 7 days of one kind of load, in percent over the usual week."""

    name: str
    percent: int


class Missed(BaseModel):
    item: str
    version: int
    label: str
    family: str
    date: str


class Signals(BaseModel):
    """The morning's numbers. `fired` names what stood out, the most important first."""

    fired: list[Trigger] = []
    night: list[Reading] = []
    session: SessionResult | None = None
    load: list[LoadPart] = []
    missed: list[Missed] = []


def _night(conn, today: date) -> tuple[list[Reading], list[float], list[float]]:
    """Last night's readings, how far each with a normal band sits on the good side of it, and
    the same for the warnings outside theirs."""
    readings, distances, warnings = [], [], []
    for metric, good in {**_NIGHT, **_WARNINGS}.items():
        rows = conn.execute(
            "SELECT local_date, value, source, unit FROM coach_v1_day_facts"
            " WHERE metric=? AND local_date BETWEEN ? AND ?",
            (metric, (today - timedelta(days=60)).isoformat(), today.isoformat()),
        ).fetchall()
        history = {date.fromisoformat(day): (value, source) for day, value, source, _ in rows}
        if today not in history:
            continue
        value, source = history[today]
        band = normal_band(source, history, today, _LEAST[metric])
        usual = None if isinstance(band, str) else band[0]
        distance = None if isinstance(band, str) else good * (value - band[0]) / band[1]
        if metric in _WARNINGS:
            if distance is None or distance > -_SLIGHT:
                continue
            warnings.append(distance)
        elif distance is not None:
            distances.append(distance)
        readings.append(Reading(metric=metric, value=value, unit=rows[-1][3], usual=usual))
    return readings, distances, warnings


def _total(parts: list, column: int) -> float | None:
    """The sum over every part, or None when a part does not say."""
    values = [part[column] for part in parts]
    return sum(values) if values and all(values) else None


def _session(conn, day: date) -> SessionResult | None:
    """The day's first planned session that ended early or ran far above its planned heart rate."""
    for item, label, family, minutes, km, avg_hr in conn.execute(
        "SELECT p.plan_item_id, p.label, p.family, w.duration_min, w.distance_km, w.avg_hr"
        " FROM coach_v1_plan_items p JOIN coach_v1_workouts w ON w.workout_id = p.matched_workout_id"
        " WHERE p.local_date = ? ORDER BY w.start_utc",
        (day.isoformat(),),
    ).fetchall():
        parts = conn.execute(
            "SELECT duration_min, distance_km, avg_hr, coalesce(duration_min, distance_km) * avg_hr"
            " FROM coach_v1_plan_parts WHERE plan_item_id=?",
            (item,),
        ).fetchall()
        planned_minutes, planned_km = _total(parts, 0), _total(parts, 1)
        # A faster run takes less time, so every total the plan held must fall short.
        shares = [
            done / planned
            for done, planned in ((minutes, planned_minutes), (km, planned_km))
            if done and planned
        ]
        weight, beats = planned_minutes or planned_km, _total(parts, 3)
        planned_hr = beats / weight if beats and weight else None
        early = bool(shares) and max(shares) < _SHORT
        hot = bool(avg_hr and planned_hr) and avg_hr >= planned_hr + _HIGH_BPM
        if early or hot:
            return SessionResult(
                label=label,
                family=family,
                minutes=minutes if early else None,
                planned_minutes=planned_minutes if early else None,
                km=km if early else None,
                planned_km=planned_km if early else None,
                avg_hr=round(avg_hr) if hot else None,
                planned_hr=round(planned_hr) if hot else None,
            )
    return None


def read(db_path: Path, today: date, missed: list[Missed], recent: set[str]) -> Signals:
    """Read this morning's numbers. `recent` names triggers that fired in the last week.

    High load and a fresh day can last for days, so each speaks up once a week.
    """
    with closing(open_reader(db_path)) as conn:
        night, distances, warnings = _night(conn, today)
        session = _session(conn, today - timedelta(days=1))
        load = [LoadPart(name=part.name, percent=part.percent) for part in _load_parts(conn, today)]
    ratios = [1 + part.percent / 100 for part in load]
    above = [ratio for ratio in ratios if ratio > LOAD_BAND[1]]
    # One number far off, or two a little off. One low number alone is an ordinary day.
    bad = any(each <= -_FAR for each in distances + warnings) or (
        sum(each <= -_SLIGHT for each in distances + warnings) >= 2
    )
    heavy = any(ratio >= _FAR_LOAD for ratio in above) or len(above) >= 2
    fresh = (
        len(distances) >= 2
        and not warnings
        and min(distances) >= 0
        and max(distances) >= _SLIGHT
        and bool(load)
        and not above
    )
    checks: dict[Trigger, bool] = {
        "bad_night": bad,
        "missed": bool(missed),
        "hard_session": session is not None,
        "load": heavy and "load" not in recent,
        "fresh": fresh and "fresh" not in recent,
    }
    fired = [name for name, on in checks.items() if on]
    if len(fired) > 1:
        fired = [name for name in fired if name != "fresh"]
    return Signals(fired=fired, night=night, session=session, load=load, missed=missed)
