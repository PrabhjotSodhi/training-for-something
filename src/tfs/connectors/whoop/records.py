"""Read WHOOP collection pages into TFS records."""

import json
from datetime import time
from pathlib import Path

from tfs.connectors.core.contract import convert, parse_iso_time, to_revision_text, to_utc_text

_STAGES = {
    "sleep_core": "total_light_sleep_time_milli",
    "sleep_deep": "total_slow_wave_sleep_time_milli",
    "sleep_rem": "total_rem_sleep_time_milli",
    "sleep_awake": "total_awake_time_milli",
}
_FAMILIES = {
    "running": "run",
    "cycling": "ride",
    "swimming": "swim",
    "rowing": "row",
    "walking": "walk_hike",
    "hiking/rucking": "walk_hike",
    "weightlifting": "strength",
    "powerlifting": "strength",
    "yoga": "mobility",
    "pilates": "mobility",
}


def read(path: str, fmt: str, out_path: str) -> dict:
    """Write records from one WHOOP response as JSON Lines."""
    try:
        items = json.loads(Path(path).read_bytes())["records"]
        rows = [record for item in items for record in _records(fmt, item)]
    except (KeyError, ValueError, TypeError, AttributeError):
        return {"status": "unreadable", "count": 0, "message": "TFS cannot read this WHOOP page."}
    Path(out_path).write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return {"status": "ok", "count": len(rows), "message": None}


def _records(fmt: str, item: dict) -> list[dict]:
    revision = to_revision_text(parse_iso_time(item["updated_at"]))
    score = item["score"] if item["score_state"] == "SCORED" else {}
    base = {
        "stream": fmt,
        "kind": "measurement",
        "revision_at": revision,
        "end_utc": None,
        "utc_offset_min": None,
        "local_date": None,
        "origin_app": None,
        "origin_device": None,
        "plan_ref": None,
        "label": None,
        "family": None,
    }
    if fmt == "recovery":
        base["start_utc"] = to_utc_text(parse_iso_time(item["created_at"]))
        return [
            base
            | {
                "key": f"{item['cycle_id']}|{metric}",
                "metric": metric,
                "values": {"value": score[field], "unit": unit},
            }
            for field, metric, unit in (
                ("hrv_rmssd_milli", "hrv_rmssd", "ms"),
                ("resting_heart_rate", "resting_hr", "bpm"),
            )
            if score.get(field) is not None
        ]
    start, end = (parse_iso_time(item[key]) for key in ("start", "end"))
    zone = time.fromisoformat("00:00" + item["timezone_offset"]).tzinfo
    if zone is None:
        raise ValueError("Missing WHOOP time zone.")
    local = (end if fmt == "sleep" else start).astimezone(zone)
    base.update(
        key=item["id"],
        start_utc=to_utc_text(start),
        end_utc=to_utc_text(end),
        local_date=local.date().isoformat(),
        utc_offset_min=int(local.utcoffset().total_seconds() / 60),
    )
    if fmt == "sleep":
        return _sleep(base, score)
    if fmt != "workout":
        raise ValueError("Unknown WHOOP page.")
    values = {"duration_s": (end - start).total_seconds()}
    for field, key in (("average_heart_rate", "avg_hr"), ("max_heart_rate", "max_hr")):
        if score.get(field) is not None:
            values[key] = score[field]
    if score.get("kilojoule") is not None:
        values["active_energy_kcal"] = convert(score["kilojoule"], "kJ")[0]
    label = item["sport_name"]
    return [
        base
        | {
            "kind": "session",
            "label": label,
            "family": _FAMILIES.get(label.lower()),
            "values": values,
        }
    ]


def _sleep(base: dict, score: dict) -> list[dict]:
    if not score:
        return []
    stages = score["stage_summary"]
    hours = {metric: stages[field] / 3_600_000 for metric, field in _STAGES.items()}
    asleep = sum(hours[metric] for metric in ("sleep_core", "sleep_deep", "sleep_rem"))
    return [
        base | {"metric": "sleep_asleep", "values": {"value": asleep, "unit": "h"}},
        *(
            base
            | {
                "key": f"{base['key']}|{metric}",
                "metric": metric,
                "values": {"value": value, "unit": "h", "sleep_summary_key": base["key"]},
            }
            for metric, value in hours.items()
        ),
    ]
