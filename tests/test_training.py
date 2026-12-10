import json
import unittest
from datetime import date
from pathlib import Path

from tests.helpers import insert_file, insert_workout, open_database
from tfs.web.training import read_training

TODAY = date(2026, 11, 26)  # Thursday


class TrainingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = open_database(self)
        self.path = Path(self.conn.execute("PRAGMA database_list").fetchone()[2])
        insert_file(self.conn, 1, "2026-10-01T00:00:00Z")

    def workout(
        self, key: str, day: str, family: str, minutes: float, km: float | None = None
    ) -> None:
        insert_workout(self.conn, key, "invented", start=f"{day}T07:00:00Z", family=family)
        chosen = {
            "family": {"value": family, "record_id": key},
            "label": {"value": family.title(), "record_id": key},
            "duration_s": {"value": minutes * 60, "record_id": key},
        }
        if km:
            chosen["distance_m"] = {"value": km * 1000, "record_id": key}
        self.conn.execute(
            "INSERT INTO session_groups VALUES (?, ?, ?, ?, ?)",
            (key, day, family, f"{day}T07:00:00Z", json.dumps(chosen)),
        )
        self.conn.execute("INSERT INTO session_group_members VALUES (?, ?)", (key, key))
        self.conn.commit()

    def test_runs_add_up_by_week_and_workouts_list_newest_first(self) -> None:
        self.workout("a", "2026-11-24", "run", 30, 5)
        self.workout("b", "2026-11-25", "run", 50, 8.5)
        self.workout("c", "2026-11-25", "strength", 45)
        self.workout("d", "2026-11-17", "run", 40, 6)
        self.workout("old", "2026-08-01", "run", 40, 9)

        training = read_training(self.path, TODAY)

        self.assertEqual((len(training.weeks), training.weeks[-1]), (12, "2026-11-23"))
        self.assertEqual(training.run_km[-2:], [6.0, 13.5])
        self.assertEqual(sum(training.run_km), 19.5)
        self.assertEqual(
            [w.date for w in training.workouts][:4],
            ["2026-11-25", "2026-11-25", "2026-11-24", "2026-11-17"],
        )
        strength = next(w for w in training.workouts if w.family == "strength")
        self.assertEqual((strength.minutes, strength.km), (45.0, None))

    def test_nothing_synced_gives_empty_weeks(self) -> None:
        training = read_training(self.path, TODAY)
        self.assertEqual((training.run_km, training.workouts), ([0.0] * 12, []))


if __name__ == "__main__":
    unittest.main()
