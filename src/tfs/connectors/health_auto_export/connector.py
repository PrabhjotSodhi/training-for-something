"""Reads a Health Auto Export REST push into measurement and session records."""

import json
import math
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path

from tfs.connectors.core.contract import METRICS, RecordError, convert, parse_local_time, utc_fields

_STREAM = "metrics"
_ORIGIN_APP = "Health Auto Export"
_NOT_A_PAYLOAD = "Not a Health Auto Export payload."
_METRIC_BY_NAME = {
    "step_count": "steps",
    "active_energy": "active_energy",
    "basal_energy_burned": "resting_energy",
    "walking_running_distance": "walking_running_distance",
    "flights_climbed": "flights_climbed",
    "apple_exercise_time": "exercise_time",
    "apple_stand_time": "stand_time",
    "apple_stand_hour": "stand_hours",
    "time_in_daylight": "time_in_daylight",
    "walking_speed": "walking_speed",
    "walking_step_length": "walking_step_length",
    "respiratory_rate": "respiratory_rate",
    "blood_oxygen_saturation": "blood_oxygen",
    "apple_sleeping_wrist_temperature": "wrist_temperature",
    "breathing_disturbances": "breathing_disturbances",
    "dietary_energy": "dietary_energy",
    "protein": "protein",
    "carbohydrates": "carbohydrates",
    "total_fat": "fat",
    "blood_glucose": "blood_glucose",
    "resting_heart_rate": "resting_hr",
    "weight_body_mass": "weight",
    "body_fat_percentage": "body_fat",
    "lean_body_mass": "lean_body_mass",
    "waist_circumference": "waist",
    "body_mass_index": "bmi",
    "height": "height",
    "vo2_max": "vo2_max",
    "heart_rate_variability": "hrv_sdnn",
    "heart_rate": "heart_rate",
    "running_power": "running_power",
    "running_stride_length": "running_stride_length",
    "running_vertical_oscillation": "running_vertical_oscillation",
    "running_ground_contact_time": "running_ground_contact_time",
}
_NOT_A_NUMBER = "with a value that is not a number"
_UNREADABLE_TIME = "with a time that TFS cannot read"
_UNREADABLE_UNIT = "with a unit or size that TFS cannot read"
_NO_ID = "without an id"
_WORKOUT_STREAM = "workouts"
_FAMILIES_BY_NAME = {
    "run": ("Outdoor Run", "Indoor Run", "Running"),
    "ride": ("Outdoor Cycle", "Indoor Cycle", "Cycling"),
    "swim": ("Pool Swim", "Open Water Swim", "Swimming"),
    "strength": ("Traditional Strength Training", "Functional Strength Training"),
    "row": ("Rowing",),
    "walk_hike": ("Outdoor Walk", "Indoor Walk", "Walking", "Hiking"),
    "mixed": ("High Intensity Interval Training",),
    "mobility": ("Yoga", "Pilates", "Flexibility"),
}
_FAMILY_BY_NAME = {name: family for family, names in _FAMILIES_BY_NAME.items() for name in names}
# A summarized night has no "value". Each stretch of an unsummarized night names its stage.
_SLEEP_STAGE_METRICS = {
    "Asleep": ("sleep_asleep",),
    "Unspecified": ("sleep_asleep",),
    "Core": ("sleep_asleep", "sleep_core"),
    "Deep": ("sleep_asleep", "sleep_deep"),
    "REM": ("sleep_asleep", "sleep_rem"),
    "Awake": ("sleep_awake",),
}
_NOT_AGGREGATED = "Turn on Aggregate Sleep Data in Health Auto Export."
# Unsummarized exports send these every few seconds. One record per minute keeps every total with far fewer rows.
_PER_MINUTE = {
    "step_count",
    "active_energy",
    "basal_energy_burned",
    "walking_running_distance",
    "flights_climbed",
    "apple_exercise_time",
    "apple_stand_time",
    "time_in_daylight",
}
# The shared converter returns these units under another name.
_CONVERTED_UNIT = {"respiratory_rate": "bpm", "breathing_disturbances": "count"}
# Measured while asleep, so they date to the morning like sleep does.
_NIGHT_METRICS = ("respiratory_rate", "wrist_temperature", "breathing_disturbances")


class _SkipError(Exception):
    """A record that cannot be imported."""


