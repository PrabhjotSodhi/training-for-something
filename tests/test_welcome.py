import http.client
import json
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from tfs import config
from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.providers import claude_code
from tfs.web.overview import read_overview
from tfs.web.proposals import list_open
from tfs.web.server import make_server
from tfs.web.welcome import welcome_router

ZONE = timezone(timedelta(hours=13))
NOW = datetime(2026, 12, 5, 8, 30, tzinfo=ZONE)
HALF = {"type": "Race", "name": "Auckland Half", "date": "2027-05-02", "colour": "blue"}


class WelcomeApiTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "tfs.db"
        self.conn = self.enterContext(closing(connect(self.path)))
        migrate(self.conn)
        self.script = folder / "fake_ai_tool.py"
        self.enterContext(patch.object(claude_code, "_PROGRAM", (sys.executable, str(self.script))))
        self.connected = True
        router = welcome_router(
            self.path,
            lambda: NOW,
            planner_connected=lambda: self.connected,
            start=lambda job: job(),
        )
        server = make_server(
            config.SCREEN_HOST, 0, push_handler=lambda *_: (200, {}), routers=[router]
        )
        server.start()
        self.addCleanup(server.stop)
        self.port = server.sock.getsockname()[1]

    def request(self, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            headers = {
                "Origin": f"http://{config.SCREEN_HOST}:{self.port}",
                "X-TFS-Write": "1",
                "Content-Type": "application/json",
            }
            c.request(method, path, json.dumps(body) if body is not None else None, headers)
            response = c.getresponse()
            return response.status, json.loads(response.read())

    def goals(self) -> list[tuple]:
        return self.conn.execute("SELECT id, type, local_date, target_json FROM goals").fetchall()

    def test_saving_a_race_tile_sets_the_goal_and_the_plate_colour(self) -> None:
        # GIVEN a new data folder
        # WHEN the person picks Race, names it Auckland Half for 2 May 2027 and taps Save
        status, body = self.request("POST", "/api/welcome/goal", HALF)

        # THEN the goal is saved as the person's own Save, and the Overview opens on a blue plate
        self.assertEqual((status, body), (200, {"ok": True}))
        ((goal_id, kind, day, target),) = self.goals()
        self.assertEqual((goal_id, kind, day), ("auckland-half", "Race", "2027-05-02"))
        self.assertEqual(json.loads(target), {"description": "Auckland Half"})
        approved_by = self.conn.execute("SELECT approved_by FROM journal").fetchone()[0]
        self.assertEqual(approved_by, "screen")
        overview = read_overview(self.path, NOW)
        self.assertEqual((overview.plate.goal_id, overview.plate.colour), ("auckland-half", "blue"))
        self.assertIsNone(overview.first_run)

    def test_going_back_and_saving_again_edits_the_same_goal(self) -> None:
        # GIVEN a saved goal
        self.request("POST", "/api/welcome/goal", HALF)
        # WHEN the person goes Back, renames it and picks a later date
        self.request(
            "POST", "/api/welcome/goal", HALF | {"name": "Auckland Full", "date": "2027-06-06"}
        )
        # THEN one goal holds the new name and date, and the plate still points at it
        ((goal_id, _, day, target),) = self.goals()
        self.assertEqual((goal_id, day), ("auckland-half", "2027-06-06"))
        self.assertEqual(json.loads(target), {"description": "Auckland Full"})
        self.assertEqual(read_overview(self.path, NOW).plate.goal_id, "auckland-half")

    def test_an_optional_target_is_saved_with_its_unit(self) -> None:
        self.request("POST", "/api/welcome/goal", HALF | {"value": 1.75, "unit": "h"})

        target = json.loads(self.goals()[0][3])
        self.assertEqual(target, {"description": "Auckland Half", "value": 1.75, "unit": "h"})

    def test_a_past_date_says_why_and_saves_nothing(self) -> None:
        # GIVEN a date that has passed
        # WHEN the person taps Save
        status, body = self.request("POST", "/api/welcome/goal", HALF | {"date": "2026-11-01"})

        # THEN the check's own words come back and nothing changes
        self.assertEqual(status, 422)
        self.assertEqual(
            body["error"], "Use a future YYYY-MM-DD date for a goal, or today or later for a limit."
        )
        self.assertEqual(self.goals(), [])
        self.assertIsNone(self.conn.execute("SELECT 1 FROM journal").fetchone())

    def answer(self, text: str) -> None:
        """Make the fake AI tool reply with this text, as the real one streams its result."""
        event = json.dumps({"type": "result", "subtype": "success", "result": text})
        self.script.write_text(f"print({event!r})\n", encoding="utf-8")

    def first_week(self, day: str = "2026-12-07") -> str:
        easy = {
            "action": "add_session",
            "item": "easy-run",
            "date": day,
            "family": "run",
            "label": "Easy run",
            "parts": [{"part_kind": "run", "duration_s": 1800}],
            "goal_ids": ["auckland-half"],
        }
        plan_version = self.conn.execute("SELECT max(version) FROM journal").fetchone()[0]
        proposal = {
            "plan_version": plan_version,
            "why": "Start easy",
            "sources": [],
            "actions": [easy],
        }
        return f"Here is your first week.\n```json\n{json.dumps(proposal)}\n```"

    def plan(self) -> tuple[int, object]:
        status, started = self.request("POST", "/api/welcome/plan")
        self.assertEqual(status, 200)
        return self.request("GET", f"/api/welcome/plan/{started['run']}")

    def test_no_ai_tool_offers_the_message_and_setup_command_instead(self) -> None:
        # GIVEN no AI tool is connected
        self.connected = False

        # WHEN the last step loads and the person asks for a plan anyway
        _, welcome = self.request("GET", "/api/welcome")
        status, body = self.request("POST", "/api/welcome/plan")

        # THEN the step has the message to copy and the setup command, and no run starts
        self.assertIsNone(welcome["planner"])
        self.assertIn("first training plan", welcome["plan_message"])
        self.assertTrue(welcome["setup_command"].endswith("-m tfs setup"))
        self.assertEqual(status, 409)
        self.assertIsNone(self.conn.execute("SELECT 1 FROM coach_runs").fetchone())

    def test_a_valid_first_week_waits_as_a_suggestion_and_saves_nothing(self) -> None:
        # GIVEN a saved goal and an AI tool that returns a valid first week
        self.request("POST", "/api/welcome/goal", HALF)
        self.answer(self.first_week())

        # WHEN the person taps Build your first plan
        _, run = self.plan()

        # THEN the plan waits as a suggestion and the plan itself is unchanged
        self.assertEqual(run, {"status": "ready", "message": None})
        (suggestion,) = list_open(self.path)
        self.assertEqual(suggestion.changes, ["Add Easy run on Mon 7 Dec"])
        self.assertIsNone(self.conn.execute("SELECT 1 FROM plan_items").fetchone())

    def test_a_failed_or_unchecked_answer_stores_nothing(self) -> None:
        self.request("POST", "/api/welcome/goal", HALF)
        outside_the_week = self.first_week("2026-12-20")
        failing_tool = "import sys; sys.exit(3)\n"
        for case, answer in (
            ("a plan outside the first week", outside_the_week),
            ("prose with no JSON", "Rest well this week."),
            ("the tool fails", None),
        ):
            with self.subTest(case):
                if answer is None:
                    self.script.write_text(failing_tool, encoding="utf-8")
                else:
                    self.answer(answer)

                _, run = self.plan()

                self.assertEqual(run["status"], "failed")
                self.assertTrue(run["message"])
                self.assertEqual(list_open(self.path), [])
