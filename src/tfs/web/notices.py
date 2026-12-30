"""Phone messages beyond the morning one: a workout came in, or an app stopped syncing."""

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import quote

from tfs.connectors.core.contract import load_manifests, to_utc_text
from tfs.diagnostics import quiet_sources

# A workout from an older day is history coming in, not news.
_NEWS = timedelta(days=1)
# A computer that just woke hears from no app at first, so it waits before it calls one quiet.
_SETTLE = timedelta(hours=1)
_DAYTIME = range(8, 20)

_WORKOUTS = """
SELECT g.id, g.start_utc, coalesce(json_extract(g.chosen_json, '$.label.value'), 'Workout') AS label,
  json_extract(g.chosen_json, '$.distance_m.value') AS metres,
  json_extract(g.chosen_json, '$.duration_s.value') AS seconds,
  json_extract(g.chosen_json, '$.avg_hr.value') AS bpm,
  (SELECT json_group_array(record_id) FROM session_group_members WHERE group_id = g.id) AS copies
FROM session_groups g WHERE g.start_utc >= ? AND NOT EXISTS (
  SELECT 1 FROM session_group_members m JOIN sent_messages s ON s.key = m.record_id
  WHERE m.group_id = g.id)
ORDER BY g.start_utc
"""


@dataclass(frozen=True)
class Notice:
    """One message. `keys` stop it from going out twice, and `hash` is the page a tap opens."""

    switch: Literal["workouts", "problems"]
    happened_at: str
    keys: list[str]
    title: str
    body: str
    hash: str


def read_notices(
    conn: sqlite3.Connection, local_now: datetime, awake_for: timedelta
) -> list[Notice]:
    """List what phones have not been told yet."""
    workouts = [
        Notice(
            "workouts",
            row["start_utc"],
            # Every app's copy counts, so the same workout from a second app is not news.
            json.loads(row["copies"]),
            f"{row['label']} synced",
            _numbers(row) or "Open it to see the details.",
            f"#training/{quote(row['id'], safe='')}",
        )
        for row in conn.execute(_WORKOUTS, (to_utc_text(local_now - _NEWS),))
    ]
    if local_now.hour not in _DAYTIME or awake_for < _SETTLE:
        return workouts
    return workouts + _problems(conn, to_utc_text(local_now))


def _numbers(row: sqlite3.Row) -> str:
    minutes = round((row["seconds"] or 0) / 60)
    return " · ".join(
        text
        for value, text in (
            (row["metres"], f"{(row['metres'] or 0) / 1000:.1f} km"),
            (
                minutes,
                f"{minutes // 60} h {minutes % 60:02}" if minutes >= 60 else f"{minutes} min",
            ),
            (row["bpm"], f"{row['bpm'] or 0:.0f} bpm"),
        )
        if value
    )


def _problems(conn: sqlite3.Connection, now: str) -> list[Notice]:
    """An app that needs a new sign-in or went quiet, once each time it happens."""
    manifests = load_manifests()
    told = {key for (key,) in conn.execute("SELECT key FROM sent_messages")}
    found = {
        name: (contact, "needs you to sign in again", "Open Settings to reconnect it.")
        for name, contact in conn.execute(
            "SELECT connector, last_contact_at FROM sources"
            " WHERE (enabled = 1 AND last_error = 'auth_failed')"
            " OR (enabled = 0 AND last_error LIKE 'Reconnect %')"
        )
    }
    for name, contact in quiet_sources(conn, now, manifests).items():
        last = datetime.fromisoformat(contact)
        found.setdefault(
            name, (contact, "stopped syncing", f"It last synced on {last.day} {last:%b}.")
        )
    return [
        Notice("problems", now, [key], f"{manifests[name]['label']} {what}", body, "#settings")
        for name, (contact, what, body) in found.items()
        if name in manifests and (key := f"{name} {contact}") not in told
    ]
