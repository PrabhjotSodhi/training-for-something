import base64
import hashlib
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from tfs import config, password_store
from tfs.cli.connect import connect_source, disconnect_source
from tfs.connectors.core import runner
from tfs.connectors.core.contract import load_manifests, to_utc_text
from tfs.importer.session import sync
from tfs.persistence.sqlite import connect
from tfs.web.server import BrowserSignIn, _make_app


class BrowserSignInTest(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"TFS_HOME": folder}))
        self.manifest = load_manifests()["whoop"].copy()
        self.spec = {
            "client_type": "own_app",
            "token_auth": "client_secret_post",
            "state_length": 8,
            "authorize_url": "https://provider.test/authorize",
            "token_url": "https://provider.test/token",
            "scopes": ["read", "offline"],
            "refresh_fields": {"scope": "offline"},
        }
        self.manifest["sign_in"] = self.spec
        self.enterContext(patch("tfs.cli.connect._manifest", return_value=self.manifest))
        self.enterContext(
            patch("tfs.importer.session.load_manifests", return_value={"sample": self.manifest})
        )
        self.browser = BrowserSignIn()
        self.client = self.enterContext(
            TestClient(
                _make_app(None, None, 100, 5, sign_in=self.browser), base_url="http://localhost"
            )
        )
        self.enterContext(patch("webbrowser.open", self.visit))
        self.network = self.enterContext(
            patch.object(runner, "http_request", side_effect=self.provider)
        )
        self.refreshes = []
        self.revoke = False
        self.issues_refresh = True
        self.answers = {"client_id": "invented-id", "client_secret": "invented-secret"}
        self.query = {}

    def visit(self, url):
        self.query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        if "state_length" in self.spec:
            self.assertEqual(len(self.query["state"]), self.spec["state_length"])
        callback = urlsplit(self.query["redirect_uri"]).path
        self.assertEqual(
            self.client.get(callback, params={"state": "wrong", "code": "bad"}).status_code, 400
        )
        params = {"state": self.query["state"], "code": "invented-code"}
        self.assertEqual(self.client.get(callback, params=params).status_code, 200)
        self.assertEqual(self.client.get(callback, params=params).status_code, 400)
        return True

    def provider(self, method, url, headers, body=None):
        if url.endswith("/discovery"):
            return (
                200,
                {},
                json.dumps(
                    {
                        "authorization_endpoint": "https://region.test/authorize",
                        "token_endpoint": "https://region.test/token",
                        "registration_endpoint": "https://region.test/connect/register",
                    }
                ).encode(),
            )
        if url.endswith("/connect/register"):
            fields = json.loads(body)
            self.assertEqual(fields["token_endpoint_auth_method"], "none")
            (self.registered_redirect,) = fields["redirect_uris"]
            return 201, {}, b'{"client_id":"registered"}'
        form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        self.assertLessEqual(self.spec.get("token_fields", {}).items(), form.items())
        if self.spec["client_type"] == "public":
            self.assertEqual(url, "https://region.test/token")
            self.assertEqual(form["client_id"], "registered")
            self.assertNotIn("client_secret", form)
            self.assertNotIn("Authorization", headers)
        elif self.spec["token_auth"] == "client_secret_basic":
            self.assertEqual(
                headers["Authorization"],
                "Basic " + base64.b64encode(b"invented-id:invented-secret").decode(),
            )
            self.assertNotIn("client_secret", form)
        else:
            self.assertEqual(form["client_secret"], self.answers["client_secret"])
        if form["grant_type"] == "authorization_code":
            self.assertEqual(
                (form["code"], form["redirect_uri"]), ("invented-code", self.query["redirect_uri"])
            )
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            self.assertEqual(
                self.query["code_challenge"], base64.urlsafe_b64encode(digest).decode().rstrip("=")
            )
            self.assertEqual(self.query["code_challenge_method"], "S256")
            self.assertEqual(self.query["scope"], "read offline")
            number = 0
        else:
            self.refreshes.append(form["refresh_token"])
            self.assertEqual(form.get("scope"), self.spec.get("refresh_fields", {}).get("scope"))
            if self.revoke:
                wrapped = "token_envelope" in self.spec
                return (
                    (200, {}, b'{"status":200}')
                    if wrapped
                    else (400, {}, b'{"error":"invalid_grant"}')
                )
            number = len(self.refreshes)
        reply = {"access_token": f"access-{number}", "expires_in": 3600, "x_user_id": 10579}
        if self.issues_refresh:
            reply["refresh_token"] = f"refresh-{number}"
        if "token_envelope" in self.spec:
            reply = {"status": 0, self.spec["token_envelope"]: reply}
        return 200, {}, json.dumps(reply).encode()

    def authorize(self):
        connect_source("sample", self.answers, sign_in=self.browser)

    def test_public_registration_and_basic_client_use_the_same_checked_callback(self):
        # GIVEN a personal app with Basic authentication
        self.spec["token_auth"] = "client_secret_basic"
        self.authorize()
        # WHEN a public app discovers and registers with its regional issuer
        self.spec.clear()
        self.spec.update(
            client_type="public",
            discovery_url="https://provider.test/discovery",
            scopes=["read", "offline"],
        )
        self.answers = {}
        self.authorize()
        # THEN registration, consent and the token request used the same return URL
        self.assertEqual(self.query["redirect_uri"], self.registered_redirect)
        self.assertEqual(self.query["client_id"], "registered")
        now = to_utc_text(datetime.now(UTC) + timedelta(hours=2))
        reply = {"files": [], "cursor": None, "auth_failed": False, "wait_until": None}
        with (
            closing(connect(config.db_path())) as conn,
            patch.object(runner, "run", return_value=reply) as fetch,
        ):
            self.assertIsNone(sync(conn, config.data_dir(), "sample", now=now).needs_you)
            self.assertEqual(fetch.call_args.args[2]["secrets"], {"access_token": "access-1"})

    def test_disconnect_hands_the_app_its_sign_in_then_forgets_it(self):
        # GIVEN a provider that names the user in its token reply
        self.authorize()
        # WHEN the person disconnects
        with patch.object(runner, "run", return_value={}) as hook:
            self.assertIsNone(disconnect_source("sample"))
        # THEN the app's disconnect step gets the token and user, and TFS forgets the sign-in
        secrets = hook.call_args.args[2]["secrets"]
        self.assertEqual((secrets["access_token"], secrets["x_user_id"]), ("access-0", 10579))
        self.assertIsNone(password_store.get("sample:oauth"))

    def test_concurrent_sync_refreshes_once_then_reconnects_after_revocation(self):
        # GIVEN an access token close to expiry and two syncs using separate connections
        self.authorize()
        now = to_utc_text(datetime.now(UTC) + timedelta(seconds=3595))
        seen = []

        def fetch(name, op, payload, **options):
            self.assertEqual(op, "fetch")
            credentials = payload["secrets"]
            self.assertEqual(set(credentials), {"access_token"})
            seen.append(credentials["access_token"])
            return {"files": [], "cursor": None, "auth_failed": False, "wait_until": None}

        def sync_once(instant):
            with closing(connect(config.db_path())) as conn:
                return sync(conn, Path(config.data_dir()), "sample", now=instant)

        # WHEN the overlapping runs refresh, then a 401 arrives while the new token is valid
        with patch.object(runner, "run", fetch), ThreadPoolExecutor(max_workers=2) as workers:
            for result in workers.map(sync_once, [now, now]):
                self.assertIsNone(result.needs_you)
        self.assertEqual(self.refreshes, ["refresh-0"])
        self.assertEqual(seen, ["access-1", "access-1"])
        with patch.object(
            runner,
            "run",
            side_effect=[
                {"auth_failed": True},
                {"files": [], "cursor": None, "auth_failed": False, "wait_until": None},
            ],
        ) as download:
            self.assertIsNone(sync_once(now).needs_you)
            self.assertEqual(download.call_args.args[2]["secrets"], {"access_token": "access-2"})
        self.assertEqual(self.refreshes, ["refresh-0", "refresh-1"])
        # THEN a rejected refresh disables the source until sign-in succeeds again
        self.revoke = True
        with patch.object(runner, "run", return_value={"auth_failed": True}):
            self.assertIn("Reconnect", sync_once(now).needs_you)
        with closing(connect(config.db_path())) as conn:
            self.assertEqual(
                conn.execute("SELECT enabled FROM sources WHERE connector='sample'").fetchone()[0],
                0,
            )
            self.authorize()
            self.assertEqual(
                conn.execute(
                    "SELECT enabled, last_error FROM sources WHERE connector='sample'"
                ).fetchone()[:],
                (1, None),
            )

    def test_grant_without_refresh_token_asks_to_reconnect_once_it_expires(self):
        # GIVEN a grant with no refresh token
        self.issues_refresh = False
        # THEN a provider that should refresh is refused at setup
        with self.assertRaises(runner.ConnectorUserError):
            self.authorize()
        # AND a provider marked long-lived connects
        self.spec["long_lived_token"] = True
        self.authorize()
        reply = {"files": [], "cursor": None, "auth_failed": False, "wait_until": None}

        def sync_at(instant):
            with closing(connect(config.db_path())) as conn:
                return sync(conn, Path(config.data_dir()), "sample", now=to_utc_text(instant))

        # WHEN TFS syncs before and after the grant expires
        with patch.object(runner, "run", return_value=reply) as fetch:
            before = sync_at(datetime.now(UTC) + timedelta(minutes=30))
            after = sync_at(datetime.now(UTC) + timedelta(hours=2))
        # THEN the token works until it expires, then the source asks for sign-in without a refresh
        self.assertIsNone(before.needs_you)
        self.assertEqual(fetch.call_count, 1)
        self.assertIn("Reconnect", after.needs_you)
        self.assertEqual(self.refreshes, [])

    def test_wrapped_token_replies_refresh_then_reconnect_when_the_status_refuses(self):
        # GIVEN a provider that needs an extra token field and wraps replies in its own status
        self.spec |= {
            "token_fields": {"action": "requesttoken"},
            "token_envelope": "body",
            "reconnect_statuses": [200, 401],
        }
        self.authorize()
        reply = {"files": [], "cursor": None, "auth_failed": False, "wait_until": None}

        def sync_at(hours):
            instant = to_utc_text(datetime.now(UTC) + timedelta(hours=hours))
            with closing(connect(config.db_path())) as conn:
                return sync(conn, Path(config.data_dir()), "sample", now=instant)

        # WHEN the token expires twice and the provider refuses the second refresh
        with patch.object(runner, "run", return_value=reply) as fetch:
            refreshed = sync_at(2)
            self.revoke = True
            refused = sync_at(4)
        # THEN the first refresh is read from inside the wrapper and the refusal asks for sign-in
        self.assertIsNone(refreshed.needs_you)
        self.assertEqual(fetch.call_args.args[2]["secrets"], {"access_token": "access-1"})
        self.assertIn("Reconnect", refused.needs_you)
        self.assertEqual(self.refreshes, ["refresh-0", "refresh-1"])
