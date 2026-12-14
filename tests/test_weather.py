import unittest
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

from tfs.web.weather import Weather

NOW = datetime(2026, 12, 5, 19, 30, tzinfo=UTC)


class WeatherTest(unittest.TestCase):
    def setUp(self) -> None:
        self.sent: list[str] = []
        self.answer: dict | Exception = {
            "current": {"time": "2026-12-05T19:30", "temperature_2m": 18.4}
        }
        self.weather = Weather(self.fetch)

    def fetch(self, url: str) -> dict:
        self.sent.append(url)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def test_asks_once_an_hour_with_only_the_coarse_position(self) -> None:
        # GIVEN weather is on for a saved town
        # WHEN the Overview loads three times over the next hour and a bit
        first = self.weather.temperature(-36.8, 174.8, NOW)
        again = self.weather.temperature(-36.8, 174.8, NOW + timedelta(minutes=59))
        self.weather.temperature(-36.8, 174.8, NOW + timedelta(minutes=61))

        # THEN Open-Meteo hears twice, and only the rounded position and the field asked for
        self.assertEqual((first, again), (18.4, 18.4))
        self.assertEqual(len(self.sent), 2)
        parts = urlsplit(self.sent[0])
        self.assertEqual(parts.netloc, "api.open-meteo.com")
        self.assertEqual(
            parse_qs(parts.query),
            {"latitude": ["-36.8"], "longitude": ["174.8"], "current": ["temperature_2m,uv_index"]},
        )

    def test_any_failure_hides_the_temperature_without_an_error(self) -> None:
        for answer in (
            OSError("offline"),
            {"error": True, "reason": "bad"},
            ValueError("not json"),
        ):
            with self.subTest(answer=answer):
                self.answer = answer
                self.assertIsNone(Weather(self.fetch).temperature(-36.8, 174.8, NOW))

    def test_a_new_town_asks_again_at_once(self) -> None:
        self.weather.temperature(-36.8, 174.8, NOW)

        self.weather.temperature(-41.3, 174.8, NOW + timedelta(minutes=5))

        self.assertEqual(len(self.sent), 2)
