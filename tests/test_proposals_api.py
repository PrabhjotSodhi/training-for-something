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
NOW = datetime(2026, 3, 3, 8, 1, tzinfo=ZONE)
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

    def request(self, method: str, path: str) -> tuple[int, object]:
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            headers = {"Origin": f"http://{config.SCREEN_HOST}:{self.port}", "X-TFS-Write": "1"}
            c.request(method, path, headers=headers)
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
                        },
                        {
                            "kind": "change",
                            "label": "Easy run",
                            "day": "Wed 4 Mar",
                            "was_label": "Tempo run",
                            "was_day": None,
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
        self.assertEqual(
            (status, listed[0]["changes"]),
            (
                200,
                [
                    {
                        "kind": "add",
                        "label": "Easy run",
                        "day": "Thu 5 Mar",
                        "was_label": None,
                        "was_day": None,
                    }
                ],
            ),
        )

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
