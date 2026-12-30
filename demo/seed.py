"""Fill an empty TFS folder with an invented athlete, as of the last Saturday.

Times are local time stored as UTC, so the demo's clock reads the same in every time zone.
"""

import json
import math
import random
from collections import defaultdict
from contextlib import closing
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from pathlib import Path
from statistics import mean
from unittest import mock

from tests.helpers import insert_file, insert_measurement, insert_workout

from demo.food import finish_reading, log_meals
from tfs import scores
from tfs.connectors.core import send
from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect, transaction
from tfs.proposals import apply, matching
from tfs.scheduling import jobs
from tfs.web import labs, uploads
from tfs.web.profile import Profile, save_profile

# The story needs a Saturday: Thursday's tempo run was missed and Sunday's lift is still to come.
_BUILD_DAY = datetime.now(UTC).date()
TODAY = _BUILD_DAY - timedelta(days=(_BUILD_DAY.weekday() - 5) % 7)
NOW = datetime.combine(TODAY, time(8, 30), UTC)
MONDAY = TODAY - timedelta(days=5)
PLAN_START = MONDAY - timedelta(weeks=2)
# Over a year of history for the 1Y charts, and all of 2026 for its recap.
FIRST_WEEK = min(PLAN_START - timedelta(weeks=55), date(2025, 12, 29))
HISTORY_WEEKS = (PLAN_START - FIRST_WEEK).days // 7
DAYS = (TODAY - FIRST_WEEK).days
RACE_DAY = TODAY - timedelta(weeks=12)

WATCH = {"stream": "metrics", "origin_app": "Health Auto Export", "origin_device": "Apple Watch"}
WATCH_SOURCE = "health_auto_export/metrics/Health Auto Export/Apple Watch"
# Seconds per km and the heart rate a run settles at.
PACE = {"Easy run": 345, "Long run": 355, "Tempo run": 300, "Harbour 10K": 288}
PEAK_HR = {"Easy run": 146, "Long run": 149, "Tempo run": 166, "Harbour 10K": 174}
LOOP = (38.75, -9.2)

NOTES = {
    "upper": "Leave two reps in the tank on every set.",
    "easy": "Slow enough to talk. It adds distance without tiring you for the tempo run.",
    "tempo": "The middle should feel hard but steady. This is close to your race pace.",
    "lower": "Heavy squats first, while your legs are fresh.",
    "long": "Keep it easy enough to talk. The distance is what builds you up for the half marathon.",
}

# Each lift: id, name, muscle, starting kg.
LOWER = [("squat", "Squat", "quads", 60), ("deadlift", "Deadlift", "hamstrings", 80)]
UPPER = [("bench", "Bench press", "chest", 40), ("press", "Overhead press", "shoulders", 25)]

# Marker, panel, unit, low, high, first value, latest value. Ferritin starts low and recovers.
MARKERS = [
    ("Haemoglobin", "Full blood count", "g/L", 130, 175, 148, 152),
    ("Ferritin", "Iron studies", "µg/L", 30, 400, 24, 61),
    ("Vitamin D", "Vitamins", "nmol/L", 50, 150, 58, 74),
    ("HbA1c", "Diabetes", "mmol/mol", 20, 40, 34, 33),
    ("Total cholesterol", "Lipids", "mmol/L", None, 5.0, 4.8, 4.5),
    ("LDL cholesterol", "Lipids", "mmol/L", None, 3.0, 2.9, 2.6),
    ("HDL cholesterol", "Lipids", "mmol/L", 1.0, None, 1.4, 1.6),
    ("Triglycerides", "Lipids", "mmol/L", None, 1.7, 1.1, 0.9),
    ("TSH", "Thyroid", "mIU/L", 0.4, 4.0, 1.9, 1.7),
    ("Creatinine", "Kidney", "µmol/L", 60, 110, 91, 88),
]


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), UTC)


def _load(kg: float, week: int) -> float:
    """A lift's working weight: 1.25 percent of the start weight more each week, in 2.5 kg steps."""
    return round(kg * (1 + week / 80) / 2.5) * 2.5


