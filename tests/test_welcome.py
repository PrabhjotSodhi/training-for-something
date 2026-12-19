import http.client
import json
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from tests.helpers import insert_file, insert_workout
from tfs import config
from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.providers import claude_code
from tfs.web.overview import read_overview
from tfs.web.proposals import list_open, proposals_router
from tfs.web.server import make_server
from tfs.web.welcome import _planner_connected, welcome_router

ZONE = timezone(timedelta(hours=13))
NOW = datetime(2026, 12, 5, 8, 30, tzinfo=ZONE)
MARATHON = {"type": "Race", "sentence": "Auckland Marathon in June", "colour": "blue"}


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
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            routers=[router, proposals_router(self.path, lambda: NOW)],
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

    def answer(self, text: str) -> None:
        """Make the fake AI tool reply with this text, as the real one streams its result."""
        event = json.dumps({"type": "result", "subtype": "success", "result": text})
        self.script.write_text(f"print({event!r})\n", encoding="utf-8")

    def first_plan(self, day: str = "2026-12-07", forecast_for: str | None = None) -> str:
        goal = {
            "action": "set_goal",
            "item": "auckland-marathon",
            "type": "Race",
            "date": "2027-06-20",
            "target": {"description": "Auckland Marathon"},
        }
        easy = {
            "action": "add_session",
            "item": "easy-run",
            "date": day,
            "family": "run",
            "label": "Easy run",
            "parts": [{"part_kind": "run", "duration_s": 1800}],
            "goal_ids": ["auckland-marathon"],
        }
        strength = easy | {
            "item": "strength",
            "date": "2026-12-09",
            "family": "strength",
            "label": "Full body strength",
            "parts": [{"part_kind": "strength", "duration_s": 2700}],
        }
        proposal = {
            "plan_version": 0,
            "why": "Start easy",
            "sources": [],
            "actions": [goal, easy, strength],
        }
        if forecast_for:
            forecast = {
                "action": "set_forecast",
                "item": forecast_for,
                "low": 225,
                "high": 245,
                "unit": "min",
                "method": "Recent long runs",
            }
            proposal["actions"].insert(1, forecast)
        return f"Here is your first plan.\n```json\n{json.dumps(proposal)}\n```"

    def plan(self, request: dict = MARATHON) -> tuple[int, dict]:
        status, started = self.request("POST", "/api/welcome/plan", request)
        self.assertEqual(status, 200)
        return started["run"], self.request("GET", f"/api/welcome/plan/{started['run']}")[1]

    def test_a_goal_in_words_comes_back_as_a_plan_and_save_stores_it(self) -> None:
        # GIVEN an AI tool that looks up the race and returns a goal and a first week
        self.answer(self.first_plan())

        # WHEN the person picks Race, writes "Auckland Marathon in June" and the run ends
        run, status = self.plan()

        # THEN the plan shows as a goal with its week, and nothing is saved yet
        question = self.conn.execute("SELECT question FROM coach_runs").fetchone()[0]
        self.assertIn("Auckland Marathon in June", question)
        self.assertEqual(status["status"], "ready")
        self.assertEqual(
            status["plan"],
            {
                "why": "Start easy",
                "goal": "Auckland Marathon",
                "goal_date": "2027-06-20",
                "sessions": [
                    {"date": "2026-12-07", "label": "Easy run", "family": "run", "minutes": 30},
                    {
                        "date": "2026-12-09",
                        "label": "Full body strength",
                        "family": "strength",
                        "minutes": 45,
                    },
                ],
            },
        )
        self.assertIsNone(self.conn.execute("SELECT 1 FROM goals").fetchone())
        (suggestion,) = list_open(self.path)
        self.assertEqual(
            [(row.kind, row.label, row.day) for row in suggestion.changes],
            [
                ("goal", "Auckland Marathon", "Sun 20 Jun"),
                ("add", "Easy run", "Mon 7 Dec"),
                ("add", "Full body strength", "Wed 9 Dec"),
            ],
        )

        # WHEN the person taps Save
        saved, _ = self.request("POST", f"/api/proposals/{run}/save")

        # THEN the goal and both sessions are saved, and the plate takes the tile's colour
        self.assertEqual(saved, 200)
        ((goal_id, goal_date),) = self.conn.execute("SELECT id, local_date FROM goals")
        self.assertEqual((goal_id, goal_date), ("auckland-marathon", "2027-06-20"))
        self.assertEqual(self.conn.execute("SELECT count(*) FROM plan_items").fetchone()[0], 2)
        plate = read_overview(self.path, NOW).plate
        self.assertEqual((plate.goal_id, plate.colour), ("auckland-marathon", "blue"))

    def test_a_forecast_for_the_new_goal_is_saved_with_the_goal_and_week(self) -> None:
        # GIVEN an AI tool that returns a goal, a forecast for it and a first week
        self.answer(self.first_plan(forecast_for="auckland-marathon"))
        run, status = self.plan()
        self.assertEqual(status["status"], "ready")

        # WHEN the person taps Save
        saved, _ = self.request("POST", f"/api/proposals/{run}/save")

        # THEN the goal, its forecast and both sessions are saved
        self.assertEqual(saved, 200)
        self.assertEqual(
            self.conn.execute("SELECT id FROM goals").fetchone()[0], "auckland-marathon"
        )
        forecasts = self.conn.execute("SELECT goal_id, low, high, unit FROM coach_forecasts")
        self.assertEqual(
            [tuple(row) for row in forecasts], [("auckland-marathon", 225, 245, "min")]
        )
        self.assertEqual(self.conn.execute("SELECT count(*) FROM plan_items").fetchone()[0], 2)

    def test_the_plan_waits_for_a_connected_app_until_asked_to_build_without_it(self) -> None:
        # GIVEN Garmin is connected and has sent no data yet
        self.conn.execute("INSERT INTO sources (connector, enabled) VALUES ('garmin', 1)")
        self.conn.commit()
        self.answer(self.first_plan())

        # WHEN the goal step asks for the plan
        status, started = self.request("POST", "/api/welcome/plan", MARATHON)

        # THEN no run starts and the step names the app it waits for
        self.assertEqual((status, started), (200, {"run": None, "waiting_for": ["Garmin"]}))
        self.assertIsNone(self.conn.execute("SELECT 1 FROM coach_runs").fetchone())

        # WHEN the person taps Build without my data
        _, status = self.plan(MARATHON | {"wait_for_data": False})

        # THEN the run starts at once
        self.assertEqual(status["status"], "ready")

    def test_the_first_week_uses_the_full_brief_and_keeps_edits_separate(self) -> None:
        self.answer(self.first_plan())
        brief = "First 10K. Short mornings before work. Sundays free, no Fridays."
        first, _ = self.plan(MARATHON | {"sentence": brief})
        question = self.conn.execute(
            "SELECT question FROM coach_runs WHERE id=?", (first,)
        ).fetchone()[0]
        self.assertIn(brief, question)
        self.assertIn("availability", question)
        self.assertIn("official schedule", question)
        self.assertIn("do not guess", question)
        second, _ = self.plan(MARATHON | {"sentence": brief + " Keep Monday free too."})
        self.assertNotEqual(first, second)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM plan_items").fetchone()[0], 0)

    def test_history_counts_local_days_without_overriding_availability(self) -> None:
        self.answer(self.first_plan())
        brief = MARATHON | {"sentence": "No Fridays. Up to 30 minutes on Wednesdays."}
        first, _ = self.plan(brief)
        insert_file(self.conn, 1, "2026-12-05T00:00:00Z")
        for key, day, minutes in [
            ("old", "2026-10-23", 100),
            ("run", "2026-11-27", 20),
            ("lift", "2026-11-27", 60),
            ("other", "2026-12-04", 40),
            ("today", "2026-12-05", 200),
            ("future", "2026-12-06", 200),
        ]:
            insert_workout(self.conn, key, "invented", start=f"{day}T08:00:00Z", end=None)
            chosen = {
                "duration_s": {"value": minutes * 60, "record_id": key},
                "label": {"value": "Hidden title", "record_id": key},
            }
            self.conn.execute(
                "INSERT INTO session_groups VALUES (?, ?, 'run', ?, ?)",
                (key, day, f"{day}T08:00:00Z", json.dumps(chosen)),
            )
            self.conn.execute("INSERT INTO session_group_members VALUES (?, ?)", (key, key))
        self.conn.commit()

        run, _ = self.plan(brief)
        self.assertNotEqual(run, first)
        question = self.conn.execute(
            "SELECT question FROM coach_runs WHERE id=?", (run,)
        ).fetchone()[0]
        self.assertIn("Friday: 2", question)
        self.assertIn("median session 40 min", question)
        self.assertIn(brief["sentence"], question)
        self.assertIn("take priority over history", question)
        self.assertNotIn("Hidden title", question)
        self.assertNotIn("Saturday:", question)
        self.assertNotIn("Sunday:", question)
        self.assertEqual(self.plan(brief)[0], run)
        self.assertIsNone(self.conn.execute("SELECT 1 FROM plan_items").fetchone())

    def test_preferred_days_go_to_the_planner_and_change_the_draft(self) -> None:
        self.answer(self.first_plan())
        first, _ = self.plan()
        self.assertEqual(first, self.plan(MARATHON | {"days": []})[0])
        choice = MARATHON | {"days": ["Monday", "Wednesday"]}
        run, _ = self.plan(choice)
        self.assertNotEqual(first, run)
        question = self.conn.execute(
            "SELECT question FROM coach_runs WHERE id=?", (run,)
        ).fetchone()
        self.assertIn("Monday, Wednesday", question[0])
        self.assertEqual(run, self.plan(choice)[0])
        self.assertNotEqual(run, self.plan(MARATHON | {"days": ["Friday"]})[0])
        status, _ = self.request("POST", "/api/welcome/plan", MARATHON | {"days": ["invalid"]})
        self.assertEqual(status, 422)

    def test_the_plan_is_kept_until_the_goal_connections_or_data_change(self) -> None:
        # GIVEN a first plan is ready
        self.answer(self.first_plan())
        first, _ = self.plan()

        # WHEN the person goes back and forward with nothing changed
        again, status = self.plan()

        # THEN the same plan shows and the AI tool is not asked again
        self.assertEqual((again, status["status"]), (first, "ready"))
        self.assertEqual(self.conn.execute("SELECT count(*) FROM coach_runs").fetchone()[0], 1)

        # WHEN the goal changes, then an app connects, then that app sends data
        runs = {first, self.plan(MARATHON | {"sentence": "Auckland Half in June"})[0]}
        self.conn.execute("INSERT INTO sources (connector, enabled) VALUES ('hevy', 1)")
        self.conn.commit()
        runs.add(self.plan(MARATHON | {"wait_for_data": False})[0])
        self.conn.execute("UPDATE sources SET last_received_at = '2026-12-04T19:31:00Z'")
        self.conn.commit()
        runs.add(self.plan()[0])

        # THEN each change starts a new run
        self.assertEqual(len(runs), 4)

    def test_no_ai_tool_starts_no_run(self) -> None:
        # GIVEN no AI tool is connected
        self.connected = False

        # WHEN the goal step asks for the plan
        status, _ = self.request("POST", "/api/welcome/plan", MARATHON)

        # THEN no run starts, so the screen offers the message to copy
        self.assertEqual(status, 409)
        self.assertIsNone(self.conn.execute("SELECT 1 FROM coach_runs").fetchone())

    def test_a_failed_or_unchecked_answer_stores_nothing(self) -> None:
        failing_tool = "import sys; sys.exit(3)\n"
        for case, answer in (
            ("a session outside the first week", self.first_plan("2026-12-20")),
            ("a forecast for another goal", self.first_plan(forecast_for="sydney-marathon")),
            ("prose with no JSON", "Rest well this week."),
            ("the tool fails", None),
        ):
            with self.subTest(case):
                # GIVEN an AI tool that fails or answers with a plan TFS cannot accept
                if answer is None:
                    self.script.write_text(failing_tool, encoding="utf-8")
                else:
                    self.answer(answer)

                # WHEN the run ends
                _, status = self.plan()

                # THEN the step says it failed and no suggestion is stored
                self.assertEqual(status["status"], "failed")
                self.assertTrue(status["message"])
                self.assertEqual(list_open(self.path), [])


class PlannerCheckTest(unittest.TestCase):
    def test_starting_a_plan_checks_only_the_planner(self) -> None:
        with (
            patch("tfs.providers.find", return_value="tool") as find,
            patch("tfs.providers.is_connected", return_value=True) as check,
            patch("tfs.providers.detect", side_effect=AssertionError("unrelated tools")),
        ):
            self.assertTrue(_planner_connected())
            find.assert_called_once()
            self.assertEqual(find.call_args.args[0].label, claude_code.LABEL)
            check.assert_called_once_with("tool", find.call_args.args[0], Path.home())

    def test_missing_planner_needs_no_connection_check(self) -> None:
        with (
            patch("tfs.providers.find", return_value=None),
            patch("tfs.providers.is_connected") as check,
            patch("tfs.providers.detect", side_effect=AssertionError("unrelated tools")),
        ):
            self.assertFalse(_planner_connected())
            check.assert_not_called()
