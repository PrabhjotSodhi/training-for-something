import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.web.overview import read_greeting
from tfs.web.profile import Profile, save_profile
from tfs.web.weather import Weather

NZDT = timezone(timedelta(hours=13))
MORNING = datetime(2026, 12, 21, 7, 10, tzinfo=NZDT)
AUCKLAND = {"place": "Auckland, New Zealand", "latitude": -36.9, "longitude": 174.8}


class GreetingTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "tfs.db"
        with closing(connect(self.path)) as conn:
            migrate(conn)
        self.weather = Weather(self.no_network)

    def no_network(self, url: str) -> dict:
        raise AssertionError(f"TFS asked the network for {url}")

    def test_greets_by_name_in_the_morning(self) -> None:
        # GIVEN the first name Sam is saved
        save_profile(self.path, Profile(first_name="Sam"))

        # WHEN the Overview loads at 07:10
        greeting = read_greeting(self.path, MORNING, self.weather)

        # THEN it greets Sam
        self.assertEqual(greeting.words, "Good morning, Sam")

    def test_no_name_and_no_town_shows_only_the_words(self) -> None:
        greeting = read_greeting(self.path, MORNING, self.weather)

        self.assertEqual(greeting.words, "Good morning")
        self.assertEqual((greeting.sunrise, greeting.sunset, greeting.place), (None, None, None))

    def test_the_words_follow_the_local_hour(self) -> None:
        for hour, words in (
            (4, "Good evening"),
            (5, "Good morning"),
            (12, "Good afternoon"),
            (17, "Good evening"),
        ):
            with self.subTest(hour=hour):
                now = MORNING.replace(hour=hour, minute=0)
                self.assertEqual(read_greeting(self.path, now, self.weather).words, words)

    def test_a_saved_town_with_weather_off_shows_sun_times_and_asks_no_one(self) -> None:
        # GIVEN a town is saved and weather is off
        save_profile(self.path, Profile(**AUCKLAND))

        # WHEN the Overview loads (any network request fails the test)
        greeting = read_greeting(self.path, MORNING, self.weather)

        # THEN the sun times come from the computer and there is no temperature
        self.assertLess(greeting.sunrise, greeting.sunset)
        self.assertTrue(greeting.sunrise.startswith("2026-12-20T16:5"))
        self.assertIsNone(greeting.temperature)
        self.assertIsNone(greeting.uv_index)

    def test_weather_on_adds_the_rounded_temperature(self) -> None:
        save_profile(self.path, Profile(**AUCKLAND, weather=True))
        weather = Weather(lambda url: {"current": {"temperature_2m": 18.6}})

        self.assertEqual(read_greeting(self.path, MORNING, weather).temperature, 19)

    def test_uv_and_temperature_are_independent_and_share_one_request(self) -> None:
        save_profile(self.path, Profile(**AUCKLAND, weather=True))
        for temperature, uv, expected in (
            (18.6, 5.7, (19, 6)),
            (None, 0, (None, 0)),
            (12.1, None, (12, None)),
            (12.1, -1, (12, None)),
        ):
            with self.subTest(temperature=temperature, uv=uv):
                sent = []

                def fetch(url: str) -> dict:
                    sent.append(url)
                    return {"current": {"temperature_2m": temperature, "uv_index": uv}}

                weather = Weather(fetch)
                for _ in range(2):
                    greeting = read_greeting(self.path, MORNING, weather)
                    self.assertEqual((greeting.temperature, greeting.uv_index), expected)
                self.assertEqual(len(sent), 1)
