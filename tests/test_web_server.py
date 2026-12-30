import hashlib
import http.client
import json
import os
import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from fastapi import APIRouter

from tests.helpers import open_database
from tfs import config, providers
from tfs.web.server import HomeWifi, ServeIdentity, make_server
from tfs.web.settings import ToolChecks, settings_reader

# Client side only. A broken server fails a test instead of hanging it.
SAFETY_TIMEOUT_S = 10


def half_push(host: str = "localhost") -> bytes:
    """Build a push to /push/x that promises 5 body bytes and sends 2."""
    return f"POST /push/x HTTP/1.1\r\nHost: {host}\r\nContent-Length: 5\r\n\r\nhe".encode()


class ServerTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.calls: list[tuple[str, bytes]] = []
        self.started = threading.Event()
        lookup = mock.patch("tfs.web.server.own_addresses", return_value=set())
        lookup.start()
        self.addCleanup(lookup.stop)

    def recording_handler(self, name, body, headers):
        self.started.set()
        self.calls.append((name, body.read()))
        return 200, {"ok": True}

    def start(self, push_handler=None, **options) -> None:
        self.server = make_server(
            config.SCREEN_HOST, 0, push_handler=push_handler or self.recording_handler, **options
        )
        self.server.start()
        self.addCleanup(self.server.stop)

    def request(self, method: str, path: str, body=None, headers=None):
        """Send one request. Return the status and the body."""
        host, port = self.server.sock.getsockname()
        client = http.client.HTTPConnection(host, port, timeout=SAFETY_TIMEOUT_S)
        self.addCleanup(client.close)
        client.request(method, path, body, headers or {})
        response = client.getresponse()
        return response.status, response.read()

    def connect(self) -> socket.socket:
        sock = socket.create_connection(self.server.sock.getsockname(), timeout=SAFETY_TIMEOUT_S)
        self.addCleanup(sock.close)
        return sock

    def status_after_close(self, sock: socket.socket) -> int:
        """Read until the server closes the connection. Return the status, or 0 if none came."""
        data = b""
        while chunk := sock.recv(65536):
            data += chunk
        return int(data.split(b" ", 2)[1]) if data else 0


