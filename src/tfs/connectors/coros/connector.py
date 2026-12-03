"""Fetch read-only COROS MCP reports and read their saved pages."""

import json
from datetime import date, timedelta
from pathlib import Path

from tfs.connectors.core.contract import parse_iso_time, to_utc_text
from tfs.connectors.coros import reports


class _AccessError(Exception):
    def __init__(self, status: int):
        self.status = status


class _WaitError(Exception):
    def __init__(self, headers: dict):
        value = next((v for k, v in headers.items() if k.lower() == "retry-after"), "")
        self.seconds = int(value) if value.isascii() and value.isdigit() else 300


def _rpc(http, access_token: str, request_id: int, method: str, params: dict) -> dict:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    request = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
    status, reply_headers, body = http(
        "https://mcp.coros.com/mcp",
        headers,
        method="POST",
        body=json.dumps(request).encode(),
    )
    if status in (401, 403):
        raise _AccessError(status)
    if status == 429:
        raise _WaitError(reply_headers)
    if status != 200:
        raise ValueError(f"COROS returned HTTP {status}.")
    return _result(body.decode("utf-8"), request_id)


def _result(body: str, request_id: int) -> dict:
    if body.lstrip().startswith("{"):
        messages = [body]
    else:
        messages = [
            "\n".join(line[5:].lstrip() for line in event.splitlines() if line.startswith("data:"))
            for event in body.replace("\r\n", "\n").split("\n\n")
        ]
    for message in filter(None, messages):
        reply = json.loads(message)
        if reply.get("id") == request_id and isinstance(reply.get("result"), dict):
            return reply["result"]
    raise ValueError("COROS did not return the requested report.")


def _content(result: dict) -> str | dict:
    if result.get("isError"):
        raise ValueError("COROS could not read this report. Try syncing again.")
    chunks = []
    for item in result["content"]:
        if item["type"] == "text":
            text = item["text"].strip()
            if text.startswith(('"', "{")):
                text = json.loads(text)
            if isinstance(text, dict):
                return text
            chunks.append(text)
    if not chunks:
        raise ValueError("COROS returned no readable content.")
    return "\n".join(chunks)


def _workouts(call, start: date, end: date, limit: int = 20):
    dates = {"startDate": start.strftime("%Y%m%d"), "endDate": end.strftime("%Y%m%d")}
    blocks = reports.activities(call("querySportRecords", dates | {"limit": limit}))
    if len(blocks) < limit:
        yield from blocks
    elif start < end:
        middle = start + (end - start) // 2
        yield from _workouts(call, start, middle)
        yield from _workouts(call, middle + timedelta(days=1), end)
    elif limit == 20:
        yield from _workouts(call, start, end, limit=1000)
    else:
        raise ValueError("COROS reached its activity limit for one day.")


def _pages(call, start: date, end: date):
    for block in _workouts(call, start, end):
        source = reports.identity(block)
        laps = call("queryActivityLapData", source)
        if isinstance(laps, str) and reports.empty(laps):
            laps = {"lapGroups": []}
        if not isinstance(laps, dict) or "lapGroups" not in laps:
            raise ValueError("COROS returned an unreadable lap report.")
        page = {"activity": block, "laps": laps}
        if "Avg HR:" not in block or "Calories:" not in block:
            page["detail"] = call("getActivityDetail", source)
        yield "workout", page
    for tool in (
        "queryDailyHealthData",
        "querySleepOverview",
        "querySleepHrv",
        "queryRestingHeartRate",
    ):
        yield "daily", {"tool": tool, "report": call(tool, {"days": 7})}


def fetch(cursor: dict | None, secrets: dict, out_dir: str, http, now: str) -> dict:
    """Poll overlapping dates, leaving the cursor in place after any failed request."""
    instant = parse_iso_time(now)
    end = instant.date() + timedelta(days=1)
    start = date.fromisoformat(cursor["since"]) if cursor else end - timedelta(days=8)
    result = {"files": [], "cursor": cursor, "auth_failed": False, "wait_until": None}
    try:
        files = _download(http, secrets["access_token"], start, end, out_dir)
    except _AccessError as error:
        return result | {"auth_failed": True, "disable_source": error.status == 403}
    except _WaitError as wait:
        return result | {"wait_until": to_utc_text(instant + timedelta(seconds=wait.seconds))}
    return result | {"files": files, "cursor": {"since": (end - timedelta(days=3)).isoformat()}}


def _download(http, access_token: str, start: date, end: date, out_dir: str) -> list[dict]:
    _rpc(
        http,
        access_token,
        1,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "Training For Something", "version": "1"},
        },
    )
    request_id = 1

    def call(name: str, args: dict):
        nonlocal request_id
        request_id += 1
        return _content(
            _rpc(http, access_token, request_id, "tools/call", {"name": name, "arguments": args})
        )

    files = []
    for index, (fmt, page) in enumerate(_pages(call, start, end)):
        path = Path(out_dir) / f"{index}.json"
        path.write_text(json.dumps({fmt: page}), encoding="utf-8")
        files.append({"path": str(path), "fmt": fmt, "ext": "json"})
    return files


def read(path: str, fmt: str, out_path: str) -> dict:
    """Write the supported records from one saved COROS report."""
    try:
        page = json.loads(Path(path).read_text(encoding="utf-8"))[fmt]
        records = (
            [reports.workout(page)]
            if fmt == "workout"
            else reports.daily(page["tool"], page["report"])
        )
    except (KeyError, ValueError, TypeError, OverflowError, OSError):
        return {
            "status": "unreadable",
            "count": 0,
            "message": "TFS could not read this COROS report.",
        }
    Path(out_path).write_text(
        "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8"
    )
    return {"status": "ok", "count": len(records), "message": None}
