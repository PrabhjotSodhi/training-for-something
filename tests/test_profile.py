import http.client
import json
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from tfs import config
from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.web.overview import read_overview
from tfs.web.profile import profile_router
from tfs.web.server import make_server

AUCKLAND = {"name": "Auckland", "admin1": "Auckland", "country": "New Zealand"}


class ProfileApiTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "tfs.db"
        with closing(connect(self.path)) as conn:
            migrate(conn)
        self.sent: list[str] = []
        self.answer: dict | Exception = {"results": []}
        server = make_server(
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            routers=[profile_router(self.path, self.fetch)],
        )
        server.start()
        self.addCleanup(server.stop)
        self.port = server.sock.getsockname()[1]

    def fetch(self, url: str) -> dict:
        self.sent.append(url)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def request(self, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            headers = {
                "Origin": f"http://{config.SCREEN_HOST}:{self.port}",
                "X-TFS-Write": "1",
                "Content-Type": "application/json",
            }
            c.request(method, path, json.dumps(body) if body else None, headers)
            response = c.getresponse()
            return response.status, json.loads(response.read())

    def test_a_new_data_folder_has_an_empty_profile_with_weather_off(self) -> None:
        status, profile = self.request("GET", "/api/profile")

        self.assertEqual(status, 200)
        self.assertEqual(
            profile,
            {
                "first_name": None,
                "place": None,
                "latitude": None,
                "longitude": None,
                "weather": False,
                "birth_year": None,
                "reference_sex": None,
            },
        )

    def test_saved_coordinates_are_rounded_to_a_tenth_of_a_degree(self) -> None:
        # GIVEN the screen sends precise coordinates
        town = {"place": "Auckland", "latitude": -36.84846, "longitude": 174.76334}

        # WHEN it saves the name and town
        self.request("POST", "/api/profile", {"first_name": " Sam ", **town, "weather": True})

        # THEN only the coarse position is kept
        _, profile = self.request("GET", "/api/profile")
        self.assertEqual(
            profile,
            {
                "first_name": "Sam",
                "place": "Auckland",
                "latitude": -36.8,
                "longitude": 174.8,
                "weather": True,
                "birth_year": None,
                "reference_sex": None,
            },
        )

    def test_find_town_sends_only_the_typed_town_and_returns_coarse_places(self) -> None:
        # GIVEN a name is saved and Open-Meteo knows one Auckland
        self.request("POST", "/api/profile", {"first_name": "Sam"})
        self.answer = {"results": [{**AUCKLAND, "latitude": -36.84853, "longitude": 174.76349}]}

        # WHEN the person taps Find my town
        status, towns = self.request("POST", "/api/profile/find-town", {"town": "Auckland"})

        # THEN one request goes out, carrying the town and nothing about the person
        self.assertEqual(status, 200)
        self.assertEqual(
            towns, [{"place": "Auckland, New Zealand", "latitude": -36.8, "longitude": 174.8}]
        )
        (url,) = self.sent
        parts = urlsplit(url)
        self.assertEqual(parts.netloc, "geocoding-api.open-meteo.com")
        self.assertEqual(
            parse_qs(parts.query),
            {"name": ["Auckland"], "count": ["5"], "language": ["en"], "format": ["json"]},
        )
        self.assertNotIn("Sam", url)

    def test_find_town_offline_says_what_to_check(self) -> None:
        self.answer = OSError("offline")

        status, body = self.request("POST", "/api/profile/find-town", {"town": "Auckland"})

        self.assertEqual(status, 502)
        self.assertEqual(
            body["error"],
            "TFS could not reach Open-Meteo. Check your internet connection and try again.",
        )

    def test_a_picked_plate_colour_replaces_the_goal_colour_and_survives_goal_changes(self) -> None:
        # GIVEN the goal plate is blue and nothing is picked yet
        def save_layout(colour: str) -> None:
            plate = {"goal_id": "g1", "colour": colour, "rows": []}
            with closing(connect(self.path)) as conn, conn:
                conn.execute(
                    "INSERT OR REPLACE INTO overview_layout VALUES (1, ?)",
                    (json.dumps({"plate": plate, "cards": []}),),
                )

        save_layout("blue")
        self.assertEqual(
            self.request("GET", "/api/profile/plate-colour"), (200, {"colour": "blue"})
        )

        # WHEN the person picks green, saves their name, and a new goal brings purple
        self.request("POST", "/api/profile/plate-colour", {"colour": "green"})
        self.request("POST", "/api/profile", {"first_name": "Sam"})
        save_layout("purple")

        # THEN green stays on the Settings picker and on the Overview plate
        self.assertEqual(self.request("GET", "/api/profile/plate-colour")[1], {"colour": "green"})
        plate = read_overview(self.path, datetime(2026, 12, 5, 9, tzinfo=UTC)).plate
        self.assertEqual(plate.colour, "green")
        # AND a colour outside the plate set is refused
        self.assertEqual(
            self.request("POST", "/api/profile/plate-colour", {"colour": "red"})[0], 422
        )

    def test_whats_new_shows_the_newest_notes_once_on_any_device(self) -> None:
        def shows(newest: str) -> bool:
            status, body = self.request("GET", f"/api/profile/whats-new?newest={newest}")
            self.assertEqual(status, 200)
            return body["show"]

        # GIVEN a data folder from before What's new existed
        # WHEN the dashboard ships notes for 0.1.2, THEN they show
        self.assertTrue(shows("0.1.2"))

        # WHEN the person reads them on one device, THEN no device shows them again
        self.request("POST", "/api/profile/whats-new", {"version": "0.1.2"})
        self.assertFalse(shows("0.1.2"))

        # GIVEN the person skips 0.1.3 and updates to 0.1.4
        # WHEN the dashboard asks with its newest notes, THEN only those show, once
        self.assertTrue(shows("0.1.4"))
        self.request("POST", "/api/profile/whats-new", {"version": "0.1.4"})
        self.assertFalse(shows("0.1.4"))

        # WHEN an older dashboard marks its notes after a downgrade, THEN seen never goes back
        self.request("POST", "/api/profile/whats-new", {"version": "0.1.10"})
        self.request("POST", "/api/profile/whats-new", {"version": "0.1.2"})
        self.assertFalse(shows("0.1.4"))
        self.assertFalse(shows("0.1.10"))

        # AND a version that is not a release number is refused
        self.assertEqual(self.request("POST", "/api/profile/whats-new", {"version": "x"})[0], 422)
        self.assertEqual(self.request("GET", "/api/profile/whats-new?newest=x")[0], 422)

    def test_a_new_install_marks_the_notes_it_started_with_as_seen(self) -> None:
        # GIVEN a new install, WHEN the welcome marks the dashboard's newest notes as seen
        self.request("POST", "/api/profile/whats-new", {"version": "0.1.2"})
        # AND the person then saves their name
        self.request("POST", "/api/profile", {"first_name": "Sam"})

        # THEN What's new waits for the next release
        self.assertEqual(
            self.request("GET", "/api/profile/whats-new?newest=0.1.2"), (200, {"show": False})
        )
