"""The Overview layout to draw, read only from the coach_v1 views."""

import json
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, time, timedelta
from math import ceil
from pathlib import Path
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from tfs import providers
from tfs.connectors.core.contract import load_manifests, to_utc_text
from tfs.diagnostics import is_stale
from tfs.mcp.tool_access import open_reader, query
from tfs.persistence.sqlite import connect
from tfs.proposals.models import (
    FoodCard,
    LabsCard,
    LiftCard,
    Plate,
    RecoveryCard,
    SetsByMuscleCard,
    SleepCard,
    TrendCard,
    VitalsCard,
    WeekCard,
)
from tfs.scores.readiness import band_state, normal_band
from tfs.scores.sleep_need import SleepNeed, tonight
from tfs.web import food, labs
from tfs.web.catalogue import (
    DEFAULT_CARDS,
    JOIN_DAYS,
    LEAST_SPREAD,
    LOAD_BAND,
    LOAD_PARTS,
    LOAD_SCORES,
    PLATE_ROWS,
    SPORT_UNITS,
    TREND_TITLES,
)
from tfs.web.daylight import sun_times
from tfs.web.profile import picked_plate_colour, read_profile
from tfs.web.recovery import Recovery, read_recovery
from tfs.web.vitals import Vitals, read_vitals
from tfs.web.weather import Weather

WINDOW_DAYS = 28
TREND_DAYS = 30
LOAD_COVERAGE_DAYS = 35


class PlateForecast(BaseModel):
    """A forecast range as text, placed on a 0 to 100 scale with the target if there is one."""

    label: str
    low: str
    high: str
    unit: str | None
    start: float
    end: float
    target: float | None
    target_text: str | None


class PlateRow(BaseModel):
    """The latest recorded value and local date for one reading."""

    name: str
    value: str
    local_date: str | None = None


class PlateData(BaseModel):
    """What the plate shows."""

    goal: str
    date: str
    days_to_go: int
    week: int | None
    weeks: int | None
    forecast: PlateForecast | None
    today: list[PlateRow]


class PlateOverview(Plate):
    """The plate with its numbers."""

    data: PlateData | None = None


class SessionSend(BaseModel):
    """An app a planned session can go to, and how its last send went."""

    app: str
    label: str
    state: Literal["sending", "sent", "needs_you"] | None = None
    routine: str | None = None
    message: str | None = None
    retry: bool = False


class LiftSet(BaseModel):
    """One set as logged or planned. Only the numbers it has are set."""

    kind: Literal["normal", "warmup", "dropset", "failure"]
    reps: int | None
    weight_kg: float | None
    minutes: float | None
    km: float | None
    rpe: float | None


class PlanExercise(BaseModel):
    """One exercise of a strength session. sets and volume_kg leave warm-ups out, entries has them."""

    name: str
    sets: int
    volume_kg: float
    entries: list[LiftSet]


class PlanPart(BaseModel):
    """One planned part that is not a named exercise set, with only the targets the plan holds."""

    kind: str
    label: str | None = None
    km: float | None = None
    minutes: float | None = None
    reps: int | None = None
    weight_kg: float | None = None
    avg_hr: float | None = None


class WeekSession(BaseModel):
    """One tile: a done, planned, missed or unknown session in its sport's unit.

    A past session that TFS cannot yet call done or missed is unknown, never planned.
    workout is set once a workout did the session. Without one, a plan item carries what to do in
    parts and exercises, and the coach's why. item and sends are set until it is done.
    """

    name: str
    sport: str
    minutes: float | None
    amount: float
    unit: str
    state: Literal["done", "planned", "missed", "unknown"]
    item: str | None = None
    sends: list[SessionSend] | None = None
    exercises: list[PlanExercise] | None = None
    parts: list[PlanPart] | None = None
    why: str | None = None
    workout: str | None = None


class WeekDay(BaseModel):
    """One day of the week with its sessions. rest is a planned rest day with no session on it."""

    date: str
    sessions: list[WeekSession]
    rest: bool


class WeekTotal(BaseModel):
    """What is done of what is planned for one sport."""

    sport: str
    unit: str
    done: float
    planned: float


class WeekData(BaseModel):
    """Monday to Sunday with the totals per sport and the number of plan items.

    first and last are the Mondays the arrows stop at: the week of the first workout or planned
    session, and the last week with a plan. This week is always between them.
    next_week is true when the week starts after today.
    week_done is true when this calendar week had planned sessions and every session in it is done,
    even while next week shows.
    plan_message is what to send the coach when the week has no session and no planned rest.
    """

    today: str
    first: str
    last: str
    days: list[WeekDay]
    totals: list[WeekTotal]
    planned_sessions: int
    next_week: bool
    week_done: bool = False
    plan_message: str | None = None


class WeekOverviewCard(WeekCard):
    """The week card with its numbers."""

    data: WeekData | None = None


class SleepNight(BaseModel):
    """One night: hours asleep on the day the person woke up, or null with no data.

    stages holds the hours of each reported stage (awake, rem, core, deep) and is empty
    when the source sent none.
    """

    date: str
    hours: float | None
    stages: dict[str, float]


