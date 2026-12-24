"""The one guarded, read-only way an AI tool reads data (HLD 9.2)."""

import json
import sqlite3
import time
from contextlib import closing
from importlib import resources
from pathlib import Path
from typing import Any

from tfs.persistence import sqlite

WORKOUT_PARTS_FROM = """
FROM main.session_groups g
JOIN main.session_parts p ON p.record_id = (
  SELECT m.record_id FROM main.session_group_members m
  JOIN main.source_records live ON live.id = m.record_id AND live.deleted_at IS NULL
  JOIN main.session_parts parts ON parts.record_id = m.record_id
  WHERE m.group_id = g.id
  GROUP BY m.record_id
  ORDER BY count(*) FILTER (WHERE parts.part_kind = 'set') DESC, count(*) DESC, m.record_id
  LIMIT 1)
"""

VIEWS = {
    "coach_v1_deliveries": (
        "One row per approved delivery job, including cancelled history. op_id is stable."
        " Times are UTC; unresolved unknown/conflict/needs_you require user action. Remote fields"
        " identify that job's recorded result, falling back to the current link while pending."
        " manual_action=delete is a manual task: the person deletes the copy in the app, and TFS"
        " no longer tracks it. safe_to_replace=1 means this"
        " needs_you operation failed before writing and can be superseded by an approved edit."
        " Sending never means training done."
    ),
    "coach_v1_pending_proposals": "Checked proposals waiting for approval, one per coach run.",
    "coach_v1_day_facts": (
        "One row per day and metric: the day's value, unit and source."
        " Coverage is full, partial or importing."
        " sleep_asleep, sleep_awake, sleep_rem, sleep_core and sleep_deep are hours on the"
        " wake date, from the same source. A missing stage has no row. Sum the nightly"
        " values for a week and count the nights with data."
    ),
    "coach_v1_scores": (
        "One row per day and score. value is 1 to 99 with 50 as the person's normal, and null"
        " when data is missing; low and high are its likely range. inputs_json shows each"
        " input's working or the reason it was left out."
    ),
    "coach_v1_workouts": (
        "One row per workout, shown once even when several apps recorded it."
        " start_utc is UTC and utc_offset_min gives local time. source names the app whose"
        " duration and distance were chosen, and each *_source column names the app of that"
        " value. sources lists every app that recorded it. conflict is 1 when the apps"
        " disagree on duration or distance by more than 10%."
    ),
    "coach_v1_workout_parts": (
        "The sets, laps or intervals of a workout, in order by seq, from one app."
        " exercise_template_id identifies the exercise. set_type marks warmup and working sets."
    ),
    "coach_v1_workout_minutes": (
        "One row per minute of a workout with recorded readings, from one app: the minute's"
        " average heart rate, speed, altitude, power and cadence. minute counts from zero at"
        " the start. A metric the device never recorded is null."
    ),
    "coach_v1_sets_by_muscle": (
        "Working sets per primary muscle for each week, from apps that tag exercises, such as"
        " Hevy. week_start is the Monday. Warmup sets are left out. An exercise with no muscle"
        " tag counts under other. A week with no sets has no row."
    ),
    "coach_v1_sources": (
        "One row per connected app: whether it is enabled, when its last file arrived, its"
        " last error, the latest time its data covers, and when TFS last reached it."
    ),
    "coach_v1_plan_items": (
        "One row per saved plan item, including removed items; filter status as needed."
        " version is the item's version; plan_version is the global version at its last"
        " change. goal_ids_json and sources_json hold JSON arrays; why explains the plan."
        " local_date is YYYY-MM-DD and start_hint is an optional local time. send_into_json"
        " maps a connector to the coach_v1_app_targets remote_id the session goes into."
        " status includes automatic workout completion; matched_workout_id and match_reason"
        " identify its evidence. matched_record_ids_json lists its active source IDs, sorted,"
        " for unlink_plan_match. Pending rebuilds hide automatic matches; manual done remains."
        " family rest is a planned rest day: it has no parts and is never missed."
    ),
    "coach_v1_plan_parts": (
        "Planned targets in seq order, never imported workout parts. Duration is in minutes,"
        " distance in km, weight in kg and avg_hr in beats/minute; missing values stay null."
        " A lift's part_kind is set, warmup, dropset or failure."
        " extras_json holds any additional stored part details."
    ),
    "coach_v1_plan_state": (
        "Exactly one row: the current global plan_version to use for a proposal,"
        " or zero before the first Save. This can exceed an unchanged item's plan_version."
    ),
    "coach_v1_goals": (
        "One row per user-approved goal. target_json holds its description and optional"
        " value/unit pair in the saved units. local_date is its target date, not a forecast."
    ),
    "coach_v1_forecasts": (
        "One row per goal with a coach estimate, the latest Save only. low and high bound the"
        " range in unit. Show it as the label, with its method, sources_json and local_date."
    ),
    "coach_v1_overview": (
        "At most one row: the saved Overview layout as JSON, a plate and a list of cards."
        " No row means the default layout."
    ),
    "coach_v1_limits": (
        "One row per user-approved training constraint. values_json holds the kind's"
        " fields, such as minutes, a date or user-recorded injury text; not a diagnosis."
    ),
    "coach_v1_app_targets": (
        "One row per object in a connected app that a session can be sent into, such as a"
        " Hevy routine, as of the last sync. folder is the app's folder ID. Name one in"
        " send_into on add_session or change_session."
    ),
    "coach_v1_meals": (
        "One row per meal the person confirmed in TFS, with its total kcal and macros in grams."
        " eaten_at is UTC and utc_offset_min gives local time. source says whether it came from"
        " a photo, typed text or manual entry. Estimates the person has not confirmed are"
        " never here."
    ),
    "coach_v1_meal_items": (
        "The foods in each confirmed meal, in order by seq. grams is null when only a portion"
        " was given. confidence is the AI estimate's high, medium or low, and null for foods"
        " the person typed in by hand. basis says how the estimate was judged."
    ),
    "coach_v1_lab_results": (
        "One row per confirmed lab result. Values, units and ranges belong to that report."
        " Missing printed values and bounds stay null. page counts from one."
    ),
    "coach_v1_food_days": (
        "One row per day with food data: kcal and macros in grams. On a day with any confirmed"
        " TFS meal the totals are those meals only and source is tfs; other days use the"
        " imported day facts and source names the app. The two are never added. A day with"
        " no food data has no row, which means unknown, not zero."
    ),
}
MAX_ROWS = 500
MAX_BYTES = 200_000
MAX_SECONDS = 2
PROGRESS_STEPS = 1000


