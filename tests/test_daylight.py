import unittest
from datetime import date, datetime, timedelta, timezone

from tfs.web.daylight import sun_times

NZDT = timezone(timedelta(hours=13))


class DaylightTest(unittest.TestCase):
    def assert_near(self, actual: datetime, expected: datetime) -> None:
        self.assertLessEqual(abs((actual - expected).total_seconds()), 120, actual)

    def test_auckland_midsummer_matches_the_noaa_calculator(self) -> None:
        # GIVEN coordinates near Auckland on the longest day
        # WHEN the computer works out the sun times
        sunrise, sunset = sun_times(-36.9, 174.8, date(2026, 12, 21), NZDT)

        # THEN they match gml.noaa.gov/grad/solcalc (05:58 and 20:40 NZDT) within two minutes
        self.assert_near(sunrise, datetime(2026, 12, 21, 5, 58, tzinfo=NZDT))
        self.assert_near(sunset, datetime(2026, 12, 21, 20, 40, tzinfo=NZDT))

    def test_a_zone_far_from_its_longitude_still_gets_its_own_day(self) -> None:
        # GIVEN Kiritimati: west longitude, but clocks at UTC+14
        line_islands = timezone(timedelta(hours=14))

        sunrise, sunset = sun_times(1.9, -157.4, date(2026, 12, 21), line_islands)

        # THEN both times fall on 21 Dec local, near NOAA's 06:27 and 18:28
        self.assert_near(sunrise, datetime(2026, 12, 21, 6, 27, tzinfo=line_islands))
        self.assert_near(sunset, datetime(2026, 12, 21, 18, 28, tzinfo=line_islands))

    def test_polar_night_has_no_sun_times(self) -> None:
        # GIVEN a town inside the Arctic Circle in December
        # THEN there is no sunrise to show
        cet = timezone(timedelta(hours=1))
        self.assertIsNone(sun_times(78.2, 15.6, date(2026, 12, 21), cet))