def _run_part(kind: str, km: float, pace: int, bpm: int | None = None) -> dict:
    part = {"part_kind": kind, "distance_m": km * 1000, "duration_s": km * pace}
    return part | ({"avg_hr": bpm} if bpm else {})


def _sets(name: str, count: int, reps: int, kg: float | None) -> list[dict]:
    part = {"part_kind": "set", "label": name, "reps": reps}
    return [part | ({"weight_kg": kg} if kg else {})] * count


def _week_plan(week: int) -> list[dict]:
    """Five sessions: two lifts, an easy run, a tempo run and a long run."""
    lifted = HISTORY_WEEKS + week
    lower = [
        {"part_kind": "warmup", "label": "Squat", "reps": 10, "weight_kg": 20},
        {"part_kind": "warmup", "label": "Squat", "reps": 5, "weight_kg": 60},
        *_sets("Squat", 4, 6, _load(60, lifted)),
        *_sets("Romanian deadlift", 3, 8, _load(55, lifted)),
        *_sets("Walking lunge", 3, 10, None),
        *_sets("Calf raise", 3, 12, None),
        *[{"part_kind": "set", "label": "Plank", "duration_s": 45}] * 2,
    ]
    warmup, cooldown = _run_part("warmup", 2, 360, 130), _run_part("cooldown", 2, 360, 135)
    days = [
        (0, "upper", "strength", "Upper body", _sets("Bench press", 4, 6, _load(40, lifted))),
        (1, "easy", "run", "Easy run", [_run_part("run", 8, 330)]),
        (3, "tempo", "run", "Tempo run", [warmup, _run_part("run", 4, 300, 162), cooldown]),
        (5, "long", "run", "Long run", [warmup, _run_part("run", 10 + week, 320, 148), cooldown]),
        (6, "lower", "strength", "Lower body", lower),
    ]
    return [
        {
            "action": "add_session",
            "item": f"{key}-{week}",
            "date": str(PLAN_START + timedelta(weeks=week, days=offset)),
            "family": family,
            "label": label,
            "goal_ids": ["harbour"],
            "parts": parts,
            "why": NOTES[key],
        }
        for offset, key, family, label, parts in days
    ]


def _save_plan(db: Path) -> None:
    layout = {
        "plate": {
            "goal_id": "harbour",
            "colour": "blue",
            "rows": ["sleep_asleep", "resting_hr", "hrv_sdnn"],
        },
        "cards": [
            {"type": "week"},
            {"type": "trend", "metric": "training_load"},
            {"type": "food"},
            {"type": "sleep"},
            {"type": "trend", "metric": "resting_hr"},
            {"type": "lift"},
            {"type": "sets_by_muscle"},
        ],
    }
    plan = {
        "plan_version": 0,
        "why": "Three weeks of building distance for the half marathon",
        "sources": [],
        "actions": [
            {
                "action": "set_goal",
                "item": "harbour",
                "type": "Harbour Half Marathon",
                "date": str(TODAY + timedelta(days=71)),
                "target": {
                    "description": "Run 21.1 km in 1 hour 45 minutes",
                    "value": 105,
                    "unit": "minutes",
                },
            },
            {
                "action": "set_forecast",
                "item": "harbour",
                "low": 104,
                "high": 110,
                "unit": "minutes",
                "method": "Recent runs",
            },
            {"action": "set_overview", "item": "overview", "layout": layout},
            *(session for week in range(3) for session in _week_plan(week)),
        ],
    }
    planned_on = NOW - timedelta(days=(TODAY - PLAN_START).days + 1)
    plan["delivery_targets"] = apply.preview(db, plan, now=planned_on)["delivery_targets"]
    apply.save(db, plan, request_id="plan", approved_by="chat", now=planned_on)
    finish_sends(db)


def _sent(job: dict, *_) -> dict:
    return {"status": "sent", "remote_id": f"sent-{job['item_id']}", "remote_version": _stamp(NOW)}


def finish_sends(db: Path) -> None:
    """Answer every send as its app would, without calling the app."""
    with mock.patch.object(send, "deliver", _sent):
        while jobs.run_one(db, _stamp(NOW)):
            pass
    with closing(connect(db)) as conn, transaction(conn):
        matching.rebuild(conn, tz=UTC)


