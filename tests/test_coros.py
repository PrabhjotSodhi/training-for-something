import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tfs.connectors.core.contract import validate_record
from tfs.connectors.coros import connector

REPORTS = json.loads((Path(__file__).parent / "fixtures/coros/reports.json").read_text("utf-8"))
NOW = "2030-01-07T12:00:00Z"
TOKEN = {
    "issuer": "https://mcpeu.coros.com",
    "client_id": "fixture-client",
    "access_token": "test-access",
    "refresh_token": "test-refresh",
    "expires_at": 2000000000,
}


class CorosTests(unittest.TestCase):
    def test_hourly_fetch_keeps_workout_identity_laps_and_daily_units(self):
        # GIVEN the provider's report formats with invented values
        def http(url, headers, **options):
            request = json.loads(options["body"])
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

        with tempfile.TemporaryDirectory() as folder:
            cursor = None
            for _ in range(2):
                # WHEN two syncs read overlapping reports
                reply = connector.fetch(
                    cursor, {"credentials": json.dumps(TOKEN)}, folder, http, NOW
                )
                cursor = reply["cursor"]
                records = []
                for file in reply["files"]:
                    output = Path(folder) / "read.jsonl"
                    self.assertEqual(
                        connector.read(file["path"], file["fmt"], str(output))["status"], "ok"
                    )
                    records.extend(
                        validate_record(json.loads(line))
                        for line in output.read_text("utf-8").splitlines()
                    )
                # THEN the same workout and daily readings have stable keys and standard units
                (session,) = [r for r in records if r["kind"] == "session"]
                self.assertEqual(session["key"], "900719925474099333")
                self.assertEqual(session["start_utc"], "2030-01-07T00:00:00Z")
                self.assertEqual(
                    session["values"],
                    {
                        "duration_s": 360,
                        "distance_m": 1200,
                        "avg_hr": 123,
                        "active_energy_kcal": 42,
                    },
                )
                self.assertEqual(session["parts"][0]["duration_s"], 360)
                self.assertEqual(
                    {
                        r["metric"]: r["values"]["value"]
                        for r in records
                        if r["kind"] == "measurement"
                    },
                    {"steps": 1234, "sleep_asleep": 8.2, "hrv_rmssd": 42, "resting_hr": 57},
                )

    def test_revoked_refresh_keeps_cursor_and_disables_source(self):
        # GIVEN an expired token and a revoked refresh grant
        cursor = {"since": "2030-01-06"}

        def revoked(*args, **kwargs):
            return 400, {}, b'{"error":"invalid_grant"}'

        # WHEN the connector fetches again
        with tempfile.TemporaryDirectory() as folder, patch.dict(TOKEN, expires_at=0):
            result = connector.fetch(
                cursor, {"credentials": json.dumps(TOKEN)}, folder, revoked, NOW
            )
        # THEN no files or cursor are advanced
        self.assertTrue(result["auth_failed"])
        self.assertEqual((result["files"], result["cursor"]), ([], cursor))
