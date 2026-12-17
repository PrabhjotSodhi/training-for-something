"""Reads an Apple Health export (export.zip or export.xml) into measurement and session records."""

import contextlib
import io
import json
import math
import re
import tempfile
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import BinaryIO
from xml.etree import ElementTree

from tfs.connectors.core.contract import METRICS, convert, parse_local_time, utc_fields

_STREAM = "records"
_START_MONTH = re.compile(rb' startDate="(\d{4}-\d{2})')
_METRIC_BY_TYPE = {
    "HKQuantityTypeIdentifierStepCount": "steps",
    "HKQuantityTypeIdentifierActiveEnergyBurned": "active_energy",
    "HKQuantityTypeIdentifierDietaryEnergyConsumed": "dietary_energy",
    "HKQuantityTypeIdentifierDietaryProtein": "protein",
    "HKQuantityTypeIdentifierDietaryCarbohydrates": "carbohydrates",
    "HKQuantityTypeIdentifierDietaryFatTotal": "fat",
    "HKQuantityTypeIdentifierBloodGlucose": "blood_glucose",
    "HKQuantityTypeIdentifierRestingHeartRate": "resting_hr",
    "HKQuantityTypeIdentifierBodyMass": "weight",
    "HKQuantityTypeIdentifierBodyFatPercentage": "body_fat",
    "HKQuantityTypeIdentifierLeanBodyMass": "lean_body_mass",
    "HKQuantityTypeIdentifierWaistCircumference": "waist",
    "HKQuantityTypeIdentifierBodyMassIndex": "bmi",
    "HKQuantityTypeIdentifierHeight": "height",
    "HKQuantityTypeIdentifierVO2Max": "vo2_max",
    "HKQuantityTypeIdentifierHeartRate": "heart_rate",
    "HKQuantityTypeIdentifierHeartRateVariabilitySDNN": "hrv_sdnn",
    "HKQuantityTypeIdentifierRunningPower": "running_power",
    "HKQuantityTypeIdentifierRunningStrideLength": "running_stride_length",
    "HKQuantityTypeIdentifierRunningVerticalOscillation": "running_vertical_oscillation",
    "HKQuantityTypeIdentifierRunningGroundContactTime": "running_ground_contact_time",
    "HKQuantityTypeIdentifierRespiratoryRate": "respiratory_rate",
    "HKQuantityTypeIdentifierOxygenSaturation": "blood_oxygen",
    "HKQuantityTypeIdentifierAppleSleepingWristTemperature": "wrist_temperature",
    "HKQuantityTypeIdentifierAppleSleepingBreathingDisturbances": "breathing_disturbances",
}
# Measured while asleep, so they date to the morning like sleep does.
_NIGHT_METRICS = ("respiratory_rate", "wrist_temperature", "breathing_disturbances")
_WORKOUT_STREAM = "workouts"
_ACTIVITY_PREFIX = "HKWorkoutActivityType"
_ACTIVITIES_BY_FAMILY = {
    "run": ("Running",),
    "ride": ("Cycling",),
    "swim": ("Swimming",),
    "strength": ("TraditionalStrengthTraining", "FunctionalStrengthTraining"),
    "row": ("Rowing",),
    "walk_hike": ("Walking", "Hiking"),
    "ski": ("DownhillSkiing", "CrossCountrySkiing", "SnowSports"),
    "racket": ("Tennis", "Squash", "Badminton", "TableTennis", "Pickleball", "Racquetball"),
    "combat": ("Boxing", "MartialArts", "Kickboxing", "Wrestling"),
    "climb": ("Climbing",),
    "mixed": ("HighIntensityIntervalTraining", "CrossTraining", "MixedCardio"),
    "mobility": ("Yoga", "Flexibility", "Pilates", "Cooldown"),
}
_FAMILY_BY_ACTIVITY = {
    activity: family
    for family, activities in _ACTIVITIES_BY_FAMILY.items()
    for activity in activities
}
_DISTANCE_TYPES = tuple(
    f"HKQuantityTypeIdentifier{name}"
    for name in ("DistanceWalkingRunning", "DistanceCycling", "DistanceSwimming")
)
_ENERGY_TYPE = "HKQuantityTypeIdentifierActiveEnergyBurned"
_HEART_RATE_TYPE = "HKQuantityTypeIdentifierHeartRate"
_NO_STATISTIC = ElementTree.Element("WorkoutStatistics")
_SLEEP_TYPE = "HKCategoryTypeIdentifierSleepAnalysis"
_SLEEP_METRICS = {
    "Asleep": ("sleep_asleep",),
    "AsleepUnspecified": ("sleep_asleep",),
    "AsleepCore": ("sleep_asleep", "sleep_core"),
    "AsleepDeep": ("sleep_asleep", "sleep_deep"),
    "AsleepREM": ("sleep_asleep", "sleep_rem"),
    "Awake": ("sleep_awake",),
}
_DEVICE_NAME = re.compile(r"name:([^,>]*)")
_NOT_A_NUMBER = "a value that is not a number"
_UNREADABLE_FIELD = "a unit or time that TFS cannot read"
_DAMAGED = (zipfile.BadZipFile, zlib.error, EOFError, ElementTree.ParseError)