def _run_streams(rng: random.Random, km: float, seconds: int, peak: int) -> dict[str, list]:
    """Readings every 5 seconds, as a watch records a run: a loop with two hills."""
    streams = defaultdict(list)
    radius = km * 1000 / (2 * math.pi)
    for second in range(0, seconds + 1, 5):
        share = second / seconds
        slope = math.cos(4 * math.pi * share)
        speed = km * 1000 / seconds * (1 - 0.06 * slope) * rng.uniform(0.97, 1.03)
        cadence = 168 + 12 * (speed - 2.8) + rng.uniform(-2, 2)
        angle = 2 * math.pi * share
        reach = radius * (1 + 0.12 * math.sin(3 * angle)) / 111_320
        climb = peak - 40 * math.exp(-second / 150) + 6 * share + 4 * slope
        reading = {
            "time": second,
            "heart_rate": round(climb + rng.uniform(-2, 2)),
            "speed": round(speed, 2),
            "altitude": round(20 + 15 * math.sin(4 * math.pi * share), 1),
            "cadence": round(cadence),
            "power": round(235 + 45 * slope + 30 * (speed - 2.8) + rng.uniform(-8, 8)),
            "vertical_oscillation": round(84 + rng.uniform(-3, 3), 1),
            "ground_contact": round(252 - 15 * (speed - 2.8) + rng.uniform(-6, 6)),
            "stride_length": round(speed * 60 / cadence, 2),
            "lat": round(LOOP[0] + reach * math.cos(angle), 6),
            "lon": round(LOOP[1] + reach * math.sin(angle) / math.cos(math.radians(LOOP[0])), 6),
        }
        for name, value in reading.items():
            streams[name].append(value)
    return streams


def _run(rng: random.Random, label: str, km: float) -> tuple[dict, list, dict[str, list]]:
    """A run's totals, the watch's heart rate each minute, and its readings."""
    seconds = round(km * PACE[label] * rng.uniform(0.97, 1.03))
    streams = _run_streams(rng, km, seconds, PEAK_HR[label] + rng.randint(-4, 4))
    heart = streams["heart_rate"]
    values = {
        "duration_s": seconds,
        "distance_m": round(km * 1000),
        "avg_hr": round(mean(heart)),
        "max_hr": max(heart),
        "active_energy_kcal": round(km * 68),
        "ascent_m": round(sum(max(0, b - a) for a, b in pairwise(streams["altitude"]))),
    }
    return values, list(zip(streams["time"], heart, strict=True))[::12], streams


def _lift(rng: random.Random, lifts: list[tuple], week: int) -> tuple[dict, list, list[tuple]]:
    """A lift's totals, the watch's heart rate each half minute, and its sets."""
    sets = []
    for exercise, name, _, kg in lifts:
        top = _load(kg, week)
        last = (
            ("failure", top, 5, 10)
            if exercise in ("deadlift", "press")
            else ("dropset", round(top * 0.7 / 2.5) * 2.5, 9, 9)
        )
        warmups = [("warmup", 20, 10, None), ("warmup", round(top * 0.6 / 2.5) * 2.5, 5, None)]
        working = [("normal", top, 6, rpe) for rpe in (7, 7.5, 8)]
        sets += [
            (
                name,
                weight,
                reps,
                json.dumps({"exercise_template_id": exercise, "set_type": kind, "rpe": rpe}),
            )
            for kind, weight, reps, rpe in [*warmups, *working, last]
        ]
    seconds = 3000 + rng.randint(-300, 300)
    rest = 105 + rng.randint(-5, 5)
    pulse = [
        (s, round(rest + 25 * max(0, math.sin(2 * math.pi * s / 150)) + rng.uniform(-4, 4)))
        for s in range(0, seconds, 30)
    ]
    values = {
        "duration_s": seconds,
        "avg_hr": round(mean(bpm for _, bpm in pulse)),
        "active_energy_kcal": round(seconds / 60 * 5.5),
    }
    return values, pulse, sets


