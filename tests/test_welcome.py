import http.client
import json
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tfs import config
from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.web.overview import read_overview
from tfs.web.server import make_server
from tfs.web.welcome import welcome_router

ZONE = timezone(timedelta(hours=13))
NOW = datetime(2026, 12, 5, 8, 30, tzinfo=ZONE)
HALF = {"type": "Race", "name": "Auckland Half", "date": "2027-05-02", "colour": "blue"}


class WelcomeApiTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "tfs.db"
        self.conn = self.enterContext(closing(connect(self.path)))
        migrate(self.conn)
        server = make_server(
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            routers=[welcome_router(self.path, lambda: NOW)],
        )
        server.start()
        self.addCleanup(server.stop)
        self.port = server.sock.getsockname()[1]

    def request(self, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            headers = {
                "Origin": f"http://{config.SCREEN_HOST}:{self.port}",
                "X-TFS-Write": "1",
                "Content-Type": "application/json",
            }
            c.request(method, path, json.dumps(body) if body is not None else None, headers)
            response = c.getresponse()
            return response.status, json.loads(response.read())

    def goals(self) -> list[tuple]:
        return self.conn.execute("SELECT id, type, local_date, target_json FROM goals").fetchall()

    def test_saving_a_race_tile_sets_the_goal_and_the_plate_colour(self) -> None:
        # GIVEN a new data folder
        # WHEN the person picks Race, names it Auckland Half for 2 May 2027 and taps Save
        status, body = self.request("POST", "/api/welcome/goal", HALF)

        # THEN the goal is saved as the person's own Save, and the Overview opens on a blue plate
        self.assertEqual((status, body), (200, {"ok": True}))
        ((goal_id, kind, day, target),) = self.goals()
        self.assertEqual((goal_id, kind, day), ("auckland-half", "Race", "2027-05-02"))
        self.assertEqual(json.loads(target), {"description": "Auckland Half"})
        approved_by = self.conn.execute("SELECT approved_by FROM journal").fetchone()[0]
        self.assertEqual(approved_by, "screen")
        overview = read_overview(self.path, NOW)
        self.assertEqual((overview.plate.goal_id, overview.plate.colour), ("auckland-half", "blue"))
        self.assertIsNone(overview.first_run)

    def test_an_optional_target_is_saved_with_its_unit(self) -> None:
        self.request("POST", "/api/welcome/goal", HALF | {"value": 1.75, "unit": "h"})

        target = json.loads(self.goals()[0][3])
        self.assertEqual(target, {"description": "Auckland Half", "value": 1.75, "unit": "h"})

    def test_a_past_date_says_why_and_saves_nothing(self) -> None:
        # GIVEN a date that has passed
        # WHEN the person taps Save
        status, body = self.request("POST", "/api/welcome/goal", HALF | {"date": "2026-11-01"})

        # THEN the check's own words come back and nothing changes
        self.assertEqual(status, 422)
        self.assertEqual(
            body["error"], "Use a future YYYY-MM-DD date for a goal, or today or later for a limit."
        )
        self.assertEqual(self.goals(), [])
        self.assertIsNone(self.conn.execute("SELECT 1 FROM journal").fetchone())
