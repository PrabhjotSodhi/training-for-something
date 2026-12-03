import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime
from importlib import import_module
from pathlib import Path
from typing import ClassVar
from unittest import mock

from tests.test_setup import FakeCommands, FakeQuestionary, run_without_engine
from tfs import config
from tfs.cli import main
from tfs.cli.connect import connect_source
from tfs.connectors.core import runner
from tfs.connectors.testing.contract_checks import ConnectorContract
from tfs.engine import FETCH_INTERVAL, Engine
from tfs.importer.session import sync
from tfs.persistence.sqlite import connect

FIXTURE = Path(__file__).parent / "fixtures" / "ultrahuman" / "daily_metrics.json"
TOKEN = "invented-ring-token"
NOW = "2026-10-26T12:00:00Z"


class UltrahumanTest(ConnectorContract, unittest.TestCase):
    module = "tfs.connectors.ultrahuman.connector"
    fixtures: ClassVar = [(str(FIXTURE), "daily_metrics")]
    fetch_args: ClassVar = {"cursor": None, "secrets": {"token": TOKEN}}

    def test_daily_metrics_keep_units_and_ignore_scores(self):
        # GIVEN a reduced Daily Metrics example with invented values
        # WHEN the reader imports it
        records = self._read_records(str(FIXTURE), "daily_metrics")
        # THEN daily totals and samples each count once in TFS units
        self.assertCountEqual(
            [(r["metric"], r["values"]["value"], r["values"]["unit"]) for r in records],
            [
                ("steps", 79, "count"),
                ("resting_hr", 54, "bpm"),
                ("hrv_rmssd", 47, "ms"),
                ("heart_rate", 71, "bpm"),
                ("heart_rate", 73, "bpm"),
                ("sleep_asleep", 6, "h"),
                ("sleep_core", 2, "h"),
                ("sleep_deep", 1, "h"),
                ("sleep_rem", 3, "h"),
                ("sleep_awake", 300 / 3600, "h"),
            ],
        )
        self.assertEqual(len({(r["stream"], r["key"]) for r in records}), len(records))
        self.assertTrue(all(r["local_date"] == "2026-10-26" for r in records))

    def test_setup_fetches_history_and_repeated_fetch_updates_a_day(self):
        # GIVEN a personal account with one day of data and an otherwise empty history
        page = json.loads(FIXTURE.read_bytes())
        empty = {"data": {"metrics": {}}, "error": None, "status": "ok"}
        dates = []

        def http(url, headers):
            base, day = url.split("?date=")
            self.assertEqual(base, "https://partner.ultrahuman.com/api/v1/partner/daily_metrics")
            self.assertEqual(headers["Authorization"], TOKEN)
            dates.append(day)
            return 200, {}, json.dumps(page if day == "2026-10-26" else empty).encode()

        def run(name, op, payload, **options):
            extra = {"http": http} if op == "fetch" else {}
            return getattr(self._module(), op)(**payload, **extra)

        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.dict(os.environ, {"TFS_HOME": folder}),
            mock.patch.object(runner, "run", run),
            mock.patch("sys.stdin", mock.Mock(isatty=lambda: True)),
            mock.patch("tfs.cli.setup.questionary", FakeQuestionary(["ultrahuman"], TOKEN)),
            mock.patch("tfs.providers.shutil.which", FakeCommands(found=set()).which),
            mock.patch("pathlib.Path.home", return_value=Path(folder)),
            mock.patch("tfs.cli.setup.webbrowser.open"),
            mock.patch("tfs.cli.setup.datetime", wraps=datetime) as clock,
            mock.patch("tfs.cli.setup.start.run", side_effect=run_without_engine),
            contextlib.redirect_stdout(io.StringIO()) as stdout,
        ):
            # WHEN setup imports the docs fixture and the next sync receives a corrected total
            clock.now.return_value = datetime.fromisoformat(NOW)
            main(["setup"])
            self.assertEqual(len(set(dates)), 28)
            page["data"]["metrics"]["2026-10-26"][0]["object"]["total"] = 89
            with contextlib.closing(connect(config.db_path())) as conn:
                sync(conn, Path(folder), "ultrahuman", now="2026-10-26T13:00:00Z")
                count = conn.execute("SELECT count(*) FROM source_records").fetchone()[0]
                steps = conn.execute("SELECT value FROM day_facts WHERE metric='steps'").fetchone()

            # THEN setup reports the count and the correction replaces the previous total
            self.assertIn("10 records stored", stdout.getvalue())
            self.assertNotIn(TOKEN, stdout.getvalue())
            self.assertEqual(count, 10)
            self.assertEqual(steps[0], 89)
            self.assertLess(len(dates) - 28, 5)

    def test_hourly_sync_stops_after_token_rejection_until_reconnected(self):
        # GIVEN three connected sources whose providers reject their credentials
        calls = []
        http = mock.Mock(return_value=(401, {}, b""))

        def run(name, op, payload, **options):
            module = import_module(f"tfs.connectors.{name}.connector")
            if op == "fetch":
                calls.append(name)
                return module.fetch(**payload, http=http)
            return module.connect(**payload)

        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.dict(os.environ, {"TFS_HOME": folder}),
            mock.patch.object(runner, "run", run),
        ):
            for name in ("hevy", "garmin"):
                connect_source(name, {"api_key": TOKEN})
            connect_source("ultrahuman", {"token": TOKEN})
            now = datetime.fromisoformat(NOW)
            engine = Engine(Path(folder), now_fn=lambda: now)
            # WHEN the scheduler fetches twice, an hour apart
            engine._fetch_due()
            calls.clear()
            now += FETCH_INTERVAL
            engine._fetch_due()
            # THEN only the other sources retry, and status tells the user how to reconnect
            self.assertCountEqual(calls, ["hevy", "garmin"])
            with contextlib.closing(connect(config.db_path())) as conn:
                row = conn.execute(
                    "SELECT enabled, last_error FROM sources WHERE connector = 'ultrahuman'"
                ).fetchone()
                self.assertEqual(row["enabled"], 0)
                self.assertIn("python -m tfs connect ultrahuman", row["last_error"])
            connect_source("ultrahuman", {"token": "invented-replacement"})
            http.return_value = (200, {}, b'{"data":{"metrics":{}}}')
            calls.clear()
            engine._fetch_due()
            self.assertEqual(calls, ["ultrahuman"])
            with contextlib.closing(connect(config.db_path())) as conn:
                row = conn.execute(
                    "SELECT enabled, last_error FROM sources WHERE connector = 'ultrahuman'"
                ).fetchone()
                self.assertEqual(tuple(row), (1, None))

    def test_rate_limit_preserves_cursor_and_returns_no_partial_batch(self):
        # GIVEN a successful day followed by a rate limit
        cursor = {"since": "2026-10-24"}
        http = mock.Mock(
            side_effect=[(200, {}, FIXTURE.read_bytes()), (429, {"Retry-After": "90"}, b"")]
        )
        # WHEN fetching with the personal token
        with tempfile.TemporaryDirectory() as folder:
            result = self._module().fetch(cursor, {"token": TOKEN}, folder, http, NOW)
        # THEN a retry covers the same days
        self.assertEqual(result["files"], [])
        self.assertEqual(result["cursor"], cursor)
        self.assertEqual(result["wait_until"], "2026-10-26T12:01:30Z")
