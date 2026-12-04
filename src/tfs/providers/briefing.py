"""The current training context for one background question."""

import json
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from tfs.mcp.tool_access import open_reader


def briefing(db_path: Path, today: date) -> str:
    """Read the goals, limits and current local week's plan from the coach views."""
    monday = today - timedelta(days=today.weekday())
    with closing(open_reader(db_path)) as conn:
        goals = conn.execute("SELECT * FROM coach_v1_goals ORDER BY goal_id")
        limits = conn.execute("SELECT * FROM coach_v1_limits ORDER BY limit_id")
        plan = conn.execute(
            "SELECT plan_item_id, local_date, start_hint, family, label, why, status FROM coach_v1_plan_items"
            " WHERE local_date >= ? AND local_date < ? AND status NOT IN ('removed', 'replaced')"
            " ORDER BY local_date, start_hint, plan_item_id",
            (monday.isoformat(), (monday + timedelta(days=7)).isoformat()),
        )
        pending = conn.execute(
            "SELECT item_id, item_version, proposal_json FROM coach_v1_pending_proposals"
            " ORDER BY coach_run_id"
        )
        return json.dumps(
            {
                "goals": [dict(row) for row in goals],
                "limits": [dict(row) for row in limits],
                "this_week": [dict(row) for row in plan],
                "pending_proposals": [
                    {"item_id": item, "item_version": version, "proposal": json.loads(proposal)}
                    for item, version, proposal in pending
                ],
            },
            ensure_ascii=False,
        )
