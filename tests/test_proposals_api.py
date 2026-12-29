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
from tfs.proposals import apply
from tfs.providers import claude_code
from tfs.providers.briefing import briefing
from tfs.scheduling import triggers
from tfs.web.proposals import proposals_router
from tfs.web.server import make_server

ZONE = timezone(timedelta(hours=12))
NOW = datetime(2026, 3, 3, 9, 1, tzinfo=ZONE)
MOVE = {"action": "move_session", "item": "practice", "to": "2026-03-04"}


class ProposalsApiTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "tfs.db"
        self.conn = self.enterContext(closing(connect(self.path)))
        migrate(self.conn)
        self.conn.execute(
            "INSERT INTO journal VALUES (1, 'plan', '{}', '{}', 'chat', '2026-02-01T00:00:00Z', 1)"
        )
        self.conn.execute(
            "INSERT INTO plan_items (id, version, plan_version, local_date, family, label, why)"
            " VALUES ('practice', 1, 1, '2026-03-02', 'run', 'Tempo run', 'Training')"
        )
        self.conn.execute(
            "INSERT INTO files (sha256, arrival_seq, connector, format, ext, size_bytes,"
            " received_at, status) VALUES ('f', 1, 'watch', 'json', 'json', 1,"
            " '2026-03-02T00:00:00Z', 'ok')"
        )
        self.conn.execute(
            "INSERT INTO sources (connector, last_contact_at) VALUES ('watch', '2026-03-02T20:00:00Z')"
        )
        self.conn.execute(
            "INSERT INTO source_records (id, connector, stream, key, kind, revision_at,"
            " arrival_seq, file_sha256, reader_version, start_utc, local_date, family, values_json)"
            " VALUES ('w', 'watch', 'workouts', 'w', 'session', '2026-02-20T00:00:00Z', 1, 'f',"
            " '1', '2026-02-20T00:00:00Z', '2026-02-20', 'run', '{}')"
        )
        self.script = folder / "fake.py"
        self.enterContext(patch.object(claude_code, "_PROGRAM", (sys.executable, str(self.script))))
        server = make_server(
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            routers=[proposals_router(self.path, lambda: NOW)],
        )
        server.start()
        self.addCleanup(server.stop)
        self.port = server.sock.getsockname()[1]

    def suggest(self, *actions: dict) -> int:
        """Let the missed-session review store one suggestion, as the scheduler does."""
        proposal = {"plan_version": 1, "why": "Recover first", "sources": [], "actions": actions}
        answer = f"Review:\n```json\n{json.dumps(proposal)}\n```"
        event = json.dumps({"type": "result", "subtype": "success", "result": answer})
        self.script.write_text(f"print({event!r})\n", encoding="utf-8")
        review = triggers.claim(self.path, NOW, tz=ZONE)
        self.assertIsNotNone(review)
        review()
        return self.conn.execute("SELECT coach_run_id FROM pending_proposals").fetchone()[0]

    def request(self, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            headers = {"Origin": f"http://{config.SCREEN_HOST}:{self.port}", "X-TFS-Write": "1"}
            if body is not None:
                headers["Content-Type"] = "application/json"
            c.request(method, path, json.dumps(body) if body is not None else None, headers)
            response = c.getresponse()
            return response.status, json.loads(response.read())

    def resolution(self, suggestion: int) -> str | None:
        return self.conn.execute(
            "SELECT resolution FROM pending_proposals WHERE coach_run_id=?", (suggestion,)
        ).fetchone()[0]

    def plan(self) -> list[tuple]:
        return [tuple(row) for row in self.conn.execute("SELECT * FROM plan_items")]

    def test_save_moves_the_session_and_the_card_is_gone_on_reload(self):
        # GIVEN one open suggestion to move and rename a session
        rename = {"action": "change_session", "item": "practice", "label": "Easy run"}
        suggestion = self.suggest(MOVE, rename)
        status, listed = self.request("GET", "/api/proposals")
        self.assertEqual(status, 200)
        self.assertEqual(
            listed,
            [
                {
                    "id": suggestion,
                    "created_at": listed[0]["created_at"],
                    "why": "Recover first",
                    "changes": [
                        {
                            "kind": "move",
                            "label": "Tempo run",
                            "day": "Wed 4 Mar",
                            "was_label": None,
                            "was_day": "Mon 2 Mar",
                            "family": "run",
                            "distance_m": None,
                            "was_distance_m": None,
                            "duration_s": None,
                            "was_duration_s": None,
                            "sets": None,
                            "was_sets": None,
                            "apps": [],
                        },
                        {
                            "kind": "change",
                            "label": "Easy run",
                            "day": "Wed 4 Mar",
                            "was_label": "Tempo run",
                            "was_day": None,
                            "family": "run",
                            "distance_m": None,
                            "was_distance_m": None,
                            "duration_s": None,
                            "was_duration_s": None,
                            "sets": None,
                            "was_sets": None,
                            "apps": [],
                        },
                    ],
                    "apps": [],
                    "sources": [],
                }
            ],
        )
        # WHEN the person taps Save
        status, body = self.request("POST", f"/api/proposals/{suggestion}/save")
        # THEN the session moves, the screen approval is journalled and the card is gone
        self.assertEqual((status, body), (200, {"ok": True}))
        date = self.conn.execute("SELECT local_date FROM plan_items").fetchone()[0]
        self.assertEqual(date, "2026-03-04")
        approvals = self.conn.execute("SELECT approved_by FROM journal ORDER BY version").fetchall()
        self.assertEqual([row[0] for row in approvals], ["chat", "screen"])
        self.assertEqual(self.resolution(suggestion), "saved")
        self.assertEqual(self.request("GET", "/api/proposals"), (200, []))
        self.assertEqual(self.request("POST", f"/api/proposals/{suggestion}/save")[0], 404)

    def test_a_session_added_then_moved_shows_one_add_line(self):
        # GIVEN a suggestion that adds a session and then moves it
        add = {
            "action": "add_session",
            "item": "easy",
            "date": "2026-03-04",
            "family": "run",
            "label": "Easy run",
            "parts": [{"part_kind": "run", "duration_s": 1800}],
        }
        self.suggest(add, {"action": "move_session", "item": "easy", "to": "2026-03-05"})
        # WHEN the dashboard lists suggestions
        status, listed = self.request("GET", "/api/proposals")
        # THEN the card shows the session where it ends up
        rows = [(row["kind"], row["label"], row["day"]) for row in listed[0]["changes"]]
        self.assertEqual((status, rows), (200, [("add", "Easy run", "Thu 5 Mar")]))

    def test_dropping_a_change_after_an_add_then_move_drops_the_right_one(self):
        # GIVEN a suggestion that adds a session, moves it, then moves practice
        add = {
            "action": "add_session",
            "item": "easy",
            "date": "2026-03-04",
            "family": "run",
            "label": "Easy run",
            "parts": [{"part_kind": "run", "duration_s": 1800}],
        }
        later = {"action": "move_session", "item": "easy", "to": "2026-03-05"}
        suggestion = self.suggest(add, later, MOVE)
        # WHEN the person drops the second line, the practice move, and taps Save
        status, _ = self.request("POST", f"/api/proposals/{suggestion}/save", {"drop": [1]})
        # THEN the added session lands on its final day and practice stays put
        plan = dict(
            self.conn.execute(
                "SELECT id, local_date FROM plan_items WHERE id IN ('easy', 'practice')"
            )
        )
        self.assertEqual((status, plan["easy"]), (200, "2026-03-05"))
        self.assertNotEqual(plan["practice"], MOVE["to"])

    def test_each_change_to_one_session_shows_its_own_numbers(self):
        # GIVEN a 14 km run, then a suggestion that moves it and then shortens it to 10 km
        self.conn.execute(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, duration_s, distance_m)"
            " VALUES ('practice', 1, 'main', 4800, 14000)"
        )
        part = {"part_kind": "main", "duration_s": 3600, "distance_m": 10000}
        shorter = {"action": "change_session", "item": "practice", "parts": [part]}
        self.suggest(MOVE, shorter)
        # WHEN the screen lists it
        move, change = self.request("GET", "/api/proposals")[1][0]["changes"]
        # THEN the move keeps 14 km and only the change goes from 14 to 10 km
        numbers = ("distance_m", "was_distance_m", "duration_s", "was_duration_s")
        self.assertEqual([move[key] for key in numbers], [14000, 14000, 4800, 4800])
        self.assertEqual([change[key] for key in numbers], [10000, 14000, 3600, 4800])

    def test_a_shorter_lift_shows_its_working_sets(self):
        self.conn.executemany(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, reps)"
            " VALUES ('practice', ?, ?, 8)",
            enumerate(["warmup", "set", "set", "dropset"], 1),
        )
        parts = [{"part_kind": "warmup", "reps": 8}, {"part_kind": "set", "reps": 8}]
        self.suggest({"action": "change_session", "item": "practice", "parts": parts})
        change = self.request("GET", "/api/proposals")[1][0]["changes"][0]
        self.assertEqual([change["sets"], change["was_sets"]], [1, 3])

    def test_dropping_the_goal_drops_its_forecast_keeps_its_sessions_and_saves(self):
        # GIVEN a first plan: a goal, its forecast, a session for it and a plate showing it
        goal = {
            "action": "set_goal",
            "item": "half",
            "type": "Race",
            "date": "2026-06-01",
            "target": {"description": "Half"},
        }
        forecast = {
            "action": "set_forecast",
            "item": "half",
            "low": 100,
            "high": 110,
            "unit": "min",
            "method": "Recent runs",
        }
        add = {
            "action": "add_session",
            "item": "easy",
            "date": "2026-03-04",
            "family": "run",
            "label": "Easy run",
            "parts": [{"part_kind": "run", "duration_s": 1800}],
            "goal_ids": ["half"],
        }
        plate = {"goal_id": "half", "colour": "blue", "rows": ["sleep_asleep"]}
        layout = {"plate": plate, "cards": []}
        overview = {"action": "set_overview", "item": "overview", "layout": layout}
        # The welcome stores first plans. This puts one in place of a stored review.
        suggestion = self.suggest(MOVE)
        first = {
            "plan_version": 1,
            "why": "First week",
            "sources": [],
            "actions": [goal, forecast, add, overview],
        }
        preview = apply.preview(self.path, first, now=NOW)
        first["delivery_targets"] = preview["delivery_targets"]
        self.conn.execute(
            "UPDATE pending_proposals SET proposal_json=?, preview_json=?",
            (json.dumps(first), json.dumps(preview)),
        )
        # WHEN the screen lists it
        listed = self.request("GET", "/api/proposals")[1][0]["changes"]
        # THEN the forecast shares the goal's row
        self.assertEqual([change["kind"] for change in listed], ["goal", "add"])
        # WHEN the person drops the goal row and taps Save
        status, _ = self.request("POST", f"/api/proposals/{suggestion}/save", {"drop": [0]})
        # THEN the session is saved and no goal or forecast is
        self.assertEqual(status, 200)
        self.assertIn("easy", dict(self.conn.execute("SELECT id, 1 FROM plan_items")))
        self.assertIsNone(self.conn.execute("SELECT 1 FROM goals").fetchone())
        self.assertIsNone(self.conn.execute("SELECT 1 FROM coach_forecasts").fetchone())

    def test_a_forecast_for_a_saved_goal_shows_its_old_and_new_range_and_saves(self):
        # GIVEN a saved goal forecast at 100 to 110 min, and a suggestion to narrow it and move practice
        self.conn.execute(
            "INSERT INTO goals VALUES ('half', 'Race', '2026-06-01', '{\"description\": \"Half\"}')"
        )
        self.conn.execute(
            "INSERT INTO coach_forecasts VALUES"
            " ('half', 100, 110, 'min', 'Recent runs', '[]', '2026-02-01')"
        )
        forecast = {
            "action": "set_forecast",
            "item": "half",
            "low": 95,
            "high": 105,
            "unit": "min",
            "method": "Recent runs",
        }
        suggestion = self.suggest(MOVE)
        proposal = {"plan_version": 1, "why": "Faster", "sources": [], "actions": [forecast, MOVE]}
        preview = apply.preview(self.path, proposal, now=NOW)
        proposal["delivery_targets"] = preview["delivery_targets"]
        self.conn.execute(
            "UPDATE pending_proposals SET proposal_json=?, preview_json=?",
            (json.dumps(proposal), json.dumps(preview)),
        )
        # WHEN the screen lists it
        listed = self.request("GET", "/api/proposals")[1][0]["changes"]
        # THEN the forecast is one goal row with its new range and the old one struck
        rows = [(row["kind"], row["label"], row["day"], row["was_label"]) for row in listed]
        self.assertEqual(rows[0], ("goal", "Half", "95 to 105 min", "100 to 110 min"))
        # WHEN the person drops the move and taps Save
        status, _ = self.request("POST", f"/api/proposals/{suggestion}/save", {"drop": [1]})
        # THEN only the new forecast is saved
        self.assertEqual(status, 200)
        saved = self.conn.execute("SELECT low, high FROM coach_forecasts").fetchall()
        self.assertEqual([tuple(row) for row in saved], [(95, 105)])
        self.assertEqual(self.plan()[0][3], "2026-03-02")

    def test_a_plan_changed_since_the_suggestion_marks_it_stale_and_changes_nothing(self):
        # GIVEN a suggestion, then a plan change saved in chat
        suggestion = self.suggest(MOVE)
        rename = {"action": "change_session", "item": "practice", "label": "Easy run"}
        chat = {"plan_version": 1, "why": "Lighter", "sources": [], "actions": [rename]}
        apply.save(self.path, chat, request_id="chat-1", approved_by="chat", now=NOW)
        before = self.plan()
        # WHEN the person taps Save on the old suggestion
        status, body = self.request("POST", f"/api/proposals/{suggestion}/save")
        # THEN TFS says the plan changed, keeps the plan and marks the suggestion stale
        self.assertEqual(status, 409)
        self.assertEqual(
            body["error"], "Your plan changed since this suggestion. Ask your coach again."
        )
        self.assertEqual(self.plan(), before)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM journal").fetchone()[0], 2)
        self.assertEqual(self.resolution(suggestion), "stale")
        self.assertEqual(self.request("GET", "/api/proposals"), (200, []))

    def test_a_suggestion_for_a_day_that_has_passed_says_so(self):
        # GIVEN a suggestion to move a session to Wed 4 Mar, opened on Fri 6 Mar
        suggestion = self.suggest(MOVE)
        before = self.plan()
        with patch(f"{__name__}.NOW", NOW + timedelta(days=3)):
            # WHEN the person taps Save
            status, body = self.request("POST", f"/api/proposals/{suggestion}/save")
        # THEN TFS names the passed day, keeps the plan and marks the suggestion stale
        self.assertEqual(status, 409)
        self.assertEqual(
            body["error"], "This suggestion uses a day that has passed. Ask your coach again."
        )
        self.assertEqual(self.plan(), before)
        self.assertEqual(self.resolution(suggestion), "stale")

    def test_dismiss_drops_the_suggestion_without_another_review(self):
        # GIVEN one open suggestion
        suggestion = self.suggest(MOVE)
        before = self.plan()
        # WHEN the person taps Dismiss
        status, body = self.request("POST", f"/api/proposals/{suggestion}/dismiss")
        # THEN the plan stays, the coach no longer sees it and the same miss is not reviewed again
        self.assertEqual((status, body), (200, {"ok": True}))
        self.assertEqual(self.resolution(suggestion), "dismissed")
        self.assertEqual(self.plan(), before)
        pending = json.loads(briefing(self.path, NOW.date()))["pending_proposals"]
        self.assertEqual(pending, [])
        self.assertIsNone(triggers.claim(self.path, NOW, tz=ZONE))
        self.assertEqual(self.request("GET", "/api/proposals"), (200, []))
        self.assertEqual(self.request("POST", f"/api/proposals/{suggestion}/dismiss")[0], 404)

    def test_save_queues_the_app_delivery_exactly_as_a_chat_save(self):
        # GIVEN a connected app that receives runs, and a suggestion that moves one
        manifests = {"invented_app": {"label": "Invented App", "sends": ["run"]}}
        self.enterContext(patch("tfs.scheduling.jobs.load_manifests", return_value=manifests))
        self.conn.execute("INSERT INTO sources (connector, enabled) VALUES ('invented_app', 1)")
        suggestion = self.suggest(MOVE)
        self.assertEqual(self.request("GET", "/api/proposals")[1][0]["apps"], ["Invented App"])
        copy_path = self.path.with_name("chat.db")
        with closing(connect(copy_path)) as copy:
            self.conn.backup(copy)
        stored = self.conn.execute("SELECT proposal_json FROM pending_proposals").fetchone()[0]
        # WHEN the screen saves it here and chat saves the same proposal in a copy
        self.assertEqual(self.request("POST", f"/api/proposals/{suggestion}/save")[0], 200)
        apply.save(copy_path, json.loads(stored), request_id="chat", approved_by="chat", now=NOW)
        # THEN both queue the same delivery job
        query = (
            "SELECT item_id, plan_version, connector, payload_json, status, created_at FROM jobs"
        )
        with closing(connect(copy_path)) as copy:
            expected = [tuple(row) for row in copy.execute(query)]
        self.assertEqual([tuple(row) for row in self.conn.execute(query)], expected)
        self.assertEqual(len(expected), 1)

    def test_save_applies_only_the_changes_left_after_a_drop(self):
        # GIVEN an app that receives runs, a 14 km run and a lift, and a suggestion for both
        manifests = {"invented_app": {"label": "Invented App", "sends": ["run"]}}
        self.enterContext(patch("tfs.scheduling.jobs.load_manifests", return_value=manifests))
        self.conn.execute("INSERT INTO sources (connector, enabled) VALUES ('invented_app', 1)")
        self.conn.execute(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, duration_s, distance_m)"
            " VALUES ('practice', 1, 'main', 4800, 14000)"
        )
        self.conn.execute(
            "INSERT INTO plan_items (id, version, plan_version, local_date, family, label, why)"
            " VALUES ('legs', 1, 1, '2026-03-05', 'strength', 'Lower body', 'Training')"
        )
        lighter = {"action": "change_session", "item": "legs", "label": "Light lower body"}
        suggestion = self.suggest(MOVE, lighter)
        run, lift = self.request("GET", "/api/proposals")[1][0]["changes"]
        self.assertEqual(
            (run["family"], run["distance_m"], run["duration_s"], run["apps"]),
            ("run", 14000, 4800, ["Invented App"]),
        )
        self.assertEqual((lift["family"], lift["apps"]), ("strength", []))
        # WHEN the person drops the run move and taps Save
        status, body = self.request("POST", f"/api/proposals/{suggestion}/save", {"drop": [0]})
        # THEN only the lift changes, nothing goes to the app and the suggestion is saved
        self.assertEqual((status, body), (200, {"ok": True}))
        rows = dict(self.conn.execute("SELECT id, local_date || ' ' || label FROM plan_items"))
        self.assertEqual(
            rows, {"practice": "2026-03-02 Tempo run", "legs": "2026-03-05 Light lower body"}
        )
        self.assertEqual(self.conn.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
        self.assertEqual(self.resolution(suggestion), "saved")

    def test_a_save_with_no_change_left_is_refused_and_the_suggestion_stays_open(self):
        # GIVEN a suggestion with one change
        suggestion = self.suggest(MOVE)
        before = self.plan()
        # WHEN the screen drops that change, or names a change that does not exist
        empty = self.request("POST", f"/api/proposals/{suggestion}/save", {"drop": [0]})
        unknown = self.request("POST", f"/api/proposals/{suggestion}/save", {"drop": [3]})
        # THEN TFS refuses both, keeps the plan and leaves the suggestion open
        self.assertEqual((empty[0], empty[1]["error"]), (409, "Keep at least one change to save."))
        self.assertEqual(
            (unknown[0], unknown[1]["error"]), (409, "This suggestion has no such change.")
        )
        self.assertEqual(self.plan(), before)
        self.assertIsNone(self.resolution(suggestion))