class _SkipError(Exception):
    """A record that cannot be imported."""


def read(path: str, fmt: str, out_path: str) -> dict:
    """Write the measurements and workouts in one Apple Health export to out_path as JSON Lines and return the result."""
    skipped: Counter = Counter()
    count = 0
    try:
        if fmt != "file":
            raise ValueError(f"format must be file, got {fmt!r}")
        with (
            Path(out_path).open("w", encoding="utf-8") as out,
            tempfile.TemporaryDirectory(dir=Path(out_path).parent) as folder,
        ):
            for export in _newest_month_first(path, Path(folder)):
                for record in _records(export, skipped):
                    out.write(json.dumps(record) + "\n")
                    count += 1
                out.flush()
    except _DAMAGED as error:
        return _unreadable(out_path, f"The export is incomplete or damaged: {error}.")
    except ValueError as error:
        return _unreadable(out_path, str(error))
    message = " ".join(
        f"Skipped {number} record{'' if number == 1 else 's'} with {reason}."
        for reason, number in skipped.items()
    )
    return {"status": "partial" if skipped else "ok", "count": count, "message": message or None}


def _newest_month_first(path: str, folder: Path) -> Iterator[BinaryIO]:
    """Yield the export's records and workouts as one small export per start month, newest first.

    One line scan copies each top-level Record and Workout into its month's file, so the
    newest month is parsed without parsing the years before it. An export that is not laid
    out one tag per line, as Apple writes it, is yielded whole.
    """
    with _open_export(path) as export, contextlib.ExitStack() as files:
        months, ended = _split_by_month(export, folder, files)
    if not months:
        with _open_export(path) as export:
            yield export
        return
    if not ended:
        raise ElementTree.ParseError("the file ends early")
    for month in sorted(months, reverse=True):
        file = folder / month.decode()
        yield io.BytesIO(b"<HealthData>\n" + file.read_bytes() + b"</HealthData>\n")
        file.unlink()


def _split_by_month(
    export: BinaryIO, folder: Path, files: contextlib.ExitStack
) -> tuple[set[bytes], bool]:
    """Copy each top-level Record and Workout into its start month's file in folder.

    Return the months found and whether the export reached its closing tag.
    """
    months: dict[bytes, BinaryIO] = {}
    target, closing, skipping, ended = None, None, None, False
    for line in export:
        tag = line.strip()
        if skipping:
            skipping = None if tag == skipping else skipping
            continue
        if closing:
            target.write(line)
            closing = None if tag == closing else closing
            continue
        ended = ended or tag == b"</HealthData>"
        name = re.match(rb"<(\w+)", tag)
        if not name or name[1] == b"HealthData":
            continue
        ends = tag.endswith(b"/>")
        if name[1] in (b"Record", b"Workout"):
            start = _START_MONTH.search(tag)
            month = start[1] if start else b"0000-00"
            if month not in months:
                months[month] = files.enter_context((folder / month.decode()).open("wb"))
            target = months[month]
            target.write(line)
            closing = None if ends else b"</" + name[1] + b">"
        elif not ends:
            # Correlations hold copies of top-level Records, so skip what they nest.
            skipping = b"</" + name[1] + b">"
    return set(months), ended


