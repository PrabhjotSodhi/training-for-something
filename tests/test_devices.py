import http.client
import json
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from tfs import config
from tfs.persistence import sqlite
from tfs.persistence.migrations import migrate
from tfs.web.connect import computer_router
from tfs.web.devices import Devices
from tfs.web.server import ServeIdentity, make_server
from tfs.web.settings import settings_reader

TAILNET = "my-pc.tail1234.ts.net"
PHONE, LAPTOP = "100.64.0.2", "100.64.0.3"


class DevicesTest(unittest.TestCase):
    def setUp(self) -> None:
        db = self.db = Path(self.enterContext(tempfile.TemporaryDirectory())) / "tfs.db"
        with closing(sqlite.connect(db)) as conn:
            migrate(conn)
        self.tailnet = {
            PHONE: ("nPHONE1CNTRL", "my-iphone", "iOS"),
            LAPTOP: ("nLAPTOP1CNTRL", "work-laptop", "macOS"),
        }
        devices = Devices(
            db, whois=self.tailnet.get, now=lambda: datetime(2026, 12, 20, 9, 30, tzinfo=UTC)
        )
        server = make_server(
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            settings=settings_reader(db),
            routers=[computer_router(devices)],
            serve_identity=ServeIdentity("member@example.test"),
            removed_device=devices.removed,
        )
        server.start()
        self.addCleanup(server.stop)
        self.port = server.sock.getsockname()[1]

    def send(self, method: str, path: str, caller: str | None = None) -> tuple[int, str]:
        """Send from the computer's screen, or from a tailnet address through Serve."""
        headers = {"Origin": f"http://{config.SCREEN_HOST}:{self.port}", "X-TFS-Write": "1"}
        if caller:
            headers = {
                "Host": TAILNET,
                "Origin": f"https://{TAILNET}",
                "X-TFS-Write": "1",
                "X-Forwarded-For": caller,
                "Tailscale-User-Login": "member@example.test",
            }
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            c.request(method, path, headers=headers)
            response = c.getresponse()
            return response.status, response.read().decode()

    def test_a_removed_device_is_refused_and_leaves_the_list(self) -> None:
        # GIVEN a phone and a laptop that opened TFS through Tailscale
        self.send("GET", "/ping", PHONE)
        self.send("GET", "/ping", LAPTOP)

        # WHEN the computer removes the phone
        removed = self.send("POST", "/api/devices/nPHONE1CNTRL/remove")

        # THEN the phone gets the removed page and no data, the laptop still gets in and is the only one listed
        page = self.send("GET", "/", PHONE)
        self.assertEqual(removed[0], 200)
        self.assertEqual(page[0], 403)
        self.assertIn("This device was removed", page[1])
        self.assertEqual(self.send("GET", "/api/settings", PHONE)[0], 403)
        self.assertEqual(self.send("GET", "/ping", LAPTOP), (200, "tfs"))
        listed = json.loads(self.send("GET", "/api/settings?check_tools=false")[1])["devices"]
        self.assertEqual(
            [(d["name"], d["os"], d["last_seen_at"]) for d in listed],
            [("work-laptop", "macOS", "2026-12-20T09:30:00Z")],
        )

    def test_a_removed_device_stays_out_when_tailscale_cannot_name_it(self) -> None:
        # GIVEN a removed phone, then a Tailscale that answers no lookups
        self.send("GET", "/ping", PHONE)
        self.send("POST", "/api/devices/nPHONE1CNTRL/remove")
        self.tailnet.clear()

        # WHEN the phone and a device TFS never saw open TFS
        phone = self.send("GET", "/ping", PHONE)
        stranger = self.send("GET", "/ping", "100.64.0.9")

        # THEN only the removed phone is refused
        self.assertEqual((phone[0], stranger[0]), (403, 200))

    def test_pages_open_and_removed_devices_stay_out_while_tfs_saves(self) -> None:
        # GIVEN a removed phone, and a sync that is busy saving
        self.send("GET", "/ping", PHONE)
        self.send("POST", "/api/devices/nPHONE1CNTRL/remove")
        with closing(sqlite.connect(self.db)) as busy, sqlite.transaction(busy):
            # WHEN both devices open TFS
            laptop = self.send("GET", "/ping", LAPTOP)
            phone = self.send("GET", "/ping", PHONE)

        # THEN the laptop gets in and the phone does not
        self.assertEqual((laptop[0], phone[0]), (200, 403))

    def test_only_the_computer_screen_removes_a_device(self) -> None:
        # GIVEN a phone and a laptop that opened TFS through Tailscale
        self.send("GET", "/ping", PHONE)
        self.send("GET", "/ping", LAPTOP)

        # WHEN the laptop tries to remove the phone, and the screen names a device it never saw
        from_laptop = self.send("POST", "/api/devices/nPHONE1CNTRL/remove", LAPTOP)
        unknown = self.send("POST", "/api/devices/nOTHER1CNTRL/remove")

        # THEN neither works and the phone still gets in
        self.assertEqual((from_laptop[0], unknown[0]), (404, 404))
        self.assertEqual(self.send("GET", "/ping", PHONE), (200, "tfs"))


if __name__ == "__main__":
    unittest.main()