def _session(
    conn, rng: random.Random, key: str, day: date, label: str, km: float, week: int
) -> None:
    """One done workout as its app sends it, and the watch's heart rate through it."""
    if km:
        family, connector, start = "run", "garmin", _at(day, 6, 30)
        values, pulse, streams = _run(rng, label, km)
        sets = []
    else:
        family, connector, start = "strength", "hevy", _at(day, 17, 30)
        values, pulse, sets = _lift(rng, LOWER if label.endswith("Lower body") else UPPER, week)
        streams = {}
    end = start + timedelta(seconds=values["duration_s"])
    insert_workout(
        conn,
        key,
        connector,
        start=_stamp(start),
        end=_stamp(end),
        family=family,
        label=label,
        values=values,
    )
    chosen = {
        name: {"value": value, "record_id": key}
        for name, value in {"family": family, "label": label, **values}.items()
    }
    conn.execute(
        "INSERT INTO session_groups VALUES (?, ?, ?, ?, ?)",
        (key, str(day), family, _stamp(start), json.dumps(chosen)),
    )
    conn.execute("INSERT INTO session_group_members VALUES (?, ?)", (key, key))
    conn.executemany(
        "INSERT INTO session_streams VALUES (?, ?, ?)",
        [(key, metric, json.dumps(data)) for metric, data in streams.items()],
    )
    conn.executemany(
        "INSERT INTO session_parts (record_id, seq, part_kind, label, weight_kg, reps, extras_json)"
        " VALUES (?, ?, 'set', ?, ?, ?, ?)",
        [(key, seq, *each) for seq, each in enumerate(sets)],
    )
    for second, bpm in pulse:
        insert_measurement(
            conn,
            f"hr-{key}-{second}",
            "health_auto_export",
            "heart_rate",
            _stamp(start + timedelta(seconds=second)),
            {"value": bpm, "unit": "bpm"},
            **WATCH,
        )


def _planned_workouts(conn, rng: random.Random) -> None:
    """Every planned session up to yesterday was done, except this week's tempo run."""
    rows = conn.execute(
        "SELECT p.id, p.local_date, p.label, SUM(s.distance_m) FROM plan_items p"
        " LEFT JOIN session_parts s ON s.plan_item_id = p.id AND p.family = 'run'"
        " WHERE p.local_date < ? AND p.id != 'tempo-2' GROUP BY p.id ORDER BY p.rowid",
        (str(TODAY),),
    ).fetchall()
    for item, day, label, planned in rows:
        km = (planned + rng.randint(-600, 600)) / 1000 if planned else 0
        week = HISTORY_WEEKS + int(item.rsplit("-", 1)[1])
        _session(conn, rng, f"w-{item}", date.fromisoformat(day), label, km, week)


def _history(conn, rng: random.Random) -> None:
    """The weeks before the plan. Every fourth is lighter, one session in fifteen is missed, and
    one Saturday is a 10K race."""
    for week in range(HISTORY_WEEKS):
        light = 0.7 if week % 4 == 3 else 1
        for offset, label, km in [
            (0, "Upper body", 0),
            (1, "Easy run", 6 + week / 18),
            (3, "Tempo run", 6 + week / 25),
            (5, "Long run", 10 + 6 * (week % 18) / 17),
            (6, "Lower body", 0),
        ]:
            day = FIRST_WEEK + timedelta(weeks=week, days=offset)
            key = f"h-{week}-{offset}"
            if day == RACE_DAY:
                _session(conn, rng, key, day, "Harbour 10K", 10, week)
            elif rng.random() >= 0.07:
                _session(
                    conn, rng, key, day, label, round(km * light * rng.uniform(0.85, 1.15), 1), week
                )


