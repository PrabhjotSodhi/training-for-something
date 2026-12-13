import http.client
import json
import unittest
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from tests.helpers import insert_file, insert_measurement, open_database
from tfs import config
from tfs.web.body import body_router, read_body, read_chart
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


if __name__ == "__main__":
    unittest.main()
