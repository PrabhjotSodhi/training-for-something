import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tests.helpers import open_database
from tfs.connectors.core import runner
from tfs.connectors.oura import connector
from tfs.importer.session import sync

PAGES = json.loads((Path(__file__).parent / "fixtures/oura/responses.json").read_bytes())
NOW = "2026-03-06T14:00:00Z"
ACCESS = {"access_token": "invented-access"}


class OuraTests(unittest.TestCase):
    def test_two_syncs_store_each_reading_once(self):
        # GIVEN Oura returns a heart rate sample on a second page
        conn = open_database(self)

        def http(url, headers):
            self.assertEqual(headers["Authorization"], "Bearer invented-access")
            parts = urlsplit(url)
            fmt = parts.path.rsplit("/", 1)[1]
            if fmt == "heartrate" and parse_qs(parts.query).get("next_token") != ["second/page"]:
                return 200, {}, b'{"data":[],"next_token":"second/page"}'
            return 200, {}, json.dumps(PAGES[fmt]).encode()

        run = runner.run

        def dispatch(name, op, payload, **options):
            if op == "fetch":
                return connector.fetch(**payload, http=http)
            return run(name, op, payload, **options)

        # WHEN the engine supplies its access token and imports overlapping pages
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, {"TFS_HOME": folder}),
            patch("tfs.browser_sign_in.access_token", return_value=ACCESS["access_token"]),
            patch.object(runner, "run", dispatch),
        ):
            first = sync(conn, Path(folder), "oura", now=NOW)
            second = sync(conn, Path(folder), "oura", now=NOW)
        # THEN each record keeps its units, sleep day and original offset
        self.assertIn("12 records stored", first.summary)
        self.assertIsNone(second.needs_you)
        self.assertEqual(conn.execute("SELECT count(*) FROM source_records").fetchone()[0], 12)
        rows = conn.execute(
            "SELECT metric, json_extract(values_json, '$.value') FROM source_records WHERE kind='measurement'"
        )
        self.assertEqual(
            dict(rows),
            {
                "sleep_asleep": 7,
                "sleep_core": 4,
                "sleep_deep": 1.5,
                "sleep_rem": 1.5,
                "sleep_awake": 0.5,
                "resting_hr": 53,
                "hrv_rmssd": 47,
                "heart_rate": 57,
                "active_energy": 219,
                "steps": 3201,
                "weight": 68.5,
            },
        )
        sleep = conn.execute(
            "SELECT local_date, utc_offset_min FROM source_records WHERE metric='sleep_asleep'"
        ).fetchone()
        self.assertEqual(tuple(sleep), ("2026-03-06", 120))

    def test_interrupted_fetch_keeps_the_previous_cursor(self):
        # GIVEN one activity page followed by a provider error
        cursor = {"since": "2026-03-05T14:00:00Z"}
        for status in (401, 403, 429):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as folder:
                replies = iter(
                    [
                        (200, {}, json.dumps(PAGES["daily_activity"]).encode()),
                        (status, {"Retry-After": "120"}, b""),
                    ]
                )
                # WHEN a later request fails
                result = connector.fetch(
                    cursor, ACCESS, folder, lambda url, headers: next(replies), NOW
                )
                # THEN partial files stay out of the import and the engine gets a retry or reconnect signal
                self.assertEqual((result["files"], result["cursor"]), ([], cursor))
                self.assertEqual(result["auth_failed"], status in (401, 403))
                self.assertEqual(result.get("disable_source", False), status == 403)
                self.assertEqual(
                    result["wait_until"], "2026-03-06T14:02:00Z" if status == 429 else None
                )
