import json
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from tests.helpers import insert_file, insert_workout, open_database
from tfs.mcp.tool_access import open_reader
from tfs.scores.recovery import recovered
from tfs.scores.sleep_need import tonight
from tfs.scores.vo2 import for_age
from tfs.web.records import read_records
from tfs.web.recovery import read_recovery
from tfs.web.vitals import read_vitals

NOW = datetime(2026, 11, 24, 9, tzinfo=UTC)
TODAY = NOW.date()


class RecoveryTimeTest(unittest.TestCase):
    def left(self, hours_ago: float, load: float, channel: str = "cardio"):
        """The percent and hours left after ten usual sessions of 100, then one more."""
        usual = [(NOW - timedelta(days=5 * back), 100.0) for back in range(1, 11)]
        return recovered(channel, [*usual, (NOW - timedelta(hours=hours_ago), load)], NOW)

    def test_a_harder_session_takes_longer_and_time_brings_it_down(self) -> None:
        usual, hard = self.left(1, 100), self.left(1, 200)
        self.assertTrue(24 <= usual[1] <= 48, usual)
        self.assertGreater(hard[1], usual[1])
        self.assertAlmostEqual(self.left(25, 100)[1], usual[1] - 24, delta=1)
        self.assertEqual(self.left(0, 100)[0], 0)
        self.assertEqual(self.left(96, 100), (100, 0))

    def test_a_short_walk_does_not_start_the_percent_again(self) -> None:
        usual = [(NOW - timedelta(days=5 * back), 100.0) for back in range(1, 11)]
        run, walk = (NOW - timedelta(hours=20), 100.0), (NOW, 5.0)
        before = recovered("cardio", [*usual, run], NOW)
        after = recovered("cardio", [*usual, run, walk], NOW)
        self.assertTrue(before[0] - 10 < after[0] <= before[0], (before, after))

    def test_the_percent_never_falls_during_rest(self) -> None:
        usual = [(NOW - timedelta(days=5 * back), 100.0) for back in range(2, 12)]
        loads = [*usual, (NOW - timedelta(hours=90), 800.0), (NOW, 100.0)]
        rest = [recovered("cardio", loads, NOW + timedelta(hours=h))[0] for h in range(0, 72, 2)]
        self.assertEqual(rest, sorted(rest))
        self.assertEqual(rest[-1], 100)

    def test_strength_takes_longer_than_cardio_and_never_passes_four_days(self) -> None:
        self.assertGreater(self.left(1, 100, "strength")[1], self.left(1, 100)[1])
        self.assertEqual(self.left(1, 100_000, "strength")[1], 96)

    def test_too_little_history_gives_no_answer(self) -> None:
        few = [(NOW - timedelta(days=back), 100.0) for back in (1, 20, 50)]
        short = [(NOW - timedelta(days=back), 100.0) for back in range(20)]
        self.assertIsNone(recovered("cardio", few, NOW))
        self.assertIsNone(recovered("cardio", short, NOW))


class SleepNeedTest(unittest.TestCase):
    def need(self, hours: list[float], target: float | None = None):
        """Tonight's need after these nights, the latest first."""
        nights = {TODAY - timedelta(days=back): night for back, night in enumerate(hours)}
        return tonight(nights, target, TODAY)

    def test_short_nights_add_to_the_base_up_to_nine_hours(self) -> None:
        rested = self.need([8] * 7, 8)
        self.assertEqual((rested.hours, rested.extra_h, rested.base), (8, 0, "Your target"))
        self.assertEqual(self.need([7.5] * 2 + [8] * 5, 8).extra_h, 0.17)
        self.assertEqual(self.need([5] * 7, 8).hours, 9)

    def test_the_base_is_never_under_seven_hours(self) -> None:
        self.assertEqual(self.need([6] * 7).base, "Healthy minimum")
        self.assertEqual(self.need([6] * 7).base_h, 7)
        self.assertEqual(self.need([7.5] * 7).base, "Last 6 weeks")

    def test_three_known_nights_are_too_few(self) -> None:
        self.assertIsNone(self.need([8] * 3, 8))


