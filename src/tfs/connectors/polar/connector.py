"""Fetch Polar AccessLink pages and read them into TFS records."""

import json
import re
import zipfile
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from tfs.connectors.core.contract import METRICS, parse_iso_time, to_utc_text, utc_fields
from tfs.connectors.core.fit import read_fit, streams

_API = "https://www.polaraccesslink.com/v3"
_PATHS = {
    "exercises": "exercises",
    "sleep": "users/sleep",
    "nightly_recharge": "users/nightly-recharge",
    "activities": "users/activities",
    "physical_info": "users/physical-info",
}
_EMPTY = ([], {"nights": []}, {"recharges": []})
_DURATION = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?")
_FAMILIES = {
    **dict.fromkeys(
        (
            "RUNNING",
            "ROAD_RUNNING",
            "TRAIL_RUNNING",
            "TREADMILL_RUNNING",
            "JOGGING",
            "TRACK_AND_FIELD_RUNNING",
        ),
        "run",
    ),
    **dict.fromkeys(
        ("CYCLING", "ROAD_BIKING", "MOUNTAIN_BIKING", "GRAVEL", "INDOOR_CYCLING", "SPINNING"),
        "ride",
    ),
    **dict.fromkeys(("SWIMMING", "POOL_SWIMMING", "OPEN_WATER_SWIMMING"), "swim"),
    **dict.fromkeys(("WALKING", "NORDIC_WALKING", "HIKING"), "walk_hike"),
    **dict.fromkeys(("ROWING", "INDOOR_ROWING"), "row"),
    **dict.fromkeys(("YOGA", "PILATES", "STRETCHING"), "mobility"),
    "STRENGTH_TRAINING": "strength",
}


class _StatusError(Exception):
    def __init__(self, status: int, headers: dict):
        self.status = status
        self.headers = headers


def disconnect(secrets: dict, http) -> dict:
    """Remove TFS from the person's Polar account, so Polar stops sharing their data."""
    if "x_user_id" not in secrets:
        raise ValueError(
            "Polar still lists TFS, because you connected before TFS kept your Polar user ID."
        )
    headers = {"Authorization": f"Bearer {secrets['access_token']}"}
    status, _, _ = http("DELETE", f"{_API}/users/{secrets['x_user_id']}", headers)
    if status != 204:
        raise ValueError(f"Polar could not remove TFS from your Polar account (HTTP {status}).")
    return {}


def fetch(cursor: dict | None, secrets: dict, out_dir: str, http, now: str) -> dict:
    """Register the user, then save every nonempty page. Polar serves the last 28 to 30 days.

    Each new workout is saved as a zip of its summary and FIT file, both named by its ID.
    """
    instant = parse_iso_time(now)
    result = {"files": [], "cursor": cursor, "auth_failed": False, "wait_until": None}
    headers = {"Authorization": f"Bearer {secrets['access_token']}", "Accept": "application/json"}
    files = []
    seen = set((cursor or {}).get("exercises", []))
    try:
        _register(http, headers)
        for fmt, path in _PATHS.items():
            status, reply_headers, body = http(f"{_API}/{path}", headers)
            if status == 204 or (status == 404 and fmt == "physical_info"):
                continue
            if status != 200:
                raise _StatusError(status, reply_headers)
            if fmt == "exercises":
                page = json.loads(body)
                files += [
                    _save_exercise(http, headers, item, out_dir)
                    for item in page
                    if item["id"] not in seen
                ]
                result["cursor"] = {"exercises": sorted(item["id"] for item in page)}
            elif json.loads(body) not in _EMPTY:
                saved = Path(out_dir) / f"{fmt}.json"
                saved.write_bytes(body)
                files.append({"path": str(saved), "fmt": fmt, "ext": "json"})
    except _StatusError as stop:
        if stop.status in (401, 403):
            return result | {"auth_failed": True, "disable_source": stop.status == 403}
        if stop.status == 429:
            # RateLimit-Reset holds the seconds left in the 15 minute and then the 24 hour window.
            reset = next((v for k, v in stop.headers.items() if k.lower() == "ratelimit-reset"), "")
            first = reset.split(",")[0].strip()
            wait = int(first) if first.isascii() and first.isdigit() else 300
            return result | {"wait_until": to_utc_text(instant + timedelta(seconds=wait))}
        raise ValueError(f"Polar returned HTTP {stop.status}. Try syncing again later.") from None
    return result | {"files": files}