# The source authorizer permits view dependencies. query() first prepares the
# exact SQL against a coach-only schema, so a same-name CTE cannot name raw tables.
def _authorize(
    action: int, arg1: str | None, arg2: str | None, db: str | None, source: str | None
) -> int:
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and (
        not arg2 or (db == "temp" and arg1 in VIEWS) or source in VIEWS
    ):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _minutes(time_json: str, *streams: str | None) -> str:
    """Return {minute: [average of each stream]} for a workout's streams, skipping empty minutes."""
    seconds = json.loads(time_json)
    lists = [json.loads(data) if data else [None] * len(seconds) for data in streams]
    found: dict[int, list[list[float]]] = {}
    for index, second in enumerate(seconds):
        minute = found.setdefault(int(second // 60), [[] for _ in lists])
        for values, data in zip(minute, lists, strict=True):
            if data[index] is not None:
                values.append(data[index])
    return json.dumps(
        {
            key: [sum(values) / len(values) if values else None for values in row]
            for key, row in found.items()
        }
    )


def open_reader(db_path: Path) -> sqlite3.Connection:
    """Open a read-only connection that can read only the coach_v1 views."""
    conn = sqlite.connect(db_path, "read_only")
    # SQL can't average a list by minute without reading every workout, so Python does it per workout.
    conn.create_function("tfs_minutes", 6, _minutes, deterministic=True)
    views = resources.files("tfs.mcp").joinpath("views.sql").read_text("utf-8")
    conn.executescript(views.replace("{workout_parts_from}", WORKOUT_PARTS_FROM))
    conn.set_authorizer(_authorize)
    return conn


def describe(conn: sqlite3.Connection) -> dict[str, Any]:
    """List each coach_v1 view with its meaning and column names."""
    conn.set_authorizer(None)
    try:
        return {
            name: {
                "meaning": meaning,
                "columns": [
                    row[0] for row in conn.execute("SELECT name FROM pragma_table_info(?)", (name,))
                ],
            }
            for name, meaning in VIEWS.items()
        }
    finally:
        conn.set_authorizer(_authorize)


def _preflight(conn: sqlite3.Connection, sql: str, deadline: float) -> None:
    """Let SQLite resolve user SQL without any raw tables in its namespace."""
    columns = {name: info["columns"] for name, info in describe(conn).items()}
    with closing(sqlite.connect(Path(":memory:"))) as check:
        for name, fields in columns.items():
            names = ", ".join('"' + field.replace('"', '""') + '"' for field in fields)
            check.execute(f'CREATE TEMP TABLE "{name}" ({names})')

        def authorize(action, table, column, db, source):
            if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_FUNCTION and (column or "").lower() != "load_extension":
                return sqlite3.SQLITE_OK
            # An empty-schema CTE count has no database name or column. Raw
            # tables cannot resolve here; SQLite's own schema remains forbidden.
            if (
                action == sqlite3.SQLITE_READ
                and db is None
                and not column
                and not table.lower().startswith("sqlite_")
            ):
                return sqlite3.SQLITE_OK
            if (
                action == sqlite3.SQLITE_READ
                and table in columns
                and db in ("temp", None)
                and (not column or column in columns[table])
            ):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        check.set_authorizer(authorize)
        check.set_progress_handler(lambda: time.monotonic() > deadline, PROGRESS_STEPS)
        check.execute("EXPLAIN " + sql)


def query(conn: sqlite3.Connection, sql: str) -> dict[str, Any]:
    """Run one SELECT within the row, byte and time limits, or return an error."""
    deadline = time.monotonic() + MAX_SECONDS
    conn.set_progress_handler(lambda: time.monotonic() > deadline, PROGRESS_STEPS)
    try:
        _preflight(conn, sql, deadline)
        if time.monotonic() > deadline:
            return {"error": f"The query ran longer than {MAX_SECONDS} seconds."}
        cursor = conn.execute(sql)
        columns = [column[0] for column in cursor.description or []]
        rows: list[list[Any]] = []
        clipped = None
        size = len(
            json.dumps(
                {"columns": columns, "rows": [], "clipped": f"Stopped at {MAX_BYTES:,} bytes."}
            )
        )
        for values in cursor:
            row = list(values)
            if len(rows) == MAX_ROWS:
                clipped = f"Stopped at {MAX_ROWS} rows."
                break
            size += len(json.dumps(row)) + 2
            if size > MAX_BYTES:
                clipped = f"Stopped at {MAX_BYTES:,} bytes."
                break
            rows.append(row)
        return {"columns": columns, "rows": rows, "clipped": clipped}
    except TypeError:
        return {"error": "A result held binary data, which cannot be shown."}
    except sqlite3.Error as error:
        code = getattr(error, "sqlite_errorcode", None)
        if code == sqlite3.SQLITE_AUTH or str(error).startswith(
            ("no such table:", "not authorized")
        ):
            return {"error": "Only coach_v1 views can be read."}
        if code == sqlite3.SQLITE_INTERRUPT:
            return {"error": f"The query ran longer than {MAX_SECONDS} seconds."}
        return {"error": str(error)}
    finally:
        conn.set_progress_handler(None, 0)