class SleepData(BaseModel):
    """The last 7 nights, oldest first, with the saved sleep goal. state compares last night with your normal."""

    nights: list[SleepNight]
    target_h: float | None
    state: Literal["Below normal", "Normal", "Above normal"] | None
    need: SleepNeed | None = None


class SleepOverviewCard(SleepCard):
    """The sleep card with its numbers."""

    data: SleepData | None = None


class TrendPoint(BaseModel):
    """One day: the value with its normal band, or nulls with no reading or no band."""

    date: str
    value: float | None
    low: float | None
    high: float | None


class TrendPart(BaseModel):
    """One line on a trend card. Training load has one per part and a percent, never load points."""

    key: str
    name: str
    value: float | None
    state: Literal["Below normal", "Normal", "Above normal"] | None
    percent: int | None
    points: list[TrendPoint]


class TrendData(BaseModel):
    """The last 30 days ending today. Readings up to join_days apart are joined by a line."""

    title: str
    unit: str | None
    join_days: int
    selected: str
    parts: list[TrendPart]


class TrendOverviewCard(TrendCard):
    """A trend card with its numbers."""

    data: TrendData | None = None


class MuscleSets(BaseModel):
    """One muscle and its working sets this week."""

    name: str
    sets: int


class SetsByMuscleData(BaseModel):
    """This week's muscles, most sets first. Empty when the week has no sets."""

    muscles: list[MuscleSets]


class SetsByMuscleOverviewCard(SetsByMuscleCard):
    """The sets by muscle card with its numbers."""

    data: SetsByMuscleData | None = None


class LiftSession(BaseModel):
    """The heaviest working weight in one workout."""

    date: str
    kg: float


class LiftExercise(BaseModel):
    """One exercise's session weights and weekly volume in kg."""

    id: str
    name: str
    sessions: list[LiftSession]
    weekly_kg: list[float | None]


class LiftData(BaseModel):
    """Recent weighted exercises, most logged first, with Monday dates for the bars."""

    selected: str
    weeks: list[str]
    exercises: list[LiftExercise]


class LiftOverviewCard(LiftCard):
    """The lift card with its numbers."""

    data: LiftData


class FoodOverviewCard(FoodCard):
    """The food card with today's totals."""

    data: food.Totals | None = None


class LabsOverviewCard(LabsCard):
    """The latest confirmed lab report on Overview."""

    data: labs.Summary


class VitalsOverviewCard(VitalsCard):
    """Last night's readings beside their normal."""

    data: Vitals


class RecoveryOverviewCard(RecoveryCard):
    """Hours until each kind of training has faded."""

    data: Recovery


class FirstRunWorkout(BaseModel):
    """The latest workout, with the app it came from when known."""

    date: str
    type: str
    minutes: float | None
    source: str | None


class WaitingSource(BaseModel):
    """A turned on app with no records yet. A phone app also needs the TFS window open."""

    app: str
    phone: bool


class FirstRun(BaseModel):
    """What the Overview shows while no goal is set."""

    workout: FirstRunWorkout | None
    waiting: list[WaitingSource]
    message: str


class Greeting(BaseModel):
    """The words above the plate. Sun times and temperature show only once the person chose them."""

    words: str
    place: str | None
    sunrise: str | None
    sunset: str | None
    temperature: int | None
    uv_index: int | None = None


class Overview(BaseModel):
    """The plate and the cards to draw."""

    plate: PlateOverview | None
    first_run: FirstRun | None
    cards: list[
        Annotated[
            WeekOverviewCard
            | SleepOverviewCard
            | TrendOverviewCard
            | SetsByMuscleOverviewCard
            | LiftOverviewCard
            | FoodOverviewCard
            | LabsOverviewCard
            | VitalsOverviewCard
            | RecoveryOverviewCard,
            Field(discriminator="type"),
        ]
    ]
    new_version: str | None = None
    update_notice: str | None = None
    update_command: str | None = None
    greeting: Greeting | None = None


SEND_STATES = {
    "pending": "sending",
    "sending": "sending",
    "not_sent": "sending",
    "in_doubt": "sending",
    "sent": "sent",
}


def _rows(connection, sql: str) -> list[list]:
    result = query(connection, sql)
    if "error" in result:
        raise HTTPException(500, "The overview could not be read. See the TFS log.")
    return result["rows"]


def _has_data(card: dict, have: set[str]) -> bool:
    if card["type"] in ("week", "lift", "labs", "vitals", "recovery"):
        return True
    if card["type"] == "sleep":
        return "sleep_asleep" in have
    if card["type"] in ("sets_by_muscle", "food"):
        return card["type"] in have
    if card["metric"] == "training_load":
        return bool(have & set(LOAD_SCORES))
    return card["metric"] in have


def _text(value: float, unit: str) -> str:
    if unit == "minutes":
        minutes = round(value)
        return f"{minutes // 60}:{minutes % 60:02d}"
    return f"{value:g}"


