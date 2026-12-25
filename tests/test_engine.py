import contextlib
import hashlib
import http.client
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

from tests.test_proposals import ADD, NOW, proposal
from tfs import config, engine, password_store
from tfs.connectors.core import send
from tfs.engine import Engine, EngineAlreadyRunningError, PortInUseError
from tfs.persistence.migrations import DatabaseTooNewError, migrate
from tfs.persistence.sqlite import connect
from tfs.proposals.apply import preview, save
from tfs.scheduling import jobs
from tfs.web import setup_page

IN_USE = "Port {port} is used by another app. Close it and try again."


def free_port() -> int:
    """Return a port that nothing holds right now."""
    with socket.socket() as sock:
        sock.bind((config.SCREEN_HOST, 0))
        return sock.getsockname()[1]


@contextlib.contextmanager
def holding(port: int, *, listen: bool) -> Iterator[None]:
    """Hold a port with a plain socket that never answers."""
    with socket.socket() as sock:
        sock.bind((config.SCREEN_HOST, port))
        if listen:
            sock.listen()
        yield


class EngineTest(unittest.TestCase):
    def setUp(self) -> None:
        # Looking up this computer's own name can stall for about 35 seconds on CI runners.
        self.enterContext(mock.patch("tfs.web.server.own_addresses", return_value=set()))
        self.data_dir = self.new_folder()
        for patch in (
            mock.patch.dict(os.environ, {"TFS_HOME": str(self.data_dir)}),
            mock.patch.object(engine, "HOME_WIFI_HOST", config.SCREEN_HOST),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def new_folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def new_engine(self, data_dir: Path | None = None, **options) -> Engine:
        options.setdefault("screen_port", free_port())
        running = Engine(data_dir or self.data_dir, **options)
        self.addCleanup(running.stop)
        return running

    def assert_port_free(self, port: int) -> None:
        with socket.socket() as sock:
            sock.bind((config.SCREEN_HOST, port))

    def test_a_failed_delivery_names_the_error_in_the_log(self):
        running = Engine(self.data_dir)

        def locked(*_):
            running._stopping.set()
            raise sqlite3.OperationalError("database is locked")

        with (
            mock.patch.object(engine.jobs, "run_one", side_effect=locked),
            self.assertLogs("tfs.engine", "ERROR") as logs,
        ):
            running._deliver()
        self.assertIn("OperationalError", logs.output[0])

    def test_a_second_engine_on_the_same_port_is_refused_and_leaves_its_folder_empty(self):
        port = free_port()
        self.new_engine(screen_port=port).start()
        other_folder = self.new_folder()
        second = self.new_engine(other_folder, screen_port=port)
        with self.assertRaises(EngineAlreadyRunningError) as caught:
            second.start()
        self.assertEqual(str(caught.exception), "TFS is already running.")
        self.assertFalse((other_folder / "tfs.db").exists())

    def test_a_port_held_by_another_app_is_refused(self):
        port = free_port()
        with (
            holding(port, listen=True),
            mock.patch.object(engine, "PING_TIMEOUT_S", 0.1),
            self.assertRaises(PortInUseError) as caught,
        ):
            self.new_engine(screen_port=port).start()
        self.assertEqual(str(caught.exception), IN_USE.format(port=port))
        self.assertFalse((self.data_dir / "tfs.db").exists())

    def test_a_taken_home_wifi_port_is_refused_and_the_screen_port_is_released(self):
        screen_port, home_wifi_port = free_port(), free_port()
        with holding(home_wifi_port, listen=False), self.assertRaises(PortInUseError) as caught:
            self.new_engine(
                home_wifi=True, screen_port=screen_port, home_wifi_port=home_wifi_port
            ).start()
        self.assertEqual(str(caught.exception), IN_USE.format(port=home_wifi_port))
        self.assert_port_free(screen_port)

    def test_start_creates_the_database_at_the_newest_schema_and_a_push_token(self):
        self.new_engine().start()
        conn = connect(self.data_dir / "tfs.db")
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], migrate(conn))
        self.assertEqual(len(password_store.get("push_token") or ""), 43)

    def test_update_notice_supplies_a_command_for_a_fresh_terminal(self):
        # GIVEN an update and a Python path containing spaces and an apostrophe
        port = free_port()
        self.new_engine(screen_port=port, new_version=lambda: "9.0").start()
        client = http.client.HTTPConnection(config.SCREEN_HOST, port)
        self.addCleanup(client.close)
        with mock.patch.object(sys, "executable", "/Example's Tools/python"):
            # WHEN the dashboard reads the notice
            client.request("GET", "/api/overview")
            notice = json.load(client.getresponse())
        # THEN the command quotes the running interpreter for the host shell
        quoted = (
            "& '/Example''s Tools/python'"
            if sys.platform == "win32"
            else """'/Example'"'"'s Tools/python'"""
        )
        self.assertEqual(notice["update_command"], f"{quoted} -m tfs update")

    def test_start_rebuilds_scores_stored_with_an_older_formula_version(self):
        with contextlib.closing(connect(self.data_dir / "tfs.db")) as conn:
            migrate(conn)
            conn.execute(
                "INSERT INTO day_facts VALUES ('2026-06-01', 'hrv_sdnn', 40, 'ms', 'a', 'full', 'v')"
            )
            conn.execute(
                "INSERT INTO scores VALUES ('2026-06-01', 'readiness', NULL, NULL, NULL, '{}', 'old')"
            )
        self.new_engine().start()
        with contextlib.closing(connect(self.data_dir / "tfs.db")) as conn:
            self.assertNotEqual(
                conn.execute("SELECT formula_version FROM scores").fetchone()[0], "old"
            )

    def test_start_fails_interrupted_coach_runs_and_keeps_finished_answers(self) -> None:
        # GIVEN a run interrupted after another one finished
        with contextlib.closing(connect(self.data_dir / "tfs.db")) as conn:
            migrate(conn)
            conn.executemany(
                "INSERT INTO coach_runs (question, tool, status, answer) VALUES ('Question?', 'fake', ?, ?)",
                [("done", "Saved answer"), ("running", None)],
            )
            # WHEN the engine starts
            self.new_engine(screen_port=47990).start()
            # THEN the answer survives and the unfinished run has an end time
            rows = conn.execute(
                "SELECT status, answer, finished_at FROM coach_runs ORDER BY id"
            ).fetchall()
            self.assertEqual(tuple(rows[0][:2]), ("done", "Saved answer"))
            self.assertEqual(rows[1]["status"], "failed")
            self.assertTrue(rows[1]["finished_at"].endswith("Z"))

    def test_stop_ends_the_server_threads(self):
        before = set(threading.enumerate())
        running = self.new_engine(home_wifi=True, home_wifi_port=free_port())
        running.start()
        started = set(threading.enumerate()) - before
        self.assertEqual(len(started), 5)
        running.stop()
        self.assertFalse(any(thread.is_alive() for thread in started))

    def test_the_home_wifi_port_answers_pushes_only_and_the_screen_port_answers_ping(self):
        # GIVEN an engine with the home Wi-Fi door on and a published phone setup page
        screen_port, home_wifi_port = free_port(), free_port()
        engine = self.new_engine(
            home_wifi=True, screen_port=screen_port, home_wifi_port=home_wifi_port
        )
        engine.start()
        assert engine.home_wifi is not None
        setup_page.publish(engine.home_wifi, "invented-code", "<p>setup</p>")

        def status(port: int, path: str) -> int:
            client = http.client.HTTPConnection(config.SCREEN_HOST, port, timeout=5)
            self.addCleanup(client.close)
            client.request("GET", path)
            return client.getresponse().status

        # WHEN a client asks the screen port for /ping, and the home Wi-Fi port for more
        # THEN /ping answers on the screen port only, and the home Wi-Fi port gives 404
        # and both ports serve the setup page, so a Tailscale phone opens the same page
        self.assertEqual(status(screen_port, "/ping"), 200)
        for port in (screen_port, home_wifi_port):
            self.assertEqual(status(port, "/setup/invented-code"), 200)
        for path in ("/", "/api/overview", "/ping"):
            with self.subTest(path=path):
                self.assertEqual(status(home_wifi_port, path), 404)

    def test_tailscale_serve_pairs_a_phone_while_home_wifi_is_off(self) -> None:
        # GIVEN Tailscale Serve sends a phone to the screen port and the Wi-Fi door is off
        tailnet = "https://studio.example.ts.net:8444/"
        screen = free_port()
        running = self.new_engine(screen_port=screen)
        running.start()
        self.enterContext(mock.patch("tfs.web.connect._tailscale.phone_link", return_value=tailnet))
        self.enterContext(mock.patch("tfs.web.connect.connect_source"))

        def request(method: str, path: str) -> tuple[int, bytes]:
            with contextlib.closing(
                http.client.HTTPConnection(config.SCREEN_HOST, screen, timeout=5)
            ) as client:
                headers = {"Origin": f"http://{config.SCREEN_HOST}:{screen}", "X-TFS-Write": "1"}
                client.request(method, path, "{}" if method == "POST" else None, headers)
                response = client.getresponse()
                return response.status, response.read()

        # WHEN Settings pairs a phone, and an app sheet pairs Health Auto Export
        dashboard = request("POST", "/api/phones/pair")
        app = request("POST", "/api/apps/health_auto_export/pair")

        # THEN both get the Tailscale address, and the app's phone page opens through it
        self.assertEqual(dashboard[0], 200)
        self.assertEqual(json.loads(dashboard[1])["link"], tailnet)
        self.assertEqual(app[0], 200)
        link = json.loads(app[1])["link"]
        self.assertTrue(link.startswith(f"{tailnet}setup/"))
        self.assertEqual(request("GET", link.removeprefix(tailnet[:-1]))[0], 200)

    def test_a_paired_phone_on_home_wifi_cannot_reach_the_tailscale_steps(self) -> None:
        # GIVEN a paired phone on home Wi-Fi, and a computer without Tailscale
        screen, wifi = free_port(), free_port()
        running = self.new_engine(home_wifi=True, screen_port=screen, home_wifi_port=wifi)
        running.start()
        token = "invented-phone-token"
        with contextlib.closing(connect(self.data_dir / "tfs.db", "save")) as conn:
            conn.execute(
                "INSERT INTO phone_pairings (secret_hash, code_expires_at) VALUES (?, NULL)",
                (hashlib.sha256(token.encode()).digest(),),
            )
            conn.commit()

        def status(port: int, method: str, path: str = "/api/phones/tailscale") -> int:
            headers = {
                "Cookie": f"tfs_phone={token}",
                "Origin": f"http://{config.SCREEN_HOST}:{port}",
                "X-TFS-Write": "1",
            }
            with contextlib.closing(
                http.client.HTTPConnection(config.SCREEN_HOST, port, timeout=5)
            ) as client:
                client.request(method, path, headers=headers)
                return client.getresponse().status

        # WHEN each asks for the steps, THEN only the computer's own screen gets them
        with mock.patch("tfs.web.connect._tailscale._program", return_value=None):
            self.assertEqual([status(screen, method) for method in ("GET", "POST")], [200, 200])
            self.assertEqual(status(wifi, "GET", "/api/overview"), 200)
            self.assertEqual([status(wifi, method) for method in ("GET", "POST")], [404, 404])

    def test_same_readings_over_wifi_and_tailscale_count_once(self) -> None:
        # GIVEN two routes to the same engine and three invented step readings
        wifi, screen = free_port(), free_port()
        running = self.new_engine(home_wifi=True, home_wifi_port=wifi, screen_port=screen)
        running.serve_identity.login = "member@example.test"
        running.start()
        shared = {"date": "2026-10-20 08:00:00 +0000", "qty": 7}
        wifi_only = {"date": "2026-10-20 09:00:00 +0000", "qty": 12}
        tailscale_only = {"date": "2026-10-20 10:00:00 +0000", "qty": 23}
        # WHEN each route sends the shared reading and its own reading
        for port, host, readings in (
            (wifi, "localhost", [shared, wifi_only]),
            (screen, "studio.example.ts.net", [shared, tailscale_only]),
        ):
            metric = {"name": "step_count", "units": "count", "data": readings}
            payload = json.dumps({"data": {"metrics": [metric]}}).encode()
            headers = {"Host": host, "Authorization": f"Bearer {password_store.get('push_token')}"}
            if port == screen:
                headers["Tailscale-User-Login"] = "member@example.test"
            with contextlib.closing(
                http.client.HTTPConnection(config.SCREEN_HOST, port, timeout=5)
            ) as client:
                client.request("POST", "/push/health_auto_export", payload, headers)
                self.assertEqual(client.getresponse().status, 200)
            running.drain()
        # THEN all three readings survive and the rebuilt daily total counts each once
        with contextlib.closing(connect(self.data_dir / "tfs.db")) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM source_records").fetchone()[0], 3)
            self.assertEqual(
                conn.execute("SELECT value FROM day_facts WHERE metric = 'steps'").fetchone()[0], 42
            )

    def test_delivery_worker_picks_up_a_save_from_another_process(self) -> None:
        delivered = threading.Event()
        manifest = {"label": "Invented app", "sends": ["strength"], "asks": []}

        def helper(connector, op, payload, **options):
            self.assertEqual((connector, op), ("invented", "send"))
            self.assertEqual(payload["item"]["label"], "Push")
            delivered.set()
            return {"status": "sent", "remote_id": "routine-1", "remote_version": "version-1"}

        with (
            mock.patch.object(jobs, "load_manifests", return_value={"invented": manifest}),
            mock.patch.object(send.runner, "run", side_effect=helper),
        ):
            running = self.new_engine(now_fn=lambda: NOW)
            running.start()
            path = self.data_dir / "tfs.db"
            with contextlib.closing(connect(path)) as conn:
                conn.execute("INSERT INTO sources(connector) VALUES ('invented')")
            code = """
import json, sys
from datetime import datetime
from pathlib import Path
from tfs.proposals.apply import preview, save
from tfs.scheduling import jobs
jobs.load_manifests = lambda: json.loads(sys.argv[2])
path, value, now = Path(sys.argv[1]), json.loads(sys.argv[3]), datetime.fromisoformat(sys.argv[4])
value['delivery_targets'] = preview(path, value, now=now)['delivery_targets']
print(save(path, value, request_id='separate-save', approved_by='chat', now=now))
"""
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    code,
                    str(path),
                    json.dumps({"invented": manifest}),
                    json.dumps(proposal(ADD)),
                    NOW.isoformat(),
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(delivered.wait(5), "The durable Save was not picked up.")
            running.stop()
            with contextlib.closing(connect(path)) as conn:
                self.assertEqual(conn.execute("SELECT status FROM jobs").fetchone()[0], "sent")
                self.assertEqual(
                    conn.execute("SELECT status FROM plan_items").fetchone()[0], "sent"
                )
                self.assertEqual(
                    conn.execute("SELECT remote_id FROM remote_links").fetchone()[0], "routine-1"
                )

    def test_stop_holds_exclusive_port_until_active_send_finishes(self) -> None:
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        manifest = {"label": "Invented app", "sends": ["strength"], "asks": []}

        def helper(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("Invented send was not released")
            return {"status": "sent", "remote_id": "routine-1", "remote_version": "version-1"}

        port = free_port()
        with (
            mock.patch.object(jobs, "load_manifests", return_value={"invented": manifest}),
            mock.patch.object(send.runner, "run", side_effect=helper) as call,
        ):
            running = self.new_engine(screen_port=port, now_fn=lambda: NOW)
            running.start()
            path = self.data_dir / "tfs.db"
            with contextlib.closing(connect(path)) as conn:
                conn.execute("INSERT INTO sources(connector) VALUES ('invented')")
            value = proposal(ADD)
            value["delivery_targets"] = preview(path, value, now=NOW)["delivery_targets"]
            save(path, value, request_id="save-1", approved_by="chat", now=NOW)
            self.assertTrue(entered.wait(5))
            stopping = threading.Thread(target=running.stop)
            stopping.start()
            try:
                self.assertTrue(running._stopping.wait(2))
                with self.assertRaises(EngineAlreadyRunningError):
                    self.new_engine(screen_port=port).start()
                self.assertEqual(call.call_count, 1)
            finally:
                release.set()
                stopping.join(5)
            self.assertFalse(stopping.is_alive())
            restarted = self.new_engine(screen_port=port, now_fn=lambda: NOW)
            restarted.start()
            restarted.stop()
            self.assertEqual(call.call_count, 1)
            with contextlib.closing(connect(path)) as conn:
                self.assertEqual(conn.execute("SELECT status FROM jobs").fetchone()[0], "sent")

    def test_an_existing_push_token_is_kept(self):
        password_store.set("push_token", "token-from-an-earlier-run")
        self.new_engine().start()
        self.assertEqual(password_store.get("push_token"), "token-from-an-earlier-run")

    def test_a_failure_after_the_ports_are_bound_releases_them(self):
        conn = connect(self.data_dir / "tfs.db")
        conn.execute("PRAGMA user_version = 999")
        conn.close()
        screen_port, home_wifi_port = free_port(), free_port()
        with self.assertRaises(DatabaseTooNewError):
            self.new_engine(
                home_wifi=True, screen_port=screen_port, home_wifi_port=home_wifi_port
            ).start()
        self.assert_port_free(screen_port)
        self.assert_port_free(home_wifi_port)
