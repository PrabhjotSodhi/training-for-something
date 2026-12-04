"""Fetch Withings Public API pages and read them into TFS records."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode

from tfs.connectors.core.contract import METRICS, parse_iso_time, to_revision_text, to_utc_text

_API = "https://wbsapi.withings.net"
_REQUESTS = {
    "measure": (
        "measure",
        "measuregrps",
        {"action": "getmeas", "meastypes": "1,4,5,6", "category": "1"},
    ),
    "sleep": (
        "v2/sleep",
        "series",
        {
            "action": "getsummary",
            "data_fields": "total_sleep_time,asleepduration,lightsleepduration,"
            "deepsleepduration,remsleepduration,wakeupduration",
        },
    ),
    "activity": (
        "v2/measure",
        "activities",
        {"action": "getactivity", "data_fields": "steps,calories"},
    ),
    "workouts": (
        "v2/measure",
        "series",
        {"action": "getworkouts", "data_fields": "calories,distance,hr_average,hr_max"},
    ),
}
# Withings answers HTTP 200 and puts these "Authentication failed" and "Unauthorized" codes in the body.
_AUTH_STATUSES = {100, 101, 102, 200, 214, 277, 401, 2553, 2555}
_TOO_MANY_REQUESTS = 601
_MEASURES = {1: "weight", 4: "height", 5: "lean_body_mass", 6: "body_fat"}
_CATEGORIES = {
    1: ("Walk", "walk_hike"),
    2: ("Run", "run"),
    3: ("Hiking", "walk_hike"),
    6: ("Bicycling", "ride"),
    7: ("Swimming", "swim"),
    12: ("Tennis", "racket"),
    13: ("Table tennis", "racket"),
    14: ("Squash", "racket"),
    15: ("Badminton", "racket"),
    16: ("Lift weights", "strength"),
    19: ("Pilates", "mobility"),
    28: ("Yoga", "mobility"),
    30: ("Boxing", "combat"),
    34: ("Skiing", "ski"),
    187: ("Rowing", "row"),
    195: ("Climbing", "climb"),
    306: ("Indoor walk", "walk_hike"),
    307: ("Indoor running", "run"),
    308: ("Indoor cycling", "ride"),
    498: ("Trail Running", "run"),
    523: ("Mountain Biking", "ride"),
    524: ("Gravel Biking", "ride"),
    552: ("Stretching", "mobility"),
}


def fetch(cursor: dict | None, secrets: dict, out_dir: str, http, now: str) -> dict:
    """Save every page changed since the cursor, then move it to a day before now."""
    instant = parse_iso_time(now)
    since = (cursor or {}).get("lastupdate", int((instant - timedelta(days=28)).timestamp()))
    result = {"files": [], "cursor": cursor, "auth_failed": False, "wait_until": None}
    headers = {
        "Authorization": f"Bearer {secrets['access_token']}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    files = []
    for fmt, (path, rows, fields) in _REQUESTS.items():
        offset = None
        while True:
            form = fields | {"lastupdate": since} | ({"offset": offset} if offset else {})
            status, _, raw = http(
                f"{_API}/{path}", headers, method="POST", body=urlencode(form).encode()
            )
            if status in (401, 403):
                return result | {"auth_failed": True, "disable_source": status == 403}
            if status != 200:
                raise ValueError(f"Withings returned HTTP {status}. Try syncing again later.")
            reply = json.loads(raw)
            code = reply.get("status")
            if code in _AUTH_STATUSES:
                return result | {"auth_failed": True}
            if code == _TOO_MANY_REQUESTS:
                return result | {"wait_until": to_utc_text(instant + timedelta(minutes=1))}
            if code != 0:
                raise ValueError(f"Withings returned status {code}. Try syncing again later.")
            if reply["body"].get(rows):
                saved = Path(out_dir) / f"{fmt}-{len(files)}.json"
                saved.write_bytes(raw)
                files.append({"path": str(saved), "fmt": fmt, "ext": "json"})
            if not reply["body"].get("more"):
                break
            offset = reply["body"]["offset"]
    next_since = int((instant - timedelta(days=1)).timestamp())
    return result | {"files": files, "cursor": {"lastupdate": next_since}}


def read(path: str, fmt: str, out_path: str) -> dict:
    """Write records from one saved Withings page as JSON Lines."""
    try:
        body = json.loads(Path(path).read_bytes())["body"]
        records = list(_READERS[fmt](body[_REQUESTS[fmt][1]]))
    except (KeyError, TypeError, ValueError, AttributeError):
        return {
            "status": "unreadable",
            "count": 0,
            "message": "TFS cannot read this Withings page.",
        }
    Path(out_path).write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
    return {"status": "ok", "count": len(records), "message": None}


def _time(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def _record(stream: str, key: str, start: datetime, local_date: str | None, **fields) -> dict:
    return {
        "stream": stream,
        "key": key,
        "revision_at": None,
        "start_utc": to_utc_text(start),
        "end_utc": None,
        "utc_offset_min": None,
        "local_date": local_date,
        "origin_app": "Withings",
        "origin_device": None,
        "plan_ref": None,
        "label": None,
        "family": None,
    } | fields


def _measurement(stream, key, start, local_date, metric, value, **fields) -> dict:
    values = {"value": value, "unit": METRICS[metric].unit}
    return (
        _record(stream, key, start, local_date, kind="measurement", metric=metric, values=values)
        | fields
    )


def _measure(groups: list):
    for group in groups:
        # attrib 1 means the scale could not tell which household member stood on it.
        if group["attrib"] == 1:
            continue
        revision = to_revision_text(_time(group["modified"]))
        for item in group["measures"]:
            metric = _MEASURES.get(item["type"])
            if metric is None:
                continue
            # The real value is value * 10^unit. Height arrives in metres.
            scale = item["unit"] + (2 if metric == "height" else 0)
            value = float(Decimal(item["value"]).scaleb(scale))
            key = f"{group['grpid']}|{metric}"
            yield _measurement(
                "measure", key, _time(group["date"]), None, metric, value, revision_at=revision
            )


def _sleep(nights: list):
    for night in nights:
        data, key = night["data"], str(night["id"])
        base = {
            "end_utc": to_utc_text(_time(night["enddate"])),
            "revision_at": to_revision_text(_time(night["modified"])),
        }
        start, local_date = _time(night["startdate"]), night["date"]
        asleep = data.get("total_sleep_time") or data.get("asleepduration")
        if asleep is not None:
            yield (
                _measurement("sleep", key, start, local_date, "sleep_asleep", asleep / 3600) | base
            )
        for field, metric in (
            ("lightsleepduration", "sleep_core"),
            ("deepsleepduration", "sleep_deep"),
            ("remsleepduration", "sleep_rem"),
            ("wakeupduration", "sleep_awake"),
        ):
            if data.get(field) is not None:
                row = _measurement(
                    "sleep", f"{key}|{metric}", start, local_date, metric, data[field] / 3600
                )
                row["values"]["sleep_summary_key"] = key
                yield row | base


def _activity(days: list):
    for day in days:
        date_text = day["date"]
        # Daily totals carry no time of day, so they start at midnight of their date.
        start = datetime.fromisoformat(date_text).replace(tzinfo=UTC)
        revision = to_revision_text(_time(day["modified"]))
        for field, metric in (("steps", "steps"), ("calories", "active_energy")):
            if day.get(field) is not None:
                key = f"{date_text}|{metric}"
                yield _measurement(
                    "activity", key, start, date_text, metric, day[field], revision_at=revision
                )


def _workouts(series: list):
    for workout in series:
        data = workout["data"]
        start, end = _time(workout["startdate"]), _time(workout["enddate"])
        label, family = _CATEGORIES.get(workout["category"], ("Workout", None))
        values = {
            "duration_s": workout["enddate"] - workout["startdate"],
            "distance_m": data.get("distance"),
            "active_energy_kcal": data.get("calories"),
            "avg_hr": data.get("hr_average"),
            "max_hr": data.get("hr_max"),
        }
        yield _record(
            "workouts",
            str(workout["id"]),
            start,
            workout["date"],
            kind="session",
            end_utc=to_utc_text(end),
            revision_at=to_revision_text(_time(workout["modified"])),
            label=label,
            family=family,
            values={name: value for name, value in values.items() if value is not None},
        )


_READERS = {"measure": _measure, "sleep": _sleep, "activity": _activity, "workouts": _workouts}
