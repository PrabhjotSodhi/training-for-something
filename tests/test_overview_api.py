import http.client
import json
import unittest
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from tests.helpers import insert_file, insert_workout, open_database
from tfs import config, providers
from tfs.providers import FIRST_MESSAGE, PLAN_MESSAGE, WEEK_MESSAGE
from tfs.scores import load
from tfs.web.overview import read_overview
from tfs.web.server import make_server
from tfs.web.training import training_router

TODAY = date(2026, 11, 24)


class OverviewApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.today = TODAY
        self.time = time(9)
        self.conn = open_database(self)
        path = Path(self.conn.execute("PRAGMA database_list").fetchone()[2])

        def now() -> datetime:
            return datetime.combine(self.today, self.time, UTC)

        self.server = make_server(
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            overview=lambda: read_overview(path, now()),
            routers=[training_router(path, now)],
        )
        self.server.start()
        self.addCleanup(self.server.stop)

    def fact(self, day: str, metric: str, value: float = 50) -> None:
        self.conn.execute(
            "INSERT INTO day_facts VALUES (?, ?, ?, 'x', 'app', 'full', 'f1')", (day, metric, value)
        )

    def ago(self, days: int) -> str:
        return (self.today - timedelta(days=days)).isoformat()

    def load(self, score: str, days_ago: int, value: float | None) -> None:
        self.conn.execute(
            "INSERT INTO scores VALUES (?, ?, ?, NULL, NULL, '{}', 'f1')",
            (self.ago(days_ago), score, value),
        )

    def trend_cards(self, *cards: dict) -> list[dict]:
        layout = {"plate": {"goal_id": "g1", "colour": "blue", "rows": []}, "cards": list(cards)}
        self.conn.execute("INSERT INTO overview_layout VALUES (1, ?)", (json.dumps(layout),))
        return self.get()["cards"]

    def workout(self, key, day, family, label, minutes, km=None, sets=0, avg_hr=None) -> None:
        insert_file(self.conn, 1, "2026-10-01T00:00:00Z")
        insert_workout(self.conn, key, "invented", start=f"{day}T07:00:00Z", family=family)
        chosen = {"family": {"value": family, "record_id": key}}
        chosen["label"] = {"value": label, "record_id": key}
        chosen["duration_s"] = {"value": minutes * 60, "record_id": key}
        if avg_hr:
            chosen["avg_hr"] = {"value": avg_hr, "record_id": key}
        if km:
            chosen["distance_m"] = {"value": km * 1000, "record_id": key}
        self.conn.execute(
            "INSERT INTO session_groups VALUES (?, ?, ?, ?, ?)",
            (key, day, family, f"{day}T07:00:00Z", json.dumps(chosen)),
        )
        self.conn.execute("INSERT INTO session_group_members VALUES (?, ?)", (key, key))
        for seq in range(sets):
            self.conn.execute(
                "INSERT INTO session_parts (record_id, seq, part_kind) VALUES (?, ?, 'set')",
                (key, seq),
            )

    def plan(self, key, day, family, label, km, matched=None) -> None:
        if not self.conn.execute("SELECT 1 FROM journal").fetchone():
            self.conn.execute(
                "INSERT INTO journal (request_id, proposal_json, before_json, approved_by,"
                " saved_at) VALUES ('r1', '{}', '{}', 'chat', '2026-11-01T10:00:00Z')"
            )
        self.conn.execute(
            "INSERT INTO plan_items (id, version, plan_version, local_date, family, label, why)"
            " VALUES (?, 1, 1, ?, ?, ?, 'w')",
            (key, day, family, label),
        )
        self.conn.execute(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, distance_m)"
            " VALUES (?, 0, 'run', ?)",
            (key, km * 1000),
        )
        if matched:
            self.conn.execute(
                "INSERT INTO plan_matches VALUES (?, ?, 'date_family')", (key, matched)
            )

    def week(self) -> dict:
        return self.get()["cards"][0]["data"]

    def lift_workout(self, key, days_ago, *sets) -> None:
        self.workout(key, self.ago(days_ago), "strength", "Strength", 40)
        for seq, (exercise, kg, reps, kind) in enumerate(sets):
            extras = json.dumps({"exercise_template_id": exercise, "set_type": kind})
            self.conn.execute(
                "INSERT INTO session_parts (record_id, seq, part_kind, label, weight_kg, reps,"
                " extras_json) VALUES (?, ?, 'set', 'Press', ?, ?, ?)",
                (key, seq, kg, reps, extras),
            )

    def test_grouped_workout_keeps_lifting_sets_when_a_watch_records_more_laps(self):
        # GIVEN one workout with 12 lifting sets and 20 watch laps
        self.lift_workout("lift", 0, *[("press", 20, 5, "normal")] * 12)
        insert_workout(self.conn, "watch", "watch", start=f"{self.today}T07:00:00Z")
        self.conn.execute("INSERT INTO session_group_members VALUES ('lift', 'watch')")
        self.conn.executemany(
            "INSERT INTO session_parts (record_id, seq, part_kind) VALUES ('watch', ?, 'lap')",
            [(seq,) for seq in range(20)],
        )
        self.conn.execute("INSERT INTO exercise_muscles VALUES ('invented', 'press', 'chest')")
        # WHEN strength load rebuilds and the Overview loads
        load.rebuild(self.conn)
        cards = {card["type"]: card["data"] for card in self.get()["cards"]}
        # THEN the Overview and strength load count the same 12 sets
        with self.subTest("weekly set count"):
            total = cards["week"]["totals"][0]
            self.assertEqual((total["unit"], total["done"]), ("sets", 12))
        with self.subTest("lift progress"):
            self.assertEqual(cards["lift"]["exercises"][0]["weekly_kg"][-1], 12 * 5 * 20)
        with self.subTest("sets by muscle"):
            self.assertEqual(cards["sets_by_muscle"]["muscles"], [{"name": "chest", "sets": 12}])
        with self.subTest("strength load"):
            row = self.conn.execute(
                "SELECT json_extract(inputs_json, '$.working_sets') FROM scores"
                " WHERE score = 'load_strength'"
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], 12)

    def test_lift_keeps_same_day_workouts_and_skips_warmups(self):
        # GIVEN two workouts on one day and a heavier warmup
        self.lift_workout("a", 0, ("p", 40, 8, "normal"), ("p", 80, 2, "warmup"))
        self.lift_workout("b", 0, ("p", 42.5, 6, "failure"), ("p", 35, 5, "dropset"))
        # WHEN the default card builds
        lift = next(card["data"] for card in self.get()["cards"] if card["type"] == "lift")
        # THEN each workout contributes its heaviest working weight and its own volume
        exercise = lift["exercises"][0]
        self.assertEqual(
            [(point["date"], point["kg"]) for point in exercise["sessions"]],
            [(self.ago(0), 40), (self.ago(0), 42.5)],
        )
        self.assertEqual(exercise["weekly_kg"][-1], 750)

    def test_lift_picker_ranks_recent_sets_by_id_and_keeps_empty_weeks(self):
        # GIVEN two exercises with the same name, an older workout and a bodyweight set
        self.lift_workout("a", 14, ("p", 30, 5, "normal"), ("q", 20, 5, "normal"))
        self.lift_workout("b", 89, ("q", 15, 8, "normal"), ("q", 0, 8, "normal"))
        self.lift_workout("c", 90, ("old", 30, 5, "normal"))
        self.lift_workout("d", 0, ("q", 22, 4, "normal"), ("floor", 0, 6, "normal"))
        self.lift_workout("e", 21, ("q", 0, 8, "normal"))
        for days_ago in (3, 5, 6):
            self.lift_workout(f"p{days_ago}", days_ago, ("p", 30, 5, "normal"))
        # WHEN the card builds with and without a saved exercise
        default, saved = self.trend_cards({"type": "lift"}, {"type": "lift", "exercise": "p"})
        # THEN the picker ranks by recent working sets and the chart spans twelve weeks
        data = default["data"]
        self.assertEqual([e["id"] for e in data["exercises"]], ["q", "p"])
        self.assertEqual((data["selected"], saved["data"]["selected"]), ("q", "p"))
        self.assertEqual(data["exercises"][0]["weekly_kg"], [None] * 8 + [0, 100, None, 88])
        self.assertEqual(len(data["exercises"][0]["sessions"]), 3)

    def test_bodyweight_only_hides_lift_in_default_and_saved_layouts(self):
        # GIVEN working sets with no external weight
        self.lift_workout("a", 0, ("floor", None, 8, "normal"), ("floor", 0, 8, "normal"))
        # WHEN the default and saved layouts build
        default = self.get()["cards"]
        saved = self.trend_cards({"type": "lift"})
        # THEN neither includes the card
        self.assertNotIn("lift", [card["type"] for card in default])
        self.assertEqual(saved, [])

    def get(self, url: str = "/api/overview") -> dict:
        host, port = self.server.sock.getsockname()
        client = http.client.HTTPConnection(host, port, timeout=5)
        self.addCleanup(client.close)
        client.request("GET", url)
        return json.loads(client.getresponse().read())

    def test_the_default_layout_has_the_nearest_goal_and_only_cards_with_recent_data(self):
        # GIVEN two goals, resting heart rate this week and hrv from before the 28 day window
        for goal, day in (("far", "2027-09-01"), ("near", "2027-04-11"), ("past", "2026-01-01")):
            self.conn.execute("INSERT INTO goals VALUES (?, 'race', ?, '{}')", (goal, day))
        self.fact("2026-11-20", "resting_hr")
        self.fact("2026-09-01", "hrv_sdnn")
        # WHEN the overview is requested
        body = self.get()
        # THEN the plate is the nearest future goal with the rows that have data
        self.assertEqual(
            {key: body["plate"][key] for key in ("goal_id", "colour", "rows")},
            {"goal_id": "near", "colour": "orange", "rows": ["resting_hr"]},
        )
        # AND only week and resting heart rate remain, each with null data
        self.assertEqual(
            [(card["type"], card["data"] is None) for card in body["cards"]],
            [("week", False), ("trend", False)],
        )

    def test_a_saved_layout_is_returned_as_saved(self):
        # GIVEN a saved layout with one hrv trend card and an hrv reading
        self.fact("2026-11-20", "hrv_sdnn")
        layout = {
            "plate": {"goal_id": "g1", "colour": "blue", "rows": ["readiness"]},
            "cards": [{"type": "trend", "metric": "hrv_sdnn"}],
        }
        self.conn.execute("INSERT INTO overview_layout VALUES (1, ?)", (json.dumps(layout),))
        # WHEN the overview is requested
        body = self.get()
        # THEN it holds that plate and that card only
        self.assertEqual(body["plate"]["goal_id"], "g1")
        self.assertEqual(body["plate"]["rows"], ["readiness"])
        self.assertIsNone(body["plate"]["data"])
        self.assertEqual(
            [(card["type"], card["metric"]) for card in body["cards"]], [("trend", "hrv_sdnn")]
        )

    def test_no_goal_means_no_plate(self):
        # GIVEN no goals
        # WHEN the overview is requested
        # THEN the plate is null
        self.assertIsNone(self.get()["plate"])

    def test_no_goal_and_a_workout_puts_the_latest_workout_in_the_first_run_panel(self):
        # GIVEN no goal and two workouts
        self.workout("w1", "2026-11-20", "run", "Easy run", 40, km=7)
        self.workout("w2", "2026-11-22", "strength", "Legs", 55, sets=6)
        # WHEN the overview is requested
        first_run = self.get()["first_run"]
        # THEN the panel holds the newest workout and the first message
        self.assertEqual(
            first_run["workout"],
            {"date": "2026-11-22", "type": "strength", "minutes": 55, "source": "invented"},
        )
        self.assertEqual(first_run["message"], providers.FIRST_MESSAGE)

    def test_no_goal_and_no_workouts_still_offers_the_first_message(self):
        # GIVEN no goal and no workouts
        # WHEN the overview is requested
        first_run = self.get()["first_run"]
        # THEN the panel holds no workout and the first message
        self.assertIsNone(first_run["workout"])
        self.assertEqual(first_run["message"], providers.FIRST_MESSAGE)

    def test_an_enabled_source_with_no_records_is_waiting_and_a_phone_source_says_so(self):
        # GIVEN a file source and a phone source with no records, a turned off source and a
        # source with one live record
        self.conn.execute("INSERT INTO sources(connector) VALUES ('hevy')")
        self.conn.execute("INSERT INTO sources(connector) VALUES ('testapp')")
        insert_file(self.conn, 1, "2026-10-01T00:00:00Z", "testapp")
        insert_workout(self.conn, "r1", "testapp")
        self.conn.execute("INSERT INTO sources(connector) VALUES ('health_auto_export')")
        self.conn.execute("INSERT INTO sources(connector, enabled) VALUES ('garmin', 0)")
        # WHEN the overview is requested
        waiting = self.get()["first_run"]["waiting"]
        # THEN each enabled source with no records is named, and only the phone one is flagged
        self.assertCountEqual(
            waiting,
            [
                {"app": "Health Auto Export", "phone": True},
                {"app": "Hevy", "phone": False},
            ],
        )

    def test_a_goal_means_no_first_run_panel(self):
        # GIVEN a goal
        self.conn.execute("INSERT INTO goals VALUES ('g1', 'race', '2027-04-11', '{}')")
        # WHEN the overview is requested
        # THEN there is no panel
        self.assertIsNone(self.get()["first_run"])

    def test_a_goal_dated_before_today_means_no_first_run_panel(self):
        # GIVEN a goal whose date has passed
        self.conn.execute("INSERT INTO goals VALUES ('g1', 'race', '2026-01-01', '{}')")
        # WHEN the overview is requested
        # THEN there is no panel
        self.assertIsNone(self.get()["first_run"])

    def test_the_plate_shows_the_forecast_on_a_scale_with_the_target_and_the_days_and_weeks(self):
        # GIVEN a goal on 2027-04-11 aiming at 180 minutes, a forecast of 175 to 185 and a plan
        # that started on 2026-11-02, with readiness and sleep for today
        self.today = date(2026, 11, 21)
        self.conn.execute(
            "INSERT INTO goals VALUES ('g1', 'marathon', '2027-04-11',"
            ' \'{"description": "Finish", "value": 180, "unit": "minutes"}\')'
        )
        self.conn.execute(
            "INSERT INTO coach_forecasts VALUES ('g1', 175, 185, 'minutes', 'm', '[]', '2026-11-20')"
        )
        self.conn.execute(
            "INSERT INTO journal (request_id, proposal_json, before_json, approved_by, saved_at)"
            " VALUES ('r1', '{}', '{}', 'chat', '2026-11-01T10:00:00Z')"
        )
        self.conn.execute(
            "INSERT INTO plan_items (id, version, plan_version, local_date, family, label, why,"
            " goal_ids_json) VALUES ('p1', 1, 1, '2026-11-02', 'run', 'Easy', 'w', '[\"g1\"]')"
        )
        self.conn.execute(
            "INSERT INTO scores VALUES ('2026-11-21', 'readiness', 72, 60, 80, '{}', 'f1')"
        )
        self.conn.execute(
            "INSERT INTO day_facts VALUES ('2026-11-21', 'sleep_asleep', 7.25, 'h', 'app', 'full', 'f1')"
        )
        layout = {
            "plate": {"goal_id": "g1", "colour": "blue", "rows": ["readiness", "sleep_asleep"]},
            "cards": [],
        }
        self.conn.execute("INSERT INTO overview_layout VALUES (1, ?)", (json.dumps(layout),))
        # WHEN the overview is requested
        data = self.get()["plate"]["data"]
        # THEN the range reads 2:55 to 3:05 with the target at the middle of the scale
        forecast = data["forecast"]
        self.assertEqual(
            (forecast["label"], forecast["low"], forecast["high"]),
            ("Prediction", "2:55", "3:05"),
        )
        self.assertEqual((forecast["start"], forecast["end"], forecast["target"]), (25, 75, 50))
        # AND 141 days remain in week 3 of 23
        self.assertEqual((data["days_to_go"], data["week"], data["weeks"]), (141, 3, 23))
        # AND the Today rows are exactly the two chosen, in order
        self.assertEqual(
            data["today"],
            [
                {"name": "readiness", "value": "72", "local_date": self.ago(0)},
                {"name": "sleep_asleep", "value": "7.2 h", "local_date": self.ago(0)},
            ],
        )

    def test_strength_load_distinguishes_a_rest_day_from_missing_history(self):
        self.conn.execute("INSERT INTO goals VALUES ('g1', 'hyrox', '2027-04-11', '{}')")
        layout = {
            "plate": {"goal_id": "g1", "colour": "green", "rows": ["load_strength"]},
            "cards": [],
        }
        self.conn.execute("INSERT INTO overview_layout VALUES (1, ?)", (json.dumps(layout),))

        self.assertEqual(self.get()["plate"]["data"]["today"][0]["value"], "No data")
        self.load("load_strength", 2, 3200)
        self.load("load_strength", -1, 900)
        self.assertEqual(
            self.get()["plate"]["data"]["today"][0],
            {"name": "load_strength", "value": "3,200 kg", "local_date": self.ago(2)},
        )
        self.load("load_strength", 0, 1200)
        self.assertEqual(self.get()["plate"]["data"]["today"][0]["value"], "1,200 kg")

    def test_each_reading_uses_its_own_latest_recorded_date(self):
        self.conn.execute("INSERT INTO goals VALUES ('g1', 'hyrox', '2027-04-11', '{}')")
        rows = ["resting_hr", "load_effort", "sleep_asleep", "readiness"]
        layout = {"plate": {"goal_id": "g1", "colour": "green", "rows": rows}, "cards": []}
        self.conn.execute("INSERT INTO overview_layout VALUES (1, ?)", (json.dumps(layout),))
        self.fact(self.ago(4), "resting_hr", 62)
        self.fact(self.ago(1), "resting_hr", 58)
        self.fact(self.ago(-1), "resting_hr", 55)
        self.load("load_effort", 3, 0)
        self.load("load_effort", 0, None)
        self.fact(self.ago(400), "sleep_asleep", 8)
        self.load("readiness", -1, 80)

        self.assertEqual(
            self.get()["plate"]["data"]["today"],
            [
                {"name": "resting_hr", "value": "58 x", "local_date": self.ago(1)},
                {"name": "load_effort", "value": "0", "local_date": self.ago(3)},
                {"name": "sleep_asleep", "value": "8 x", "local_date": self.ago(400)},
                {"name": "readiness", "value": "No data"},
            ],
        )

    def test_a_goal_with_no_forecast_and_no_plan_items_still_shows_its_days(self):
        # GIVEN a goal with no forecast, no plan items and no data today
        self.conn.execute("INSERT INTO goals VALUES ('g1', 'hyrox', '2027-04-11', '{}')")
        layout = {"plate": {"goal_id": "g1", "colour": "green", "rows": ["readiness"]}, "cards": []}
        self.conn.execute("INSERT INTO overview_layout VALUES (1, ?)", (json.dumps(layout),))
        # WHEN the overview is requested
        data = self.get()["plate"]["data"]
        # THEN there is no forecast and no week, the days remain and the row says No data
        self.assertIsNone(data["forecast"])
        self.assertEqual((data["week"], data["weeks"], data["days_to_go"]), (None, None, 138))
        self.assertEqual(data["today"], [{"name": "readiness", "value": "No data"}])

    def test_a_planned_run_matched_to_a_workout_is_one_tile_counted_once(self):
        # GIVEN a planned 10 km run on Wednesday matched to a 10.4 km workout
        self.workout("w1", "2026-11-25", "run", "Morning run", 55, km=10.4)
        self.plan("p1", "2026-11-25", "run", "Easy run", 10, matched="w1")
        # WHEN the overview is requested
        week = self.week()
        # THEN Wednesday has one done tile of 10.4 km
        wednesday = week["days"][2]
        self.assertEqual(wednesday["date"], "2026-11-25")
        self.assertEqual(
            [
                (s["name"], s["amount"], s["unit"], s["state"], s["minutes"])
                for s in wednesday["sessions"]
            ],
            [("Easy run", 10.4, "km", "done", 55)],
        )
        # AND the run total is 10.4 done of 10 planned
        self.assertEqual(
            week["totals"], [{"sport": "run", "unit": "km", "done": 10.4, "planned": 10}]
        )

    def test_a_planned_lift_lists_its_exercises_in_order(self):
        # GIVEN tomorrow's lift: a warm-up and 2 squat sets with a drop set, then one timed plank
        self.plan("p1", "2026-11-25", "strength", "Lower body", 0)
        sets = [("warmup", "Squat", 10, 20, None), ("set", "Squat", 6, 60, None)]
        sets += [("set", "Squat", 6, 60, None), ("dropset", "Squat", 8, 40, None)]
        sets += [("set", "Plank", None, None, 60)]
        self.conn.executemany(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, label, reps, weight_kg,"
            " duration_s) VALUES ('p1', ?, ?, ?, ?, ?, ?)",
            [(seq, *planned) for seq, planned in enumerate(sets, start=1)],
        )
        # WHEN the overview is requested
        session = self.week()["days"][2]["sessions"][0]

        # THEN every set keeps its type, and the warm-up is out of the set count and the volume
        def entry(kind, reps, kg, minutes=None):
            numbers = {"reps": reps, "weight_kg": kg, "minutes": minutes, "km": None, "rpe": None}
            return {"kind": kind, **numbers}

        squats = [entry("warmup", 10, 20), *[entry("normal", 6, 60)] * 2, entry("dropset", 8, 40)]
        plank = [entry("normal", None, None, 1)]
        self.assertEqual(
            session["exercises"],
            [
                {"name": "Squat", "sets": 3, "volume_kg": 1040, "entries": squats},
                {"name": "Plank", "sets": 1, "volume_kg": 0, "entries": plank},
            ],
        )
        self.assertEqual((session["amount"], session["unit"]), (4, "sets"))
        # AND a timed set is not the length of the session
        self.assertIsNone(session["minutes"])

    def test_a_warm_up_in_a_run_stays_a_step(self):
        # GIVEN a run planned for tomorrow with a labelled warm-up
        self.plan("p1", "2026-11-25", "run", "Tempo", 5)
        self.conn.execute(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, label, duration_s)"
            " VALUES ('p1', 1, 'warmup', 'Warm up', 600)"
        )
        # WHEN the overview is requested
        session = self.week()["days"][2]["sessions"][0]
        # THEN it is one of the run's parts and no exercise
        self.assertEqual([part["kind"] for part in session["parts"]], ["run", "warmup"])
        self.assertIsNone(session["exercises"])

    def test_a_long_history_of_lifts_still_shows_this_weeks_exercises(self):
        # GIVEN an old lift with more sets than one read returns, and tomorrow's lift
        self.plan("p0", "2026-10-01", "strength", "Old lift", 0)
        self.conn.executemany(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, label, reps)"
            " VALUES ('p0', ?, 'set', 'Row', 5)",
            [(seq,) for seq in range(1, 602)],
        )
        self.plan("p1", "2026-11-25", "strength", "Lower body", 0)
        self.conn.execute(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, label, reps)"
            " VALUES ('p1', 1, 'set', 'Squat', 6)"
        )
        # WHEN the overview is requested
        session = self.week()["days"][2]["sessions"][0]
        # THEN tomorrow's lift still lists its exercise
        self.assertEqual([e["name"] for e in session["exercises"]], ["Squat"])

    def test_a_planned_run_is_missed_12_hours_after_its_day_while_the_source_is_fresh(self):
        # GIVEN runs planned yesterday, today and tomorrow with no workouts, and Hevy in contact
        for key, day in (("p1", "2026-11-23"), ("p2", "2026-11-24"), ("p3", "2026-11-25")):
            self.plan(key, day, "run", "Easy run", 8)
        self.conn.execute(
            "INSERT INTO sources (connector, last_contact_at) VALUES ('hevy', '2026-11-24T08:00:00Z')"
        )

        def states() -> list[str]:
            return [s["state"] for day in self.week()["days"] for s in day["sessions"]]

        # WHEN the overview is requested at 11:59, the minute before the grace period ends
        self.time = time(11, 59)
        # THEN yesterday's run is not known yet, and today's and tomorrow's are planned
        self.assertEqual(states(), ["unknown", "planned", "planned"])
        # WHEN it is requested at 12:00
        self.time = time(12)
        week = self.week()
        # THEN only yesterday's run is missed, and it still counts as planned
        self.assertEqual(
            [s["state"] for day in week["days"] for s in day["sessions"]],
            ["missed", "planned", "planned"],
        )
        self.assertEqual(week["totals"], [{"sport": "run", "unit": "km", "done": 0, "planned": 24}])
        self.assertEqual(week["planned_sessions"], 3)
        # WHEN a workout with no sport family arrived yesterday
        self.workout("w1", "2026-11-23", None, "Workout", 30)
        # THEN yesterday's run is not known to be missed
        self.assertEqual(states()[0], "unknown")
        # WHEN that workout is deleted and Hevy is past its 168 hours without contact
        self.conn.execute("UPDATE source_records SET deleted_at = '2026-11-24T08:00:00Z'")
        self.conn.execute("UPDATE sources SET last_contact_at = '2026-11-16T11:59:00Z'")
        # THEN yesterday's run is still not known, and never reads planned
        self.assertEqual(states()[0], "unknown")

    def test_a_strength_workout_counts_its_sets(self):
        # GIVEN a strength workout of 18 working sets and a warmup on Thursday
        self.workout("w1", "2026-11-26", "strength", "Push day", 60, sets=18)
        self.conn.execute(
            "INSERT INTO session_parts (record_id, seq, part_kind, extras_json)"
            """ VALUES ('w1', 18, 'set', '{"set_type": "warmup"}')"""
        )
        # WHEN the overview is requested
        week = self.week()
        # THEN Thursday shows 18 sets and the other days are empty
        session = week["days"][3]["sessions"][0]
        self.assertEqual((session["amount"], session["unit"]), (18, "sets"))
        self.assertEqual([len(day["sessions"]) for day in week["days"]], [0, 0, 0, 1, 0, 0, 0])

    def test_a_run_with_no_plan_item_is_its_own_done_tile_and_other_weeks_stay_out(self):
        # GIVEN a 12 km run on Tuesday with no plan item, and a run from last week
        self.workout("w1", "2026-11-24", "run", "Long run", 70, km=12)
        self.workout("w2", "2026-11-22", "run", "Last week", 30, km=5)
        # WHEN the overview is requested
        week = self.week()
        # THEN Tuesday has a done 12 km tile and the totals hold only that run
        self.assertEqual(week["days"][1]["sessions"][0]["state"], "done")
        self.assertEqual(week["totals"], [{"sport": "run", "unit": "km", "done": 12, "planned": 0}])
        self.assertEqual(week["planned_sessions"], 0)
        self.assertFalse(week["next_week"])

    def test_a_planned_session_lists_its_parts_in_order_with_the_coachs_reason(self):
        # GIVEN an interval run whose second part has a name and a target heart rate
        self.plan("p1", "2026-11-25", "run", "Intervals", 2)
        self.conn.execute(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, label, duration_s,"
            " distance_m, avg_hr) VALUES ('p1', 1, 'interval', '1 km fast', 270, 1000, 165)"
        )
        # AND a lift with one named set
        self.plan("p2", "2026-11-26", "strength", "Upper body", 0)
        self.conn.execute("DELETE FROM session_parts WHERE plan_item_id = 'p2'")
        self.conn.execute(
            "INSERT INTO session_parts (plan_item_id, seq, part_kind, label, reps)"
            " VALUES ('p2', 1, 'set', 'Bench press', 6)"
        )
        # WHEN the overview is requested
        days = self.week()["days"]
        # THEN the run has both parts in order, with only the values the plan holds
        run = days[2]["sessions"][0]
        self.assertEqual(
            run["parts"],
            [
                {"kind": "run", "km": 2},
                {"kind": "interval", "label": "1 km fast", "km": 1, "minutes": 4.5, "avg_hr": 165},
            ],
        )
        self.assertEqual(run["why"], "w")
        # AND a named set is an exercise, never a part
        lift = days[3]["sessions"][0]
        self.assertIsNone(lift["parts"])
        self.assertEqual([e["name"] for e in lift["exercises"]], ["Bench press"])

    def test_a_done_session_carries_the_id_of_its_workout(self):
        # GIVEN a planned run matched to a workout, and a run with no plan item
        self.workout("w1", "2026-11-23", "run", "Morning run", 50, km=8)
        self.plan("p1", "2026-11-23", "run", "Easy run", 8, matched="w1")
        self.workout("w2", "2026-11-24", "run", "Extra run", 20, km=3)
        # AND a run marked done by hand, and one still planned
        self.plan("p2", "2026-11-25", "run", "Tempo run", 7)
        self.conn.execute("UPDATE plan_items SET status = 'done' WHERE id = 'p2'")
        self.plan("p3", "2026-11-28", "run", "Long run", 14)
        # WHEN the overview is requested
        sessions = [s for day in self.week()["days"] for s in day["sessions"]]
        # THEN only sessions with a workout carry its id
        self.assertEqual([s.get("workout") for s in sessions], ["w1", "w2", None, None])
        # AND the one marked by hand keeps what was planned
        self.assertEqual(sessions[2]["parts"], [{"kind": "run", "km": 7}])

    def test_an_empty_week_carries_the_next_message_for_the_coach(self):
        # GIVEN no goal and no plan
        # THEN the message asks for a goal first
        self.assertEqual(self.week()["plan_message"], FIRST_MESSAGE)
        # WHEN a goal is saved
        self.conn.execute("INSERT INTO goals VALUES ('g1', 'race', '2027-04-11', '{}')")
        # THEN it asks for a plan
        self.assertEqual(self.week()["plan_message"], PLAN_MESSAGE)
        # WHEN a plan is saved with nothing this week
        self.plan("p1", "2026-11-10", "run", "Easy run", 8)
        # THEN it asks for this week
        self.assertEqual(self.week()["plan_message"], WEEK_MESSAGE)
        # WHEN this week holds only a rest day
        self.plan("p2", "2026-11-25", "rest", "Rest", 0)
        # THEN the week is planned
        self.assertNotIn("plan_message", self.week())

    def test_a_rest_day_counts_as_nothing_and_a_session_that_day_replaces_it(self):
        # GIVEN yesterday's run done, then rest today and tomorrow
        self.workout("w1", "2026-11-23", "run", "Morning run", 50, km=8)
        self.plan("p1", "2026-11-23", "run", "Easy run", 8, matched="w1")
        self.plan("r1", "2026-11-24", "rest", "Rest", 0)
        self.plan("r2", "2026-11-25", "rest", "Rest", 0)
        # AND a swim done today
        self.workout("w2", "2026-11-24", "swim", "Swim", 30, km=1)
        # WHEN the overview is requested
        week = self.week()
        # THEN tomorrow is rest, and today shows the swim instead
        self.assertEqual([d["date"] for d in week["days"] if d["rest"]], ["2026-11-25"])
        self.assertEqual([s["state"] for s in week["days"][1]["sessions"]], ["done"])
        # AND rest is no planned session, so the week is done
        self.assertEqual(week["planned_sessions"], 1)
        self.assertTrue(week["week_done"])
        self.assertEqual([total["sport"] for total in week["totals"]], ["run", "swim"])

    def test_the_week_shows_next_week_once_this_week_has_no_sessions_left(self):
        # GIVEN Monday's run done, nothing else planned this week, and a run next Wednesday
        self.workout("w1", "2026-11-23", "run", "Morning run", 50, km=8)
        self.plan("p1", "2026-11-23", "run", "Easy run", 8, matched="w1")
        self.plan("p2", "2026-12-02", "run", "Tempo run", 7)
        # WHEN the overview is requested on Tuesday
        week = self.week()
        # THEN it shows next week, Monday 30 November to Sunday, with the planned run, and this week is done
        self.assertTrue(week["next_week"])
        self.assertTrue(week["week_done"])
        self.assertEqual(week["days"][0]["date"], "2026-11-30")
        self.assertEqual([s["name"] for s in week["days"][2]["sessions"]], ["Tempo run"])
        # WHEN a run is planned this Saturday
        self.plan("p3", "2026-11-28", "run", "Long run", 14)
        week = self.week()
        # THEN this week shows again, not done yet
        self.assertFalse(week["next_week"])
        self.assertFalse(week["week_done"])
        self.assertEqual(week["days"][0]["date"], "2026-11-23")

    def test_the_arrows_reach_every_week_from_the_first_session_to_the_last_plan(self):
        # GIVEN a run three weeks ago, Monday's run done, and runs next week and the week after
        self.workout("w0", "2026-11-04", "run", "First run", 30, km=5)
        self.workout("w1", "2026-11-23", "run", "Morning run", 50, km=8)
        self.plan("p1", "2026-11-23", "run", "Easy run", 8, matched="w1")
        self.plan("p2", "2026-12-02", "run", "Tempo run", 7)
        self.plan("p3", "2026-12-09", "run", "Long run", 14)
        # WHEN the card opens on next week and the arrows ask for others by any day in them
        opened = self.week()
        this, past, empty = (
            self.get(f"/api/training/week?day=2026-11-{day}") for day in ("24", "08", "11")
        )
        # THEN each is the week that holds the day, and the ends are the same in all of them
        for week, monday in (
            (opened, "2026-11-30"),
            (this, "2026-11-23"),
            (past, "2026-11-02"),
            (empty, "2026-11-09"),
        ):
            self.assertEqual(week["days"][0]["date"], monday)
            self.assertEqual((week["first"], week["last"]), ("2026-11-02", "2026-12-07"))
        self.assertEqual([s["name"] for s in past["days"][2]["sessions"]], ["First run"])
        self.assertFalse(any(day["sessions"] for day in empty["days"]))
        self.assertNotIn("plan_message", empty)

    def test_with_no_history_and_no_plan_the_arrows_stay_on_this_week(self):
        week = self.get("/api/training/week?day=2026-11-24")
        self.assertEqual((week["first"], week["last"]), ("2026-11-23", "2026-11-23"))
        self.assertEqual(week["plan_message"], FIRST_MESSAGE)

    def test_the_sleep_card_holds_seven_nights_with_a_gap_and_the_saved_target(self):
        # GIVEN six nights averaging 7 h 35 min, a gap on the 21st, and older sleep outside the week
        nights = (("11-18", 7), ("11-19", 8), ("11-20", 7.5), ("11-22", 7.75), ("11-23", 7))
        for day, hours in (*nights, ("11-24", 8.25), ("11-17", 3)):
            self.conn.execute(
                "INSERT INTO day_facts VALUES (?, 'sleep_asleep', ?, 'h', 'app', 'full', 'f1')",
                (f"2026-{day}", hours),
            )
        layout = {
            "plate": {"goal_id": "g1", "colour": "blue", "rows": []},
            "cards": [{"type": "sleep", "target_h": 8}, {"type": "sleep"}],
        }
        self.conn.execute("INSERT INTO overview_layout VALUES (1, ?)", (json.dumps(layout),))
        # WHEN the overview is requested
        with_target, without = (card["data"] for card in self.get()["cards"])
        # THEN the nights run from the 18th to today, the 21st is null and the target passes through
        hours = [night["hours"] for night in with_target["nights"]]
        self.assertEqual(hours, [7, 8, 7.5, None, 7.75, 7, 8.25])
        self.assertEqual(with_target["nights"][0]["date"], "2026-11-18")
        self.assertEqual(with_target["target_h"], 8)
        self.assertIsNone(without["target_h"])

    def test_each_night_carries_its_own_stages(self):
        # GIVEN yesterday has stages and today has only a total
        for name, hours in (("awake", 0.5), ("rem", 2), ("core", 4), ("deep", 1)):
            self.fact(self.ago(1), "sleep_" + name, hours)
        self.fact(self.ago(0), "sleep_asleep", 7)
        # WHEN the card opens
        (card,) = self.trend_cards({"type": "sleep"})
        # THEN yesterday keeps its four stages and today has none
        *_, yesterday, today = card["data"]["nights"]
        self.assertEqual(yesterday["stages"], {"awake": 0.5, "rem": 2, "core": 4, "deep": 1})
        self.assertEqual(today["stages"], {})

    def test_a_trend_reaches_today_after_years_of_readings(self):
        # GIVEN more days of resting heart rate than one capped read returns
        self.conn.execute("BEGIN")
        for days_ago in reversed(range(600)):
            self.fact(self.ago(days_ago), "resting_hr", 50 + days_ago % 3)
        self.conn.execute("COMMIT")

        # WHEN the trend card is read
        [card] = self.trend_cards({"type": "trend", "metric": "resting_hr"})

        # THEN it ends today, with a normal band on its first day too
        points = card["data"]["parts"][0]["points"]
        self.assertEqual(points[-1]["date"], self.ago(0))
        self.assertEqual(points[-1]["value"], 50)
        self.assertIsNotNone(points[0]["low"])

    def test_a_light_week_keeps_its_sets_after_years_of_lifting(self):
        # GIVEN more past weeks than one capped read returns, each with more sets than this week
        self.conn.execute("BEGIN")
        for week in range(1, 502):
            self.workout(f"w{week}", self.ago(7 * week), "strength", "Lift", 30, sets=2)
        self.conn.execute("COMMIT")
        self.workout("now", self.ago(0), "strength", "Lift", 30, sets=1)

        # WHEN the card is read
        [card] = self.trend_cards({"type": "sets_by_muscle"})

        # THEN this week's sets are still there
        self.assertEqual(card["data"]["muscles"], [{"name": "other", "sets": 1}])

    def test_the_sets_by_muscle_card_is_empty_in_a_week_with_no_hevy_sets(self):
        # GIVEN a saved layout with the card and no Hevy workouts
        layout = {
            "plate": {"goal_id": "g1", "colour": "blue", "rows": []},
            "cards": [{"type": "sets_by_muscle"}],
        }
        self.conn.execute("INSERT INTO overview_layout VALUES (1, ?)", (json.dumps(layout),))
        # WHEN the overview is requested
        card = self.get()["cards"][0]
        # THEN the card holds no muscles, not a zero for each
        self.assertEqual(card["data"], {"muscles": []})

    def test_resting_heart_rate_shows_today_against_the_median_and_spread_of_the_42_days_before(
        self,
    ):
        # GIVEN 42 earlier days of 47, 49 and 51 (median 49, spread 3) and 49 today
        for back in range(1, 43):
            self.fact(self.ago(back), "resting_hr", (47, 49, 51)[back % 3])
        self.fact(self.ago(0), "resting_hr", 49)
        # WHEN the overview is requested
        data = self.trend_cards({"type": "trend", "metric": "resting_hr"})[0]["data"]
        # THEN 30 days end today at 49 with band edges 46 and 52
        points = data["parts"][0]["points"]
        self.assertEqual(len(points), 30)
        self.assertEqual(points[-1], {"date": self.ago(0), "value": 49, "low": 46, "high": 52})

    def test_a_day_with_no_reading_is_null(self):
        # GIVEN readings today and the day before yesterday
        self.fact(self.ago(0), "resting_hr")
        self.fact(self.ago(2), "resting_hr")
        # WHEN the overview is requested
        data = self.trend_cards({"type": "trend", "metric": "resting_hr"})[0]["data"]
        # THEN yesterday is null between two readings
        self.assertEqual([p["value"] for p in data["parts"][0]["points"][-3:]], [50, None, 50])

    def test_cardio_load_of_679_against_2340_over_the_previous_28_days_is_above_normal(self):
        # GIVEN 679 of cardio load in the last 7 days, 2340 in the 28 before, first load 30 days ago
        self.load("load_cardio", 30, 2340)
        self.load("load_cardio", 0, 679)
        # WHEN the overview is requested
        data = self.trend_cards({"type": "trend", "metric": "training_load"})[0]["data"]
        # THEN it is Above normal at +16% and carries no load value
        part = data["parts"][0]
        self.assertEqual(
            (part["state"], part["percent"], part["value"]), ("Above normal", 16, None)
        )

    def test_strength_data_only_has_one_part_and_no_chips(self):
        # GIVEN strength load with its first day 30 days ago
        self.load("load_strength", 30, 400)
        self.load("load_strength", 0, 100)
        # WHEN the overview is requested
        data = self.trend_cards({"type": "trend", "metric": "training_load", "first": "effort"})[0][
            "data"
        ]
        # THEN only strength shows, selected although effort was asked for
        self.assertEqual(
            ([part["key"] for part in data["parts"]], data["selected"]), (["strength"], "strength")
        )

    def test_a_first_workout_10_days_ago_drops_training_load_out(self):
        # GIVEN cardio load that started 10 days ago
        self.load("load_cardio", 10, 300)
        self.load("load_cardio", 0, 300)
        # WHEN the overview is requested
        # THEN there is no card
        self.assertEqual(self.trend_cards({"type": "trend", "metric": "training_load"}), [])

    def test_all_three_parts_show_in_order_and_the_layout_picks_the_first(self):
        # GIVEN cardio, strength and effort load that started 30 days ago
        for score in ("load_effort", "load_strength", "load_cardio"):
            self.load(score, 30, 400)
            self.load(score, 0, 100)
        # WHEN the overview is requested with and without a first part
        plain, picked = (
            card["data"]
            for card in self.trend_cards(
                {"type": "trend", "metric": "training_load"},
                {"type": "trend", "metric": "training_load", "first": "strength"},
            )
        )
        # THEN the chips run Cardio, Strength, Effort and the card opens on the one asked for
        self.assertEqual(
            [part["name"] for part in plain["parts"]], ["Cardio", "Strength", "Effort"]
        )
        self.assertEqual((plain["selected"], picked["selected"]), ("cardio", "strength"))

    def test_cardio_needs_heart_rate_on_three_in_four_workouts(self):
        # GIVEN cardio load with one workout with heart rate and one without
        self.load("load_cardio", 30, 400)
        self.load("load_cardio", 0, 100)
        self.workout("w1", self.ago(3), "run", "Run", 30, avg_hr=140)
        self.workout("w2", self.ago(2), "run", "Run", 30)
        # WHEN the overview is requested
        # THEN cardio does not show
        self.assertEqual(self.trend_cards({"type": "trend", "metric": "training_load"}), [])
