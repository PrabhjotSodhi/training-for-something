import base64
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from tests.helpers import open_database
from tfs import password_store
from tfs.cli.connect import connect_source
from tfs.connectors.core import runner
from tfs.connectors.testing.contract_checks import ConnectorContract
from tfs.connectors.whoop import connector
from tfs.importer.session import sync
from tfs.web.server import BrowserSignIn, _make_app

FIXTURES = Path(__file__).with_name("fixtures") / "whoop"
NOW = "2026-10-27T07:00:00Z"
ACCESS = {"access_token": "invented-access"}


class WhoopTests(ConnectorContract, unittest.TestCase):
    module = "tfs.connectors.whoop.connector"
    fixtures: ClassVar = [(str(path), path.stem) for path in sorted(FIXTURES.glob("*.json"))]
    fetch_args: ClassVar = {"cursor": None, "secrets": ACCESS}

    def test_rotated_tokens_survive_a_failed_download_and_revocation_turns_source_off(self):
        # GIVEN a connected app whose access token has expired
        conn = open_database(self)
        conn.execute("INSERT INTO sources (connector, enabled) VALUES ('whoop', 1)")
        old = ACCESS | {
            "refresh_token": "invented-old",
            "client_id": "invented-id",
            "client_secret": "invented-secret",
            "expires_at": NOW,
        }
        data_reply = 503
        refreshed = {
            "access_token": "invented-new",
            "refresh_token": "invented-rotated",
            "expires_in": 3600,
        }

        def request(method, url, headers, body):
            form = parse_qs(body.decode())
            self.assertEqual(form["scope"], ["offline"])
            if form["refresh_token"] == ["invented-old"]:
                return 200, {}, json.dumps(refreshed).encode()
            return 400, {}, b'{"error":"invalid_grant"}'

        def http(url, headers):
            self.assertEqual(headers["Authorization"], "Bearer invented-new")
            if data_reply != 200:
                return data_reply, {}, b""
            if "nextToken" in parse_qs(urlsplit(url).query):
                return 200, {}, b'{"records":[],"next_token":null}'
            fmt = urlsplit(url).path.rsplit("/", 1)[1]
            return 200, {}, (FIXTURES / f"{fmt}.json").read_bytes()

        run = runner.run

        def dispatch(name, op, payload, **kwargs):
            if op == "refresh":
                return connector.refresh(**payload)
            if op == "fetch":
                return connector.fetch(**payload, http=http)
            return run(name, op, payload, **kwargs)

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, {"TFS_HOME": folder}),
            patch.object(runner, "run", dispatch),
            patch.object(runner, "http_request", request),
        ):
            password_store.set("whoop:oauth", json.dumps(old))
            # WHEN the data endpoint fails after WHOOP rotates both tokens
            failed = sync(conn, Path(folder), "whoop", now=NOW)
            self.assertIn("503", failed.summary)
            self.assertEqual(
                json.loads(password_store.get("whoop:oauth"))["refresh_token"], "invented-rotated"
            )
            data_reply = 200
            sync(conn, Path(folder), "whoop", now=NOW)
            sync(conn, Path(folder), "whoop", now=NOW)
            # THEN retries import exactly eight records and a revoked grant disables the source
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM source_records").fetchone()[0], 8)
            revoked = sync(conn, Path(folder), "whoop", now="2026-10-28T07:00:00Z")
            self.assertIn("setup", revoked.needs_you)
            self.assertEqual(
                conn.execute("SELECT enabled FROM sources WHERE connector='whoop'").fetchone()[0], 0
            )

    def test_documented_units_and_dates(self):
        # GIVEN the WHOOP collection examples
        # WHEN TFS reads the three pages
        sleep, *stages = self._read_records(str(FIXTURES / "sleep.json"), "sleep")
        recovery = self._read_records(str(FIXTURES / "recovery.json"), "recovery")
        (workout,) = self._read_records(str(FIXTURES / "workout.json"), "workout")
        # THEN sleep belongs to wake day, workouts to start day, and all units match TFS
        self.assertEqual((sleep["local_date"], workout["local_date"]), ("2022-04-24", "2022-04-23"))
        self.assertAlmostEqual(sleep["values"]["value"], (14905851 + 6630370 + 5879573) / 3600000)
        self.assertEqual({row["values"]["sleep_summary_key"] for row in stages}, {sleep["key"]})
        self.assertEqual(
            {r["metric"]: r["values"]["value"] for r in recovery},
            {"resting_hr": 64, "hrv_rmssd": 31.813562},
        )
        self.assertEqual((workout["family"], workout["values"]["duration_s"]), ("run", 28800))
        self.assertEqual((workout["values"]["avg_hr"], workout["values"]["max_hr"]), (123, 146))
        self.assertAlmostEqual(workout["values"]["active_energy_kcal"], 1569.34033203125 / 4.184)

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

    def test_browser_return_requires_matching_state_once(self):
        # GIVEN the setup listener and a personal app
        browser = BrowserSignIn()
        client = TestClient(
            _make_app(None, None, 100, 5, sign_in=browser), base_url="http://localhost"
        )
        answers = {"client_id": "invented-id", "client_secret": "invented-secret"}

        def visit(url):
            state = parse_qs(urlsplit(url).query)["state"][0]
            self.assertEqual(client.get("/oauth/callback?state=wrong&code=bad").status_code, 400)
            params = {"state": state, "code": "invented-code"}
            self.assertEqual(client.get("/oauth/callback", params=params).status_code, 200)
            self.assertEqual(client.get("/oauth/callback", params=params).status_code, 400)
            return True

        def exchange(method, url, headers, body):
            form = parse_qs(body.decode())
            self.assertEqual(form["code"], ["invented-code"])
            self.assertEqual(form["client_secret"], [answers["client_secret"]])
            self.assertIn("code_verifier", form)
            return (
                200,
                {},
                b'{"access_token":"invented-access","refresh_token":"invented-refresh","expires_in":3600}',
            )

        # WHEN the browser returns to setup
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, {"TFS_HOME": folder}),
            patch("webbrowser.open", visit),
            patch.object(runner, "http_request", exchange),
            patch.object(
                runner,
                "run",
                side_effect=lambda name, op, payload, **kwargs: connector.connect(**payload),
            ),
        ):
            self.assertTrue(connect_source("whoop", answers, sign_in=browser))
            # THEN setup saved both tokens and app credentials together
            stored = json.loads(password_store.get("whoop:oauth"))
            self.assertEqual(stored["client_id"], answers["client_id"])
            self.assertEqual(stored["access_token"], "invented-access")
            self.assertEqual(stored["refresh_token"], "invented-refresh")

    def test_sign_in_requests_only_required_scopes_and_pkce(self):
        # GIVEN an app created by the user
        answers = {"client_id": "invented-id", "client_secret": "invented-secret"}
        # WHEN the connector starts sign-in
        result = connector.connect(answers)
        query = parse_qs(urlsplit(result["authorize_url"]).query)
        # THEN the browser sees only the challenge and the read scopes
        self.assertEqual(
            set(query["scope"][0].split()),
            {"offline", "read:sleep", "read:recovery", "read:workout"},
        )
        verifier = result["code_verifier"].encode("ascii")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier).digest()).decode().rstrip("=")
        self.assertEqual(query["code_challenge"], [challenge])
        self.assertEqual(query["state"], [result["state"]])
        self.assertNotIn(answers["client_secret"], result["authorize_url"])
