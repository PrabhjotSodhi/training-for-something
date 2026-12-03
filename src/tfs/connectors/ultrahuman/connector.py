"""Read ring measurements from the Ultrahuman Daily Metrics API."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from tfs.connectors.core.contract import parse_iso_time, to_utc_text

_URL = "https://partner.ultrahuman.com/api/v1/partner/daily_metrics"
_DAY = timedelta(days=1)
_SLEEP = {
    "total_sleep": "sleep_asleep",
    "deep_sleep": "sleep_deep",
    "light_sleep": "sleep_core",
    "rem_sleep": "sleep_rem",
}


def connect(answers: dict) -> dict:
    """Return the personal token for local storage."""
    token = answers.get("token", "").strip()
    if not token:
        raise ValueError("Enter your Ultrahuman personal API token.")
    return {"secrets": {"token": token}}


def fetch(cursor: dict | None, secrets: dict, out_dir: str, http, now: str) -> dict:
    """Fetch whole calendar days and revisit yesterday for late ring readings."""
    instant = parse_iso_time(now)
    today = instant.astimezone().date()
    day = date.fromisoformat(cursor["since"]) if cursor else today - 27 * _DAY
    last = min(today, day + 27 * _DAY)
    result = {"files": [], "cursor": cursor, "auth_failed": False, "wait_until": None}
    files = []
    while day <= last:
        status, headers, body = http(f"{_URL}?date={day}", {"Authorization": secrets["token"]})
        if status in (401, 403):
            return result | {"auth_failed": True, "disable_source": True}
        if status == 429:
            retry = next((v for k, v in headers.items() if k.lower() == "retry-after"), "")
            seconds = int(retry) if retry.isascii() and retry.isdigit() else 300
            return result | {"wait_until": to_utc_text(instant + timedelta(seconds=seconds))}
        if status != 200:
            raise ValueError(f"Ultrahuman returned HTTP {status} for daily metrics.")
        if secrets["token"].encode() in body:
            raise ValueError("Ultrahuman returned the token in a response.")
        if any(_days(body).values()):
            path = Path(out_dir) / f"{day}.json"
            path.write_bytes(body)
            files.append({"path": str(path), "fmt": "daily_metrics", "ext": "json"})
        day += _DAY
    return result | {"files": files, "cursor": {"since": (last - _DAY).isoformat()}}


def _days(body: bytes) -> dict:
    page = json.loads(body)
    if page.get("error") or not isinstance((page.get("data") or {}).get("metrics"), dict):
        raise ValueError("Ultrahuman returned an invalid daily metrics page.")
    return page["data"]["metrics"]


def read(path: str, fmt: str, out_path: str) -> dict:
    """Write the supported daily totals and heart samples as TFS records."""
    try:
        if fmt != "daily_metrics":
            raise ValueError
        records = [
            record
            for day, entries in _days(Path(path).read_bytes()).items()
            for record in _records(day, entries)
        ]
    except (AttributeError, KeyError, OSError, OverflowError, TypeError, ValueError):
        return {"status": "unreadable", "count": 0, "message": "Invalid Ultrahuman daily metrics."}
    Path(out_path).write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return {"status": "ok", "count": len(records), "message": None}


def _records(day: str, entries: list) -> list[dict]:
    metrics = {entry["type"]: entry["object"] for entry in entries}
    records = []

    def add(metric, value, unit, timestamp, *, key=day, stream=None, end=None, **values):
        if value is None:
            return
        records.append(
            {
                "kind": "measurement",
                "stream": stream or metric,
                "key": key,
                "metric": metric,
                "local_date": day,
                "utc_offset_min": None,
                "start_utc": to_utc_text(datetime.fromtimestamp(timestamp, UTC)),
                "end_utc": to_utc_text(datetime.fromtimestamp(end, UTC))
                if end is not None
                else None,
                "origin_app": "Ultrahuman",
                "values": {"value": value, "unit": unit, **values},
            }
        )

    for name, metric, unit, field in (
        ("steps", "steps", "count", "total"),
        ("sleep_rhr", "resting_hr", "bpm", "value"),
        ("avg_sleep_hrv", "hrv_rmssd", "ms", "value"),
    ):
        item = metrics.get(name)
        if item and item.get(field) is not None:
            add(metric, item[field], unit, item["day_start_timestamp"])
    for sample in (metrics.get("hr") or {}).get("values") or []:
        add(
            "heart_rate",
            sample.get("value"),
            "bpm",
            sample["timestamp"],
            key=str(sample["timestamp"]),
        )

    details = (metrics.get("sleep") or {}).get("details") or {}
    start, end = details.get("bedtime_start"), details.get("bedtime_end")
    for name, metric in _SLEEP.items():
        item = metrics.get(name)
        if not item or item.get("value") is None or item.get("unit") != "seconds":
            continue
        stage = {} if name == "total_sleep" else {"sleep_summary_key": day}
        add(
            metric,
            item["value"] / 3600,
            "h",
            start or item["day_start_timestamp"],
            stream="sleep",
            key=f"{day}|{metric}" if stage else day,
            end=end,
            **stage,
        )
    graph = (details.get("sleep_graph") or {}).get("data") or []
    if graph and start is not None and end is not None:
        intervals = [item for item in graph if start <= item["start"] < item["end"] <= end]
        if not intervals:
            return records
        awake = sum(item["end"] - item["start"] for item in intervals if item["type"] == "awake")
        add(
            "sleep_awake",
            awake / 3600,
            "h",
            start,
            stream="sleep",
            key=f"{day}|sleep_awake",
            end=end,
            sleep_summary_key=day,
        )
    return records
