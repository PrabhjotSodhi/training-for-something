import http.client
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from tfs import config
from tfs.cli import start
from tfs.connectors.core import runner
from tfs.persistence import sqlite
from tfs.persistence.migrations import migrate
from tfs.web import connect
from tfs.web.connect import computer_router, connect_router, import_router
from tfs.web.devices import Devices
from tfs.web.file_import import FileImports
from tfs.web.server import BrowserSignIn, HomeWifi, ServeIdentity, make_server


class ConnectApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.calls: list[tuple] = []
        self.problem: str | None = None
        self.notice: str | None = None
        self.sign_in = BrowserSignIn()

        def connect_app(name: str, answers: dict, *, sign_in: BrowserSignIn) -> None:
            self.calls.append((name, answers, sign_in))
            if answers.get("api_key") == "wrong":
                raise runner.ConnectorUserError("Garmin rejected the key. Create a new one.")

        router = connect_router(
            self.sign_in,
            connect_app=connect_app,
            connect_tool=lambda label: self.problem,
            disconnect_app=lambda name: self.notice,
            pair=lambda name: f"http://192.0.2.5:48200/setup/{name}-code",
            pair_dashboard=lambda: "http://192.0.2.5:48200/pair/one-time-code",
        )
        server = make_server(
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            routers=[
                router,
                computer_router(Devices(Path("unused.db"))),
                import_router(FileImports(Path("unused"), lambda: None)),
            ],
            serve_identity=ServeIdentity("member@example.test"),
        )
        server.start()
        self.addCleanup(server.stop)
        self.port = server.sock.getsockname()[1]

    def post(self, path: str, body: dict, tailnet: str | None = None) -> tuple[int, dict]:
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            headers = {
                "Origin": f"http://{config.SCREEN_HOST}:{self.port}",
                "X-TFS-Write": "1",
                "Content-Type": "application/json",
            }
            if tailnet:
                headers |= {
                    "Host": tailnet,
                    "Origin": f"https://{tailnet}",
                    "Tailscale-User-Login": "member@example.test",
                }
            c.request("POST", path, json.dumps(body), headers)
            response = c.getresponse()
            return response.status, json.loads(response.read())

    def test_an_app_connects_with_its_answers_or_says_why_not(self) -> None:
        # GIVEN the welcome's Garmin sheet
        # WHEN the person pastes a key the connector accepts, then one it rejects
        accepted = self.post("/api/apps/garmin/connect", {"answers": {"api_key": "good"}})
        rejected = self.post("/api/apps/garmin/connect", {"answers": {"api_key": "wrong"}})

        # THEN the first connects through the shared sign-in, and the second shows the reason
        self.assertEqual(accepted, (200, {"ok": True}))
        self.assertEqual(self.calls[0], ("garmin", {"api_key": "good"}, self.sign_in))
        self.assertEqual(
            rejected, (422, {"ok": False, "error": "Garmin rejected the key. Create a new one."})
        )

    def test_an_app_disconnects_and_says_what_the_app_did_not_do(self) -> None:
        # WHEN the person disconnects Polar, once cleanly and once when Polar refuses
        clean = self.post("/api/apps/polar/disconnect", {})
        self.notice = "Disconnected on this computer. Polar could not remove TFS."
        refused = self.post("/api/apps/polar/disconnect", {})

        # THEN both disconnect, and the second passes on what Polar did not do
        self.assertEqual(clean, (200, {"ok": True, "notice": None}))
        self.assertEqual(refused, (200, {"ok": True, "notice": self.notice}))

    def test_a_phone_through_tailscale_cannot_reach_computer_only_settings(self) -> None:
        # GIVEN the person's own phone on their tailnet
        tailnet = "my-pc.tail1234.ts.net"
        # WHEN it tries to turn updates off, forget phones or disconnect an app
        paths = [
            "/api/settings/auto-update",
            "/api/settings/start-at-sign-in",
            "/api/phones/forget",
            "/api/apps/polar/disconnect",
            "/api/apps/apple_health/import?file=export.zip",
        ]
        answers = [self.post(path, {"on": False}, tailnet)[0] for path in paths]
        # THEN none of them exist there, and Settings says to use the computer
        self.assertEqual(answers, [404] * 5)

    def test_settings_turns_updates_off_and_forgets_phones(self) -> None:
        # GIVEN a fresh TFS folder with one paired phone
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.dict("os.environ", {"TFS_HOME": folder}))
        with closing(sqlite.connect(config.db_path())) as conn:
            migrate(conn)
            conn.execute("INSERT INTO phone_pairings (secret_hash) VALUES ('token')")
            conn.commit()

        # WHEN the person turns updates off, then forgets all phones
        off = self.post("/api/settings/auto-update", {"on": False})
        forgot = self.post("/api/phones/forget", {})

        # THEN updates stay off and no phone can reach TFS
        self.assertEqual((off, forgot), ((200, {"on": False}), (200, {"ok": True})))
        self.assertFalse(config.auto_enabled(Path(folder)))
        with closing(sqlite.connect(config.db_path())) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM phone_pairings").fetchone()[0], 0)

    def test_settings_turns_starting_at_sign_in_on(self) -> None:
        with mock.patch.object(connect.sign_in_start, "turn") as turn:
            answer = self.post("/api/settings/start-at-sign-in", {"on": True})
        self.assertEqual(answer, (200, {"on": True}))
        turn.assert_called_once_with(True)

    def test_an_ai_tool_connects_or_says_why_not(self) -> None:
        # GIVEN an installed AI tool
        path = f"/api/tools/{quote('Claude Code')}/connect"

        # WHEN the connection works, then when it fails
        connected = self.post(path, {})
        self.problem = "Could not install the TFS skill in Claude Code."
        failed = self.post(path, {})

        # THEN the screen gets OK, then the problem in plain words
        self.assertEqual(connected, (200, {"ok": True}))
        self.assertEqual(failed, (422, {"ok": False, "error": self.problem}))

    def test_a_phone_app_or_a_phone_gets_a_link_and_a_code_to_scan(self) -> None:
        for path, link in (
            ("/api/apps/health_auto_export/pair", "/setup/health_auto_export-code"),
            ("/api/phones/pair", "/pair/one-time-code"),
        ):
            with self.subTest(path):
                # GIVEN the Health Auto Export sheet, or Pair a phone in Settings
                # WHEN the person asks for a code
                status, body = self.post(path, {})

                # THEN the screen gets the phone link and a QR code to show
                self.assertEqual(status, 200)
                self.assertEqual(body["link"], f"http://192.0.2.5:48200{link}")
                self.assertTrue(body["qr"].startswith("<svg"))