def _plate_data(connection, plate: dict, today: date) -> PlateData | None:
    goal_id = plate["goal_id"]
    goals = {
        row[0]: row[1:]
        for row in _rows(
            connection, "SELECT goal_id, type, local_date, target_json FROM coach_v1_goals"
        )
    }
    if goal_id not in goals:
        return None
    kind, goal_date, target_json = goals[goal_id]
    forecast_row = {
        row[0]: row[1:]
        for row in _rows(
            connection, "SELECT goal_id, low, high, unit, label FROM coach_v1_forecasts"
        )
    }.get(goal_id)
    plan_start = min(
        (
            start
            for ids, start in _rows(
                connection,
                "SELECT goal_ids_json, MIN(local_date) FROM coach_v1_plan_items"
                " GROUP BY goal_ids_json",
            )
            if goal_id in json.loads(ids)
        ),
        default=None,
    )
    readings = []
    for name in plate["rows"]:
        if name == "readiness" or name.startswith("load_"):
            query = "SELECT local_date, value, '' FROM coach_v1_scores WHERE score = ?"
        else:
            query = "SELECT local_date, value, unit FROM coach_v1_day_facts WHERE metric = ?"
        reading = connection.execute(
            query + " AND local_date <= ? AND value IS NOT NULL ORDER BY local_date DESC LIMIT 1",
            (name, today.isoformat()),
        ).fetchone()
        if reading is None:
            readings.append(PlateRow(name=name, value="No data"))
            continue
        day, value, unit = reading
        text = (
            f"{value:,.0f} kg" if name == "load_strength" else f"{round(value, 1):g} {unit}".strip()
        )
        readings.append(PlateRow(name=name, value=text, local_date=day))
    days_to_go = max(0, (date.fromisoformat(goal_date) - today).days)
    week = weeks = None
    if plan_start:
        start = date.fromisoformat(plan_start)
        weeks = max(1, ceil((date.fromisoformat(goal_date) - start).days / 7))
        week = min(weeks, max(1, (today - start).days // 7 + 1))
    forecast = None
    if forecast_row:
        low, high, unit, label = forecast_row
        target = json.loads(target_json)
        target_value = target["value"] if target.get("unit") == unit else None
        bottom = min(low, target_value if target_value is not None else low)
        top = max(high, target_value if target_value is not None else high)
        pad = (high - low) / 2
        bottom, top = bottom - pad, top + pad
        span = (top - bottom) or 1

        def place(value: float) -> float:
            return (value - bottom) / span * 100

        forecast = PlateForecast(
            label=label,
            low=_text(low, unit),
            high=_text(high, unit),
            unit=None if unit == "minutes" else unit,
            start=place(low),
            end=place(high),
            target=None if target_value is None else place(target_value),
            target_text=None if target_value is None else _text(target_value, unit),
        )
    return PlateData(
        goal=kind,
        date=goal_date,
        days_to_go=days_to_go,
        week=week,
        weeks=weeks,
        forecast=forecast,
        today=readings,
    )


def _amount(sport: str, km: float | None, sets: int, minutes: float | None) -> tuple[float, str]:
    unit = SPORT_UNITS.get(sport)
    value = {"km": km, "m": (km or 0) * 1000, "sets": sets}.get(unit)
    if value:
        return round(value, 2), unit
    return round(minutes or 0, 1), "min"


def _sends(
    rows: Callable[[str], list[list]], sources: list, manifests: dict
) -> Callable[[str, str, dict], list[SessionSend]]:
    """For a plan item: the connected apps that take its sport, and how its last send went."""
    deliveries = {
        (item, app): rest
        for item, app, *rest in rows(
            "SELECT plan_item_id, connector, status, message, remote_id, safe_to_replace"
            " FROM coach_v1_deliveries WHERE status != 'cancelled'"
            " AND manual_action IS NOT 'delete' AND plan_item_id IN ({week})"
            " ORDER BY created_at, op_id"
        )
    }
    titles = {
        (app, remote_id): title
        for app, remote_id, title in rows(
            "SELECT connector, remote_id, title FROM coach_v1_app_targets"
        )
    }

    def sends(item: str, sport: str, send_into: dict) -> list[SessionSend]:
        result = []
        for app, _ in sources:
            if app not in manifests or sport not in manifests[app]["sends"]:
                continue
            send = SessionSend(app=app, label=manifests[app]["label"])
            if (item, app) in deliveries:
                status, message, remote_id, retry = deliveries[(item, app)]
                send.state = SEND_STATES.get(status, "needs_you")
                send.retry = send.state == "needs_you" and retry == 1
                if send.state == "needs_you":
                    send.message = message
                if status != "sent":
                    remote_id = send_into.get(app, remote_id)
                send.routine = titles.get((app, remote_id))
            elif app in send_into:
                send.routine = titles.get((app, send_into[app]))
            result.append(send)
        return result

    return sends


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _week_data(connection, now: datetime, day: date | None = None) -> WeekData:
    """The week that holds the day. With no day, this week, or next week once this one is finished."""
    monday = _monday(now.date())
    if day and _monday(day) != monday:
        return _week_from(connection, now, _monday(day))
    week = _week_from(connection, now, monday)
    week.week_done = week.planned_sessions > 0 and all(
        session.state == "done" for day in week.days for session in day.sessions
    )
    if day is None and not any(
        session.state == "planned"
        for day in week.days
        if day.date >= week.today
        for session in day.sessions
    ):
        following = _week_from(connection, now, monday + timedelta(days=7))
        if following.planned_sessions:
            following.week_done = week.week_done
            return following
    if not any(day.sessions or day.rest for day in week.days):
        if _rows(
            connection,
            "SELECT 1 FROM coach_v1_plan_items WHERE status NOT IN ('removed', 'replaced') LIMIT 1",
        ):
            week.plan_message = providers.WEEK_MESSAGE
        elif _rows(connection, "SELECT 1 FROM coach_v1_goals LIMIT 1"):
            week.plan_message = providers.PLAN_MESSAGE
        else:
            week.plan_message = providers.FIRST_MESSAGE
    return week


# A coach can plan a lift's sets by type. A warmup in any other sport is a step.
_PLANNED_SET = (
    "p.label IS NOT NULL AND (part_kind = 'set' OR"
    " family = 'strength' AND part_kind IN ('normal', 'warmup', 'dropset', 'failure'))"
)


def _plan_exercises(rows: Callable[[str], list[list]]) -> dict[str, list[PlanExercise]]:
    """Each planned session's exercises, with back to back sets of one exercise folded into one row."""
    sets: dict[str, list[list]] = {}
    for item_id, *part in rows(
        "SELECT plan_item_id, p.label, part_kind, reps, weight_kg, duration_min, distance_km, NULL"
        " FROM coach_v1_plan_parts p JOIN coach_v1_plan_items USING (plan_item_id)"
        " WHERE {planned_set} AND plan_item_id IN ({week})"
        " ORDER BY plan_item_id, seq"
    ):
        sets.setdefault(item_id, []).append(part)
    return {item_id: fold_sets(parts) for item_id, parts in sets.items()}


def _plan_parts(rows: Callable[[str], list[list]]) -> dict[str, list[PlanPart]]:
    """Each planned session's other parts, in the order the coach wrote them."""
    parts: dict[str, list[PlanPart]] = {}
    names = ("kind", "label", "km", "minutes", "reps", "weight_kg", "avg_hr")
    for item_id, *values in rows(
        "SELECT plan_item_id, part_kind, p.label, distance_km, duration_min, reps, weight_kg, avg_hr"
        " FROM coach_v1_plan_parts p JOIN coach_v1_plan_items USING (plan_item_id)"
        " WHERE NOT ({planned_set}) AND plan_item_id IN ({week}) ORDER BY plan_item_id, seq"
    ):
        held = {name: value for name, value in zip(names, values, strict=True) if value is not None}
        parts.setdefault(item_id, []).append(PlanPart(**held))
    return parts


def fold_sets(sets: list) -> list[PlanExercise]:
    """Fold back to back (name, kind, reps, weight_kg, minutes, km, rpe) sets into exercises."""
    exercises: list[PlanExercise] = []
    for name, stored, reps, weight, minutes, km, rpe in sets:
        if not exercises or exercises[-1].name != name:
            exercises.append(PlanExercise(name=name, sets=0, volume_kg=0, entries=[]))
        last = exercises[-1]
        kind = stored if stored in ("warmup", "dropset", "failure") else "normal"
        last.entries.append(
            LiftSet(kind=kind, reps=reps, weight_kg=weight, minutes=minutes, km=km, rpe=rpe)
        )
        if kind != "warmup":
            last.sets += 1
            last.volume_kg += (reps or 0) * (weight or 0)
    return exercises


def _week_reader(connection, days: list[str]) -> Callable[[str], list[list]]:
    """Read SQL with {span}, {planned_set}, {week} and {workouts} filled in for the shown week.

    Queries stop at a row cap, so each one reads only that week. The dates come from date
    objects, so they are safe to put in the SQL.
    """
    span = f"local_date BETWEEN '{days[0]}' AND '{days[-1]}'"
    fill = {
        "span": span,
        "planned_set": _PLANNED_SET,
        "week": f"SELECT plan_item_id FROM coach_v1_plan_items WHERE {span}",  # noqa: S608
        "workouts": f"SELECT workout_id FROM coach_v1_workouts WHERE {span}",  # noqa: S608
    }
    return lambda sql: _rows(connection, sql.format(**fill))


def _session_state(
    day: str, done, now: datetime, checkable: bool
) -> Literal["done", "planned", "missed", "unknown"]:
    """A past session not done is missed 12 hours after its day, when the apps can tell."""
    if done:
        return "done"
    if day >= now.date().isoformat():
        return "planned"
    cutoff = datetime.combine(date.fromisoformat(day) + timedelta(days=1), time(12), now.tzinfo)
    return "missed" if checkable and now >= cutoff else "unknown"


def _week_ends(connection, today: date) -> tuple[str, str]:
    """The Mondays of the first week with a session and the last week with a plan."""
    [[workout, session, plan]] = _rows(
        connection,
        "SELECT (SELECT min(local_date) FROM coach_v1_workouts),"
        " min(local_date) FILTER (WHERE family != 'rest'), max(local_date)"
        " FROM coach_v1_plan_items WHERE status NOT IN ('removed', 'replaced', 'skipped')",
    )
    days = [today.isoformat(), *filter(None, (workout, session, plan))]
    first, last = (_monday(date.fromisoformat(end)).isoformat() for end in (min(days), max(days)))
    return first, last


def _week_from(connection, now: datetime, monday: date) -> WeekData:
    today = now.date()
    days = [(monday + timedelta(days=offset)).isoformat() for offset in range(7)]
    rows = _week_reader(connection, days)
    plan_sums = {
        row[0]: row[1:]
        for row in rows(
            "SELECT plan_item_id, sum(part_kind IN ('set', 'normal', 'dropset', 'failure')),"
            " sum(distance_km), sum(duration_min) FILTER (WHERE NOT ({planned_set}))"
            " FROM coach_v1_plan_parts p JOIN coach_v1_plan_items USING (plan_item_id)"
            " WHERE plan_item_id IN ({week}) GROUP BY plan_item_id"
        )
    }
    set_counts = dict(
        rows(
            "SELECT workout_id, sum(part_kind = 'set' AND coalesce(set_type, '') != 'warmup')"
            " FROM coach_v1_workout_parts WHERE workout_id IN ({workouts}) GROUP BY workout_id"
        )
    )
    exercises = _plan_exercises(rows)
    parts = _plan_parts(rows)
    rest = {
        row[0]
        for row in rows(
            "SELECT local_date FROM coach_v1_plan_items"
            " WHERE {span} AND family = 'rest' AND status NOT IN ('removed', 'replaced', 'skipped')"
        )
    }
    workouts = {
        row[0]: row[1:]
        for row in rows(
            "SELECT workout_id, local_date, family, label, duration_min, distance_km"
            " FROM coach_v1_workouts WHERE {span}"
        )
    }
    manifests = load_manifests()
    stale_after = {name: manifest.get("stale_after_hours") for name, manifest in manifests.items()}
    sources = _rows(
        connection, "SELECT connector, last_contact_at FROM coach_v1_sources WHERE enabled = 1"
    )
    known = bool(sources) and not any(
        is_stale(contact, stale_after.get(name), now.isoformat()) for name, contact in sources
    )
    sends = _sends(rows, sources, manifests)
    unsorted = {day for day, family, *_ in workouts.values() if family is None}
    sessions: dict[str, list[WeekSession]] = {day: [] for day in days}
    totals: dict[tuple[str, str], list[float]] = {}
    planned_sessions = 0

    def add(day: str, name: str, sport: str, minutes, done, planned, **details) -> None:
        amount, unit = done or planned
        sessions[day].append(
            WeekSession(
                name=name,
                sport=sport,
                minutes=minutes,
                amount=amount,
                unit=unit,
                state=_session_state(day, done, now, known and day not in unsorted),
                **details,
            )
        )
        total = totals.setdefault((sport, unit), [0, 0])
        total[0] += amount if done else 0
        total[1] += planned[0] if planned and planned[1] == unit else 0

    def workout_amount(workout_id: str, sport: str) -> tuple[tuple[float, str], float | None]:
        minutes, km = workouts[workout_id][3:]
        return _amount(sport, km, set_counts.get(workout_id) or 0, minutes), minutes

    matched = set()
    for item_id, day, sport, label, status, workout_id, send_json, why in rows(
        "SELECT plan_item_id, local_date, family, label, status, matched_workout_id,"
        " send_into_json, why FROM coach_v1_plan_items WHERE {span} ORDER BY local_date, plan_item_id"
    ):
        if sport == "rest" or status in ("removed", "replaced", "skipped"):
            continue
        planned_sessions += 1
        sets, km, minutes = plan_sums.get(item_id, (0, None, None))
        planned = _amount(sport, km, sets or 0, minutes)
        if workout_id in workouts:
            matched.add(workout_id)
            done, minutes = workout_amount(workout_id, sport)
            add(day, label, sport, minutes, done, planned, workout=workout_id)
            continue
        plan = {"exercises": exercises.get(item_id), "parts": parts.get(item_id), "why": why}
        if status == "done":
            add(day, label, sport, minutes, planned, planned, **plan)
        else:
            plan["item"] = item_id
            plan["sends"] = sends(item_id, sport, json.loads(send_json or "{}"))
            add(day, label, sport, minutes, None, planned, **plan)
    for workout_id, (day, family, label, *_) in workouts.items():
        if workout_id not in matched:
            sport = family or "other"
            done, minutes = workout_amount(workout_id, sport)
            add(day, label or sport, sport, minutes, done, None, workout=workout_id)
    first, last = _week_ends(connection, today)
    return WeekData(
        today=today.isoformat(),
        first=first,
        last=last,
        days=[
            WeekDay(date=day, sessions=sessions[day], rest=day in rest and not sessions[day])
            for day in days
        ],
        totals=[
            WeekTotal(sport=sport, unit=unit, done=round(done, 2), planned=round(planned, 2))
            for (sport, unit), (done, planned) in sorted(totals.items())
        ],
        planned_sessions=planned_sessions,
        next_week=monday > today,
    )


def _sleep_data(connection, target_h: float | None, today: date) -> SleepData:
    days = [(today - timedelta(days=offset)).isoformat() for offset in range(6, -1, -1)]
    asleep = {}
    history = {}
    stages = {day: {} for day in days}
    for day, metric, hours, source in _rows(
        connection,
        "SELECT local_date, metric, value, source FROM coach_v1_day_facts"
        " WHERE metric IN ('sleep_asleep', 'sleep_awake', 'sleep_rem', 'sleep_core', 'sleep_deep')"
        " ORDER BY local_date DESC",
    ):
        if metric == "sleep_asleep":
            history[date.fromisoformat(day)] = (hours, source)
        if day not in stages:
            continue
        if metric == "sleep_asleep":
            asleep[day] = hours
        else:
            stages[day][metric.removeprefix("sleep_")] = hours
    band = (
        normal_band(history[today][1], history, today, LEAST_SPREAD["sleep_asleep"])
        if today in history
        else ""
    )
    return SleepData(
        nights=[SleepNight(date=day, hours=asleep.get(day), stages=stages[day]) for day in days],
        target_h=target_h,
        need=tonight({day: hours for day, (hours, _) in history.items()}, target_h, today),
        state=None
        if isinstance(band, str)
        else band_state(history[today][0], band[0] - band[1], band[0] + band[1]),
    )


def _sets_by_muscle_data(connection, today: date) -> SetsByMuscleData:
    monday = (today - timedelta(days=today.weekday())).isoformat()
    rows = connection.execute(
        "SELECT muscle, sets FROM coach_v1_sets_by_muscle WHERE week_start = ?"
        " ORDER BY sets DESC, muscle",
        (monday,),
    )
    return SetsByMuscleData(muscles=[MuscleSets(name=muscle, sets=sets) for muscle, sets in rows])


def _first_run(connection) -> FirstRun:
    manifests = load_manifests()
    labels = {name: manifest["label"] for name, manifest in manifests.items()}
    latest = _rows(
        connection,
        "SELECT local_date, family, duration_min, source FROM coach_v1_workouts"
        " ORDER BY start_utc DESC LIMIT 1",
    )
    sources = _rows(
        connection,
        "SELECT connector FROM coach_v1_sources WHERE enabled = 1 AND covered_until IS NULL"
        " ORDER BY connector",
    )
    workout = None
    if latest:
        day, family, minutes, source = latest[0]
        workout = FirstRunWorkout(
            date=day,
            type=family or "other",
            minutes=minutes,
            source=source and labels.get(source, source),
        )
    return FirstRun(
        workout=workout,
        waiting=[
            WaitingSource(
                app=labels.get(name, name),
                phone=manifests.get(name, {}).get("routes", {}).get("push", False),
            )
            for (name,) in sources
        ],
        message=providers.FIRST_MESSAGE,
    )


def _trend_days(today: date, start: date | None = None) -> list[date]:
    """The last 30 days, or every day from `start`, ending today."""
    length = (today - start).days + 1 if start else TREND_DAYS
    return [today - timedelta(days=offset) for offset in range(length - 1, -1, -1)]


def _metric_part(connection, metric: str, today: date) -> tuple[TrendPart, str] | None:
    days = _trend_days(today)
    # The first day's normal band needs the days before it.
    since = days[0] - timedelta(days=60)
    rows = connection.execute(
        "SELECT local_date, value, unit, source FROM coach_v1_day_facts"
        " WHERE metric = ? AND local_date BETWEEN ? AND ?",
        (metric, since.isoformat(), today.isoformat()),
    ).fetchall()
    history = {date.fromisoformat(day): (value, source) for day, value, _, source in rows}
    units = {date.fromisoformat(day): unit for day, _, unit, _ in rows}
    points = []
    for day in days:
        if day not in history:
            points.append(TrendPoint(date=day.isoformat(), value=None, low=None, high=None))
            continue
        value, source = history[day]
        band = normal_band(source, history, day, LEAST_SPREAD.get(metric, 0))
        low, high = (
            (None, None) if isinstance(band, str) else (band[0] - band[1], band[0] + band[1])
        )
        points.append(
            TrendPoint(
                date=day.isoformat(),
                value=round(value, 1),
                low=None if low is None else round(low, 1),
                high=None if high is None else round(high, 1),
            )
        )
    latest = next((point for point in reversed(points) if point.value is not None), None)
    if latest is None:
        return None
    state = None if latest.low is None else band_state(latest.value, latest.low, latest.high)
    part = TrendPart(
        key=metric,
        name=TREND_TITLES[metric],
        value=latest.value,
        state=state,
        percent=None,
        points=points,
    )
    return part, units[date.fromisoformat(latest.date)]


def _load_ratio(daily: dict[date, float], workouts: list, day: date) -> float | None:
    """Return the last 7 days of load over the usual week, or None when the part does not show."""
    if min(daily) > day - timedelta(days=28):
        return None
    usual = sum(daily.get(day - timedelta(days=back), 0) for back in range(7, 35)) / 4
    recent = sum(daily.get(day - timedelta(days=back), 0) for back in range(7))
    window = [
        covered
        for found, covered in workouts
        if day - timedelta(days=LOAD_COVERAGE_DAYS - 1) <= found <= day
    ]
    if 4 * sum(window) < 3 * len(window):
        return None
    return recent / usual if usual > 0 else None


def _load_parts(connection, today: date, start: date | None = None) -> list[TrendPart]:
    """Each load part's ratio for every shown day. A period keeps parts with any ratio in it."""
    days = _trend_days(today, start)
    # The ratio looks back 35 days. Bounded reads, so long histories are never cut at a row cap.
    since = (days[0] - timedelta(days=LOAD_COVERAGE_DAYS)).isoformat()
    scores = connection.execute(
        "SELECT local_date, score, value FROM coach_v1_scores"
        " WHERE score IN ('load_cardio', 'load_strength', 'load_effort')"
        " AND local_date BETWEEN ? AND ?",
        (since, today.isoformat()),
    ).fetchall()
    workouts = [
        (date.fromisoformat(day), bool(minutes and avg_hr))
        for day, minutes, avg_hr in connection.execute(
            "SELECT local_date, duration_min, avg_hr FROM coach_v1_workouts"
            " WHERE local_date BETWEEN ? AND ?",
            (since, today.isoformat()),
        )
    ]
    parts = []
    for key, (name, score) in LOAD_PARTS.items():
        daily = {date.fromisoformat(day): value for day, found, value in scores if found == score}
        if not daily:
            continue
        points = []
        for day in days:
            found = _load_ratio(daily, workouts if key == "cardio" else [], day)
            points.append(
                TrendPoint(
                    date=day.isoformat(),
                    value=None if found is None else round(found, 3),
                    low=None if found is None else LOAD_BAND[0],
                    high=None if found is None else LOAD_BAND[1],
                )
            )
        shown = [p.value for p in points if p.value is not None]
        last = points[-1].value if not start else (shown[-1] if shown else None)
        if last is not None:
            parts.append(
                TrendPart(
                    key=key,
                    name=name,
                    value=None,
                    state=band_state(last, *LOAD_BAND),
                    percent=round((last - 1) * 100),
                    points=points,
                )
            )
    return parts


def _trend_data(connection, card: dict, today: date, start: date | None = None) -> TrendData | None:
    metric = card["metric"]
    unit = None
    if metric == "training_load":
        parts = _load_parts(connection, today, start)
    else:
        found = _metric_part(connection, metric, today)
        parts, unit = ([found[0]], found[1]) if found else ([], None)
    if not parts:
        return None
    keys = [part.key for part in parts]
    return TrendData(
        title=TREND_TITLES[metric],
        unit=unit,
        join_days=JOIN_DAYS.get(metric, 1),
        selected=card.get("first") if card.get("first") in keys else keys[0],
        parts=parts,
    )


def _lift_data(
    connection, selected: str | None, today: date, start: date | None = None
) -> LiftData | None:
    """The last 12 weeks, or the weeks from `start`. Exercises rank by sets over at least 90 days."""
    monday = today - timedelta(days=today.weekday())
    first_week = start - timedelta(days=start.weekday()) if start else monday - timedelta(weeks=11)
    first_day = start or first_week
    count = (monday - first_week).days // 7 + 1
    weeks = [(first_week + timedelta(weeks=i)).isoformat() for i in range(count)]
    rows = connection.execute(
        """
        WITH sessions AS (
            SELECT exercise_template_id, parts.label, local_date, start_utc, workout_id,
                   count(*) AS sets, max(weight_kg) AS heaviest, sum(weight_kg * reps) AS volume
            FROM coach_v1_workouts JOIN coach_v1_workout_parts parts USING (workout_id)
            WHERE local_date BETWEEN ? AND ? AND part_kind = 'set'
              AND coalesce(set_type, '') != 'warmup' AND exercise_template_id != ''
            GROUP BY workout_id, exercise_template_id
        )
        SELECT exercise_template_id, label, local_date, sets, heaviest, volume FROM sessions
        WHERE exercise_template_id IN (SELECT exercise_template_id FROM sessions WHERE heaviest > 0)
        ORDER BY local_date, start_utc, workout_id
        """,
        (min(first_day, today - timedelta(days=89)).isoformat(), today.isoformat()),
    )
    exercises: dict[str, LiftExercise] = {}
    counts: dict[str, int] = {}
    for exercise_id, label, day, sets, heaviest, volume in rows:
        if exercise_id not in exercises:
            exercises[exercise_id] = LiftExercise(
                id=exercise_id,
                name=label or exercise_id,
                sessions=[],
                weekly_kg=[None] * len(weeks),
            )
            counts[exercise_id] = 0
        exercise = exercises[exercise_id]
        exercise.name = label or exercise.name
        counts[exercise_id] += sets
        local_day = date.fromisoformat(day)
        if local_day < first_day:
            continue
        if heaviest is not None:
            exercise.sessions.append(LiftSession(date=day, kg=heaviest))
        if volume is not None:
            week = (local_day - first_week).days // 7
            exercise.weekly_kg[week] = (exercise.weekly_kg[week] or 0) + volume
    if start:
        # A period lists only what was lifted in it, still ranked by sets over 90 days.
        exercises = {k: e for k, e in exercises.items() if e.sessions}
    if not exercises:
        return None
    ranked = sorted(exercises.values(), key=lambda e: (-counts[e.id], e.name.casefold(), e.id))
    return LiftData(
        selected=selected if selected in exercises else ranked[0].id, weeks=weeks, exercises=ranked
    )


def _card_data(
    connection, card: dict, now: datetime
) -> (
    WeekData
    | SleepData
    | TrendData
    | SetsByMuscleData
    | LiftData
    | food.Totals
    | labs.Summary
    | Vitals
    | Recovery
    | None
):
    today = now.date()
    readers = {
        "labs": lambda: labs.summary(connection),
        "food": lambda: food.totals(connection, today, today)[0],
        "week": lambda: _week_data(connection, now),
        "vitals": lambda: read_vitals(connection, today),
        "recovery": lambda: read_recovery(connection, now),
        "sets_by_muscle": lambda: _sets_by_muscle_data(connection, today),
        "lift": lambda: _lift_data(connection, card.get("exercise"), today),
        "sleep": lambda: _sleep_data(connection, card.get("target_h"), today),
        "trend": lambda: _trend_data(connection, card, today),
    }
    return readers[card["type"]]()


def _cards(connection, cards: list[dict], now: datetime) -> list[dict]:
    drawn = [{**card, "data": _card_data(connection, card, now)} for card in cards]
    return [card for card in drawn if card["data"] is not None]


def read_overview(db_path: Path, now: datetime) -> Overview:
    """Return the saved layout, or the default one built from recent data.

    now is the local time, so today and the end of each day follow the person's clock.
    A plate colour picked in Settings replaces the goal's colour.
    """
    overview = _read_layout(db_path, now)
    if overview.plate:
        with closing(connect(db_path, "read_only")) as conn:
            overview.plate.colour = picked_plate_colour(conn) or overview.plate.colour
    return overview


def _read_layout(db_path: Path, now: datetime) -> Overview:
    today = now.date()
    since = (today - timedelta(days=WINDOW_DAYS - 1)).isoformat()
    with closing(open_reader(db_path)) as connection:
        saved = _rows(connection, "SELECT layout_json FROM coach_v1_overview")
        has_goal = bool(_rows(connection, "SELECT 1 FROM coach_v1_goals LIMIT 1"))
        first_run = None if has_goal else _first_run(connection)
        if saved:
            layout = json.loads(saved[0][0])
            saved_types = {card["type"] for card in layout["cards"]}
            after_week = bool(layout["cards"]) and layout["cards"][0]["type"] == "week"
            layout["cards"][after_week:after_week] = [
                {"type": name} for name in ("vitals", "recovery") if name not in saved_types
            ]
            if "labs" not in saved_types:
                layout["cards"].append({"type": "labs"})
            plate = {**layout["plate"], "data": _plate_data(connection, layout["plate"], today)}
            return Overview.model_validate(
                {
                    "plate": plate,
                    "first_run": first_run,
                    "cards": _cards(connection, layout["cards"], now),
                }
            )
        goals = _rows(
            connection, "SELECT goal_id, local_date FROM coach_v1_goals ORDER BY local_date"
        )
        latest = _rows(
            connection,
            "SELECT metric, MAX(local_date) FROM coach_v1_day_facts GROUP BY metric"
            " UNION ALL SELECT score, MAX(local_date) FROM coach_v1_scores"
            " WHERE value IS NOT NULL GROUP BY score",
        )
        have = {name for name, day in latest if day >= since}
        if (
            _rows(connection, "SELECT MAX(week_start) FROM coach_v1_sets_by_muscle")[0][0] or ""
        ) >= since:
            have.add("sets_by_muscle")
        if (
            _rows(connection, "SELECT MAX(local_date) FROM coach_v1_food_days")[0][0] or ""
        ) >= since:
            have.add("food")
        goal = next((goal_id for goal_id, day in goals if day >= today.isoformat()), None)
        plate = None
        if goal:
            plate = {
                "goal_id": goal,
                "colour": "orange",
                "rows": [r for r in PLATE_ROWS if r in have],
            }
            plate["data"] = _plate_data(connection, plate, today)
        cards = _cards(connection, [card for card in DEFAULT_CARDS if _has_data(card, have)], now)
    return Overview.model_validate({"plate": plate, "first_run": first_run, "cards": cards})


def read_greeting(db_path: Path, now: datetime, weather: Weather) -> Greeting:
    """Greet by the local hour. Open-Meteo is asked only when weather is on and a town is saved."""
    profile = read_profile(db_path)
    part = "morning" if 5 <= now.hour < 12 else "afternoon" if 12 <= now.hour < 17 else "evening"
    sun = temperature = uv = None
    if profile.latitude is not None and profile.longitude is not None:
        sun = sun_times(profile.latitude, profile.longitude, now.date(), now.tzinfo)
        if profile.weather:
            value, uv = weather.current(profile.latitude, profile.longitude, now)
            temperature = None if value is None else round(value)
    return Greeting(
        words=f"Good {part}, {profile.first_name}" if profile.first_name else f"Good {part}",
        place=profile.place,
        sunrise=to_utc_text(sun[0]) if sun else None,
        sunset=to_utc_text(sun[1]) if sun else None,
        temperature=temperature,
        uv_index=None if uv is None else round(uv),
    )