def _night(conn, rng: random.Random, morning: date) -> dict[str, float]:
    """One night of watch sleep stretches, and its hours per stage. Each 90 minute cycle runs core,
    deep, core, REM: deep shrinks and REM grows toward morning."""
    moment = _at(morning - timedelta(days=1), 22, 30) + timedelta(minutes=rng.randint(-20, 50))
    wake = _at(morning, 6, 15) + timedelta(minutes=rng.randint(-15, 40))
    stretches = [("awake", rng.randint(4, 14))]
    for cycle in range(8):
        stretches += [
            ("core", rng.randint(15, 25)),
            ("deep", max(4, 34 - cycle * 11 + rng.randint(-6, 6))),
            ("core", rng.randint(15, 30)),
            ("rem", 10 + cycle * 6 + rng.randint(-4, 4)),
        ]
        if rng.random() < 0.35:
            stretches.append(("awake", rng.randint(2, 7)))
    hours = defaultdict(float)
    for seq, (stage, minutes) in enumerate(stretches):
        end = min(moment + timedelta(minutes=minutes), wake)
        if end <= moment:
            break
        length = (end - moment).total_seconds() / 3600
        for metric in ("sleep_awake",) if stage == "awake" else ("sleep_asleep", f"sleep_{stage}"):
            hours[metric] += length
            insert_measurement(
                conn,
                f"sleep-{morning}-{seq}-{metric}",
                "health_auto_export",
                metric,
                _stamp(moment),
                {"value": round(length, 7), "unit": "h", "sleep_stage": True},
                end_utc=_stamp(end),
                local_date=str(morning),
                **WATCH,
            )
        moment = end
    for hour in (1, 3, 5):
        insert_measurement(
            conn,
            f"breath-{morning}-{hour}",
            "health_auto_export",
            "respiratory_rate",
            _stamp(_at(morning, hour)),
            {"value": round(14.2 + rng.uniform(-0.6, 0.6), 1), "unit": "breaths/min"},
            local_date=str(morning),
            **WATCH,
        )
    return hours


def _save_facts(conn, day: date, facts: dict[str, tuple[float, str]], source: str) -> None:
    conn.executemany(
        "INSERT INTO day_facts VALUES (?, ?, ?, ?, ?, 'full', 'demo')",
        [(str(day), metric, value, unit, source) for metric, (value, unit) in facts.items()],
    )


def _days(conn, rng: random.Random) -> None:
    """Every day's sleep, heart, weight, food, activity and vitals, each drifting a little better."""
    trained = {
        day: (minutes, metres or 0)
        for day, minutes, metres in conn.execute(
            "SELECT local_date, sum(json_extract(chosen_json, '$.duration_s.value')) / 60,"
            " sum(json_extract(chosen_json, '$.distance_m.value')) FROM session_groups GROUP BY 1"
        )
    }
    resting, hrv, vo2, fat = 53.0, 56.0, 49.0, 15.6
    for back in range(DAYS, -1, -1):
        day, ago = TODAY - timedelta(days=back), back / DAYS
        minutes, metres = trained.get(str(day), (0, 0))
        resting += 0.3 * (49 + 4 * ago - resting) + rng.uniform(-0.8, 0.8)
        hrv += 0.3 * (63 - 7 * ago - hrv) + rng.uniform(-3, 3)
        vo2 += 0.05 * (52 - 3 * ago - vo2) + rng.uniform(-0.15, 0.15)
        fat += 0.05 * (14.2 + 1.4 * ago - fat) + rng.uniform(-0.15, 0.15)
        weight = 72.2 + 1.4 * ago
        steps = round(7800 + rng.uniform(-2200, 2200) + metres * 1.3)
        summer = math.cos(2 * math.pi * (day.timetuple().tm_yday - 172) / 365)
        light = 50 + 25 * summer + rng.uniform(-20, 20) + minutes / 2
        facts = {
            "resting_hr": (round(resting), "bpm"),
            "hrv_sdnn": (round(hrv), "ms"),
            "weight": (round(weight + rng.uniform(-0.4, 0.4), 1), "kg"),
            "dietary_energy": (round(2350 + rng.uniform(-250, 250)), "kcal"),
            "protein": (round(130 + rng.uniform(-20, 20)), "g"),
            "carbohydrates": (round(280 + rng.uniform(-40, 40)), "g"),
            "fat": (round(78 + rng.uniform(-12, 12)), "g"),
            "steps": (steps, "count"),
            "active_energy": (round(420 + rng.uniform(-90, 90) + minutes * 9), "kcal"),
            "resting_energy": (round(1690 + rng.uniform(-35, 35)), "kcal"),
            "walking_running_distance": (round(steps * 0.63 + metres * 0.15), "m"),
            "flights_climbed": (rng.randint(4, 16), "count"),
            "exercise_time": (round((20 + rng.uniform(-8, 12) + minutes) * 60), "s"),
            "stand_time": (round((170 + rng.uniform(-40, 40)) * 60), "s"),
            "stand_hours": (rng.randint(9, 14), "count"),
            "time_in_daylight": (round(light * 60), "s"),
            "walking_speed": (round(1.38 + rng.uniform(-0.06, 0.06), 2), "m/s"),
            "walking_step_length": (round(73 + rng.uniform(-1.5, 1.5), 1), "cm"),
            "blood_glucose": (round(5.4 + rng.uniform(-0.3, 0.3), 1), "mmol/L"),
            "vo2_max": (round(vo2, 1), "mL/kg/min"),
            "respiratory_rate": (round(14.2 + rng.uniform(-0.6, 0.6), 1), "breaths/min"),
            "blood_oxygen": (round(96.5 + rng.uniform(-1, 1.2), 1), "%"),
            "wrist_temperature": (round(35.4 + rng.uniform(-0.25, 0.25), 2), "°C"),
            "breathing_disturbances": (round(rng.uniform(0.5, 4), 1), "count/h"),
        }
        if back % 3 == 0:
            facts |= {
                "body_fat": (round(fat, 1), "%"),
                "lean_body_mass": (round(weight * (1 - fat / 100), 1), "kg"),
                "bmi": (round(weight / 1.78**2, 1), "count"),
            }
        if back % 7 == 0:
            facts["waist"] = (round(78.5 + 1.5 * ago + rng.uniform(-0.5, 0.5), 1), "cm")
        if back == DAYS:
            facts["height"] = (178, "cm")
        _save_facts(conn, day, facts, "garmin")
        slept = {name: (round(value, 2), "h") for name, value in _night(conn, rng, day).items()}
        _save_facts(conn, day, slept, WATCH_SOURCE)


