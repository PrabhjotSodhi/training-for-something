import json
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import ec

from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.providers import claude_code
from tfs.scheduling import signals, triggers
from tfs.web import messages
from tfs.web.morning import read_morning

ZONE = timezone(timedelta(hours=12))
TODAY = date(2026, 3, 3)
NORMAL = {"sleep_asleep": (7.5, "h"), "hrv_sdnn": (60, "ms"), "resting_hr": (50, "bpm")}
SPREAD = {"sleep_asleep": 0.5, "hrv_sdnn": 5, "resting_hr": 2}
# The published example from RFC 8291, appendix A.
RFC_KEYS = messages.Keys(
    p256dh="BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
    auth="BTBZMqHH6r4Tts7J_aSIgg",
)
RFC_BODY = (
    "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS"
    "6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qu"
    "lcy4a-fN"
)


class MorningTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "tfs.db"
        self.conn = self.enterContext(closing(connect(self.path)))
        migrate(self.conn)
        self.now = datetime(2026, 3, 3, 7, 0, tzinfo=ZONE)
        self.conn.execute(
            "INSERT INTO journal VALUES (1, 'plan', '{}', '{}', 'chat', '2026-02-01T00:00:00Z', 1)"
        )
        self.conn.executemany(
            "INSERT INTO plan_items (id, version, plan_version, local_date, family, label, why)"
            " VALUES (?, 1, 1, ?, 'run', ?, 'Training')",
            [("long", "2026-03-04", "Long run"), ("tempo", "2026-03-02", "Tempo run")],
        )
        self.conn.execute("UPDATE plan_items SET status='done' WHERE id='tempo'")
        # 30 ordinary nights, a little above and below normal in turn.
        for back in range(1, 31):
            wobble = (-1) ** back * 0.6745
            self.night(TODAY - timedelta(days=back), dict.fromkeys(NORMAL, wobble))
        self.script = folder / "fake.py"
        self.enterContext(patch.object(claude_code, "_PROGRAM", (sys.executable, str(self.script))))
        self.say("Keep the plan as it is.")

    def night(self, day: date, distances: dict[str, float]) -> None:
        """Store a night by how far each number sits from normal, in usual spreads."""
        self.conn.executemany(
            "INSERT OR REPLACE INTO day_facts VALUES (?, ?, ?, ?, 'watch', 'full', '1')",
            [
                (day.isoformat(), name, NORMAL[name][0] + far * SPREAD[name], NORMAL[name][1])
                for name, far in distances.items()
            ],
        )

    def breathing(self, day: date, value: float) -> None:
        self.conn.execute(
            "INSERT INTO day_facts VALUES (?, 'respiratory_rate', ?, 'brpm', 'watch', 'full', '1')",
            (day.isoformat(), value),
        )

    def say(self, answer: str) -> None:
        event = json.dumps({"type": "result", "subtype": "success", "result": answer})
        self.script.write_text(f"print({event!r})\n", encoding="utf-8")

    def suggest_move(self) -> None:
        move = {"action": "move_session", "item": "long", "to": "2026-03-05"}
        proposal = {"plan_version": 1, "why": "Short night.", "sources": [], "actions": [move]}
        self.say(f"Move the long run to Thursday?\n```json\n{json.dumps(proposal)}\n```")

    def load(self, recent: float) -> None:
        """Four usual weeks of strength load, then a week at `recent` times that."""
        self.conn.executemany(
            "INSERT INTO scores VALUES (?, 'load_strength', ?, NULL, NULL, '{}', '1')",
            [
                ((TODAY - timedelta(days=back)).isoformat(), 100 * (recent if back < 7 else 1))
                for back in range(35)
            ],
        )

    def chosen(self, minutes: float, avg_hr: float) -> str:
        values = {"duration_s": minutes * 60, "avg_hr": avg_hr}
        return json.dumps({k: {"value": v, "record_id": "r"} for k, v in values.items()})

    def yesterday(self, minutes: float, avg_hr: float) -> None:
        """Yesterday's tempo run, planned as 60 minutes at 150 bpm."""
        self.conn.execute(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, duration_s, avg_hr)"
            " VALUES ('tempo', 1, 'run', 3600, 150)"
        )
        self.conn.execute(
            "INSERT INTO session_groups VALUES ('g', '2026-03-02', 'run', '2026-03-02T00:00:00Z', ?)",
            (self.chosen(minutes, avg_hr),),
        )
        self.conn.execute(
            "INSERT INTO files (sha256, arrival_seq, connector, format, ext, size_bytes,"
            " received_at, status) VALUES ('f', 1, 'watch', 'json', 'json', 1, '', 'ok')"
        )
        self.conn.execute(
            "INSERT INTO source_records (id, connector, stream, key, kind, revision_at,"
            " arrival_seq, file_sha256, reader_version, start_utc, local_date, family, values_json)"
            " VALUES ('r', 'watch', 'workouts', 'r', 'session', '', 1, 'f', '1',"
            " '2026-03-02T00:00:00Z', '2026-03-02', 'run', '{}')"
        )
        self.conn.execute("INSERT INTO session_group_members VALUES ('g', 'r')")
        self.conn.execute("INSERT INTO plan_matches VALUES ('tempo', 'g', 'date_family')")

    def check(self) -> list[str] | None:
        """Make the check as the scheduler does and return what fired."""
        review = triggers.claim(self.path, self.now, tz=ZONE)
        if review:
            review()
        found = read_morning(self.path, self.now)
        return found and found.fired

    def test_one_slightly_low_number_is_an_ordinary_day_with_no_coach_run(self) -> None:
        # GIVEN a slightly short night with the rest normal
        self.night(TODAY, {"sleep_asleep": -1.4, "hrv_sdnn": 0, "resting_hr": 0})
        # WHEN the morning check runs, THEN nothing fires and no AI is used
        self.assertEqual(self.check(), [])
        self.assertEqual(self.conn.execute("SELECT count(*) FROM coach_runs").fetchone()[0], 0)

    def test_one_very_bad_number_or_two_slightly_bad_ones_is_a_bad_night(self) -> None:
        for night in (
            {"sleep_asleep": -2.5, "hrv_sdnn": 0, "resting_hr": 0},
            {"sleep_asleep": 0, "hrv_sdnn": -1.4, "resting_hr": 1.4},
        ):
            with self.subTest(night=night):
                self.conn.execute("DELETE FROM morning_checks")
                self.night(TODAY, night)
                self.assertEqual(self.check(), ["bad_night"])

    def test_fast_breathing_adds_to_a_slightly_low_number(self) -> None:
        # GIVEN steady breathing before a night with fast breathing and slightly low HRV
        for back in range(1, 43):
            self.breathing(TODAY - timedelta(days=back), 14 + back % 2)
        self.breathing(TODAY, 15.8)
        self.night(TODAY, {"sleep_asleep": 0, "hrv_sdnn": -1.4, "resting_hr": 0})
        # WHEN the morning check runs, THEN the two together are a bad night
        self.assertEqual(self.check(), ["bad_night"])

    def test_waits_for_sleep_until_nine_then_checks_once(self) -> None:
        # GIVEN high load and no sleep data yet
        self.load(1.5)
        for hour, fired in ((5, None), (8, None), (9, ["load"])):
            self.now = self.now.replace(hour=hour)
            self.assertEqual(self.check(), fired)
        # WHEN a bad night arrives later the same day, THEN there is no second check
        self.night(TODAY, dict.fromkeys(NORMAL, -3))
        self.assertIsNone(triggers.claim(self.path, self.now, tz=ZONE))

    def test_waits_while_no_app_has_synced_this_week(self) -> None:
        # GIVEN no sleep, and training that stops 7 days ago
        self.now = self.now.replace(hour=9)
        self.load(0)
        self.assertIsNone(self.check())
        # WHEN this week's workouts are still being read, THEN the check waits for them
        self.conn.execute("DELETE FROM scores")
        self.load(1.5)
        self.conn.execute(
            "INSERT INTO files (sha256, arrival_seq, connector, format, ext, size_bytes,"
            " received_at, status) VALUES ('new', 1, 'watch', 'json', 'json', 1, '', 'new')"
        )
        self.assertIsNone(self.check())
        self.conn.execute("UPDATE files SET status='ok'")
        self.assertEqual(self.check(), ["load"])

    def test_high_load_speaks_up_once_a_week(self) -> None:
        self.load(1.5)
        self.now = self.now.replace(hour=9)
        self.assertEqual(self.check(), ["load"])
        self.now += timedelta(days=1)
        self.assertEqual(self.check(), [])

    def test_a_short_or_hot_session_fires_and_one_on_plan_does_not(self) -> None:
        self.night(TODAY, dict.fromkeys(NORMAL, 0))
        self.yesterday(58, 152)
        for minutes, avg_hr, fired in (
            (58, 152, []),
            (30, 150, ["hard_session"]),
            (60, 165, ["hard_session"]),
        ):
            with self.subTest(minutes=minutes, avg_hr=avg_hr):
                self.conn.execute("DELETE FROM morning_checks")
                self.conn.execute(
                    "UPDATE session_groups SET chosen_json=?", (self.chosen(minutes, avg_hr),)
                )
                self.assertEqual(self.check(), fired)

    def test_a_steady_heart_rate_still_has_a_usual_and_ignores_one_beat(self) -> None:
        self.conn.execute("UPDATE day_facts SET value=50 WHERE metric='resting_hr'")
        for beats, fired in ((1, []), (8, ["bad_night"])):
            with self.subTest(beats=beats):
                self.night(TODAY, {"sleep_asleep": 0, "hrv_sdnn": 0, "resting_hr": beats / 2})
                found = signals.read(self.path, TODAY, [], set())
                self.assertEqual(found.fired, fired)
                self.assertEqual(found.night[2].usual, 50)

    def test_a_good_night_with_normal_load_is_fresh(self) -> None:
        self.load(1)
        self.night(TODAY, {"sleep_asleep": 1.2, "hrv_sdnn": 0.5, "resting_hr": -0.5})
        self.assertEqual(self.check(), ["fresh"])
        self.assertEqual(read_morning(self.path, self.now).note, "Keep the plan as it is.")

    def test_on_sunday_the_coach_may_move_a_session_to_monday(self) -> None:
        # GIVEN a bad night before a Sunday long run
        self.now += timedelta(days=5)
        sunday = self.now.date()
        self.conn.execute("UPDATE plan_items SET local_date='2026-03-08' WHERE id='long'")
        self.night(sunday, dict.fromkeys(NORMAL, -3) | {"resting_hr": 3})
        move = {"action": "move_session", "item": "long", "to": "2026-03-09"}
        proposal = {"plan_version": 1, "why": "Short night.", "sources": [], "actions": [move]}
        self.say(f"```json\n{json.dumps(proposal)}\n```")
        self.assertEqual(self.check(), ["bad_night"])
        # THEN the suggestion waits and the plan has not moved
        (change,) = read_morning(self.path, self.now).suggestion.changes
        self.assertEqual((change.was_day, change.day), ("Sun 8 Mar", "Mon 9 Mar"))
        day = self.conn.execute("SELECT local_date FROM plan_items WHERE id='long'").fetchone()[0]
        self.assertEqual(day, "2026-03-08")

    def test_the_message_is_sent_once_with_the_coach_question(self) -> None:
        # GIVEN one phone that asked for messages and a bad night
        self.phone("https://web.push.apple.com/one")
        self.night(TODAY, {"sleep_asleep": -3, "hrv_sdnn": 0, "resting_hr": 0})
        self.suggest_move()
        self.check()
        sent = self.send(201)
        # THEN one message goes out, and a second tick sends nothing
        self.assertEqual(sent, ["https://web.push.apple.com/one"])
        self.assertEqual(self.send(201), [])
        text = messages.text_for(read_morning(self.path, self.now), self.answer())
        self.assertEqual(
            text, {"title": "You slept 6 h 00", "body": "Move the long run to Thursday?"}
        )

    def test_an_ordinary_morning_says_nothing_to_change(self) -> None:
        self.night(TODAY, dict.fromkeys(NORMAL, 0))
        self.check()
        text = messages.text_for(read_morning(self.path, self.now), None)
        self.assertEqual(text, {"title": "You slept 7 h 30", "body": "Nothing to change today."})

    def test_a_failed_send_tries_again_and_a_gone_phone_is_forgotten(self) -> None:
        self.phone("https://web.push.apple.com/one")
        self.night(TODAY, dict.fromkeys(NORMAL, 0))
        self.check()
        self.assertEqual(len(self.send(500)), 1)
        self.assertEqual(len(self.send(410)), 1)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM message_phones").fetchone()[0], 0)

    def test_an_answered_or_late_check_sends_nothing(self) -> None:
        self.phone("https://web.push.apple.com/one")
        self.night(TODAY, dict.fromkeys(NORMAL, -3))
        self.suggest_move()
        self.check()
        self.now = self.now.replace(hour=21)
        self.assertEqual(self.send(201), [])
        self.now = self.now.replace(hour=8)
        self.conn.execute("UPDATE pending_proposals SET resolution='saved'")
        self.assertEqual(self.send(201), [])

    def test_encrypts_like_the_published_example(self) -> None:
        body = messages.encrypt(
            b"When I grow up, I want to be a watermelon",
            RFC_KEYS,
            sender=messages._private("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"),
            salt=messages._unb64("DGv6ra1nlYgDCS1FRnbzlw"),
        )
        self.assertEqual(messages._b64(body), RFC_BODY)

    def test_only_known_message_services_are_accepted(self) -> None:
        for endpoint, known in (
            ("https://web.push.apple.com/a", True),
            ("https://wns2-par02p.notify.windows.com/a", True),
            ("http://web.push.apple.com/a", False),
            ("https://web.push.apple.com.example.com/a", False),
            ("https://192.168.1.1/a", False),
        ):
            self.assertEqual(messages._known(endpoint), known, endpoint)

    def phone(self, endpoint: str) -> None:
        self.conn.execute(
            "INSERT INTO message_phones (endpoint, p256dh, auth, created_at) VALUES (?, ?, ?, '')",
            (endpoint, RFC_KEYS.p256dh, RFC_KEYS.auth),
        )

    def answer(self) -> str:
        return self.conn.execute("SELECT answer FROM coach_runs").fetchone()[0]

    def send(self, status: int) -> list[str]:
        sent = []

        def post(phone: messages.Phone, body: bytes, now: datetime) -> int:
            sent.append(phone.endpoint)
            return status

        with patch.object(messages, "_post", post):
            messages.send_due(self.path, self.now)
        return sent

    def test_the_token_is_signed_by_this_tfs(self) -> None:
        key = ec.generate_private_key(ec.SECP256R1())
        head, claims, _ = messages._token("https://web.push.apple.com/a", key, self.now).split(".")
        self.assertEqual(json.loads(messages._unb64(head))["alg"], "ES256")
        self.assertEqual(json.loads(messages._unb64(claims))["aud"], "https://web.push.apple.com")
