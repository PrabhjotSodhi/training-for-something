import json
import unittest
from datetime import date
from pathlib import Path

from fastapi import HTTPException

from tests.helpers import insert_file, insert_measurement, insert_workout, open_database
from tfs.web.training import read_recap, read_training, read_workout

TODAY = date(2026, 11, 26)  # Thursday


class TrainingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = open_database(self)
        self.path = Path(self.conn.execute("PRAGMA database_list").fetchone()[2])
        insert_file(self.conn, 1, "2026-10-01T00:00:00Z")

    def workout(
        self,
        key: str,
        day: str,
        family: str,
        minutes: float,
        km: float | None = None,
        bpm: float | None = None,
    ) -> None:
        insert_workout(self.conn, key, "invented", start=f"{day}T07:00:00Z", family=family)
        chosen = {
            "family": {"value": family, "record_id": key},
            "label": {"value": family.title(), "record_id": key},
            "duration_s": {"value": minutes * 60, "record_id": key},
        }
        if km:
            chosen["distance_m"] = {"value": km * 1000, "record_id": key}
        if bpm:
            chosen["avg_hr"] = {"value": bpm, "record_id": key}
        self.conn.execute(
            "INSERT INTO session_groups VALUES (?, ?, ?, ?, ?)",
            (key, day, family, f"{day}T07:00:00Z", json.dumps(chosen)),
        )
        self.conn.execute("INSERT INTO session_group_members VALUES (?, ?)", (key, key))
        self.conn.commit()

    def test_recap_counts_each_day_once_and_only_this_year_through_today(self) -> None:
        self.workout("prior", "2025-12-31", "run", 15, 2)
        self.workout("first", "2026-01-01", "run", 20, 3.25)
        self.workout("second", "2026-01-01", "ride", 40, 12)
        self.workout("last", "2026-11-26", "run", 35, 5)
        self.workout("future", "2026-11-27", "run", 50, 9)
        recap = read_recap(self.path, TODAY, 2026)
        self.assertEqual(recap.through, TODAY)
        self.assertEqual((recap.workouts, recap.minutes), (3, 95))
        self.assertEqual(recap.weekdays, [0, 0, 0, 2, 0, 0, 0])
        self.assertEqual((recap.runs, recap.longest_km), (2, 5))
        self.assertEqual(recap.run_km, [3.25] + [0] * 9 + [5])
        self.assertEqual(recap.sets, [0] * 11)
        previous = read_recap(self.path, TODAY, 2025)
        self.assertEqual(previous.through, date(2025, 12, 31))
        self.assertEqual(previous.workouts, 1)

    def test_an_old_link_finds_a_workout_whose_id_a_second_app_changed(self) -> None:
        self.workout("a", "2026-03-02", "run", 30, 5)
        self.conn.execute("PRAGMA foreign_keys=OFF")
        self.conn.execute("INSERT INTO session_group_members VALUES ('a', 'b')")
        self.conn.commit()
        self.assertEqual(read_workout(self.path, "b").label, "Run")

    def test_recap_counts_working_sets_once_across_sources_and_omits_warmups(self) -> None:
        self.workout("lift", "2026-03-02", "strength", 30)
        insert_workout(self.conn, "copy", "other", start="2026-03-02T07:00:00Z", family="strength")
        self.conn.execute("INSERT INTO session_group_members VALUES ('lift', 'copy')")
        self.conn.executemany(
            "INSERT INTO session_parts (record_id, seq, part_kind, weight_kg, reps, extras_json)"
            " VALUES (?, ?, 'set', ?, ?, ?)",
            [
                ("lift", 1, 10, 4, '{"set_type":"warmup"}'),
                ("lift", 2, 45, 8, "{}"),
                ("lift", 3, None, 10, "{}"),
                ("copy", 1, 45, 8, "{}"),
            ],
        )
        self.conn.commit()
        recap = read_recap(self.path, TODAY, 2026)
        self.assertEqual(recap.sets, [0, 0, 2] + [0] * 8)
        self.assertEqual((recap.workouts, recap.weighted_sets, recap.volume_kg), (1, 1, 360))

    def test_recap_adds_climb_heartbeats_top_lifts_and_heart_changes(self) -> None:
        self.workout("hill", "2026-02-03", "run", 60, 10)
        self.workout("flat", "2026-04-07", "run", 30, 5)
        self.workout("press", "2026-04-08", "strength", 40)
        self.workout("press2", "2026-05-08", "strength", 40)
        extra = {"ascent_m": 120.4, "avg_hr": 150}
        for key, field in [("hill", "ascent_m"), ("hill", "avg_hr"), ("flat", "avg_hr")]:
            self.conn.execute(
                "UPDATE session_groups SET chosen_json = json_set(chosen_json, ?, json(?))"
                " WHERE id = ?",
                (f"$.{field}", json.dumps({"value": extra[field], "record_id": key}), key),
            )
        self.conn.executemany(
            "INSERT INTO session_parts (record_id, seq, part_kind, label, weight_kg, reps,"
            " extras_json) VALUES (?, ?, 'set', ?, 40, 8, ?)",
            [
                ("press", 1, "Bench Press", '{"exercise_template_id":"b"}'),
                ("press", 2, "Bench Press", '{"exercise_template_id":"b"}'),
                ("press", 3, "Squat", '{"exercise_template_id":"s"}'),
                ("press2", 1, "Bench Press", '{"exercise_template_id":"b"}'),
            ],
        )
        self.conn.executemany(
            "INSERT INTO day_facts VALUES (?, ?, ?, 'x', 'app', 'full', 'f1')",
            [
                ("2026-04-02", "resting_hr", 64),
                ("2026-04-20", "resting_hr", 62),
                ("2026-09-01", "resting_hr", 59),
                ("2026-09-01", "vo2_max", 45),
            ],
        )
        self.conn.commit()
        recap = read_recap(self.path, TODAY, 2026)
        self.assertEqual(recap.ascent_m, 120)
        self.assertEqual(recap.heartbeats, 150 * 90)
        self.assertEqual(
            [(lift.name, lift.months[3:5]) for lift in recap.top_lifts],
            [("Bench Press", [1, 1]), ("Squat", [1, 0])],
        )
        self.assertEqual((recap.resting_hr.first_month, recap.resting_hr.start), ("2026-04", 63))
        self.assertEqual((recap.resting_hr.last_month, recap.resting_hr.end), ("2026-09", 59))
        self.assertIsNone(recap.vo2_max)

    def test_recap_has_no_recent_list_cutoff_and_handles_missing_measurements(self) -> None:
        for key in range(12):
            self.workout(str(key), "2026-03-02", "run", 10)
        self.conn.execute("UPDATE session_groups SET chosen_json = '{}' WHERE id = '0'")
        self.conn.commit()
        recap = read_recap(self.path, TODAY, 2026)
        self.assertEqual(recap.workouts, 12)
        self.assertIsNone(recap.minutes)
        self.assertIsNone(recap.longest_km)
        self.assertEqual(recap.runs, 11)
        self.assertEqual(read_recap(self.path, TODAY, 2024).workouts, 0)
        for year in [0, 2027]:
            with self.assertRaises(HTTPException):
                read_recap(self.path, TODAY, year)

    def test_elapsed_time_includes_pauses_and_total_energy_is_separate(self) -> None:
        self.workout("paused", "2026-11-24", "run", 601 / 60, 2)
        self.conn.execute(
            "UPDATE source_records SET end_utc='2026-11-24T07:12:00Z' WHERE id='paused'"
        )
        chosen = json.loads(
            self.conn.execute("SELECT chosen_json FROM session_groups").fetchone()[0]
        )
        chosen["total_energy_kcal"] = {"value": 99, "record_id": "paused"}
        chosen["active_energy_kcal"] = {"value": 81, "record_id": "paused"}
        self.conn.execute("UPDATE session_groups SET chosen_json = ?", (json.dumps(chosen),))
        self.conn.commit()
        workout = read_workout(self.path, "paused")
        self.assertEqual((workout.minutes, workout.elapsed_s), (601 / 60, 720))
        self.assertEqual((workout.kcal, workout.total_kcal), (81, 99))

        self.workout("bare", "2026-11-25", "run", 10, 2)
        bare = read_workout(self.path, "bare")
        self.assertIsNone(bare.elapsed_s)
        self.assertIsNone(bare.total_kcal)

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

    def test_a_period_covers_its_own_days(self) -> None:
        # GIVEN a run and pressing sets inside a 5 day period, and both again the day before it
        for key, day in (("in", "2026-11-24"), ("out", "2026-11-21")):
            self.workout(key, day, "run", 30, 5)
            extras = json.dumps({"exercise_template_id": "press", "set_type": "normal"})
            self.conn.executemany(
                "INSERT INTO session_parts (record_id, seq, part_kind, label, weight_kg, reps,"
                " extras_json) VALUES (?, ?, 'set', 'Press', 40, 5, ?)",
                [(key, seq, extras) for seq in range(3)],
            )
        squat = json.dumps({"exercise_template_id": "squat", "set_type": "normal"})
        self.conn.execute(
            "INSERT INTO session_parts (record_id, seq, part_kind, label, weight_kg, reps,"
            " extras_json) VALUES ('out', 9, 'set', 'Squat', 60, 5, ?)",
            (squat,),
        )
        self.conn.execute("INSERT INTO exercise_muscles VALUES ('invented', 'press', 'chest')")
        self.conn.commit()

        training = read_training(self.path, TODAY, date(2026, 11, 22), date(2026, 11, 26))

        self.assertEqual(training.weeks, ["2026-11-16", "2026-11-23"])
        self.assertEqual(training.run_km, [0.0, 5.0])
        self.assertEqual([w.date for w in training.workouts], ["2026-11-24"])
        self.assertEqual([(m.name, m.sets) for m in training.sets.muscles], [("chest", 3)])
        self.assertEqual([e.id for e in training.lift.exercises], ["press"])
        lift = training.lift.exercises[0]
        self.assertEqual(
            ([s.date for s in lift.sessions], lift.weekly_kg), (["2026-11-24"], [None, 600])
        )

    def test_nothing_synced_gives_empty_weeks(self) -> None:
        training = read_training(self.path, TODAY)
        self.assertEqual((training.run_km, training.workouts), ([0.0] * 12, []))

    def test_a_workout_page_thins_its_readings_and_counts_splits_and_climb(self) -> None:
        # GIVEN a 10 minute run at 3 m/s, 150 bpm, climbing 0.1 m a second, in one place
        self.workout("a", "2026-11-24", "run", 10, 1.8)
        seconds = range(600)
        streams = {
            "time": list(seconds),
            "speed": [3.0] * 600,
            "heart_rate": [150] * 600,
            "altitude": [second / 10 for second in seconds],
            "lat": [-36.85] * 600,
            "lon": [174.76] * 600,
        }
        self.conn.executemany(
            "INSERT INTO session_streams VALUES ('a', ?, ?)",
            [(metric, json.dumps(data)) for metric, data in streams.items()],
        )
        self.conn.commit()

        workout = read_workout(self.path, "a")

        # THEN 1 km took 334 s, readings are 120 averages and the route keeps every second point
        self.assertEqual([(s.km, s.seconds, s.hr) for s in workout.splits], [(1, 334, 150)])
        self.assertEqual(sorted(workout.streams), ["altitude", "heart_rate", "speed", "time"])
        self.assertEqual(workout.streams["time"][:3], [0, 5, 10])
        self.assertEqual(workout.streams["altitude"][:2], [0.2, 0.7])
        self.assertAlmostEqual(workout.ascent_m, 59.5)
        self.assertEqual((len(workout.route), workout.route[0]), (300, (-36.85, 174.76)))
        with self.assertRaises(HTTPException):
            read_workout(self.path, "missing")

    def test_a_workout_page_splits_heart_rate_into_zones_from_that_days_load(self) -> None:
        # GIVEN resting 50 and max 190 from that day's cardio load, and readings every 10 s
        # that sit in zone 1, then zone 5, with one long gap
        self.workout("z", "2026-11-24", "hiit", 5)
        self.conn.execute(
            "INSERT INTO scores VALUES ('2026-11-24', 'load_cardio', 1, NULL, NULL, ?, 'v')",
            (json.dumps({"resting_hr": 50, "max_hr": 190}),),
        )
        time = [0, 10, 20, 30, 200, 210]
        streams = {"time": time, "heart_rate": [100, 100, 180, 180, 180, 180]}
        self.conn.executemany(
            "INSERT INTO session_streams VALUES ('z', ?, ?)",
            [(metric, json.dumps(data)) for metric, data in streams.items()],
        )
        self.conn.commit()

        zones = read_workout(self.path, "z").zones

        # THEN zones start at 60, 70, 80 and 90% of reserve and the gap counts nowhere
        self.assertEqual([(z.low, z.high) for z in zones][1:3], [(134, 148), (148, 162)])
        self.assertEqual([z.seconds for z in zones], [20, 0, 0, 0, 20])
        # AND a day without a cardio load has no zones
        self.workout("bare", "2026-11-25", "hiit", 5)
        self.assertEqual(read_workout(self.path, "bare").zones, [])

    def test_running_form_measurements_join_the_run_they_fall_in(self) -> None:
        # GIVEN a 10 minute run with heart rate every 60 s, and power and oscillation readings
        # inside it, plus a power reading after it ends
        self.workout("r", "2026-11-24", "run", 10, 2)
        streams = {"time": list(range(0, 601, 60)), "heart_rate": [150] * 11}
        self.conn.executemany(
            "INSERT INTO session_streams VALUES ('r', ?, ?)",
            [(metric, json.dumps(data)) for metric, data in streams.items()],
        )
        readings = [
            ("running_power", "07:01:05", 250),
            ("running_power", "07:02:50", 270),
            ("running_vertical_oscillation", "07:01:00", 8.5),
            ("running_power", "07:20:00", 999),
        ]
        for index, (metric, clock, value) in enumerate(readings):
            insert_measurement(
                self.conn, f"k{index}", "invented", metric, f"2026-11-24T{clock}Z", {"value": value}
            )
        self.conn.commit()

        workout = read_workout(self.path, "r")

        # THEN each reading sits at the nearest minute, oscillation turns into mm,
        # the late reading is left out, and running form is no longer locked
        self.assertEqual(workout.streams["power"][:4], [None, 250, None, 270])
        self.assertEqual(workout.streams["vertical_oscillation"][1], 85)
        self.assertNotIn(999, workout.streams["power"])
        self.assertEqual(workout.locked, [])

    def test_watch_heart_rate_fills_a_workout_without_its_own(self) -> None:
        # GIVEN a 4 minute lift with no heart rate stream, watch readings every 30 s
        # during it, and one reading before it and one after it
        self.workout("lift", "2026-11-24", "strength", 4)
        self.conn.execute(
            "INSERT INTO scores VALUES ('2026-11-24', 'load_cardio', 1, NULL, NULL, ?, 'v')",
            (json.dumps({"resting_hr": 50, "max_hr": 190}),),
        )
        clocks = ["06:59:00", *(f"07:0{m}:{s}" for m in range(4) for s in ("00", "30")), "07:10:00"]
        values = [60, 100, 110, 120, 130, 140, 150, 160, 170, 61]
        for index, (clock, bpm) in enumerate(zip(clocks, values, strict=True)):
            insert_measurement(
                self.conn,
                f"h{index}",
                "invented",
                "heart_rate",
                f"2026-11-24T{clock}Z",
                {"value": bpm},
            )
        self.conn.commit()

        workout = read_workout(self.path, "lift")

        # THEN only the readings inside the lift count, and they cover enough of it for zones
        self.assertEqual(workout.streams["heart_rate"][0], 100)
        self.assertEqual((workout.avg_hr, workout.max_hr), (135, 170))
        self.assertEqual(sum(zone.seconds for zone in workout.zones), 210)

        # AND readings that cover too little of a longer workout give no zones
        self.workout("long", "2026-11-25", "strength", 60)
        insert_measurement(
            self.conn, "x1", "invented", "heart_rate", "2026-11-25T07:00:00Z", {"value": 90}
        )
        insert_measurement(
            self.conn, "x2", "invented", "heart_rate", "2026-11-25T07:00:30Z", {"value": 95}
        )
        self.conn.commit()
        self.assertEqual(read_workout(self.path, "long").zones, [])

    def test_heart_rate_reads_above_normal_against_the_same_workout_before_it(self) -> None:
        # GIVEN five runs at 138 to 142 bpm, one lift at 90 and then a run at 160
        for index, bpm in enumerate([138, 139, 140, 141, 142]):
            self.workout(f"r{index}", f"2026-11-0{index + 1}", "run", 30, bpm=bpm)
        self.workout("lift", "2026-11-06", "strength", 30, bpm=90)
        self.workout("hard", "2026-11-07", "run", 30, bpm=160)

        # AND a sixth lift at 120 bpm after five with watch readings of 98 to 102
        for index, bpm in enumerate([98, 99, 100, 101, 102, 120]):
            self.workout(f"s{index}", f"2026-11-1{index}", "strength", 30)
            insert_measurement(
                self.conn,
                f"w{index}",
                "invented",
                "heart_rate",
                f"2026-11-1{index}T07:10:00Z",
                {"value": bpm},
            )
        self.conn.commit()
        self.assertEqual(read_workout(self.path, "s5").hr_normal.state, "Above normal")

        # THEN it is above the runs before it, and an early run has too few to compare with
        self.assertEqual(read_workout(self.path, "hard").hr_normal.state, "Above normal")
        self.assertIsNone(read_workout(self.path, "r4").hr_normal)

    def test_pace_reads_against_the_same_workout_before_it(self) -> None:
        # GIVEN five 30 minute runs of 4.8 to 5.2 km and then one of 6 km
        for index, km in enumerate([4.8, 4.9, 5, 5.1, 5.2, 6]):
            self.workout(f"r{index}", f"2026-11-0{index + 1}", "run", 30, km)

        # THEN 300 seconds a km is under the usual 349 to 371
        usual = read_workout(self.path, "r5").pace_normal
        self.assertEqual((usual.low, usual.high, usual.state), (349, 371, "Below normal"))

    def test_workout_preserves_every_set_and_only_recorded_effort(self) -> None:
        self.workout("lift", "2026-11-24", "strength", 40)
        self.conn.executemany(
            "INSERT INTO session_parts (record_id, seq, part_kind, label, reps, weight_kg, extras_json)"
            " VALUES ('lift', ?, 'set', ?, ?, ?, ?)",
            [
                (1, "Squat", 10, 40, '{"set_type":"warmup","rpe":3}'),
                (2, "Squat", 5, 100, '{"rpe":7.5}'),
                (3, "Squat", 3, 110, None),
                (4, "Press", 8, 30, None),
                (5, "Squat", 6, 90, '{"rpe":9}'),
            ],
        )
        self.conn.commit()

        squat, press, final = read_workout(self.path, "lift").exercises
        self.assertEqual(squat.volume_kg, 830)
        self.assertEqual(
            [(entry.kind, entry.reps, entry.weight_kg, entry.rpe) for entry in squat.entries],
            [("warmup", 10, 40, 3), ("normal", 5, 100, 7.5), ("normal", 3, 110, None)],
        )
        self.assertIsNone(press.entries[0].rpe)
        self.assertEqual(final.entries[0].rpe, 9)

    def test_a_workout_page_lists_sets_and_locks_what_a_missing_app_would_add(self) -> None:
        # GIVEN a lifting session with a warmup and two different working sets, one without sets, and a run
        self.workout("lift", "2026-11-24", "strength", 40)
        self.workout("bare", "2026-11-24", "strength", 30)
        self.workout("run", "2026-11-25", "run", 30, 5)
        self.conn.executemany(
            "INSERT INTO session_parts (record_id, seq, part_kind, label, reps, weight_kg, extras_json)"
            " VALUES ('lift', ?, 'set', 'Squat', ?, ?, ?)",
            [(1, 10, 40, '{"set_type": "warmup"}'), (2, 5, 100, None), (3, 3, 110, None)],
        )
        self.conn.commit()

        # THEN the exercise counts its working sets and their volume,
        # and only missing apps lock a part
        lift, bare, run = (read_workout(self.path, key) for key in ("lift", "bare", "run"))
        squat = lift.exercises[0]
        self.assertEqual(
            (squat.name, squat.sets, squat.volume_kg, len(squat.entries)), ("Squat", 2, 830, 3)
        )
        self.assertEqual((lift.locked, bare.locked, run.locked), ([], ["sets"], ["form"]))
        # AND a connected watch unlocks running form
        for connector in ("polar", "health_auto_export"):
            with self.subTest(connector=connector):
                self.conn.execute(
                    "INSERT INTO sources (connector, enabled) VALUES (?, 1)", (connector,)
                )
                self.conn.commit()
                self.assertEqual(read_workout(self.path, "run").locked, [])
                self.conn.execute("DELETE FROM sources WHERE connector = ?", (connector,))


if __name__ == "__main__":
    unittest.main()