def read(path: str, fmt: str, out_path: str) -> dict:
    """Write the measurements and workouts in one Health Auto Export push to out_path as JSON Lines and return the result."""
    skipped: Counter = Counter()
    try:
        if fmt != "rest_json":
            raise ValueError(f"format must be rest_json, got {fmt!r}")
        metrics, workouts = _payload(path)
        records = [*_measurements(metrics, skipped), *_sessions(workouts, skipped)]
    except ValueError as error:
        Path(out_path).write_text("", encoding="utf-8")
        return {"status": "unreadable", "count": 0, "message": str(error)}
    Path(out_path).write_text(
        "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8"
    )
    message = " ".join(
        _NOT_AGGREGATED
        if reason == _NOT_AGGREGATED
        else f"Skipped {number} {noun}{'' if number == 1 else 's'} {reason}."
        for (noun, reason), number in skipped.items()
    )
    return {
        "status": "partial" if skipped else "ok",
        "count": len(records),
        "message": message or None,
    }


def _payload(path: str) -> tuple[list[dict], list]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))["data"]
    except (ValueError, KeyError, TypeError):
        raise ValueError(_NOT_A_PAYLOAD) from None
    if not isinstance(data, dict) or not ("metrics" in data or "workouts" in data):
        raise ValueError(_NOT_A_PAYLOAD)
    metrics = data.get("metrics", [])
    workouts = data.get("workouts", [])
    if (
        not isinstance(metrics, list)
        or not all(isinstance(entry, dict) for entry in metrics)
        or not isinstance(workouts, list)
    ):
        raise ValueError(_NOT_A_PAYLOAD)
    return metrics, workouts


def _measurements(metrics: list[dict], skipped: Counter) -> Iterator[dict]:
    for entry in metrics:
        name = entry.get("name")
        if name not in _METRIC_BY_NAME and name != "sleep_analysis":
            continue
        samples = entry.get("data")
        if not isinstance(samples, list):
            raise ValueError(_NOT_A_PAYLOAD)
        minutes: dict[str, dict] = {}
        for sample in samples:
            try:
                if not isinstance(sample, dict):
                    raise _SkipError(_NOT_A_NUMBER)
                if name == "sleep_analysis":
                    yield from _sleep(entry.get("units"), sample)
                elif name in _PER_MINUTE:
                    record = _measurement(name, entry.get("units"), sample)
                    if same := minutes.get(record["key"]):
                        same["values"]["value"] += record["values"]["value"]
                    else:
                        minutes[record["key"]] = record
                else:
                    yield _measurement(name, entry.get("units"), sample)
            except _SkipError as skip:
                skipped["sample", str(skip)] += 1
        yield from minutes.values()


def _sessions(workouts: list, skipped: Counter) -> Iterator[dict]:
    for workout in workouts:
        try:
            yield _session(workout)
        except _SkipError as skip:
            skipped["workout", str(skip)] += 1


def _session(workout: object) -> dict:
    workout_id = workout.get("id") if isinstance(workout, dict) else None
    if not isinstance(workout_id, str) or not workout_id:
        raise _SkipError(_NO_ID)
    start, end = _local_time(workout.get("start")), _local_time(workout.get("end"))
    name = workout.get("name")
    name = name if isinstance(name, str) else None
    start_utc, offset_min, local_date = utc_fields(start)
    streams = _streams(workout, start)
    return {
        "kind": "session",
        "stream": _WORKOUT_STREAM,
        "key": workout_id,
        "revision_at": None,
        "start_utc": start_utc,
        "end_utc": utc_fields(end)[0],
        "utc_offset_min": offset_min,
        "local_date": local_date,
        "label": name,
        "family": _FAMILY_BY_NAME.get(name),
        "values": {
            key: value for key, value in _workout_values(workout).items() if value is not None
        },
        "origin_app": None,
        "origin_device": None,
        "plan_ref": None,
    } | ({"streams": streams} if streams else {})


