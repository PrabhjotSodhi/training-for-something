"""Read COROS text reports and lap groups into TFS records."""

import re
from datetime import UTC, date, datetime

from tfs.connectors.core.contract import METRICS, to_utc_text

_TITLE = re.compile(r"^\d+\.\s+(.+?)\s+[\u2014\u2013-]\s+(\d{4}-\d{2}-\d{2})\s*$", re.M)
_FAMILIES = {
    **dict.fromkeys((100, 101, 102, 103), "run"),
    **dict.fromkeys((104, 105, 900), "walk_hike"),
    **dict.fromkeys((200, 201, 202, 203, 204, 205), "ride"),
    300: "swim",
    301: "swim",
    402: "strength",
    700: "row",
    701: "row",
}


def empty(report: str) -> bool:
    """Recognize the provider's explicit empty reports."""
    return bool(
        re.match(
            r"^(?:No .{0,80}(?:found|available)\b|Data not available yet\b|null$)",
            report.strip(),
            re.I,
        )
    )


def activities(report: str) -> list[str]:
    """Split numbered workout blocks and verify the provider's count."""
    if empty(report):
        return []
    count = re.search(r"\((\d+) records?\)", report)
    blocks = re.split(r"\n(?=\d+\.\s)", report)[1:]
    if not count or len(blocks) != int(count[1]):
        raise ValueError("COROS returned an unreadable workout list.")
    return blocks


def identity(block: str) -> dict:
    """Read the exact activity ID and sport code for follow-up calls."""
    label = re.search(r"\bLabelId:[ \t]*(\d+)\b", block)
    sport = re.search(r"\bSportType:\s*(\d+)\b", block)
    if not label or not sport:
        raise ValueError("A COROS workout has no activity ID or sport code.")
    return {"labelId": label[1], "sportType": int(sport[1])}


def _duration(match: re.Match) -> int:
    seconds = 0
    for part in match[1].split(":"):
        seconds = seconds * 60 + int(part)
    return seconds


def _workout_values(text: str) -> dict:
    values = {}
    if match := re.search(r"(?:Duration|Workout Time):\s*(\d+(?::\d{2}){1,2})", text):
        values["duration_s"] = _duration(match)
    if match := re.search(r"Distance:\s*([\d.]+)\s*(km|m)\b", text):
        values["distance_m"] = float(match[1]) * (1000 if match[2] == "km" else 1)
    if match := re.search(r"(?:Avg HR|Average Heart Rate):\s*(\d+) bpm", text):
        values["avg_hr"] = int(match[1])
    if match := re.search(r"Calories:\s*([\d,]+) kcal", text):
        values["active_energy_kcal"] = int(match[1].replace(",", ""))
    return values


def workout(page: dict) -> dict:
    """Build one session with its recorded laps, keeping the ID as text."""
    block = page["activity"]
    title = _TITLE.search(block)
    times = re.search(r"startTimestamp=(\d+)\s*\|\s*endTimestamp=(\d+)", block)
    if not title or not times:
        raise ValueError("A COROS workout is missing its title or time window.")
    source = identity(block)
    groups = page["laps"]["lapGroups"]
    laps = next((group["laps"] for group in groups if group.get("laps")), [])
    return {
        "kind": "session",
        "stream": "activities",
        "key": source["labelId"],
        "start_utc": to_utc_text(datetime.fromtimestamp(int(times[1]), UTC)),
        "end_utc": to_utc_text(datetime.fromtimestamp(int(times[2]), UTC)),
        "local_date": title[2],
        "label": title[1],
        "family": _FAMILIES.get(source["sportType"]),
        "values": _workout_values(block + "\n" + page.get("detail", "")),
        "parts": [
            {
                "seq": i,
                "part_kind": "lap",
                "duration_s": lap.get("time"),
                "avg_hr": lap.get("avgHr"),
            }
            for i, lap in enumerate(laps, 1)
        ],
    }


def _sleep_hours(value: str) -> float:
    hours = re.search(r"(\d+)\s*h", value)
    minutes = re.search(r"(\d+)\s*min", value)
    if not hours and not minutes:
        raise ValueError("COROS sleep duration has no unit.")
    return (int(hours[1]) if hours else 0) + (int(minutes[1]) / 60 if minutes else 0)


_DAILY = {
    "queryDailyHealthData": ("steps", r"---\s*(\d{8})\s*---", r"\bSteps:\s*([\d,]+)"),
    "querySleepOverview": ("sleep_asleep", r"^(\d{4}-\d\d-\d\d)\s*$", r"Daily Sleep:\s*([^\n(]+)"),
    "querySleepHrv": (
        "hrv_rmssd",
        r"^(\d{4}-\d\d-\d\d):?[ \t]*$",
        r"(?:HRV Avg|Daily average):\s*([\d.]+)\s*ms",
    ),
    "queryRestingHeartRate": ("resting_hr", r"^(\d{4}-\d\d-\d\d):", r"^\s*(\d+)\s*bpm"),
}


def daily(tool: str, report: str) -> list[dict]:
    """Read daily totals and averages without turning missing readings into zeros."""
    if empty(report):
        return []
    metric, dates, field = _DAILY[tool]
    blocks = re.split(dates, report.partition("Time Series")[0], flags=re.M)
    if len(blocks) == 1:
        raise ValueError("COROS returned an unreadable daily report.")
    records = []
    for raw_date, body in zip(blocks[1::2], blocks[2::2], strict=True):
        if not (match := re.search(field, body)):
            continue
        day = date.fromisoformat(raw_date).isoformat()
        value = (
            _sleep_hours(match[1]) if metric == "sleep_asleep" else float(match[1].replace(",", ""))
        )
        if value == 0 and METRICS[metric].zero_is_missing:
            continue
        records.append(
            {
                "kind": "measurement",
                "stream": metric,
                "key": day,
                "local_date": day,
                "start_utc": day + "T00:00:00Z",
                "metric": metric,
                "values": {"value": value, "unit": METRICS[metric].unit},
            }
        )
    return records