class RoutesTest(ServerTestCase):
    def test_settings_lists_connections_and_reuses_tool_checks_for_sixty_seconds(self):
        # GIVEN one connected source, a paired phone and an unused pairing code
        conn = open_database(self)
        db = Path(conn.execute("PRAGMA database_list").fetchone()[2])
        conn.execute(
            "INSERT INTO sources (connector, last_received_at) VALUES ('hevy', '2026-11-01T00:00:00Z')"
        )
        conn.execute(
            "INSERT INTO phone_pairings (secret_hash, code_expires_at) VALUES (x'01', NULL), (x'02', '2099-01-01')"
        )
        self.enterContext(mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(db.parent)}))
        (db.parent / ".claude.json").write_text(
            json.dumps(
                {"mcpServers": {"tfs": {"command": sys.executable, "args": ["-m", "tfs", "mcp"]}}}
            )
        )
        tools = ToolChecks()
        self.start(settings=settings_reader(db, tools))
        with (
            mock.patch.object(providers, "find", side_effect=lambda tool: tool.command),
            mock.patch.object(providers.mcp_tools, "find", return_value=None),
            mock.patch.object(
                providers,
                "run_command",
                side_effect=lambda argv: (True, providers.PLUGIN if argv[0] == "claude" else ""),
            ) as run,
            mock.patch("tfs.web.settings.monotonic", return_value=100) as clock,
        ):
            # WHEN the page loads the fast rows, then asks for tool status twice
            fast = json.loads(self.request("GET", "/api/settings?check_tools=false")[1])
            run.assert_not_called()
            result = json.loads(self.request("GET", "/api/settings")[1])
            clock.return_value += 59
            self.assertEqual(json.loads(self.request("GET", "/api/settings")[1]), result)
            # THEN each installed program ran once and a fresh visit after expiry checks again
            self.assertEqual(run.call_count, 2)
            # AND the fast rows hold the last answer, even once it is old
            clock.return_value += 1
            stale = json.loads(self.request("GET", "/api/settings?check_tools=false")[1])
            self.assertEqual(stale["tools"], result["tools"])
            self.assertEqual(run.call_count, 2)
            self.request("GET", "/api/settings")
            self.assertEqual(run.call_count, 4)
            # WHEN one tool fails to connect and then connects
            for problem, status in (("No.", "Found, not connected"), (None, "Connected")):
                self.assertEqual(tools.connect(lambda _, answer=problem: answer, "Codex"), problem)
                # THEN the fast rows show its true state at once
                rows = json.loads(self.request("GET", "/api/settings?check_tools=false")[1])
                self.assertIn({"label": "Codex", "status": status}, rows["tools"])
        self.assertEqual(
            fast["phones"], [{"id": 1, "name": None, "device": None, "paired_at": None}]
        )
        self.assertTrue(all(tool["status"] is None for tool in fast["tools"]))
        self.assertEqual(
            {tool["status"] for tool in result["tools"]},
            {"Connected", "Found, not connected", "Not installed"},
        )
        self.assertIn(
            {
                "name": "hevy",
                "label": "Hevy",
                "connected": True,
                "last_received_at": "2026-11-01T00:00:00Z",
                "quiet": False,
                "way": "key",
                "asks": [{"key": "api_key", "label": "API key", "secret": True}],
                "opens": "https://developers.hevy.com/api-key",
                "steps": ["Needs Hevy Pro."],
                "file_import": None,
            },
            fast["apps"],
        )
        ways = {app["name"]: app["way"] for app in fast["apps"]}
        self.assertEqual(
            (ways["oura"], ways["health_auto_export"], ways["apple_health"]),
            ("sign_in", "phone", "file"),
        )
        self.assertTrue(any(not app["connected"] for app in fast["apps"]))
        self.assertEqual(
            self.request("GET", "/api/settings", headers={"Host": "unknown.test"})[0], 421
        )

    def test_ping_answers_tfs(self):
        # GIVEN a running server
        self.start()
        # WHEN a client asks for /ping
        reply = self.request("GET", "/ping")
        # THEN it answers 200 tfs
        self.assertEqual(reply, (200, b"tfs"))

    def test_phone_origin_and_host_reach_ping(self):
        # GIVEN a phone opens the dashboard through private HTTPS
        host = "laptop.example-tailnet.ts.net"
        self.start(serve_identity=ServeIdentity("mémber@example.test"))
        # WHEN it requests the engine on the same origin
        reply = self.request(
            "GET",
            "/ping",
            headers={
                "Host": host,
                "Origin": f"https://{host}",
                "Tailscale-User-Login": "=?utf-8?q?m=C3=A9mber@example.test?=",
            },
        )
        # THEN the engine answers
        self.assertEqual(reply, (200, b"tfs"))

    def test_other_paths_are_not_found(self):
        # GIVEN a running server
        self.start()
        # WHEN a client asks for a path that is not /ping or /push/<name>
        paths = ("GET", "/api/overview"), ("GET", "/docs"), ("GET", "/openapi.json")
        pushes = ("POST", "/other"), ("POST", "/push/"), ("POST", "/push/a/b")
        # THEN every one gets 404 and no push reaches the handler
        for method, path in (*paths, *pushes):
            with self.subTest(path=path):
                self.assertEqual(self.request(method, path)[0], 404)
        self.assertEqual(self.calls, [])

    def test_a_missing_dashboard_folder_gives_the_build_line_and_pushes_still_work(self):
        # GIVEN a server whose dashboard folder was never built
        with (
            tempfile.TemporaryDirectory() as empty,
            mock.patch("tfs.web.server.DASHBOARD_DIR", Path(empty) / "dashboard"),
        ):
            self.start()
            # WHEN a client asks for /
            status, body = self.request("GET", "/")
        # THEN it gets a line that says how to build it
        self.assertEqual(status, 200)
        self.assertIn(b"npm --prefix dashboard run build", body)
        # AND a push still works
        self.assertEqual(self.request("POST", "/push/x", b"hi")[0], 200)

    def test_a_push_reaches_the_handler_with_its_name_body_and_headers(self):
        # GIVEN a handler that records what it gets
        seen = []

        def handler(name, body, headers):
            seen.append((name, body.read(), headers["Authorization"]))
            return 200, {"ok": True}

        self.start(push_handler=handler)
        # WHEN a client posts a body with a token
        status, body = self.request("POST", "/push/x", b"hello", {"Authorization": "Bearer t"})
        # THEN the handler gets all three and its payload comes back
        self.assertEqual((status, json.loads(body)), (200, {"ok": True}))
        self.assertEqual(seen, [("x", b"hello", "Bearer t")])

    def test_the_handler_status_and_payload_are_sent_back(self):
        # GIVEN a handler that refuses
        self.start(push_handler=lambda name, body, headers: (401, {"ok": False, "error": "no"}))
        # WHEN a client pushes
        status, body = self.request("POST", "/push/x", b"")
        # THEN the client gets that status and payload
        self.assertEqual((status, json.loads(body)), (401, {"ok": False, "error": "no"}))

    def test_an_empty_body_and_a_body_of_exactly_max_body_are_allowed(self):
        # GIVEN a server with a 5 byte limit
        self.start(max_body=5)
        # WHEN a client pushes 0 bytes, then 5 bytes
        statuses = [self.request("POST", "/push/x", body)[0] for body in (b"", b"hello")]
        # THEN both get 200
        self.assertEqual(statuses, [200, 200])
        self.assertEqual(self.calls, [("x", b""), ("x", b"hello")])

    def test_handler_errors_and_their_causes_never_reach_the_response_or_the_logs(self):
        # GIVEN a handler that fails with a token in its message and in its cause
        token, cause_token = "tok-invented-7f3a", "tok-invented-c91d"

        def handler(name, body, headers):
            raise RuntimeError(f"failed with {token}") from ValueError(f"caused by {cause_token}")

        self.start(push_handler=handler)
        # WHEN a client pushes
        with self.assertLogs(level="DEBUG") as logs:
            status, body = self.request("POST", "/push/x", b"")
            self.assertEqual(self.request("GET", "/ping"), (200, b"tfs"))
        # THEN it gets 500, neither token appears anywhere, and nothing logs a traceback
        self.assertEqual(status, 500)
        for secret in (token, cause_token):
            with self.subTest(secret=secret):
                self.assertNotIn(secret.encode(), body)
                self.assertNotIn(secret, "\n".join(logs.output))
        self.assertEqual([record.exc_info for record in logs.records], [None] * len(logs.records))

    def test_a_handler_that_returns_the_wrong_shape_gives_500(self):
        # GIVEN a handler that returns things that are not (status, payload)
        results = [None, (200, {"ok": object()}), (999, {}), ("200", {})]
        self.start(push_handler=lambda name, body, headers: results.pop(0))
        # WHEN a client pushes four times
        for _ in range(4):
            # THEN each gets 500 and the server keeps answering
            with self.assertLogs("tfs.web.server", level="ERROR"):
                self.assertEqual(self.request("POST", "/push/x", b"")[0], 500)
        self.assertEqual(self.request("GET", "/ping")[0], 200)

    def test_a_request_for_another_host_gets_421_and_reaches_nothing(self):
        # GIVEN a running server
        self.start()
        # WHEN a client sends a Host that is not this computer, or its Tailscale or local name
        for method, path in (("GET", "/ping"), ("POST", "/push/x")):
            with self.subTest(path=path):
                # THEN it gets 421
                self.assertEqual(self.request(method, path, headers={"Host": "evil.test"})[0], 421)
        # AND only the local name is answered when the login is unknown
        for headers, expected in (
            ({"Host": "my-pc.tail1234.ts.net", "Tailscale-User-Login": "guest@example.test"}, 403),
            ({"Host": "localhost", "X-Forwarded-Host": "localhost"}, 403),
            ({"Host": f"{socket.gethostname()}.local:47823"}, 200),
        ):
            with self.subTest(headers=headers):
                self.assertEqual(self.request("GET", "/ping", headers=headers)[0], expected)
        self.assertEqual(self.calls, [])

    def test_a_push_to_the_computers_own_ip_address_is_accepted(self):
        # GIVEN a server on a computer whose address is 192.0.2.7
        with mock.patch("tfs.web.server.own_addresses", return_value={"192.0.2.7"}):
            self.start(home_wifi=HomeWifi(Path("unused.db")))
        # WHEN a push arrives with that address as the Host
        status = self.request("POST", "/push/x", b"hi", headers={"Host": "192.0.2.7:47824"})[0]
        # THEN it is accepted
        self.assertEqual(status, 200)
        # AND another IP address or a made-up name gets 421. No body: Windows can drop a refusal sent before the body is read
        for host in ("192.0.2.8:47824", "evil.test"):
            with self.subTest(host=host):
                self.assertEqual(self.request("POST", "/push/x", headers={"Host": host})[0], 421)
        self.assertEqual(len(self.calls), 1)

    def test_the_home_wifi_server_refuses_unpaired_screen_requests(self):
        # GIVEN a server for the home Wi-Fi door
        self.start(home_wifi=HomeWifi(Path("unused.db")), overview=lambda: None)
        # WHEN a client asks for a screen, an API route or /ping
        for path in ("/", "/api/overview", "/api/settings", "/ping", "/docs"):
            # THEN it gets 404
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)
        # AND a push still works
        self.assertEqual(self.request("POST", "/push/x", b"hi")[0], 200)


