"""Translate Oura collection documents to TFS measurements and sessions."""

import json
from pathlib import Path

from tfs.connectors.core.contract import METRICS, parse_iso_time, to_utc_text, utc_fields

_SLEEP_FIELDS = {
    "total_sleep_duration": "sleep_asleep",
    "awake_time": "sleep_awake",
    "light_sleep_duration": "sleep_core",
    "rem_sleep_duration": "sleep_rem",
    "deep_sleep_duration": "sleep_deep",
    "lowest_heart_rate": "resting_hr",
    "average_hrv": "hrv_rmssd",
}
_FAMILIES = {
    "running": "run",
    "cycling": "ride",
    "walking": "walk_hike",
    "hiking": "walk_hike",
    "swimming": "swim",
    "strength_training": "strength",
    "rowing": "row",
}


def _base(stream, key, start, day=None, end=None):
    utc, offset, local_date = utc_fields(parse_iso_time(start))
    return {
        "stream": stream,
        "key": key,
        "start_utc": utc,
        "utc_offset_min": offset,
        "local_date": day or local_date,
        "end_utc": to_utc_text(parse_iso_time(end)) if end else None,
        "origin_app": "Oura",
        "revision_at": None,
    }


def _measurement(base, metric, value, **extra):
    return base | {
        "kind": "measurement",
        "metric": metric,
        "values": {"value": value, "unit": METRICS[metric].unit, **extra},
    }


def _sleep(item):
    key = item["id"]
    for field, metric in _SLEEP_FIELDS.items():
        record_key = key if metric == "sleep_asleep" else f"{key}|{metric}"
        if item.get("type") in ("rest", "deleted"):
            yield {"kind": "deleted", "stream": "sleep", "key": record_key, "revision_at": None}
            continue
        value = item.get(field)
        if value is None:
            continue
        base = _base("sleep", record_key, item["bedtime_start"], item["day"], item["bedtime_end"])
        extra = (
            {"sleep_summary_key": key}
            if metric.startswith("sleep_") and metric != "sleep_asleep"
            else {}
        )
        yield _measurement(
            base, metric, value / 3600 if METRICS[metric].unit == "h" else value, **extra
        )


def _activity(item):
    for field, metric in (("steps", "steps"), ("active_calories", "active_energy")):
        if item.get(field) is not None:
            base = _base(metric, item["id"], item["timestamp"], item["day"])
            yield _measurement(base, metric, item[field])


def _workout(item):
    start, end = item["start_datetime"], item["end_datetime"]
    duration = (parse_iso_time(end) - parse_iso_time(start)).total_seconds()
    values = {
        "duration_s": duration,
        "distance_m": item.get("distance"),
        "active_energy_kcal": item.get("calories"),
    }
    yield _base("workout", item["id"], start, item["day"], end) | {
        "kind": "session",
        "label": item.get("label") or item["activity"],
        "family": _FAMILIES.get(item["activity"]),
        "values": {k: v for k, v in values.items() if v is not None},
    }


def _heart(item):
    instant = parse_iso_time(item["timestamp"])
    base = _base("heartrate", f"{instant.timestamp()}|{item['source']}", item["timestamp"])
    yield _measurement(base, "heart_rate", item["bpm"])


_READERS = {"sleep": _sleep, "daily_activity": _activity, "workout": _workout, "heartrate": _heart}


def read(path: str, fmt: str, out_path: str) -> dict:
    """Read one saved Oura page into JSON Lines, preserving each document's natural key."""
    try:
        page = json.loads(Path(path).read_bytes())
        if fmt == "weight":
            when = page["observed_at"]
            records = [_measurement(_base("weight", when, when), "weight", page["weight"])]
        else:
            records = [record for item in page["data"] for record in _READERS[fmt](item)]
    except (KeyError, TypeError, ValueError):
        return {"status": "unreadable", "count": 0, "message": "TFS cannot read this Oura page."}
    Path(out_path).write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
    return {"status": "ok", "count": len(records), "message": None}
