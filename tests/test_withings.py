import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch
from urllib.parse import parse_qs

from tests.helpers import open_database
from tfs.connectors.core import runner
from tfs.connectors.testing.contract_checks import ConnectorContract
from tfs.connectors.withings import connector
from tfs.importer.session import sync

FIXTURES = Path(__file__).with_name("fixtures") / "withings"
NOW = "2026-10-27T07:00:00Z"
ACCESS = {"access_token": "invented-access"}
PAGES = {
    "getmeas": "measure",
    "getsummary": "sleep",
    "getactivity": "activity",
    "getworkouts": "workouts",
}


def form(body: bytes) -> dict:
    return {key: values[0] for key, values in parse_qs(body.decode()).items()}


class WithingsTests(ConnectorContract, unittest.TestCase):
    module = "tfs.connectors.withings.connector"
    fixtures: ClassVar = [(str(path), path.stem) for path in sorted(FIXTURES.glob("*.json"))]
    fetch_args: ClassVar = {"cursor": {"lastupdate": 1792886400}, "secrets": ACCESS}

    def test_documented_units_and_dates(self):
        # GIVEN the Withings examples with invented values
        def read(fmt):
            return self._read_records(str(FIXTURES / f"{fmt}.json"), fmt)

        # WHEN TFS reads each page
        body = {row["metric"]: row for row in read("measure")}
        sleep = {row["metric"]: row for row in read("sleep")}
        daily = {row["metric"]: row for row in read("activity")}
        run, lift = read("workouts")
        # THEN scaled values become TFS units and the scale's unsure weigh-in is left out
        self.assertEqual(
            {metric: row["values"]["value"] for metric, row in body.items()},
            {"weight": 72.45, "body_fat": 18.5, "lean_body_mass": 59.047, "height": 178},
        )
        self.assertEqual(
            (body["weight"]["start_utc"], body["weight"]["revision_at"]),
            ("2026-10-25T19:10:00Z", "2026-10-25T19:11:00.000Z"),
        )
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
        asleep = sleep["sleep_asleep"]
        self.assertEqual(
            (asleep["start_utc"], asleep["end_utc"], asleep["local_date"]),
            ("2026-10-25T11:00:00Z", "2026-10-25T18:30:00Z", "2026-10-26"),
        )
        self.assertEqual(sleep["sleep_rem"]["values"]["sleep_summary_key"], asleep["key"])
        self.assertEqual(
            {metric: (row["values"]["value"], row["start_utc"]) for metric, row in daily.items()},
            {
                "steps": (9876, "2026-10-26T00:00:00Z"),
                "active_energy": (612.5, "2026-10-26T00:00:00Z"),
            },
        )
        self.assertEqual(
            (run["label"], run["family"], run["local_date"], run["end_utc"]),
            ("Run", "run", "2026-10-26", "2026-10-26T05:40:00Z"),
        )
        self.assertEqual(
            run["values"],
            {
                "duration_s": 2400,
                "distance_m": 7500,
                "active_energy_kcal": 410,
                "avg_hr": 152,
                "max_hr": 174,
            },
        )
        self.assertEqual((lift["label"], lift["family"]), ("Lift weights", "strength"))
        self.assertNotIn("distance_m", lift["values"])

    def test_two_syncs_follow_pages_and_store_each_record_once(self):
        # GIVEN a Withings account whose weigh-ins arrive over two pages
        conn = open_database(self)
        requests = []
        empty = json.dumps({"status": 0, "body": {"measuregrps": [], "more": 0}}).encode()

        def http(url, headers, method="GET", body=None):
            self.assertEqual((method, headers["Authorization"]), ("POST", "Bearer invented-access"))
            fields = form(body)
            requests.append(fields)
            if fields["action"] == "getmeas" and "offset" not in fields:
                page = json.loads((FIXTURES / "measure.json").read_bytes())
                page["body"] |= {"more": 1, "offset": 3}
                return 200, {}, json.dumps(page).encode()
            if fields["action"] == "getmeas" and fields["offset"] == "3":
                return 200, {}, empty
            return 200, {}, (FIXTURES / f"{PAGES[fields['action']]}.json").read_bytes()

        run = runner.run

        def dispatch(name, op, payload, **options):
            if op == "fetch":
                return connector.fetch(**payload, http=http)
            return run(name, op, payload, **options)

        # WHEN TFS syncs twice
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, {"TFS_HOME": folder}),
            patch.object(runner, "run", dispatch),
            patch("tfs.browser_sign_in.access_token", return_value=ACCESS["access_token"]),
        ):
            first = sync(conn, Path(folder), "withings", now=NOW)
            second = sync(conn, Path(folder), "withings", now=NOW)
        # THEN the first sync reads 28 days, the next starts a day back, and nothing is doubled
        self.assertIn("13 records stored", first.summary)
        self.assertIsNone(second.needs_you)
        self.assertEqual(conn.execute("SELECT count(*) FROM source_records").fetchone()[0], 13)
        self.assertEqual(
            [(r["action"], r["lastupdate"], r.get("offset")) for r in requests[:6]],
            [
                ("getmeas", "1790665200", None),
                ("getmeas", "1790665200", "3"),
                ("getsummary", "1790665200", None),
                ("getactivity", "1790665200", None),
                ("getworkouts", "1790665200", None),
                ("getmeas", "1792998000", None),
            ],
        )

    def test_status_in_the_reply_body_reports_auth_and_rate_limits(self):
        # GIVEN Withings replies that carry a failure status inside HTTP 200
        cursor = {"lastupdate": 1792886400}

        def fetch_with(status):
            def http(url, headers, method="GET", body=None):
                return 200, {}, json.dumps({"status": status, "error": "invented"}).encode()

            with tempfile.TemporaryDirectory() as folder:
                return connector.fetch(cursor, ACCESS, folder, http, NOW)

        # WHEN the token is refused and when the request limit is reached
        refused, limited = fetch_with(401), fetch_with(601)
        # THEN TFS refreshes sign-in or waits a minute, keeping the cursor either way
        self.assertEqual((refused["auth_failed"], refused["cursor"]), (True, cursor))
        self.assertEqual(
            (limited["auth_failed"], limited["cursor"], limited["wait_until"]),
            (False, cursor, "2026-10-27T07:01:00Z"),
        )
        with self.assertRaisesRegex(ValueError, "status 503"):
            fetch_with(503)
