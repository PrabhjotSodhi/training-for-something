import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests.helpers import open_database
from tfs import browser_sign_in
from tfs.connectors.core import runner
from tfs.connectors.coros import connector
from tfs.importer.session import sync

REPORTS = json.loads((Path(__file__).parent / "fixtures/coros/reports.json").read_text("utf-8"))
NOW = "2030-01-07T12:00:00Z"
ACCESS = {"access_token": "invented-access"}


class CorosTests(unittest.TestCase):
    def test_replaying_reports_keeps_one_workout_its_lap_and_four_daily_readings(self):
        # GIVEN invented reports and an access token from the engine
        db = open_database(self)
        run = runner.run

        def http(url, headers, *, method, body):
            self.assertEqual((method, url), ("POST", "https://mcp.coros.com/mcp"))
            self.assertEqual(headers["Authorization"], "Bearer invented-access")
            request = json.loads(body)
            result = {}
            if request["method"] == "tools/call":
                name = request["params"]["name"]
                if name == "queryActivityLapData":
                    self.assertEqual(
                        request["params"]["arguments"],
                        {"labelId": "900719925474099333", "sportType": 100},
                    )
                result = {"content": [{"type": "text", "text": json.dumps(REPORTS[name])}]}
            return (
                200,
                {},
                json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}).encode(),
            )

        def dispatch(name, op, payload, **options):
            if op == "fetch":
                return connector.fetch(**payload, http=http)
            return run(name, op, payload, **options)

        # WHEN two syncs fetch overlapping reports
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, TFS_HOME=folder),
            patch.object(runner, "run", dispatch),
            patch.object(browser_sign_in, "access_token", return_value=ACCESS["access_token"]),
        ):
            first = sync(db, Path(folder), "coros", now=NOW)
            second = sync(db, Path(folder), "coros", now=NOW)

        # THEN the saved workout keeps its full ID, UTC time, units and lap
        self.assertIn("5 records stored", first.summary)
        self.assertIsNone(second.needs_you)
        (workout,) = db.execute(
            "SELECT key, start_utc, values_json FROM source_records WHERE kind='session'"
        )
        self.assertEqual(
            (workout["key"], workout["start_utc"]), ("900719925474099333", "2030-01-07T00:00:00Z")
        )
        self.assertEqual(
            json.loads(workout["values_json"]),
            {"duration_s": 360, "distance_m": 1200, "avg_hr": 123, "active_energy_kcal": 42},
        )
        (lap,) = db.execute("SELECT duration_s, avg_hr FROM session_parts")
        self.assertEqual(tuple(lap), (360, 123))
        daily = db.execute(
            "SELECT metric, values_json FROM source_records WHERE kind='measurement' ORDER BY metric"
        )
        self.assertEqual(
            [(metric, json.loads(values)["value"]) for metric, values in daily],
            [("hrv_rmssd", 42), ("resting_hr", 57), ("sleep_asleep", 8.2), ("steps", 1234)],
        )

    def test_rejected_and_rate_limited_requests_keep_the_cursor(self):
        # GIVEN a saved cursor and a failed data request
        cursor = {"since": "2030-01-06"}
        for status in (401, 403, 429):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as folder:
                http = Mock(return_value=(status, {"Retry-After": "90"}, b""))

                # WHEN the connector reports the response to the engine
                result = connector.fetch(cursor, ACCESS, folder, http, NOW)
                # THEN a rejected token or a retry time is returned without advancing
                self.assertEqual((result["cursor"], result["files"]), (cursor, []))
                self.assertEqual(result["auth_failed"], status != 429)
                self.assertEqual(result.get("disable_source", False), status == 403)
                self.assertEqual(
                    result["wait_until"], "2030-01-07T12:01:30Z" if status == 429 else None
                )
