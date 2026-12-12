import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch
from urllib.parse import urlsplit

from tests.helpers import open_database
from tests.test_fit import UINT8, UINT32, data, definition, fit_file
from tfs.connectors.core import runner
from tfs.connectors.polar import connector
from tfs.connectors.testing.contract_checks import ConnectorContract
from tfs.importer.session import sync

FIXTURES = Path(__file__).with_name("fixtures") / "polar"
NOW = "2026-10-27T07:00:00Z"
ACCESS = {"access_token": "invented-access"}
PAGES = {
    "/v3/exercises": "exercises",
    "/v3/users/sleep": "sleep",
    "/v3/users/nightly-recharge": "nightly_recharge",
    "/v3/users/activities": "activities",
    "/v3/users/physical-info": "physical_info",
}


class PolarTests(ConnectorContract, unittest.TestCase):
    module = "tfs.connectors.polar.connector"
    fixtures: ClassVar = [(str(path), path.stem) for path in sorted(FIXTURES.glob("*.json"))]
    fetch_args: ClassVar = {"cursor": None, "secrets": ACCESS}

    def test_documented_units_and_dates(self):
        # GIVEN the AccessLink examples with invented values
        def read(fmt):
            return self._read_records(str(FIXTURES / f"{fmt}.json"), fmt)

        # WHEN TFS reads each page
        run, strength = read("exercises")
        sleep = {row["metric"]: row for row in read("sleep")}
        (hrv,) = read("nightly_recharge")
        daily = {row["metric"]: row["values"]["value"] for row in read("activities")}
        profile = {row["metric"]: row for row in read("physical_info")}
        # THEN local times keep their offset, sleep belongs to its date and units match TFS
        self.assertEqual(
            (run["start_utc"], run["end_utc"], run["utc_offset_min"], run["local_date"]),
            ("2026-10-25T18:05:00Z", "2026-10-25T18:50:30Z", 780, "2026-10-26"),
        )
        self.assertEqual(
            run["values"],
            {
                "duration_s": 2730,
                "distance_m": 8250.5,
                "active_energy_kcal": 512,
                "avg_hr": 148,
                "max_hr": 171,
            },
        )
        self.assertEqual((run["family"], strength["family"]), ("run", "strength"))
        self.assertEqual(
            (strength["label"], strength["values"]["duration_s"]), ("STRENGTH_TRAINING", 3720)
        )
        self.assertNotIn("distance_m", strength["values"])
        self.assertEqual(
            {metric: row["values"]["value"] for metric, row in sleep.items()},
            {
                "sleep_asleep": 7,
                "sleep_core": 4,
                "sleep_deep": 1.5,
                "sleep_rem": 1.5,
                "sleep_awake": 0.5,
            },
        )
        self.assertEqual({row["local_date"] for row in sleep.values()}, {"2026-10-26"})
        self.assertEqual(
            sleep["sleep_deep"]["values"]["sleep_summary_key"], sleep["sleep_asleep"]["key"]
        )
        self.assertEqual(
            (hrv["metric"], hrv["values"]["value"], hrv["local_date"]),
            ("hrv_rmssd", 61, "2026-10-26"),
        )
        self.assertEqual(daily, {"steps": 10234, "active_energy": 820})
        self.assertEqual(
            {metric: (row["values"]["value"], row["start_utc"]) for metric, row in profile.items()},
            {"weight": (72.4, "2026-10-20T08:30:00Z"), "vo2_max": (54, "2026-10-20T08:30:00Z")},
        )

    def test_disconnect_removes_the_user_from_polar_once(self):
        # GIVEN a sign-in that holds the Polar user ID
        calls = []

        def http(method, url, headers, body=None):
            calls.append((method, url, headers["Authorization"]))
            return 204, {}, b""

        # WHEN the person disconnects Polar
        result = connector.disconnect({**ACCESS, "x_user_id": 10579}, http)

        # THEN Polar gets one delete for that user
        self.assertEqual(result, {})
        self.assertEqual(
            calls,
            [
                (
                    "DELETE",
                    "https://www.polaraccesslink.com/v3/users/10579",
                    "Bearer invented-access",
                )
            ],
        )

    def test_disconnect_says_why_polar_still_lists_tfs(self):
        def refuse(method, url, headers, body=None):
            return 500, {}, b""

        for secrets, words in (({**ACCESS, "x_user_id": 1}, "HTTP 500"), (ACCESS, "user ID")):
            with self.subTest(words), self.assertRaisesRegex(ValueError, words):
                connector.disconnect(secrets, refuse)

    def test_two_syncs_register_once_per_run_and_store_each_record_once(self):
        # GIVEN a Polar user who registered with this client in an earlier sync
        conn = open_database(self)
        registrations = []

        def http(url, headers, method="GET", body=None):
            self.assertEqual(headers["Authorization"], "Bearer invented-access")
            path = urlsplit(url).path
            if method == "POST":
                self.assertEqual((path, json.loads(body)), ("/v3/users", {"member-id": "tfs"}))
                registrations.append(path)
                return 409, {}, b""
            if path.endswith("/fit"):
                return 404, {}, b""
            return 200, {}, (FIXTURES / f"{PAGES[path]}.json").read_bytes()

        run = runner.run

        def dispatch(name, op, payload, **options):
            if op == "fetch":
                return connector.fetch(**payload, http=http)
            return run(name, op, payload, **options)

        # WHEN the same pages arrive twice
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, {"TFS_HOME": folder}),
            patch.object(runner, "run", dispatch),
            patch("tfs.browser_sign_in.access_token", return_value=ACCESS["access_token"]),
        ):
            first = sync(conn, Path(folder), "polar", now=NOW)
            second = sync(conn, Path(folder), "polar", now=NOW)
        # THEN an existing registration is accepted and the importer keeps one copy of each record
        self.assertEqual(len(registrations), 2)
        self.assertIn("12 records stored", first.summary)
        self.assertIsNone(second.needs_you)
        self.assertEqual(conn.execute("SELECT count(*) FROM source_records").fetchone()[0], 12)

    def test_each_new_workout_is_saved_with_its_fit_and_read_with_streams(self):
        # GIVEN two workouts, one already saved in an earlier sync, and a FIT recording
        fit = fit_file(
            definition(0, 20, [(253, 4, UINT32), (3, 1, UINT8)]),
            data(0, "IB", 1_000_000_000, 140),
            data(0, "IB", 1_000_000_002, 152),
        )
        asked = []

        def http(url, headers, method="GET", body=None):
            path = urlsplit(url).path
            asked.append(path)
            if path == "/v3/exercises":
                return 200, {}, (FIXTURES / "exercises.json").read_bytes()
            if path.endswith("/fit"):
                return 200, {}, fit
            return (409, {}, b"") if method == "POST" else (204, {}, b"")

        # WHEN Polar is fetched and the saved workout is read
        with tempfile.TemporaryDirectory() as folder:
            cursor = {"exercises": ["3XQ9K2B"]}
            result = connector.fetch(cursor, ACCESS, folder, http, NOW)
            (saved,) = result["files"]
            with zipfile.ZipFile(saved["path"]) as archive:
                names = archive.namelist()
            (record,) = self._read_records(saved["path"], saved["fmt"])
        # THEN only the new workout's FIT is downloaded, and its readings ride on the session
        self.assertEqual(
            [path for path in asked if path.endswith("/fit")], ["/v3/exercises/7KD20LA/fit"]
        )
        self.assertEqual(names, ["7KD20LA.json", "7KD20LA.fit"])
        self.assertEqual(result["cursor"], {"exercises": ["3XQ9K2B", "7KD20LA"]})
        self.assertEqual((record["key"], record["label"]), ("7KD20LA", "STRENGTH_TRAINING"))
        self.assertEqual(record["streams"], {"time": [0.0, 2.0], "heart_rate": [140, 152]})

    def test_rate_limit_keeps_the_cursor_and_waits_for_the_short_window(self):
        # GIVEN one page followed by Polar's rate limit reply
        replies = iter(
            [
                (200, {}, b"{}"),
                (200, {}, (FIXTURES / "exercises.json").read_bytes()),
                (429, {"RateLimit-Reset": "120, 80000"}, b""),
            ]
        )

        def http(url, headers, method="GET", body=None):
            return next(replies)

        # WHEN the fetch stops partway
        with tempfile.TemporaryDirectory() as folder:
            result = connector.fetch(None, ACCESS, folder, http, NOW)
        # THEN no partial pages are kept and the next try waits for the 15 minute window to reset
        self.assertEqual(
            (result["files"], result["cursor"], result["wait_until"]),
            ([], None, "2026-10-27T07:02:00Z"),
        )