def _save_exercise(http, headers: dict, item: dict, out_dir: str) -> dict:
    status, reply_headers, fit = http(
        f"{_API}/exercises/{item['id']}/fit", headers | {"Accept": "*/*"}
    )
    if status not in (200, 204, 404):
        raise _StatusError(status, reply_headers)
    saved = Path(out_dir) / f"exercise-{item['id']}.zip"
    with zipfile.ZipFile(saved, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{item['id']}.json", json.dumps(item))
        if status == 200:
            archive.writestr(f"{item['id']}.fit", fit)
    return {"path": str(saved), "fmt": "exercise", "ext": "zip"}


def _register(http, headers: dict) -> None:
    # Polar shares data only after the client registers the user. 409 means already registered.
    # 403 here means the user has not accepted Polar's mandatory consents.
    status, reply_headers, _ = http(
        f"{_API}/users",
        headers | {"Content-Type": "application/json"},
        method="POST",
        body=json.dumps({"member-id": "tfs"}).encode(),
    )
    if status not in (200, 409):
        raise _StatusError(status, reply_headers)


def read(path: str, fmt: str, out_path: str) -> dict:
    """Write records from one saved Polar page as JSON Lines."""
    try:
        if fmt == "exercise":
            records = _exercise(path)
        else:
            records = list(_READERS[fmt](json.loads(Path(path).read_bytes())))
    except (KeyError, TypeError, ValueError, AttributeError, zipfile.BadZipFile):
        return {"status": "unreadable", "count": 0, "message": "TFS cannot read this Polar page."}
    Path(out_path).write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
    return {"status": "ok", "count": len(records), "message": None}


def _record(stream: str, key: str, start: datetime, local_date: str | None, **fields) -> dict:
    return {
        "stream": stream,
        "key": key,
        "revision_at": None,
        "start_utc": to_utc_text(start),
        "end_utc": None,
        "utc_offset_min": None,
        "local_date": local_date,
        "origin_app": "Polar",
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


def _day(date_text: str) -> datetime:
    # Daily readings carry no time of day, so they start at midnight of their date.
    return datetime.fromisoformat(date_text).replace(tzinfo=UTC)


def _seconds(duration: str) -> float:
    match = _DURATION.fullmatch(duration)
    if not match:
        raise ValueError(f"unknown duration {duration!r}")
    hours, minutes, seconds = (float(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _exercises(page: list):
    for item in page:
        offset = timedelta(minutes=item["start_time_utc_offset"])
        start = datetime.fromisoformat(item["start_time"]).replace(tzinfo=timezone(offset))
        duration = _seconds(item["duration"])
        _, offset_min, local_date = utc_fields(start)
        heart = item.get("heart_rate") or {}
        values = {
            "duration_s": duration,
            "distance_m": item.get("distance"),
            "active_energy_kcal": item.get("calories"),
            "avg_hr": heart.get("average"),
            "max_hr": heart.get("maximum"),
        }
        label = item.get("detailed_sport_info") or item["sport"]
        yield _record(
            "exercises",
            item["id"],
            start,
            local_date,
            kind="session",
            end_utc=to_utc_text(start + timedelta(seconds=duration)),
            utc_offset_min=offset_min,
            label=label,
            family=_FAMILIES.get(label, _FAMILIES.get(item["sport"])),
            values={name: value for name, value in values.items() if value is not None},
        )


def _exercise(path: str) -> list[dict]:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        (summary,) = (name for name in names if name.endswith(".json"))
        (record,) = _exercises([json.loads(archive.read(summary))])
        fit = [archive.read(name) for name in names if name.endswith(".fit")]
    if fit:
        record["streams"] = streams(read_fit(fit[0]).records)
    return [record]


def _sleep(page: dict):
    for night in page["nights"]:
        start, end = (parse_iso_time(night[key]) for key in ("sleep_start_time", "sleep_end_time"))
        stages = {
            "sleep_core": night["light_sleep"],
            "sleep_deep": night["deep_sleep"],
            "sleep_rem": night["rem_sleep"],
            "sleep_awake": night["total_interruption_duration"],
        }
        asleep = stages["sleep_core"] + stages["sleep_deep"] + stages["sleep_rem"]
        asleep += night.get("unrecognized_sleep_stage") or 0
        base = {"end_utc": to_utc_text(end), "utc_offset_min": utc_fields(end)[1]}
        key = night["date"]
        yield _measurement("sleep", key, start, key, "sleep_asleep", asleep / 3600) | base
        for metric, seconds in stages.items():
            row = _measurement("sleep", f"{key}|{metric}", start, key, metric, seconds / 3600)
            row["values"]["sleep_summary_key"] = key
            yield row | base


def _nightly_recharge(page: dict):
    for item in page["recharges"]:
        if item.get("heart_rate_variability_avg") is not None:
            date_text = item["date"]
            hrv = item["heart_rate_variability_avg"]
            yield _measurement(
                "nightly_recharge", date_text, _day(date_text), date_text, "hrv_rmssd", hrv
            )


def _activities(page: list):
    for item in page:
        date_text = item["start_time"][:10]
        for field, metric in (("steps", "steps"), ("active_calories", "active_energy")):
            if item.get(field) is not None:
                key = f"{date_text}|{metric}"
                yield _measurement(
                    "activities", key, _day(date_text), date_text, metric, item[field]
                )


def _physical_info(page: dict):
    changed = parse_iso_time(page["modified"])
    for field, metric in (("weight", "weight"), ("vo2_max", "vo2_max")):
        if page.get(field):
            key = f"{page['modified']}|{metric}"
            yield _measurement("physical_info", key, changed, None, metric, page[field])


_READERS = {
    "exercises": _exercises,
    "sleep": _sleep,
    "nightly_recharge": _nightly_recharge,
    "activities": _activities,
    "physical_info": _physical_info,
}