def _streams(workout: dict, start: datetime) -> dict[str, list]:
    """Heart rate, route, speed and cadence on one list of seconds from the start. A bad sample drops them all."""
    columns: dict[str, dict[int, float]] = {}
    try:
        for second, row in _series(workout, "heartRateData", start):
            columns.setdefault("heart_rate", {})[second] = _number(row["Avg"], row["units"], "bpm")
        route = _series(workout, "route", start, "timestamp")
        for metric, field in _ROUTE_FIELDS:
            for second, point in route:
                columns.setdefault(metric, {})[second] = _number(point[field], "m", "m")
        # Indoor walks and runs have no route, so speed comes from the watch's distance samples.
        if not route:
            _per_second(
                workout,
                "walkingAndRunningDistance",
                start,
                columns.setdefault("speed", {}),
                lambda row: _number(row["qty"], row["units"], "m"),
            )
        if "walkingAndRunningDistance" in workout:
            _per_second(
                workout,
                "stepCount",
                start,
                columns.setdefault("cadence", {}),
                lambda row: _number(row["qty"], "count", "count") * 60,
            )
    except (_SkipError, KeyError, TypeError):
        return {}
    columns = {metric: column for metric, column in columns.items() if column}
    time = sorted({second for column in columns.values() for second in column if second >= 0})
    if not time:
        return {}
    return {"time": time} | {
        metric: [column.get(second) for second in time] for metric, column in columns.items()
    }


_ROUTE_FIELDS = (
    ("lat", "latitude"),
    ("lon", "longitude"),
    ("altitude", "altitude"),
    ("speed", "speed"),
)


def _series(
    workout: dict, name: str, start: datetime, when: str = "date"
) -> list[tuple[int, dict]]:
    return [
        (round((_local_time(row[when]) - start).total_seconds()), row)
        for row in workout.get(name) or []
    ]


def _per_second(workout: dict, name: str, start: datetime, column: dict, amount) -> None:
    # Each sample holds the amount since the sample before it.
    for (before, _), (second, row) in pairwise(_series(workout, name, start)):
        if second > before:
            column[second] = round(amount(row) / (second - before), 3)


def _workout_values(workout: dict) -> dict[str, float | None]:
    heart_rate = workout.get("heartRate")
    if heart_rate is None:
        heart_rate = {}
    elif not isinstance(heart_rate, dict):
        raise _SkipError(_NOT_A_NUMBER)
    try:
        total = _workout_quantity(workout.get("totalEnergy"), "kcal")
    except _SkipError:
        total = None
    return {
        "total_energy_kcal": total,
        "duration_s": _workout_number(workout.get("duration"), "s", "s"),
        "distance_m": _workout_quantity(workout.get("distance"), "m"),
        "active_energy_kcal": _workout_quantity(workout.get("activeEnergyBurned"), "kcal"),
        "avg_hr": _workout_quantity(heart_rate.get("avg", workout.get("avgHeartRate")), "bpm"),
        "max_hr": _workout_quantity(heart_rate.get("max", workout.get("maxHeartRate")), "bpm"),
        "effort_rating": _workout_quantity(workout.get("effortScore"), "effort"),
        "effort_estimate": _workout_quantity(workout.get("estimatedEffortScore"), "effort"),
        "ascent_m": _ascent(workout.get("elevationUp")),
        "temperature_c": _workout_quantity(workout.get("temperature"), "°C"),
        "humidity_pct": _workout_quantity(workout.get("humidity"), "%"),
        "hr_recovery_bpm": _recovery(workout),
    }


def _ascent(raw: object) -> float | None:
    # TFS keeps feet as cm, so feet turn into metres here.
    if isinstance(raw, dict) and raw.get("units") == "ft":
        raw = raw | {"qty": _number(raw.get("qty"), "ft", "cm") / 100, "units": "m"}
    return _workout_quantity(raw, "m")


def _recovery(workout: dict) -> float | None:
    """How far heart rate fell in the minute after the end: the first reading less the one nearest a minute on."""
    readings = workout.get("heartRateRecovery") or []
    try:
        end = _local_time(workout["end"])
        timed = [((_local_time(row["date"]) - end).total_seconds(), row) for row in readings]
        later = min(timed, key=lambda item: abs(item[0] - 60))
        if len(timed) < 2 or not 45 <= later[0] <= 75:
            return None
        bpm = [_number(row.get("Avg"), row.get("units"), "bpm") for row in (timed[0][1], later[1])]
    except (_SkipError, KeyError, TypeError, ValueError):
        return None
    return round(bpm[0] - bpm[1])


def _workout_quantity(raw: object, target: str) -> float | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise _SkipError(_NOT_A_NUMBER)
    return _workout_number(raw.get("qty"), raw.get("units"), target)


def _workout_number(raw: object, units: object, target: str) -> float | None:
    return None if raw is None else _number(raw, units, target)