class WriteGuardTest(ServerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.writes: list[str] = []
        self.router = APIRouter()

        @self.router.api_route("/api/invented", methods=["POST", "PUT", "PATCH", "DELETE"])
        def invented() -> dict:
            self.writes.append("ran")
            return {"ok": True}

    def send(self, method: str, headers: list[tuple[str, str]]) -> tuple[int, bytes]:
        """Send headers as given, repeats included, with no Host unless listed."""
        client = http.client.HTTPConnection(*self.server.sock.getsockname(), SAFETY_TIMEOUT_S)
        self.addCleanup(client.close)
        client.putrequest(method, "/api/invented", skip_host=True, skip_accept_encoding=True)
        for name, value in headers:
            client.putheader(name, value)
        client.endheaders()
        response = client.getresponse()
        return response.status, response.read()

    def own_host(self) -> str:
        return "{}:{}".format(*self.server.sock.getsockname())

    def test_a_write_with_the_header_from_its_own_origin_reaches_the_handler(self):
        # GIVEN the screen listener with a write route
        self.start(routers=[self.router])
        host = self.own_host()
        # WHEN the dashboard sends a change with the header from its own origin
        status, body = self.send(
            "POST", [("Host", host), ("Origin", f"http://{host}"), ("X-TFS-Write", "1")]
        )
        # THEN the handler runs
        self.assertEqual((status, json.loads(body)), (200, {"ok": True}))
        self.assertEqual(self.writes, ["ran"])

    def test_a_write_without_the_header_or_from_another_origin_gets_403_and_runs_nothing(self):
        # GIVEN the screen listener with a write route
        self.start(routers=[self.router])
        host = self.own_host()
        same = ("Origin", f"http://{host}")
        header = ("X-TFS-Write", "1")
        port = int(host.rsplit(":", 1)[1])
        refused = {
            "no header": [same],
            "header not 1": [same, ("X-TFS-Write", "true")],
            "header twice": [same, header, header],
            "no origin": [header],
            "null origin": [("Origin", "null"), header],
            "other site": [("Origin", "https://evil.example"), header],
            "other port": [("Origin", f"http://127.0.0.1:{port + 1}"), header],
            "origin with a user": [("Origin", f"http://evil@{host}"), header],
            "origin with a path": [("Origin", f"http://{host}/x"), header],
            "other scheme": [("Origin", f"file://{host}"), header],
            "origin twice": [same, ("Origin", "https://evil.example"), header],
        }
        for case, headers in refused.items():
            for method in ("POST", "DELETE"):
                with self.subTest(case=case, method=method):
                    # WHEN a write arrives without the header or from another origin
                    status, body = self.send(method, [("Host", host), *headers])
                    # THEN TFS answers 403 and the handler never runs
                    self.assertEqual(status, 403)
                    self.assertFalse(json.loads(body)["ok"])
        self.assertEqual(self.writes, [])

    def test_host_and_tailscale_login_checks_still_refuse_a_write_with_the_header(self):
        # GIVEN the screen listener with a write route and a known Tailscale login
        self.start(routers=[self.router], serve_identity=ServeIdentity("member@example.test"))
        tailnet = "my-pc.tail1234.ts.net"
        for headers, expected in (
            # WHEN a write with the header comes from a foreign Host or another Tailscale login
            ([("Host", "evil.test"), ("Origin", "http://evil.test")], 421),
            (
                [
                    ("Host", tailnet),
                    ("Origin", f"https://{tailnet}"),
                    ("Tailscale-User-Login", "guest@example.test"),
                ],
                403,
            ),
        ):
            with self.subTest(host=headers[0][1]):
                # THEN the earlier checks refuse it
                status, _ = self.send("POST", [*headers, ("X-TFS-Write", "1")])
                self.assertEqual(status, expected)
        self.assertEqual(self.writes, [])

    def test_the_wifi_listener_needs_a_paired_phone_before_the_write_header_counts(self):
        # GIVEN the Wi-Fi listener with a write route and one paired phone
        conn = open_database(self)
        db = Path(conn.execute("PRAGMA database_list").fetchone()[2])
        token = "invented-phone-token"
        conn.execute(
            "INSERT INTO phone_pairings (secret_hash, code_expires_at) VALUES (?, NULL)",
            (hashlib.sha256(token.encode()).digest(),),
        )
        self.start(home_wifi=HomeWifi(db), routers=[self.router])
        host = self.own_host()
        write = [("Host", host), ("Origin", f"http://{host}"), ("X-TFS-Write", "1")]
        # WHEN an unpaired client sends a write with the header
        status, body = self.send("POST", write)
        # THEN the scan page answers and nothing runs
        self.assertEqual(status, 404)
        self.assertIn(b"Scan the QR code", body)
        self.assertEqual(self.writes, [])
        # AND the paired phone still needs the header
        cookie = ("Cookie", f"tfs_phone={token}")
        self.assertEqual(self.send("POST", [cookie, *write[:2]])[0], 403)
        self.assertEqual(self.writes, [])
        self.assertEqual(self.send("POST", [cookie, *write])[0], 200)
        self.assertEqual(self.writes, ["ran"])


class SizeLimitTest(ServerTestCase):
    def test_a_declared_length_over_the_limit_gets_413_before_the_body_is_read(self):
        # GIVEN a server with a 10 byte limit
        self.start(max_body=10)
        # WHEN a client declares 11 bytes
        status, body = self.request("POST", "/push/x", b"x" * 11)
        # THEN it gets 413 with a message that names the limit, and nothing is read
        self.assertEqual(status, 413)
        self.assertIn("10", json.loads(body)["error"])
        self.assertEqual(self.calls, [])

    def test_a_streamed_body_over_the_limit_gets_413(self):
        # GIVEN a server with a 10 byte limit
        self.start(max_body=10)
        # WHEN a client sends 11 bytes with no Content-Length
        status, _ = self.request("POST", "/push/x", iter([b"hello", b"world!"]))
        # THEN it gets 413 and the handler never finishes a read
        self.assertEqual(status, 413)
        self.assertEqual(self.calls, [])

    def test_a_push_the_size_of_the_largest_measured_phone_payload_is_accepted(self):
        # GIVEN a server with the default limits
        received = []

        def handler(name, body, headers):
            received.append(len(body.read()))
            return 200, {"ok": True}

        self.start(push_handler=handler)
        # WHEN a phone pushes 22 MB, the largest payload measured from a phone
        size = 22_000_000
        status = self.request("POST", "/push/x", b"x" * size)[0]
        # THEN it is accepted whole
        self.assertEqual((status, received), (200, [size]))


class RequestCapTest(ServerTestCase):
    def test_a_request_over_the_cap_gets_503_and_the_running_one_finishes(self):
        # GIVEN a server with a cap of one request, busy with a push whose body is still arriving
        self.start(max_requests=1)
        sock = self.connect()
        sock.sendall(half_push())
        self.assertTrue(self.started.wait(SAFETY_TIMEOUT_S))
        # WHEN another client asks for /ping
        status = self.request("GET", "/ping")[0]
        # THEN it gets 503
        self.assertEqual(status, 503)
        # AND the running push finishes
        sock.sendall(b"llo")
        self.assertEqual(self.status_after_close(sock), 200)
        self.assertEqual(self.calls, [("x", b"hello")])


class StalledClientTest(ServerTestCase):
    def test_a_body_still_arriving_when_the_request_limit_passes_is_closed(self):
        # GIVEN a server whose request limit passes long before its read timeout
        self.start(read_timeout_s=SAFETY_TIMEOUT_S * 3, request_timeout_s=0.2)
        # WHEN a client sends half its body and stops
        sock = self.connect()
        sock.sendall(half_push())
        # THEN the server closes the connection with no reply and the handler gets no body
        self.assertEqual(self.status_after_close(sock), 0)
        self.assertEqual(self.calls, [])

    def test_headers_still_arriving_when_the_request_limit_passes_are_closed(self):
        # GIVEN a server with a short request limit
        self.start(request_timeout_s=0.2)
        # WHEN a client sends part of its headers and stops
        sock = self.connect()
        sock.sendall(b"POST /push/x HTTP/1.1\r\nHost: localhost\r\n")
        # THEN the server closes the connection with no reply
        self.assertEqual(self.status_after_close(sock), 0)
        self.assertEqual(self.calls, [])

    def test_stop_returns_within_the_shutdown_deadline_while_a_request_is_stuck(self):
        # GIVEN a request stuck in its body far longer than the shutdown deadline
        self.start(read_timeout_s=SAFETY_TIMEOUT_S * 3, shutdown_timeout_s=0.2)
        sock = self.connect()
        sock.sendall(half_push())
        self.assertTrue(self.started.wait(SAFETY_TIMEOUT_S))
        # WHEN the server stops
        stopping = threading.Thread(target=self.server.stop)
        stopping.start()
        stopping.join(SAFETY_TIMEOUT_S)
        # THEN stop returns
        self.assertFalse(stopping.is_alive())

    def test_a_body_that_stops_early_gets_400_after_the_read_timeout(self):
        # GIVEN a server with a short read timeout
        self.start(read_timeout_s=0.2)
        # WHEN a client sends half its body and stops
        sock = self.connect()
        sock.sendall(half_push())
        # THEN the read times out, the client gets 400 and the handler gets no body
        self.assertEqual(self.status_after_close(sock), 400)
        self.assertEqual(self.calls, [])

    def test_stop_waits_for_a_request_in_progress(self):
        # GIVEN a request stuck in the middle of its body
        self.start(read_timeout_s=0.2)
        sock = self.connect()
        sock.sendall(half_push())
        self.assertTrue(self.started.wait(SAFETY_TIMEOUT_S))
        # WHEN the server stops
        stopping = threading.Thread(target=self.server.stop)
        stopping.start()
        stopping.join(SAFETY_TIMEOUT_S)
        # THEN stop returns once the request ends, and the handler got no body
        self.assertFalse(stopping.is_alive())
        self.assertEqual(self.calls, [])

    def test_a_stalled_body_does_not_block_other_requests(self):
        # GIVEN a client stuck in the middle of its body
        self.start(read_timeout_s=SAFETY_TIMEOUT_S * 3)
        self.connect().sendall(half_push())
        self.assertTrue(self.started.wait(SAFETY_TIMEOUT_S))
        # WHEN another client asks for /ping
        # THEN it is answered
        self.assertEqual(self.request("GET", "/ping"), (200, b"tfs"))

    def test_a_client_that_resets_the_connection_mid_body_does_not_crash_the_server(self):
        # GIVEN a running server
        self.start()
        # WHEN a client sends half its body and resets the connection
        sock = self.connect()
        sock.sendall(half_push())
        self.assertTrue(self.started.wait(SAFETY_TIMEOUT_S))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        sock.close()
        # THEN the server keeps answering and the handler got no body
        self.assertEqual(self.request("GET", "/ping"), (200, b"tfs"))
        self.assertEqual(self.calls, [])


class PortTest(ServerTestCase):
    def test_a_second_server_cannot_take_the_same_port(self):
        # GIVEN a running server
        self.start()
        port = self.server.sock.getsockname()[1]
        # WHEN a second server binds the same port
        # THEN it fails
        with self.assertRaises(OSError):
            make_server(config.SCREEN_HOST, port, push_handler=self.recording_handler)

    def test_a_new_server_can_take_the_port_of_one_that_just_served_a_request(self):
        # GIVEN a server that has answered a request
        self.start()
        port = self.server.sock.getsockname()[1]
        self.request("GET", "/ping")
        # WHEN it stops
        self.server.stop()
        # THEN a new server binds the port
        restarted = make_server(config.SCREEN_HOST, port, push_handler=self.recording_handler)
        self.addCleanup(restarted.stop)
        self.assertEqual(restarted.sock.getsockname()[1], port)

    def test_the_server_listens_only_on_the_host_it_was_given(self):
        # GIVEN a server made for the screen host
        self.start()
        # THEN it listens on that host only
        self.assertEqual(self.server.sock.getsockname()[0], config.SCREEN_HOST)


if __name__ == "__main__":
    unittest.main()