class Vo2ForAgeTest(unittest.TestCase):
    def test_the_same_value_reads_higher_at_an_older_age(self) -> None:
        (young,), (old,) = for_age(49, 32, "male").groups, for_age(49, 62, "male").groups
        self.assertEqual((young.word, young.percentile), ("Below average", 49))
        self.assertEqual(old.word, "High")

    def test_no_saved_sex_compares_with_both(self) -> None:
        self.assertEqual([g.sex for g in for_age(40, 45, None).groups], ["female", "male"])

    def test_stays_inside_the_ages_and_shares_the_study_covers(self) -> None:
        self.assertIsNone(for_age(50, 19, "male"))
        self.assertEqual(for_age(30, 85, "female").ages, "70 and over")
        self.assertEqual(for_age(90, 30, "male").groups[0].percentile, 95)


class FromTheDatabaseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = open_database(self)
        insert_file(self.conn, 1, "2026-10-01T00:00:00Z")

    def reader(self):
        self.conn.commit()
        path = Path(self.conn.execute("PRAGMA database_list").fetchone()[2])
        reader = open_reader(path)
        self.addCleanup(reader.close)
        return reader

    def fact(self, day: date, metric: str, value: float) -> None:
        self.conn.execute(
            "INSERT INTO day_facts VALUES (?, ?, ?, 'x', 'app', 'full', 'f1')",
            (day.isoformat(), metric, value),
        )

    def workout(self, key: str, days_ago: int, family: str, **chosen: float) -> None:
        day = (TODAY - timedelta(days=days_ago)).isoformat()
        insert_workout(self.conn, key, "invented", start=f"{day}T07:00:00Z", family=family)
        values = {"family": family, "label": key, "duration_s": 3600, **chosen}
        picked = {name: {"value": value, "record_id": key} for name, value in values.items()}
        self.conn.execute(
            "INSERT INTO session_groups VALUES (?, ?, ?, ?, ?)",
            (key, day, family, f"{day}T07:00:00Z", json.dumps(picked)),
        )
        self.conn.execute("INSERT INTO session_group_members VALUES (?, ?)", (key, key))

    def test_vitals_read_the_latest_night(self) -> None:
        # GIVEN steady nights, a warm fast-breathing night, and only a heart rate today
        for back in range(1, 40):
            night = TODAY - timedelta(days=back)
            self.fact(night, "sleep_asleep", 8)
            self.fact(night, "resting_hr", 50)
            self.fact(night, "respiratory_rate", 18 if back == 1 else 14)
            self.fact(night, "wrist_temperature", 36 if back == 1 else 35)
        self.fact(TODAY, "resting_hr", 50)
        # WHEN the overnight check reads them
        vitals = read_vitals(self.reader(), TODAY)
        # THEN it shows last night, with temperature as a change
        self.assertEqual(vitals.date, "2026-11-23")
        shown = {each.key: (each.value, each.normal.state) for each in vitals.readings}
        self.assertEqual(shown["resting_hr"], (50, "Normal"))
        self.assertEqual(shown["respiratory_rate"], (18, "Above normal"))
        self.assertEqual(shown["wrist_temperature"], (1, "Above normal"))

    def test_recovery_shows_a_session_without_load_as_unknown(self) -> None:
        # GIVEN runs with a heart rate every four days, and one lift with no load
        for back in range(0, 80, 4):
            self.workout(f"run {back}", back, "run", avg_hr=150)
            self.conn.execute(
                "INSERT INTO scores VALUES (?, 'load_cardio', 80, NULL, NULL, '{}', '1')",
                ((TODAY - timedelta(days=back)).isoformat(),),
            )
        self.workout("lift", 1, "strength")
        # WHEN the card reads them
        cardio, strength = read_recovery(self.reader(), NOW).channels
        # THEN cardio has a range from its last run and strength has none
        self.assertEqual((cardio.percent < 100, cardio.hours_left > 0), (True, True))
        self.assertEqual((strength.percent, strength.hours_left), (None, None))

    def test_records_keep_the_first_best_and_judge_a_run_whole(self) -> None:
        self.workout("slow", 60, "run", distance_m=5000, duration_s=1800)
        self.workout("fast", 30, "run", distance_m=4990, duration_s=1500)
        self.workout("long", 10, "run", distance_m=16000, duration_s=5400)
        fastest, longest = read_records(self.reader(), TODAY)
        self.assertEqual((fastest.name, fastest.workout_id), ("Fastest 5 km", "fast"))
        self.assertEqual((longest.workout_id, longest.longest), ("long", True))


if __name__ == "__main__":
    unittest.main()