def _all_day_pulse(conn, rng: random.Random) -> None:
    """The watch's heart rate every ten minutes, outside workouts."""
    busy = [
        (datetime.fromisoformat(start), datetime.fromisoformat(end))
        for start, end in conn.execute(
            "SELECT start_utc, end_utc FROM source_records WHERE kind = 'session' ORDER BY 1"
        )
    ]
    bpm = 52.0
    moment = datetime.combine(FIRST_WEEK, time(), UTC)
    while moment <= NOW:
        while busy and busy[0][1] < moment:
            busy.pop(0)
        minute = moment.hour * 60 + moment.minute
        asleep = minute < 380 or minute >= 1370
        commute = 14 if 480 <= minute < 530 else 0
        target = rng.uniform(46, 56) if asleep else rng.uniform(62, 86) + commute
        bpm = round(0.5 * bpm + 0.5 * target)
        if not busy or moment < busy[0][0]:
            insert_measurement(
                conn,
                f"hr-{_stamp(moment)}",
                "health_auto_export",
                "heart_rate",
                _stamp(moment),
                {
                    "value": bpm,
                    "min": bpm - rng.randint(1, 4),
                    "max": bpm + rng.randint(1, 6),
                    "unit": "bpm",
                },
                **WATCH,
            )
        moment += timedelta(minutes=10)


def _suggestion(db: Path) -> None:
    """Store the coach's review of the missed tempo run, as the scheduler would."""
    proposal = {
        "plan_version": 1,
        "why": "Thursday's tempo run was missed. Run it on Sunday and keep Saturday's long run"
        " easy, so the two hard days stay apart.",
        "sources": [],
        "actions": [
            {
                "action": "move_session",
                "item": "tempo-2",
                "to": str(TODAY + timedelta(days=1)),
            },
            {
                "action": "change_session",
                "item": "long-2",
                "label": "Easy long run",
                "parts": [_run_part("run", 12, 350)],
            },
            {"action": "change_session", "item": "lower-2", "label": "Light lower body"},
        ],
    }
    preview = apply.preview(db, proposal, now=NOW)
    proposal["delivery_targets"] = preview["delivery_targets"]
    answered = _stamp(_at(TODAY, 7, 2))
    with closing(connect(db)) as conn, conn:
        run = conn.execute(
            "INSERT INTO coach_runs (question, tool, status, item_id, item_version, started_at,"
            " finished_at, answer) VALUES ('Session tempo-2 was missed.', 'claude', 'done',"
            " 'tempo-2', 1, ?, ?, 'Review') RETURNING id",
            (_stamp(_at(TODAY, 7)), answered),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO pending_proposals (coach_run_id, item_id, item_version, proposal_json,"
            " preview_json, created_at) VALUES (?, 'tempo-2', 1, ?, ?, ?)",
            (run, json.dumps(proposal), json.dumps(preview), answered),
        )


def _pdf(title: str) -> bytes:
    """A one page PDF that prints its title."""
    stream = f"BT /F1 18 Tf 72 760 Td ({title}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    body, offsets = b"%PDF-1.4\n", []
    for number, content in enumerate(objects, 1):
        offsets.append(len(body))
        body += b"%d 0 obj\n%s\nendobj\n" % (number, content)
    xref = len(body)
    body += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    body += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return body + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )


