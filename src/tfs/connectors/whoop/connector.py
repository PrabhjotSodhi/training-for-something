"""Download WHOOP v2 collection pages for the reader."""

import json
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

from tfs.connectors.core.contract import parse_iso_time, to_utc_text
from tfs.connectors.whoop.records import read

__all__ = ["fetch", "read"]

_API = "https://api.prod.whoop.com/developer/v2"
_PATHS = {"sleep": "activity/sleep", "recovery": "recovery", "workout": "activity/workout"}


def fetch(cursor: dict | None, secrets: dict, out_dir: str, http, now: str) -> dict:
    """Save each nonempty page and advance the time window after all three collections finish."""
    end = parse_iso_time(now)
    start = cursor["since"] if cursor else to_utc_text(end - timedelta(days=28))
    headers = {"Authorization": f"Bearer {secrets['access_token']}"}
    result = {"files": [], "cursor": cursor, "wait_until": None, "auth_failed": False}
    files = []
    for fmt, path in _PATHS.items():
        params = {"limit": 25, "start": start, "end": now}
        seen = set()
        while True:
            status, response_headers, body = http(f"{_API}/{path}?{urlencode(params)}", headers)
            if status in (401, 403):
                return result | {"auth_failed": True, "disable_source": status == 403}
            if status == 429:
                delay = next(
                    (v for k, v in response_headers.items() if k.lower() == "x-ratelimit-reset"), ""
                )
                wait = int(delay) if delay.isascii() and delay.isdigit() else 300
                return result | {"wait_until": to_utc_text(end + timedelta(seconds=wait))}
            if status != 200:
                raise ValueError(f"WHOOP returned status {status} for {fmt}.")
            page = json.loads(body)
            if page["records"]:
                saved = Path(out_dir) / f"{fmt}-{len(files)}.json"
                saved.write_bytes(body)
                files.append({"path": str(saved), "fmt": fmt, "ext": "json"})
            token = page.get("next_token")
            if not token:
                break
            if token in seen:
                raise ValueError("WHOOP returned the same page twice. Try syncing again.")
            seen.add(token)
            params["nextToken"] = token
    return result | {"files": files, "cursor": {"since": to_utc_text(end - timedelta(days=1))}}
