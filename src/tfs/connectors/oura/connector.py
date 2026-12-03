"""Fetch Oura pages that the reader can import."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

from tfs import __version__
from tfs.connectors.core.contract import parse_iso_time, to_utc_text
from tfs.connectors.oura.reader import read

__all__ = ["fetch", "read"]
_API = "https://api.ouraring.com"
_HEADERS = {"User-Agent": f"TFS/{__version__}"}
_WINDOW = timedelta(days=28)
_FIELDS = {
    "daily_activity": "day,timestamp,steps,active_calories",
    "sleep": "type,day,bedtime_start,bedtime_end,total_sleep_duration,awake_time,light_sleep_duration,deep_sleep_duration,rem_sleep_duration,average_hrv,lowest_heart_rate",
    "workout": "day,activity,label,start_datetime,end_datetime,distance,calories",
    "heartrate": "timestamp,bpm,source",
}


class _ResponseError(Exception):
    def __init__(self, status: int, headers: dict):
        self.status = status
        self.headers = headers


def fetch(cursor: dict | None, secrets: dict, out_dir: str, http, now: str) -> dict:
    """Fetch complete pages and advance the cursor only after all requests succeed."""
    instant = parse_iso_time(now)
    result = {"cursor": cursor, "files": [], "auth_failed": False, "wait_until": None}
    headers = _HEADERS | {"Authorization": f"Bearer {secrets['access_token']}"}

    def get(fmt, query):
        url = f"{_API}/v2/usercollection/{fmt}" + ("?" + urlencode(query) if query else "")
        status, reply_headers, body = http(url, headers)
        if status != 200:
            raise _ResponseError(status, reply_headers)
        return body

    try:
        files, next_cursor = _download(get, cursor or {}, Path(out_dir), instant)
    except _ResponseError as stop:
        if stop.status in (401, 403):
            return result | {"auth_failed": True, "disable_source": stop.status == 403}
        if stop.status == 429:
            delay = next(
                (value for key, value in stop.headers.items() if key.lower() == "retry-after"), ""
            )
            seconds = int(delay) if delay.isascii() and delay.isdigit() else 300
            return result | {"wait_until": to_utc_text(instant + timedelta(seconds=seconds))}
        raise ValueError(f"Oura returned HTTP {stop.status}. Try syncing again later.") from None
    return result | {"files": files, "cursor": next_cursor}


def _download(get, cursor: dict, folder: Path, now: datetime) -> tuple[list, dict]:
    since = parse_iso_time(cursor["since"]) if "since" in cursor else now - _WINDOW
    files = []

    def save(fmt, body):
        path = folder / f"{fmt}-{len(files)}.json"
        path.write_bytes(body)
        files.append({"path": str(path), "fmt": fmt, "ext": "json"})

    while since < now:
        end = min(since + _WINDOW, now)
        for fmt, fields in _FIELDS.items():
            query = (
                {"start_datetime": to_utc_text(since), "end_datetime": to_utc_text(end)}
                if fmt == "heartrate"
                else {
                    "start_date": (since.date() - timedelta(days=1)).isoformat(),
                    "end_date": (end.date() + timedelta(days=1)).isoformat(),
                }
            )
            for body in _pages(get, fmt, query | {"fields": fields}):
                save(fmt, body)
        since = end
    weight = json.loads(get("personal_info", {})).get("weight")
    previous = cursor.get("weight")
    if weight is not None and weight != previous:
        # The profile has no measurement date. Keep the first time TFS observes a change.
        save("weight", json.dumps({"weight": weight, "observed_at": to_utc_text(now)}).encode())
    return files, {
        "since": to_utc_text(now - timedelta(days=1)),
        "weight": weight if weight is not None else previous,
    }


def _pages(get, fmt, query):
    seen = set()
    while True:
        body = get(fmt, query)
        page = json.loads(body)
        if page["data"]:
            yield body
        token = page.get("next_token")
        if not token:
            return
        if token in seen:
            raise ValueError("Oura repeated a page token. Try syncing again later.")
        seen.add(token)
        query = query | {"next_token": token}
