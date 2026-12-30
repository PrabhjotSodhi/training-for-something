"""Phone messages about new workouts and lost connections, and each phone's choices."""

import json
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.test_morning import RFC_KEYS
from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.web import messages
from tfs.web.devices import rename_router

PHONE = "https://web.push.apple.com/one"


class NoticesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "tfs.db"
        self.conn = self.enterContext(closing(connect(self.path)))
        migrate(self.conn)
        # The workouts here have no files behind them.
        self.conn.execute("PRAGMA foreign_keys=OFF")
        self.now = datetime(2026, 3, 3, 12, 0, tzinfo=UTC)
        self.conn.execute(
            "INSERT INTO message_phones (endpoint, p256dh, auth, created_at) VALUES (?, ?, ?, ?)",
            (PHONE, RFC_KEYS.p256dh, RFC_KEYS.auth, "2026-03-03T06:00:00Z"),
        )
        app = FastAPI()
        app.include_router(messages.messages_router(self.path, lambda: self.now))
        app.include_router(rename_router(self.path))
        self.client = self.enterContext(TestClient(app))

    def workout(self, start: str, *copies: str) -> None:
        """Group one run with a record from each app, the way the importer leaves it."""
        self.conn.executescript("DELETE FROM session_group_members; DELETE FROM session_groups;")
        chosen = {
            "label": {"value": "Easy run"},
            "distance_m": {"value": 8210},
            "duration_s": {"value": 2760},
            "avg_hr": {"value": 141.6},
        }
        self.conn.execute(
            "INSERT INTO session_groups VALUES (?, ?, 'run', ?, ?)",
            (min(copies), start[:10], start, json.dumps(chosen)),
        )
        self.conn.executemany(
            "INSERT INTO session_group_members VALUES (?, ?)",
            [(min(copies), copy) for copy in copies],
        )

    def source(self, contact: str, *, enabled: int = 1, error: str | None = None) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO sources (connector, enabled, last_contact_at, last_error)"
            " VALUES ('garmin', ?, ?, ?)",
            (enabled, contact, error),
        )

    def sent(self, status: int = 201, awake_for: timedelta = timedelta(hours=2)) -> list[str]:
        """Run one tick and return the title of each message."""
        texts = []

        def encrypt(text: bytes, keys: messages.Keys) -> bytes:
            texts.append(json.loads(text))
            return text

        with (
            patch.object(messages, "encrypt", encrypt),
            patch.object(messages, "_post", lambda *_: status),
        ):
            messages.send_due(self.path, self.now, awake_for=awake_for)
        self.texts = texts
        return [text["title"] for text in texts]

    def test_a_new_workout_is_told_once_even_when_a_second_app_sends_it(self) -> None:
        self.workout("2026-03-03T10:00:00Z", "b")
        self.assertEqual(self.sent(), ["Easy run synced"])
        self.assertEqual(self.texts[0]["body"], "8.2 km · 46 min · 142 bpm")
        self.assertEqual(self.texts[0]["hash"], "#training/b")
        # WHEN a second app's copy joins it and changes the workout's id
        self.workout("2026-03-03T10:00:00Z", "a", "b")
        self.assertEqual(self.sent(), [])

    def test_a_workout_from_before_notifications_were_on_is_not_news(self) -> None:
        self.workout("2026-03-03T05:00:00Z", "a")
        self.assertEqual(self.sent(), [])

    def test_a_failed_send_tries_again(self) -> None:
        self.workout("2026-03-03T10:00:00Z", "a")
        self.assertEqual(self.sent(500), ["Easy run synced"])
        self.assertEqual(self.sent(), ["Easy run synced"])

    def test_a_quiet_app_is_told_once_each_time(self) -> None:
        self.source("2026-02-28T09:00:00Z")
        # A computer that just woke has not heard from any app yet.
        self.assertEqual(self.sent(awake_for=timedelta(minutes=5)), [])
        self.assertEqual(self.sent(), ["Garmin stopped syncing"])
        self.assertEqual(self.texts[0]["body"], "It last synced on 28 Feb.")
        self.assertEqual(self.sent(), [])
        # WHEN it comes back and stops again
        self.source("2026-03-04T09:00:00Z")
        self.now += timedelta(days=4)
        self.assertEqual(self.sent(), ["Garmin stopped syncing"])

    def test_a_lost_sign_in_is_told_and_a_disconnected_app_is_not(self) -> None:
        self.source("2026-03-03T09:00:00Z", error="auth_failed")
        self.now = self.now.replace(hour=22)
        self.assertEqual(self.sent(), [])
        self.now += timedelta(hours=11)
        self.assertEqual(self.sent(), ["Garmin needs you to sign in again"])
        self.source("2026-03-03T10:00:00Z", enabled=0, error="auth_failed")
        self.assertEqual(self.sent(), [])

    def test_a_phone_gets_only_the_messages_it_wants(self) -> None:
        self.workout("2026-03-03T10:00:00Z", "a")
        self.source("2026-02-28T09:00:00Z")
        choices = self.client.post(
            "/api/messages/choices", json={"endpoint": PHONE, "workouts": False}
        )
        self.assertEqual(choices.json(), {"morning": True, "workouts": False, "problems": True})
        self.assertEqual(self.sent(), ["Garmin stopped syncing"])
        unknown = self.client.post("/api/messages/choices", json={"endpoint": "https://other"})
        self.assertEqual(unknown.status_code, 404)

    def test_an_empty_name_brings_back_the_devices_own(self) -> None:
        self.conn.execute(
            "INSERT INTO tailscale_devices VALUES"
            " ('n1', 'iphone-15', 'iOS', '100.64.0.1', '2026-03-03T09:00:00Z', NULL, NULL)"
        )
        for typed, saved in ((" Gym phone ", "Gym phone"), ("  ", None)):
            answer = self.client.post("/api/devices/n1/rename", json={"name": typed})
            self.assertEqual(answer.status_code, 200)
            row = self.conn.execute("SELECT given_name FROM tailscale_devices").fetchone()
            self.assertEqual(row[0], saved)
        missing = self.client.post("/api/devices/n2/rename", json={"name": "x"})
        self.assertEqual(missing.status_code, 404)


if __name__ == "__main__":
    unittest.main()