def _measurement(name: str, units: object, sample: dict) -> dict:
    metric = _METRIC_BY_NAME[name]
    target = METRICS[metric].unit
    converted = _CONVERTED_UNIT.get(metric, target)
    text = sample.get("date")
    if name in _PER_MINUTE and isinstance(text, str) and text[16:17] == ":":
        text = text[:17] + "00" + text[19:]
    start = _local_time(text)
    if metric == "heart_rate":
        values = {"value": _number(sample.get("Avg"), units, target)}
        for bound in ("min", "max"):
            if bound.capitalize() in sample:
                values[bound] = _number(sample[bound.capitalize()], units, target)
    else:
        values = {"value": _number(sample.get("qty"), units, converted)}
    values["unit"] = target
    start_utc, offset_min, local_date = utc_fields(start)
    if metric in _NIGHT_METRICS:
        end = _local_time(sample.get("end", text))
        local_date = (end + timedelta(hours=6)).date().isoformat()
    return _record(name, text, sample, metric, values, (start_utc, None, offset_min, local_date))


def _sleep(units: object, sample: dict) -> Iterator[dict]:
    if "value" in sample:
        yield from _sleep_stage(sample)
        return
    if not sample.get("sleepStart") or not sample.get("sleepEnd"):
        raise _SkipError(_NOT_AGGREGATED)
    start, end = _local_time(sample["sleepStart"]), _local_time(sample["sleepEnd"])
    total = sample.get("totalSleep")
    value = _number(sample.get("asleep") if total is None else total, units, "h")
    start_utc, offset_min, _ = utc_fields(start)
    # Sleep that ends at 18:00 or later belongs to the next day (HLD 5.6).
    local_date = (end + timedelta(hours=6)).date().isoformat()
    when = (start_utc, utc_fields(end)[0], offset_min, local_date)
    total_record = _record(
        "sleep_analysis",
        sample["sleepStart"],
        sample,
        "sleep_asleep",
        {"value": value, "unit": "h", "sleep_summary": True},
        when,
    )
    yield total_record
    for stage in ("deep", "core", "rem", "awake"):
        if sample.get(stage) is not None:
            metric = f"sleep_{stage}"
            yield total_record | {
                "key": f"{total_record['key']}|{metric}",
                "metric": metric,
                "values": total_record["values"]
                | {
                    "value": _number(sample[stage], units, "h"),
                    "sleep_summary_key": total_record["key"],
                },
            }


def _sleep_stage(sample: dict) -> Iterator[dict]:
    """One stretch of a night, sent when sleep is not summarized. In Bed is not sleep."""
    metrics = _SLEEP_STAGE_METRICS.get(sample["value"])
    if metrics is None:
        return
    start_text, end_text = sample.get("startDate"), sample.get("endDate")
    start, end = _local_time(start_text), _local_time(end_text)
    start_utc, offset_min, _ = utc_fields(start)
    local_date = (end + timedelta(hours=6)).date().isoformat()
    when = (start_utc, utc_fields(end)[0], offset_min, local_date)
    hours = round((end - start).total_seconds() / 3600, 7)
    for metric in metrics:
        values = {"value": hours, "unit": "h", "sleep_stage": True}
        yield _record("sleep_analysis", f"{start_text}|{metric}", sample, metric, values, when)


def _record(name: str, key_time: str, sample: dict, metric: str, values: dict, when: tuple) -> dict:
    start_utc, end_utc, offset_min, local_date = when
    source = sample.get("source")
    source = source if isinstance(source, str) and source else None
    if source and "|" in source:
        values["merged"] = True
    return {
        "kind": "measurement",
        "stream": _STREAM,
        "key": f"{name}|{source or '-'}|{key_time}",
        "revision_at": None,
        "start_utc": start_utc,
        "end_utc": end_utc,
        "utc_offset_min": offset_min,
        "local_date": local_date,
        "label": None,
        "family": None,
        "metric": metric,
        "values": values,
        "origin_app": _ORIGIN_APP,
        "origin_device": source,
        "plan_ref": None,
    }


def _local_time(text: object) -> datetime:
    try:
        return parse_local_time(text)
    except (TypeError, ValueError):
        raise _SkipError(_UNREADABLE_TIME) from None


def _number(raw: object, units: object, target: str) -> float:
    if not isinstance(raw, int | float) or isinstance(raw, bool) or not math.isfinite(raw):
        raise _SkipError(_NOT_A_NUMBER)
    try:
        value, unit = convert(raw, units, target_unit=target)
    except (RecordError, TypeError):
        raise _SkipError(_UNREADABLE_UNIT) from None
    if unit != target:
        raise _SkipError(_UNREADABLE_UNIT)
    return round(value, 7)