def _range_text(low: float | None, high: float | None) -> str:
    if low and high:
        return f"{low} to {high}"
    return f"< {high}" if high else f"> {low}"


def _lab_reports(db: Path) -> None:
    """Two blood tests, saved the way Labs saves a reviewed upload."""
    for which, days_ago in enumerate((270, 17)):
        collected = TODAY - timedelta(days=days_ago)
        saved = _at(collected + timedelta(days=2), 19)
        markers = [
            labs.Marker(
                name=name,
                panel=panel,
                value=values[which],
                value_text=str(values[which]),
                unit=unit,
                range_low=low,
                range_high=high,
                page=1,
                unsure=False,
                range_text=_range_text(low, high),
            )
            for name, panel, unit, low, high, *values in MARKERS
        ]
        report = labs.Report(collected_on=collected, lab_name="Harbour Lab", markers=markers)
        file = _pdf(f"Invented blood test, {collected}")
        upload = uploads.receive(db, "lab", "application/pdf", file, saved)
        finish_reading(db, upload, report.model_dump_json(), saved)
        labs.confirm(db, labs.ReviewedReport(upload=upload, **report.model_dump()), saved)


def _connected(conn) -> None:
    """Three apps that all sent data this morning, a paired phone, and four Hevy routines."""
    conn.executemany(
        "INSERT INTO sources (connector, enabled, last_received_at) VALUES (?, 1, ?)",
        [
            ("health_auto_export", _stamp(_at(TODAY, 7, 20))),
            ("hevy", _stamp(_at(TODAY, 7, 40))),
            ("garmin", _stamp(_at(TODAY, 7, 45))),
        ],
    )
    conn.execute(
        "INSERT INTO phone_pairings (secret_hash, device, paired_at) VALUES (x'01', 'iPhone', ?)",
        (_stamp(NOW - timedelta(days=9)),),
    )
    conn.executemany(
        "INSERT INTO app_targets (connector, remote_id, title, folder, remote_version)"
        " VALUES ('hevy', ?, ?, NULL, ?)",
        [
            (f"r{number}", title, _stamp(NOW - timedelta(days=15)))
            for number, title in enumerate(["Upper A", "Lower A", "Full body", "Push day"])
        ],
    )


def seed(folder: Path) -> Path:
    """Fill folder/tfs.db with the invented athlete and return its path."""
    db = folder / "tfs.db"
    rng = random.Random(7)
    with closing(connect(db)) as conn:
        migrate(conn)
        with transaction(conn):
            _connected(conn)
    _save_plan(db)
    with closing(connect(db)) as conn, transaction(conn):
        insert_file(conn, 1, _stamp(_at(PLAN_START, 7)), "hevy")
        _planned_workouts(conn, rng)
        _history(conn, rng)
        _days(conn, rng)
        _all_day_pulse(conn, rng)
        matching.rebuild(conn, tz=UTC)
        scores.rebuild(conn)
    _suggestion(db)
    _lab_reports(db)
    log_meals(db, NOW)
    lisbon = Profile(
        first_name="Alex",
        place="Lisbon, Portugal",
        latitude=38.72,
        longitude=-9.14,
        weather=True,
        birth_year=1991,
        reference_sex="male",
    )
    save_profile(db, lisbon)
    return db
