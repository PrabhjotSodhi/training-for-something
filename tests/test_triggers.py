import json
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.providers import claude_code
from tfs.providers.briefing import briefing
from tfs.scheduling import triggers


class MissedSessionTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "tfs.db"
        self.conn = self.enterContext(closing(connect(self.path)))
        migrate(self.conn)
        self.zone = timezone(timedelta(hours=12))
        self.now = datetime(2026, 3, 3, 8, 1, tzinfo=self.zone)
        self.conn.execute(
            "INSERT INTO journal VALUES (1, 'plan', '{}', '{}', 'chat', '2026-02-01T00:00:00Z', 1)"
        )
        self.conn.execute(
            "INSERT INTO plan_items (id, version, plan_version, local_date, family, label, why)"
            " VALUES ('practice', 1, 1, '2026-03-02', 'run', 'Practice', 'Training')"
        )
        self.conn.execute(
            "INSERT INTO files (sha256, arrival_seq, connector, format, ext, size_bytes, received_at, status)"
            " VALUES ('f', 1, 'watch', 'json', 'json', 1, '2026-03-02T00:00:00Z', 'ok')"
        )
        self.conn.executemany(
            "INSERT INTO sources (connector, last_contact_at) VALUES (?, '2026-03-02T20:00:00Z')",
            [("watch",), ("tracker",)],
        )
        self.workout("watch", "run")
        self.workout("tracker", "strength")
        self.move = {"action": "move_session", "item": "practice", "to": "2026-03-04"}
        self.proposal = {"plan_version": 1, "why": "Recover", "sources": [], "actions": [self.move]}
        self.script = folder / "fake.py"
        self.enterContext(patch.object(claude_code, "_PROGRAM", (sys.executable, str(self.script))))
        self.answer(self.proposal)

    def workout(self, source: str, family: str | None, day: str = "2026-02-20") -> None:
        self.conn.execute(
            "INSERT INTO source_records (id, connector, stream, key, kind, revision_at,"
            " arrival_seq, file_sha256, reader_version, start_utc, local_date, family, values_json)"
            " VALUES (?, ?, 'workouts', ?, 'session', ?, 1, 'f', '1', ?, ?, ?, '{}')",
            (source + day, source, day, day + "T00:00:00Z", day + "T00:00:00Z", day, family),
        )

    def answer(self, proposal: dict | None) -> None:
        answer = "Rest." if proposal is None else f"Review:\n```json\n{json.dumps(proposal)}\n```"
        event = json.dumps({"type": "result", "subtype": "success", "result": answer})
        self.script.write_text(f"print({event!r})\n", encoding="utf-8")

    def check(self) -> bool:
        review = triggers.claim(self.path, self.now, tz=self.zone)
        if review is None:
            return False
        review()
        return True

    def test_review_is_pending_once_and_the_next_briefing_includes_it(self) -> None:
        # GIVEN all running sources have synced since local midnight
        # WHEN the worker checks twice using fresh connections
        self.assertTrue(self.check())
        self.assertFalse(self.check())
        # THEN one completed run produced a checked preview without changing the plan
        (run,) = self.conn.execute("SELECT id, status FROM coach_runs").fetchall()
        self.assertEqual(run["status"], "done")
        (row,) = self.conn.execute("SELECT * FROM pending_proposals").fetchall()
        self.assertEqual(
            (row["item_id"], row["item_version"], row["coach_run_id"]), ("practice", 1, run["id"])
        )
        self.assertEqual(json.loads(row["proposal_json"])["actions"], [self.move])
        self.assertEqual(json.loads(row["preview_json"])["items"][0]["local_date"], "2026-03-04")
        pending = json.loads(briefing(self.path, self.now.date()))["pending_proposals"]
        self.assertEqual([entry["proposal"]["actions"] for entry in pending], [[self.move]])
        self.assertEqual(
            self.conn.execute("SELECT local_date FROM plan_items").fetchone()[0], "2026-03-02"
        )
        self.assertEqual(self.conn.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)

    def test_a_resolved_suggestion_leaves_the_briefing_and_is_not_reviewed_again(self) -> None:
        # GIVEN one pending suggestion
        self.assertTrue(self.check())
        for resolution in ("saved", "dismissed", "stale"):
            with self.subTest(resolution=resolution):
                # WHEN the person resolves it
                self.conn.execute(
                    "UPDATE pending_proposals SET resolution=?, resolved_at='2026-03-03T00:00:00Z'",
                    (resolution,),
                )
                # THEN the briefing omits it and the same item version is not reviewed again
                pending = json.loads(briefing(self.path, self.now.date()))["pending_proposals"]
                self.assertEqual(pending, [])
                self.assertFalse(self.check())

    def test_waits_for_every_running_source_then_checks_again(self) -> None:
        # GIVEN a lifting source and two running sources, one last synced before local midnight
        self.conn.execute("INSERT INTO sources (connector) VALUES ('shoes')")
        self.workout("shoes", "run")
        self.conn.execute(
            "UPDATE sources SET last_contact_at='2026-03-02T11:59:00Z' WHERE connector='watch'"
        )
        self.assertFalse(self.check())
        self.conn.execute(
            "UPDATE sources SET last_contact_at='2026-03-02T22:00:00Z' WHERE connector='watch'"
        )
        self.now += timedelta(hours=2)
        self.assertFalse(self.check())
        # WHEN the second running source syncs, a stale lifting source does not hold up the run
        self.conn.execute("UPDATE sources SET last_contact_at=NULL WHERE connector='tracker'")
        self.conn.execute(
            "UPDATE sources SET last_contact_at='2026-03-02T22:00:00Z' WHERE connector='shoes'"
        )
        # THEN the next check starts the review
        self.assertTrue(self.check())

    def test_fallback_needs_recent_history_and_a_known_family_on_the_day(self) -> None:
        # GIVEN no enabled source recorded a recent workout
        self.conn.execute("UPDATE sources SET enabled=0 WHERE connector='watch'")
        self.conn.execute(
            "UPDATE source_records SET local_date='2026-01-30' WHERE connector='tracker'"
        )
        self.assertFalse(self.check())
        # WHEN a source recorded a different sport inside the window and an unknown sport on the day
        self.workout("tracker", "strength", "2026-01-31")
        self.workout("tracker", None, "2026-03-02")
        self.assertFalse(self.check())
        # THEN removing the unknown workout lets the fallback source confirm the miss
        self.conn.execute("DELETE FROM source_records WHERE family IS NULL")
        self.assertTrue(self.check())

    def test_done_skipped_and_matched_items_do_not_start_a_run(self) -> None:
        # GIVEN a session the user marked done or skipped
        for status in ("done", "skipped"):
            self.conn.execute("UPDATE plan_items SET status=?", (status,))
            self.assertFalse(self.check())
        # WHEN a sent session has a workout match
        self.conn.execute("UPDATE plan_items SET status='sent'")
        self.conn.execute(
            "INSERT INTO session_groups VALUES ('g','2026-03-02','run','2026-03-02T00:00:00Z','{}')"
        )
        self.conn.execute("INSERT INTO plan_matches VALUES ('practice','g','date_family')")
        # THEN no review starts
        self.assertFalse(self.check())
        self.assertEqual(self.conn.execute("SELECT count(*) FROM coach_runs").fetchone()[0], 0)

    def test_a_rest_day_is_never_missed(self) -> None:
        # GIVEN yesterday was a planned rest day
        self.conn.execute("UPDATE plan_items SET family='rest'")
        # WHEN the trigger checks
        # THEN no review starts
        self.assertFalse(self.check())

    def test_sessions_older_than_a_week_are_not_reviewed(self) -> None:
        # GIVEN the missed session was eight days ago and every source has synced
        self.now += timedelta(days=7)
        self.conn.execute("UPDATE sources SET last_contact_at='2026-03-09T20:00:00Z'")
        # WHEN the trigger checks
        # THEN no review starts
        self.assertFalse(self.check())

    def test_a_late_completion_during_review_leaves_only_the_coach_answer(self) -> None:
        # GIVEN one missed session under review and a second one due
        review = triggers.claim(self.path, self.now, tz=self.zone)
        self.assertIsNotNone(review)
        self.conn.execute(
            "INSERT INTO plan_items (id, version, plan_version, local_date, family, label, why)"
            " VALUES ('second', 1, 1, '2026-03-02', 'run', 'Practice', 'Training')"
        )
        self.assertIsNone(triggers.claim(self.path, self.now, tz=self.zone))
        # WHEN the user marks the first item done before its answer arrives
        self.conn.execute("UPDATE plan_items SET status='done' WHERE id='practice'")
        review()
        # THEN the answer survives, its proposal does not, and another review can start
        self.assertEqual(self.conn.execute("SELECT status FROM coach_runs").fetchone()[0], "done")
        self.assertEqual(
            self.conn.execute("SELECT count(*) FROM pending_proposals").fetchone()[0], 0
        )
        self.assertTrue(self.check())

    def test_invalid_answers_leave_only_the_run_for_each_version(self) -> None:
        # GIVEN answers without a proposal, stale previews or actions outside the rule
        for version, proposal in enumerate(
            [
                None,
                {**self.proposal, "plan_version": 0},
                {**self.proposal, "actions": [{"action": "mark_done", "item": "practice"}]},
                {**self.proposal, "actions": [{**self.move, "to": "2026-03-09"}]},
            ],
            start=1,
        ):
            with self.subTest(version=version):
                self.conn.execute("UPDATE plan_items SET version=?", (version,))
                self.answer(proposal)
                # WHEN a new item version is reviewed
                self.assertTrue(self.check())
                # THEN the run is stored without a pending proposal or another attempt
                self.assertFalse(self.check())
                self.assertEqual(
                    self.conn.execute("SELECT count(*) FROM coach_runs").fetchone()[0], version
                )
                self.assertEqual(
                    self.conn.execute("SELECT count(*) FROM pending_proposals").fetchone()[0], 0
                )