def _unreadable(out_path: str, message: str) -> dict:
    Path(out_path).write_text("", encoding="utf-8")
    return {"status": "unreadable", "count": 0, "message": message}


@contextmanager
def _open_export(path: str) -> Iterator[BinaryIO]:
    if Path(path).suffix.lower() != ".zip":
        with Path(path).open("rb") as export:
            yield export
        return
    with zipfile.ZipFile(path) as archive:
        names = [
            name
            for name in archive.namelist()
            if name.lower().endswith("export.xml") and "cda" not in name.lower()
        ]
        if not names:
            raise ValueError("The zip has no export.xml inside.")
        with archive.open(names[0]) as export:
            yield export


def _records(export: BinaryIO, skipped: Counter) -> Iterator[dict]:
    root = None
    depth = 0
    for event, element in ElementTree.iterparse(export, events=("start", "end")):
        if event == "start":
            root = element if root is None else root
            depth += 1
            continue
        depth -= 1
        if depth != 1:
            continue
        if element.tag in ("Record", "Workout"):
            try:
                if element.tag == "Record":
                    yield from _measurements(element)
                else:
                    yield _session(element)
            except _SkipError as skip:
                skipped[str(skip)] += 1
        # Clearing a child on its own would empty a Record or Workout before it is read.
        root.clear()


def _measurement_value(metric: str, raw_value: str, unit: str | None) -> tuple[float, str]:
    value, unit = _quantity(raw_value, unit, METRICS[metric].unit)
    if metric in ("body_fat", "blood_oxygen"):
        # Apple stores percentages as a fraction, 0.21 for 21 percent.
        value = round(value * 100, 7)
    if metric == "running_stride_length" and unit == "cm":
        # The shared converter returns centimetres for feet and inches.
        value, unit = value / 100, "m"
    if metric == "respiratory_rate" and unit == "bpm":
        unit = "breaths/min"
    if metric == "breathing_disturbances" and unit == "count":
        # Apple writes the night's rate per hour with the unit "count".
        unit = "count/h"
    return value, unit


def _measurements(element: ElementTree.Element) -> Iterator[dict]:
    type_ = element.get("type")
    raw_value = element.get("value", "")
    if type_ == _SLEEP_TYPE:
        metrics = _SLEEP_METRICS.get(raw_value.removeprefix("HKCategoryValueSleepAnalysis"), ())
        if not metrics:
            return
        start, end = _times(element)
        value, unit = round((end - start).total_seconds() / 3600, 7), "h"
    else:
        metric = _METRIC_BY_TYPE.get(type_)
        if metric is None:
            return
        metrics = (metric,)
        value, unit = _measurement_value(metric, raw_value, element.get("unit"))
        start, end = _times(element)
    if unit != METRICS[metrics[0]].unit:
        raise _SkipError(_UNREADABLE_FIELD)
    start_utc, offset_min, local_date = utc_fields(start)
    if type_ == _SLEEP_TYPE or metrics[0] in _NIGHT_METRICS:
        # Sleep that ends at 18:00 or later belongs to the next day (HLD 5.6).
        local_date = (end + timedelta(hours=6)).date().isoformat()
    source = element.get("sourceName", "")
    key = "|".join((type_, source, element.get("startDate"), element.get("endDate"), raw_value))
    device = _DEVICE_NAME.search(element.get("device", ""))
    record = {
        "kind": "measurement",
        "stream": _STREAM,
        "key": key,
        "revision_at": None,
        "start_utc": start_utc,
        # Most samples start and end on the same text, which parses to the same object.
        "end_utc": start_utc if end is start else utc_fields(end)[0],
        "utc_offset_min": offset_min,
        "local_date": local_date,
        "label": None,
        "family": None,
        "metric": metrics[0],
        "values": {"value": value, "unit": unit},
        "origin_app": source,
        "origin_device": device.group(1).strip() if device else None,
        "plan_ref": None,
    }
    yield record
    for stage in metrics[1:]:
        yield record | {"key": f"{key}|{stage}", "metric": stage}


