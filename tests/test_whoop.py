import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tfs.connectors.testing.contract_checks import ConnectorContract
from tfs.connectors.whoop import connector
from tfs.web.server import BrowserSignIn

FIXTURES = Path(__file__).with_name("fixtures") / "whoop"
NOW = "2026-10-27T07:00:00Z"
ACCESS = {"access_token": "invented-access"}


class WhoopTests(ConnectorContract, unittest.TestCase):
    module = "tfs.connectors.whoop.connector"
    fixtures = [(str(path), path.stem) for path in sorted(FIXTURES.glob("*.json"))]
    fetch_args = {"cursor": None, "secrets": ACCESS}

    def test_documented_units_and_dates(self):
        # GIVEN the WHOOP collection examples
        # WHEN TFS reads the three pages
        sleep, *stages = self._read_records(str(FIXTURES / "sleep.json"), "sleep")
        recovery = self._read_records(str(FIXTURES / "recovery.json"), "recovery")
        workout, = self._read_records(str(FIXTURES / "workout.json"), "workout")
        # THEN sleep belongs to wake day, workouts to start day, and all units match TFS
        self.assertEqual((sleep["local_date"], workout["local_date"]), ("2022-04-24", "2022-04-23"))
        self.assertAlmostEqual(sleep["values"]["value"], (14905851 + 6630370 + 5879573) / 3600000)
        self.assertEqual({row["values"]["sleep_summary_key"] for row in stages}, {sleep["key"]})
        self.assertEqual({r["metric"]: r["values"]["value"] for r in recovery}, {"resting_hr": 64, "hrv_rmssd": 31.813562})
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
        self.assertEqual((result["files"], result["cursor"], result["wait_until"]), ([], cursor, "2026-10-27T07:00:17Z"))

    def test_browser_return_requires_matching_state_once(self):
        # GIVEN a browser sign-in with a pending state
        browser = BrowserSignIn()
        def visit(url):
            self.assertFalse(browser.receive("wrong", "bad"))
            self.assertTrue(browser.receive("expected", "invented-code"))
            self.assertFalse(browser.receive("expected", "replayed"))
            return True
        # WHEN the browser returns to setup
        with patch("webbrowser.open", visit):
            code = browser.authorize("https://example.test/auth", "expected")
        # THEN only the first matching code reaches the token exchange
        self.assertEqual(code, "invented-code")
        self.assertFalse(browser.receive("expected", "late"))

    def test_sign_in_requests_only_required_scopes_and_pkce(self):
        # GIVEN an app created by the user
        answers = {"client_id": "invented-id", "client_secret": "invented-secret"}
        # WHEN the connector starts sign-in
        result = connector.connect(answers)
        query = parse_qs(urlsplit(result["authorize_url"]).query)
        # THEN the browser sees only the challenge and the read scopes
        self.assertEqual(set(query["scope"][0].split()), {"offline", "read:sleep", "read:recovery", "read:workout"})
        verifier = result["code_verifier"].encode("ascii")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier).digest()).decode().rstrip("=")
        self.assertEqual(query["code_challenge"], [challenge])
        self.assertEqual(query["state"], [result["state"]])
        self.assertNotIn(answers["client_secret"], result["authorize_url"])
