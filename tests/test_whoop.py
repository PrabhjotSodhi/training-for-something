import os
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tests.helpers import open_database
from tfs.connectors.core import runner
from tfs.connectors.testing.contract_checks import ConnectorContract
from tfs.connectors.whoop import connector
from tfs.importer.session import sync

FIXTURES = Path(__file__).with_name("fixtures") / "whoop"
NOW = "2026-10-27T07:00:00Z"
ACCESS = {"access_token": "invented-access"}


class WhoopTests(ConnectorContract, unittest.TestCase):
    module = "tfs.connectors.whoop.connector"
    fixtures: ClassVar = [(str(path), path.stem) for path in sorted(FIXTURES.glob("*.json"))]
    fetch_args: ClassVar = {"cursor": None, "secrets": ACCESS}

    def test_replaying_fixture_pages_keeps_eight_records(self):
        # GIVEN a collection with one data page and an empty last page
        conn = open_database(self)

        def http(url, headers):
            parts = urlsplit(url)
            if "nextToken" in parse_qs(parts.query):
                return 200, {}, b'{"records":[]}'
            return 200, {}, (FIXTURES / (parts.path.rsplit("/", 1)[1] + ".json")).read_bytes()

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
            first = sync(conn, Path(folder), "whoop", now=NOW)
            second = sync(conn, Path(folder), "whoop", now=NOW)
        # THEN the importer stores one copy of each record
        self.assertIn("8 records stored", first.summary)
        self.assertIsNone(second.needs_you)
        self.assertEqual(conn.execute("SELECT count(*) FROM source_records").fetchone()[0], 8)

    def test_documented_units_and_dates(self):
        # GIVEN the WHOOP collection examples
        # WHEN TFS reads the three pages
        sleep, *stages = self._read_records(str(FIXTURES / "sleep.json"), "sleep")
        recovery = self._read_records(str(FIXTURES / "recovery.json"), "recovery")
        (workout,) = self._read_records(str(FIXTURES / "workout.json"), "workout")
        # THEN sleep belongs to wake day, workouts to start day, and all units match TFS
        self.assertEqual((sleep["local_date"], workout["local_date"]), ("2026-05-04", "2026-05-03"))
        self.assertAlmostEqual(sleep["values"]["value"], 5)
        self.assertEqual({row["values"]["sleep_summary_key"] for row in stages}, {sleep["key"]})
        self.assertEqual(
            {r["metric"]: r["values"]["value"] for r in recovery},
            {"resting_hr": 55, "hrv_rmssd": 48.5},
        )
        self.assertEqual((workout["family"], workout["values"]["duration_s"]), ("run", 1800))
        self.assertEqual((workout["values"]["avg_hr"], workout["values"]["max_hr"]), (125, 144))
        self.assertAlmostEqual(workout["values"]["active_energy_kcal"], 100)

    def test_second_page_rate_limit_preserves_cursor(self):
        # GIVEN a page token followed by a rate limit
        requests = []

        def http(url, headers):
            requests.append(parse_qs(urlsplit(url).query))
            if len(requests) == 1:
                return 200, {}, b'{"records":[{}],"next_token":"a+/="}'
            return 429, {"X-RateLimit-Reset": "17"}, b""

        cursor = {"since": "2026-10-25T00:00:00Z"}
        # WHEN a fetch stops partway
        with tempfile.TemporaryDirectory() as folder:
            result = connector.fetch(cursor, ACCESS, folder, http, NOW)
        # THEN the next attempt can replay every page
        self.assertEqual(requests[1], requests[0] | {"nextToken": ["a+/="]})
        self.assertEqual(
            (result["files"], result["cursor"], result["wait_until"]),
            ([], cursor, "2026-10-27T07:00:17Z"),
        )
