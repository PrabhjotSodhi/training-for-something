import http.client
import json
import subprocess
import types
import unittest
from contextlib import closing
from unittest import mock

from tfs import config
from tfs.cli import _tailscale
from tfs.web.connect import tailscale_router
from tfs.web.server import ServeIdentity, make_server

HOST = "studio.example-tailnet.ts.net"
LOGIN = "member@example.test"
TARGET = "http://127.0.0.1:47823"
SERVE = ("serve", "--bg", TARGET)
READS = {("status", "--json"), ("serve", "status", "--json")}


class TailscaleStepsTest(unittest.TestCase):
    """The browser's steps to phone access, against an invented Tailscale program."""

    def setUp(self) -> None:
        self.installed = True
        self.signed_in = True
        self.serve: dict | str = {}
        self.answer = subprocess.CompletedProcess([], 0, b"Available within your tailnet", b"")
        self.commands: list[tuple[str, ...]] = []
        self.enterContext(
            mock.patch.object(
                _tailscale, "_program", lambda: "tailscale" if self.installed else None
            )
        )
        # Only this module gets the fake: Python itself also calls subprocess.run on Windows.
        fake = types.SimpleNamespace(**vars(subprocess) | {"run": self.run_tailscale})
        self.enterContext(mock.patch.object(_tailscale, "subprocess", fake))
        self.live = ServeIdentity()
        server = make_server(
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            routers=[tailscale_router(self.live, None)],
            serve_identity=self.live,
        )
        server.start()
        self.addCleanup(server.stop)
        self.port = server.sock.getsockname()[1]

    def run_tailscale(self, command: list[str], **_) -> subprocess.CompletedProcess:
        args = tuple(command[1:])
        self.commands.append(args)
        # Funnel, another port or any other change fails here, and so does the request.
        self.assertIn(args, READS | {SERVE})
        if args == SERVE:
            if self.answer.returncode == 0:
                self.serve = self.route(TARGET)
            return self.answer
        status = {"BackendState": "NeedsLogin", "Self": {}}
        if self.signed_in:
            status = {
                "BackendState": "Running",
                "Self": {"DNSName": f"{HOST}.", "UserID": 1},
                "User": {"1": {"LoginName": LOGIN}},
            }
        found = status if args == ("status", "--json") else self.serve
        return subprocess.CompletedProcess(command, 0, json.dumps(found).encode(), b"")

    def route(self, target: str) -> dict:
        return {
            "TCP": {"443": {"HTTPS": True}},
            "Web": {f"{HOST}:443": {"Handlers": {"/": {"Proxy": target}}}},
        }

    def ask(self, method: str, headers: dict | None = None) -> tuple[int, dict]:
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            own = {"Origin": f"http://{config.SCREEN_HOST}:{self.port}", "X-TFS-Write": "1"}
            c.request(method, "/api/phones/tailscale", headers=own if headers is None else headers)
            response = c.getresponse()
            return response.status, json.loads(response.read())

    def step(self, method: str = "GET") -> str:
        status, body = self.ask(method)
        self.assertEqual(status, 200, body)
        return body["step"]

    def test_each_step_shows_until_the_person_finishes_it(self) -> None:
        # GIVEN a computer without Tailscale, WHEN the person works through the steps
        self.installed = self.signed_in = False
        found = [self.step()]
        self.installed = True
        found.append(self.step())
        self.signed_in = True
        found.append(self.step())

        # THEN each check finds the next step, and looking alone changed nothing
        self.assertEqual(found, ["install", "sign_in", "turn_on"])
        self.assertNotIn(SERVE, self.commands)

        # AND one press shares TFS, and TFS then lets this login in without a restart
        self.assertEqual(self.ask("POST")[1]["link"], f"https://{HOST}/")
        self.assertEqual(self.step(), "ready")
        self.assertEqual(self.commands.count(SERVE), 1)
        self.assertEqual(self.live.login, LOGIN)

    def test_a_press_before_sign_in_changes_nothing(self) -> None:
        self.signed_in = False
        self.assertEqual(self.step("POST"), "sign_in")
        self.assertNotIn(SERVE, self.commands)

    def test_unreadable_settings_change_nothing(self) -> None:
        self.serve = "not settings"
        self.assertEqual([self.ask(method)[0] for method in ("GET", "POST")], [422, 422])
        self.assertNotIn(SERVE, self.commands)

    def test_approval_shows_only_a_tailscale_link(self) -> None:
        # GIVEN Tailscale asks for approval
        link = "https://login.tailscale.com/f/serve?node=invented"
        self.answer = subprocess.CompletedProcess(
            [], 1, b"", f"To enable, visit:\n {link}".encode()
        )
        # WHEN the person presses the button, THEN they get that link
        body = self.ask("POST")[1]
        self.assertEqual((body["step"], body["link"]), ("approve", link))
        # AND any other link in the output stays hidden
        self.answer = subprocess.CompletedProcess(
            [], 1, b"", b"https://login.tailscale.com.example.test/"
        )
        status, body = self.ask("POST")
        self.assertEqual(status, 422)
        self.assertNotIn("example.test", json.dumps(body))

    def test_a_taken_port_443_stays_as_it_is(self) -> None:
        funnel = self.route(TARGET) | {"AllowFunnel": {f"{HOST}:443": True}}
        for name, taken in {
            "other app": self.route("http://127.0.0.1:3000"),
            "Funnel": funnel,
        }.items():
            with self.subTest(name):
                # GIVEN another service, or a public Funnel, on port 443
                self.serve = taken
                # WHEN the person presses the button anyway
                body = self.ask("POST")[1]
                # THEN TFS runs nothing and shows a private command for another port
                self.assertEqual(body["step"], "port_taken")
                self.assertTrue(body["command"].endswith(f"serve --bg --https=8443 {TARGET}"))
                self.assertNotIn(SERVE, self.commands)

    def test_only_the_computers_own_screen_reads_or_starts_it(self) -> None:
        # GIVEN the person's own phone on Tailscale, and a page from another site
        self.live.login = LOGIN
        phone = {
            "Host": HOST,
            "Origin": f"https://{HOST}",
            "X-TFS-Write": "1",
            "Tailscale-User-Login": LOGIN,
        }
        # WHEN they ask, THEN TFS refuses them before it runs Tailscale at all
        self.assertEqual([self.ask(method, phone)[0] for method in ("GET", "POST")], [404, 404])
        self.assertEqual(self.ask("POST", {"Origin": "https://example.test"})[0], 403)
        self.assertEqual(self.commands, [])


if __name__ == "__main__":
    unittest.main()
