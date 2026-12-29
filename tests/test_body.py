import http.client
import json
import unittest
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from tests.helpers import insert_file, insert_measurement, insert_workout, open_database
from tfs import config
from tfs.web.body import (
    body_router,
    read_app_data,
    read_body,
    read_chart,
    read_heart_day,
    read_night,
    read_nights,
)
from tfs.web.server import make_server

TODAY = date(2026, 11, 24)


class BodyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = open_database(self)
        self.path = Path(self.conn.execute("PRAGMA database_list").fetchone()[2])
        insert_file(self.conn, 1, "2026-10-01T00:00:00Z")

    def fact(self, days_ago: int, metric: str, value: float) -> None:
        self.conn.execute(
            "INSERT INTO day_facts VALUES (?, ?, ?, 'x', 'app', 'full', 'f1')",
            ((TODAY - timedelta(days=days_ago)).isoformat(), metric, value),
        )

    def beat(self, key: str, days_ago: int, hour: int, bpm: float, **columns) -> None:
        day = (TODAY - timedelta(days=days_ago)).isoformat()
        insert_measurement(
            self.conn,
            key,
            "watch",
            "heart_rate",
            f"{day}T{hour:02d}:00:00Z",
            {"value": bpm},
            **columns,
        )

    def night(self, day: str, stretches: list[tuple[str, str, str]]) -> None:
        """A night sent stretch by stretch: (stage, start, end) in UTC, staged stretches also asleep."""
        self.conn.execute(
            "INSERT INTO day_facts VALUES (?, 'sleep_asleep', 7, 'h', 'watch/sleep/-/-', 'full', 'f1')",
            (day,),
        )
        for stage, start, end in stretches:
            metrics = ["sleep_awake"] if stage == "awake" else ["sleep_asleep", f"sleep_{stage}"]
            for metric in metrics:
                insert_measurement(
                    self.conn,
                    f"{metric}|{start}",
                    "watch",
                    metric,
                    start,
                    {"value": 1, "sleep_stage": True},
                    stream="sleep",
                    end_utc=end,
                    local_date=day,
                )

    def test_tiles_show_only_metrics_with_data_and_one_hrv(self) -> None:
        self.fact(0, "hrv_sdnn", 60)
        self.fact(0, "hrv_rmssd", 40)
        self.fact(200, "height", 178)
        self.fact(2, "steps", 8000)
        self.fact(0, "protein", 120)
        self.fact(1, "sleep_asleep", 6.5)
        self.fact(1, "sleep_deep", 1.0)
        self.fact(1, "sleep_rem", 1.5)

        body = read_body(self.path, TODAY)

        metrics = {metric.key: metric for metric in body.metrics}
        self.assertEqual(list(metrics), ["steps", "sleep_asleep", "height", "hrv_sdnn"])
        self.assertEqual(metrics["height"].latest.value, 178)
        self.assertEqual(
            [p.value for p in metrics["steps"].points], [None] * 4 + [8000, None, None]
        )
        self.assertEqual(metrics["sleep_asleep"].latest.stages, {"deep": 1.0, "rem": 1.5})

    def test_distance_time_and_speed_show_in_the_units_people_read(self) -> None:
        self.fact(0, "walking_running_distance", 5200)
        self.fact(0, "exercise_time", 1800)
        self.fact(0, "walking_speed", 1.5)

        metrics = {m.key: m for m in read_body(self.path, TODAY).metrics}
        chart = read_chart(self.path, "walking_running_distance", "W", TODAY)

        self.assertEqual(
            [(m.unit, m.latest.value) for m in metrics.values()],
            [("km", 5.2), ("min", 30), ("km/h", 5.4)],
        )
        self.assertEqual(chart.weekdays[TODAY.weekday()], 5.2)

    def test_a_period_gives_tiles_its_days_and_their_average(self) -> None:
        self.fact(0, "steps", 9000)
        self.fact(10, "steps", 7000)
        self.fact(40, "steps", 1000)

        week = read_body(self.path, TODAY).metrics[0]
        month = read_body(self.path, TODAY, TODAY - timedelta(days=29)).metrics[0]

        self.assertEqual((len(week.points), week.average), (7, None))
        self.assertEqual(
            (len(month.points), month.average.value, month.latest.value), (30, 8000, 9000)
        )

    def test_a_period_hides_metrics_without_days_in_it(self) -> None:
        self.fact(10, "weight", 80)
        self.fact(0, "steps", 9000)

        tiles = read_body(self.path, TODAY, TODAY - timedelta(days=6)).metrics

        self.assertEqual([metric.key for metric in tiles], ["steps"])

    def test_long_ranges_end_on_a_full_week(self) -> None:
        self.fact(0, "steps", 9000)

        tiles = read_body(self.path, TODAY, TODAY - timedelta(days=99)).metrics

        self.assertEqual((len(tiles[0].points), tiles[0].points[-1].date), (15, "2026-11-18"))

    def test_heart_rate_comes_from_readings(self) -> None:
        self.beat("a", 1, 6, 48)
        self.beat("b", 1, 12, 150)
        self.beat("c", 0, 6, 0)
        self.beat("d", 0, 7, 200, deleted_at="2026-11-24T08:00:00Z")
        self.beat("e", 0, 9, 72)
        self.beat("f", 0, 8, 90)

        heart = read_body(self.path, TODAY).metrics[0]

        self.assertEqual(heart.key, "heart_rate")
        self.assertEqual((heart.latest.value, heart.latest.low, heart.latest.high), (72, 72, 90))
        self.assertEqual((heart.points[-2].low, heart.points[-2].high), (48, 150))

    def test_an_app_lists_only_what_it_sent_with_the_last_day(self) -> None:
        for day, connector in (("20", "watch"), ("23", "watch"), ("24", "watch"), ("22", "phone")):
            start = f"2026-11-{day}T06:00:00Z"
            insert_measurement(self.conn, day, connector, "steps", start, {"value": 60})
        self.conn.execute("UPDATE source_records SET deleted_at = start_utc WHERE id = '24'")
        start = "2026-11-20T07:00:00Z"
        insert_workout(self.conn, "run", "watch", start=start, end="2026-11-20T07:30:00Z")
        self.assertEqual(
            read_app_data(self.path, "watch", TODAY),
            {"steps": "2026-11-23", "workouts": "2026-11-20"},
        )

    def test_heart_rate_tracks_corrections_and_removed_readings(self) -> None:
        self.beat("morning", 0, 7, 65)
        self.beat("later", 0, 8, 95)
        self.conn.execute(
            "UPDATE source_records SET values_json = ? WHERE id = 'morning'",
            (json.dumps({"value": 70}),),
        )
        self.conn.execute(
            "UPDATE source_records SET deleted_at = '2026-11-24T09:00:00Z' WHERE id = 'later'"
        )
        self.conn.commit()

        heart = read_chart(self.path, "heart_rate", "Y", TODAY)

        self.assertEqual((heart.latest.value, heart.latest.low, heart.latest.high), (70, 70, 70))

    def test_heart_rate_reaches_back_to_its_oldest_reading(self) -> None:
        # GIVEN heart rate 60 days ago and today, with nothing between
        self.beat("old", 60, 6, 55)
        self.beat("new", 0, 6, 60)
        # WHEN the week before the gap is read
        chart = read_chart(self.path, "heart_rate", "W", TODAY, end=TODAY - timedelta(days=30))
        # THEN the first day is the oldest reading, so Earlier and the calendar reach it
        self.assertEqual(chart.first, (TODAY - timedelta(days=60)).isoformat())

    def test_chart_band_and_weekly_points(self) -> None:
        for days_ago in range(1, 43):
            self.fact(days_ago, "resting_hr", 50 + days_ago % 3)
        self.fact(0, "resting_hr", 60)

        week = read_chart(self.path, "resting_hr", "W", TODAY)
        half_year = read_chart(self.path, "resting_hr", "6M", TODAY)

        self.assertEqual(week.normal.state, "Above normal")
        self.assertLess(week.normal.low, 51)
        self.assertEqual(len(week.points), 7)
        self.assertEqual(len(half_year.points), 26)
        self.assertEqual(
            half_year.points[-1].value, round((60 + 52 + 51 + 50 + 52 + 51 + 50) / 7, 2)
        )

    def test_chart_steps_back_and_compares_with_the_range_before(self) -> None:
        for days_ago in range(21):
            self.fact(days_ago, "steps", 1000 * (days_ago // 7 + 1))

        week = read_chart(self.path, "steps", "W", TODAY, end=TODAY - timedelta(days=7))
        custom = read_chart(self.path, "steps", "W", TODAY, TODAY, start=TODAY - timedelta(days=13))

        self.assertEqual(
            (week.start, week.end, week.first), ("2026-11-11", "2026-11-17", "2026-11-04")
        )
        self.assertEqual(
            (week.latest.date, week.average.value, week.previous.value), ("2026-11-17", 2000, 3000)
        )
        self.assertEqual(
            (len(custom.points), custom.average.value, custom.previous.value), (14, 1500, 3000)
        )

    def test_night_dots_keep_the_recorded_dates_across_gaps(self) -> None:
        self.fact(0, "sleep_asleep", 7)
        for ago in (0, 2, 6, 8):
            self.fact(ago, "resting_hr", 50 + ago)

        vital = read_chart(self.path, "sleep_asleep", "M", TODAY).night["resting_hr"]

        self.assertEqual(vital.past, [56, 52])
        self.assertEqual(vital.past_dates, ["2026-11-18", "2026-11-22"])

    def test_a_picked_range_gives_one_dot_per_night_and_their_mean(self) -> None:
        self.fact(0, "sleep_asleep", 7)
        for ago, value in ((0, 50), (1, 52), (2, 54), (9, 70)):
            self.fact(ago, "resting_hr", value)

        start = date.fromisoformat(TODAY.isoformat()) - timedelta(days=3)
        vital = read_chart(self.path, "sleep_asleep", "M", TODAY, start=start).night["resting_hr"]

        self.assertEqual((vital.value, vital.past), (52, [54, 52, 50]))

    def test_sleep_chart_reads_weekdays_by_evening_and_the_night_vitals(self) -> None:
        # 24 November 2026 is a Tuesday morning, so Monday night.
        for days_ago, hours in ((0, 7.0), (1, 6.0), (7, 8.0)):
            self.fact(days_ago, "sleep_asleep", hours)
        for days_ago in range(1, 6):
            self.fact(days_ago, "wrist_temperature", 35.0)
        for days_ago in range(1, 31):
            self.fact(days_ago, "resting_hr", 50 if days_ago % 2 else 52)
        for metric, value in (
            ("wrist_temperature", 35.4),
            ("hrv_sdnn", 60),
            ("hrv_rmssd", 40),
            ("resting_hr", 48),
        ):
            self.fact(0, metric, value)

        sleep = read_chart(self.path, "sleep_asleep", "M", TODAY)

        self.assertEqual(sleep.weekdays, [7.5, None, None, None, None, None, 6.0])
        self.assertEqual(
            {key: vital.model_dump() for key, vital in sleep.night.items()},
            {
                "hrv_sdnn": {"value": 60, "normal": None, "past": [], "past_dates": []},
                "resting_hr": {
                    "value": 48,
                    "normal": {"low": 49.5, "high": 52.5, "state": "Below normal"},
                    "past": [50, 52, 50, 52, 50, 52, 50],
                    "past_dates": [f"2026-11-{d}" for d in range(17, 24)],
                },
                "wrist_temperature": {
                    "value": 0.4,
                    "normal": None,
                    "past": [0.0] * 5,
                    "past_dates": [f"2026-11-{d}" for d in range(19, 24)],
                },
            },
        )
        self.assertIsNone(read_chart(self.path, "wrist_temperature", "M", TODAY).weekdays)

    def test_a_night_reads_bedtime_wake_awakenings_and_vitals_while_asleep(self) -> None:
        # GIVEN a night with awake stretches before sleep, inside it and after the final wake
        self.night(
            "2026-11-24",
            [
                ("awake", "2026-11-23T21:50:00Z", "2026-11-23T22:00:00Z"),
                ("core", "2026-11-23T22:00:00Z", "2026-11-23T23:00:00Z"),
                ("awake", "2026-11-23T23:00:00Z", "2026-11-23T23:10:00Z"),
                ("deep", "2026-11-23T23:10:00Z", "2026-11-24T01:00:00Z"),
                ("awake", "2026-11-24T01:00:00Z", "2026-11-24T01:05:00Z"),
                ("rem", "2026-11-24T01:05:00Z", "2026-11-24T06:00:00Z"),
                ("awake", "2026-11-24T06:00:00Z", "2026-11-24T06:20:00Z"),
            ],
        )
        # AND heart rate and breathing readings before, during and after it
        for key, start, values in (
            ("hr-before", "2026-11-23T21:00:00Z", {"value": 40}),
            ("hr-1", "2026-11-23T23:30:00Z", {"value": 60, "min": 48, "max": 70}),
            ("hr-2", "2026-11-24T03:00:00Z", {"value": 50}),
            ("hr-after", "2026-11-24T07:00:00Z", {"value": 30}),
        ):
            insert_measurement(self.conn, key, "watch", "heart_rate", start, values)
        for key, start, value in (("br-1", "02", 14), ("br-2", "04", 16), ("br-after", "08", 30)):
            insert_measurement(
                self.conn,
                key,
                "watch",
                "respiratory_rate",
                f"2026-11-24T{start}:00:00Z",
                {"value": value},
            )

        night = read_night(self.path, TODAY)

        # THEN only the two awake stretches between bedtime and wake count
        self.assertEqual(
            night.model_dump(exclude={"segments"}),
            {
                "date": "2026-11-24",
                "bedtime": "2026-11-23T22:00",
                "wake": "2026-11-24T06:00",
                "awakenings": 2,
                "awake_minutes": 15,
                "heart_rate_average": 55.0,
                "heart_rate_lowest": 48,
                "respiratory_rate_average": 15.0,
            },
        )

    def test_nights_give_the_spread_of_bedtimes_and_wake_times(self) -> None:
        # GIVEN two nights in stretches, a summary night going to bed after midnight with a
        # summarized stage and a reading, and a night with no sleep records
        for day, bed, wake in (
            ("2026-11-21", "2026-11-20T23:00:00Z", "2026-11-21T06:00:00Z"),
            ("2026-11-22", "2026-11-21T23:30:00Z", "2026-11-22T06:00:00Z"),
        ):
            self.night(day, [("core", bed, wake)])
        self.night("2026-11-23", [])
        for metric, values in (
            ("sleep_asleep", {"value": 6.5, "sleep_summary": True}),
            ("sleep_core", {"value": 1, "sleep_summary_key": "summary"}),
        ):
            insert_measurement(
                self.conn,
                f"summary|{metric}",
                "watch",
                metric,
                "2026-11-23T00:30:00Z",
                values,
                stream="sleep",
                end_utc="2026-11-23T07:00:00Z",
            )
        self.beat("hr", 1, 3, 52)
        self.fact(0, "sleep_asleep", 7)

        nights = read_nights(self.path, TODAY, end=TODAY)

        # THEN the summary gives bedtime, wake and vitals but no awakenings, and the spread is the
        # standard deviation in minutes
        self.assertEqual(
            [(n.date, n.bedtime, n.wake, n.awakenings, n.heart_rate_lowest) for n in nights.nights],
            [
                ("2026-11-21", "2026-11-20T23:00", "2026-11-21T06:00", 0, None),
                ("2026-11-22", "2026-11-21T23:30", "2026-11-22T06:00", 0, None),
                ("2026-11-23", "2026-11-23T00:30", "2026-11-23T07:00", None, 52),
                ("2026-11-24", None, None, None, None),
            ],
        )
        self.assertEqual(
            (nights.start, nights.bedtime_spread, nights.wake_spread), ("2026-11-18", 37, 28)
        )
        self.assertIsNone(read_nights(self.path, TODAY, start=TODAY).bedtime_spread)

    def test_a_heart_rate_day_buckets_local_time_from_one_app_and_shades_workouts(self) -> None:
        # GIVEN a day 13 hours ahead of UTC: readings at 06:01 and 06:08 local, one at 23:55 local,
        # a zero and a removed reading, a second app with fewer readings, a workout sent without
        # its offset and resting HR
        local = {"local_date": "2026-11-23"}
        reading = {"value": 60, "min": 55, "max": 66}
        insert_measurement(
            self.conn, "a", "watch", "heart_rate", "2026-11-22T17:01:00Z", reading, **local
        )
        insert_measurement(
            self.conn, "b", "watch", "heart_rate", "2026-11-22T17:08:00Z", {"value": 70}, **local
        )
        insert_measurement(
            self.conn, "c", "watch", "heart_rate", "2026-11-23T10:55:00Z", {"value": 90}, **local
        )
        insert_measurement(
            self.conn, "zero", "watch", "heart_rate", "2026-11-22T18:00:00Z", {"value": 0}, **local
        )
        insert_measurement(
            self.conn,
            "gone",
            "watch",
            "heart_rate",
            "2026-11-22T19:00:00Z",
            {"value": 190},
            deleted_at="2026-11-23T00:00:00Z",
            **local,
        )
        insert_measurement(
            self.conn, "copy", "phone", "heart_rate", "2026-11-22T17:02:00Z", {"value": 40}, **local
        )
        insert_workout(
            self.conn,
            "run",
            "watch",
            start="2026-11-22T18:00:00Z",
            local_date="2026-11-23",
        )
        chosen = {
            "label": {"value": "Run", "record_id": "run"},
            "duration_s": {"value": 1800, "record_id": "run"},
        }
        self.conn.execute(
            "INSERT INTO session_groups VALUES ('run', '2026-11-23', 'run', '2026-11-22T18:00:00Z', ?)",
            (json.dumps(chosen),),
        )
        self.conn.execute("INSERT INTO session_group_members VALUES ('run', 'run')")
        self.conn.execute(
            "UPDATE source_records SET utc_offset_min = 780 WHERE kind = 'measurement'"
        )
        self.fact(1, "resting_hr", 52)
        self.conn.commit()

        # WHEN the latest day is read
        heart = read_heart_day(self.path, TODAY, None)

        # THEN the readings fall in 10 minute buckets of local time, from the app with the most
        self.assertEqual(
            [bucket.model_dump() for bucket in heart.buckets],
            [
                {"minute": 360, "average": 65, "low": 55, "high": 70},
                {"minute": 1430, "average": 90, "low": 90, "high": 90},
            ],
        )
        self.assertEqual(
            (heart.date, heart.low, heart.high, heart.resting), ("2026-11-23", 55, 90, 52)
        )
        self.assertEqual(
            [w.model_dump() for w in heart.workouts],
            [{"label": "Run", "start": "2026-11-23T07:00", "end": "2026-11-23T07:30"}],
        )

    def test_route_reads_the_range_and_refuses_food(self) -> None:
        self.fact(0, "steps", 9000)
        self.fact(0, "protein", 120)
        server = make_server(
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            routers=[
                body_router(self.path, lambda: datetime.combine(TODAY, datetime.min.time(), UTC))
            ],
        )
        server.start()
        self.addCleanup(server.stop)

        def get(route: str) -> tuple[int, dict]:
            port = server.sock.getsockname()[1]
            with closing(http.client.HTTPConnection(config.SCREEN_HOST, port, timeout=5)) as client:
                client.request("GET", route)
                response = client.getresponse()
                return response.status, json.loads(response.read())

        status, chart = get("/api/body/steps?range=M")
        self.assertEqual((status, len(chart["points"]), chart["normal"]), (200, 30, None))
        self.assertEqual(get("/api/body/protein")[0], 404)
        self.assertEqual(get("/api/body/steps?range=D")[0], 422)
        self.assertEqual(get("/api/body/steps?start=2026-11-24&end=2026-11-20")[0], 422)
        self.assertEqual(get("/api/body/steps?start=2026-11-20")[1]["start"], "2026-11-20")
        status, nights = get("/api/body/sleep_asleep/nights?start=2026-11-20")
        self.assertEqual((status, nights["start"], nights["nights"]), (200, "2026-11-20", []))
        status, heart = get("/api/body/heart_rate/day?date=2026-11-20")
        self.assertEqual((status, heart["buckets"], heart["low"]), (200, [], None))
        self.assertEqual(get("/api/body/heart_rate/day")[0], 404)


if __name__ == "__main__":
    unittest.main()