class PairPhoneTest(unittest.TestCase):
    def test_the_phone_page_and_its_automations_use_one_address(self) -> None:
        tailnet = "https://laptop.example-tailnet.ts.net:8444/"
        for served, home in ((None, "http://192.0.2.5:48200/"), (tailnet, tailnet)):
            with self.subTest(served=served):
                # GIVEN home Wi-Fi, or Tailscale Serve while Windows blocks the Wi-Fi
                wifi = HomeWifi(Path(tempfile.mkdtemp()) / "tfs.db")
                blocked = "Wi-Fi blocked" if served else None
                with (
                    mock.patch.object(connect, "connect_source") as connect_source,
                    mock.patch.object(connect.password_store, "get", return_value="upload-token"),
                    mock.patch.object(connect, "wifi_host", return_value="192.0.2.5"),
                    mock.patch.object(start, "wifi_blocked", return_value=blocked),
                    mock.patch.object(connect._tailscale, "phone_link", return_value=served),
                ):
                    # WHEN the welcome pairs Health Auto Export
                    link = connect.pair_phone("health_auto_export", wifi, 48200)

                # THEN the scanned link and both automations use the same single address
                assert wifi.setup is not None
                code, visit = wifi.setup
                connect_source.assert_called_once_with("health_auto_export", {})
                self.assertEqual(link, f"{home}setup/{code}")
                page = visit().body.decode()
                pushes = quote(f"{home}push/health_auto_export", safe="")
                self.assertEqual(page.count(f"com.HealthExport://automation?url={pushes}&"), 2)
                self.assertNotIn("%28", page)
                self.assertIn("upload-token", page)
                self.assertNotIn("press Enter", page)

    def test_a_phone_opens_the_dashboard_through_tailscale_or_a_one_time_wifi_code(self) -> None:
        folder = self.enterContext(tempfile.TemporaryDirectory())
        tailnet = "https://laptop.example-tailnet.ts.net:8444/"

        def link(served: str | None, blocked: str | None, port: int | None = 48200) -> str:
            with (
                mock.patch.dict("os.environ", {"TFS_HOME": folder}),
                mock.patch("tfs.web.pairing.wifi_host", return_value="192.0.2.5"),
                mock.patch.object(start, "wifi_blocked", return_value=blocked),
                mock.patch.object(connect._tailscale, "phone_link", return_value=served),
            ):
                return connect.pair_dashboard(port)

        # GIVEN Tailscale Serve, WHEN Settings asks for a link, THEN the phone gets its address
        self.assertEqual(link(tailnet, "Wi-Fi blocked"), tailnet)

        # GIVEN home Wi-Fi, WHEN Settings asks, THEN the phone gets a one-time pairing code
        self.assertTrue(link(None, None).startswith("http://192.0.2.5:48200/pair/"))
        with closing(sqlite.connect(Path(folder) / "tfs.db", "read_only")) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM phone_pairings").fetchone()[0], 1)

        # GIVEN Windows blocks home Wi-Fi, WHEN Settings asks, THEN it says why
        with self.assertRaisesRegex(runner.ConnectorUserError, "Wi-Fi blocked"):
            link(None, "Wi-Fi blocked")

        # GIVEN no Tailscale and the Wi-Fi door off, WHEN Settings asks, THEN it says how to open it
        with self.assertRaisesRegex(runner.ConnectorUserError, "start --home-wifi"):
            link(None, None, port=None)

    def test_a_firewall_block_stops_pairing_before_the_phone_gets_a_code(self) -> None:
        # GIVEN Windows blocks Python on home networks
        wifi = HomeWifi(Path(tempfile.mkdtemp()) / "tfs.db")
        connected: list[str] = []
        with (
            mock.patch.object(connect, "connect_source", lambda name, _: connected.append(name)),
            mock.patch.object(start, "_firewall_state", lambda: (True, ["Python"])),
            mock.patch.object(start.sys, "platform", "win32"),
            mock.patch.object(connect._tailscale, "phone_link", return_value=None),
            # WHEN the welcome pairs Health Auto Export
            self.assertRaisesRegex(runner.ConnectorUserError, "Windows is blocking Python"),
        ):
            connect.pair_phone("health_auto_export", wifi, 48200)

        # THEN nothing is connected and no phone page is served
        self.assertEqual(connected, [])
        self.assertIsNone(wifi.setup)


class ToolVerificationTest(unittest.TestCase):
    def test_provider_must_be_connected_after_install(self) -> None:
        tool = connect.providers.PROVIDERS[0]
        with (
            mock.patch.object(connect.providers, "find", return_value="tool"),
            mock.patch.object(connect.providers, "connect", return_value=None),
            mock.patch.object(connect.providers, "is_connected", side_effect=[False, True]),
        ):
            self.assertIn("verify", connect.connect_tool(tool.label))
            self.assertIsNone(connect.connect_tool(tool.label))

    def test_desktop_tool_must_be_connected_after_registration(self) -> None:
        tool = connect.mcp_tools.TOOLS[0]
        with (
            mock.patch.object(connect.mcp_tools, "find", return_value="tool"),
            mock.patch.object(connect.mcp_tools, "add", return_value=None),
            mock.patch.object(connect.mcp_tools, "is_connected", side_effect=[False, True]),
        ):
            self.assertIn("verify", connect.connect_tool(tool.label))
            self.assertIsNone(connect.connect_tool(tool.label))