def _session(element: ElementTree.Element) -> dict:
    type_ = element.get("workoutActivityType", "")
    activity = type_.removeprefix(_ACTIVITY_PREFIX)
    start, end = _times(element)
    source = element.get("sourceName", "")
    key = "|".join((type_, source, element.get("startDate"), element.get("endDate")))
    device = _DEVICE_NAME.search(element.get("device", ""))
    start_utc, offset_min, local_date = utc_fields(start)
    values = _workout_values(element)
    return {
        "kind": "session",
        "stream": _WORKOUT_STREAM,
        "key": key,
        "revision_at": None,
        "start_utc": start_utc,
        "end_utc": utc_fields(end)[0],
        "utc_offset_min": offset_min,
        "local_date": local_date,
        "label": activity,
        "family": _FAMILY_BY_ACTIVITY.get(activity),
        "values": {name: number for name, number in values.items() if number is not None},
        "origin_app": source,
        "origin_device": device.group(1).strip() if device else None,
        "plan_ref": None,
    }


def _workout_values(element: ElementTree.Element) -> dict[str, float | None]:
    statistics = {stat.get("type"): stat for stat in element.iterfind("WorkoutStatistics")}
    distance = next((statistics[t] for t in _DISTANCE_TYPES if t in statistics), _NO_STATISTIC)
    energy = statistics.get(_ENERGY_TYPE, _NO_STATISTIC)
    heart_rate = statistics.get(_HEART_RATE_TYPE, _NO_STATISTIC)
    heart_unit = heart_rate.get("unit")
    return {
        "duration_s": _amount(element.get("duration"), element.get("durationUnit"), "s"),
        "distance_m": _statistic_or_total(distance, element, "totalDistance", "m"),
        "active_energy_kcal": _statistic_or_total(energy, element, "totalEnergyBurned", "kcal"),
        "avg_hr": _amount(heart_rate.get("average"), heart_unit, "bpm"),
        "max_hr": _amount(heart_rate.get("maximum"), heart_unit, "bpm"),
    }


def _statistic_or_total(
    statistic: ElementTree.Element,
    workout: ElementTree.Element,
    total: str,
    target: str,
) -> float | None:
    value = _amount(statistic.get("sum"), statistic.get("unit"), target)
    if value is None:
        value = _amount(workout.get(total), workout.get(f"{total}Unit"), target)
    return value


def _amount(raw_value: str | None, unit: str | None, target: str) -> float | None:
    if raw_value is None:
        return None
    value, converted_unit = _quantity(raw_value, unit)
    if converted_unit != target:
        raise _SkipError(_UNREADABLE_FIELD)
    return value


def _quantity(
    raw_value: str, unit: str | None, target_unit: str | None = None
) -> tuple[float, str]:
    try:
        number = float(raw_value)
    except ValueError:
        raise _SkipError(_NOT_A_NUMBER) from None
    if not math.isfinite(number):
        raise _SkipError(_NOT_A_NUMBER)
    try:
        return convert(number, unit, target_unit=target_unit)
    except ValueError:
        raise _SkipError(_UNREADABLE_FIELD) from None


def _times(element: ElementTree.Element) -> tuple[datetime, datetime]:
    try:
        return (
            parse_local_time(element.get("startDate", "")),
            parse_local_time(element.get("endDate", "")),
        )
    except ValueError:
        raise _SkipError(_UNREADABLE_FIELD) from None
