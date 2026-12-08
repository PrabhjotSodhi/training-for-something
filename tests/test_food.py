import http.client
import json
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tfs import config
from tfs.mcp.tool_access import open_reader, query
from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.web import uploads
from tfs.web.food import ESTIMATE, food_router
from tfs.web.overview import read_overview
from tfs.web.server import make_server

NZ = timezone(timedelta(hours=13))
NOW = datetime(2026, 12, 5, 12, 30, tzinfo=NZ)
SALMON = {
    "name": "Salmon",
    "portion": "1 fillet",
    "grams": 150,
    "kcal": 300,
    "protein_g": 30.0,
    "carbs_g": 0.0,
    "fat_g": 19.5,
    "confidence": "high",
    "basis": "typical serving",
}
TOAST = {
    "name": "Toast",
    "portion": "1 slice",
    "grams": None,
    "kcal": 80,
    "protein_g": 3.0,
    "carbs_g": 14.0,
    "fat_g": 1.0,
    "confidence": "low",
    "basis": "typical serving",
}


class FoodBase(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "tfs.db"
        self.conn = self.enterContext(closing(connect(self.path)))
        migrate(self.conn)
        server = make_server(
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            routers=[
                food_router(self.path, lambda: NOW),
                uploads.uploads_router(
                    self.path, {"food": ESTIMATE}, lambda job: None, lambda: NOW
                ),
            ],
        )
        server.start()
        self.addCleanup(server.stop)
        self.port = server.sock.getsockname()[1]

    def request(self, method: str, path: str, body: object = None) -> tuple[int, object]:
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            headers = {
                "Origin": f"http://{config.SCREEN_HOST}:{self.port}",
                "X-TFS-Write": "1",
                "Content-Type": "application/json",
            }
            c.request(method, path, None if body is None else json.dumps(body), headers)
            response = c.getresponse()
            return response.status, json.loads(response.read())

    def estimate(self, *items: dict) -> int:
        """An upload whose AI read has finished with these items."""
        upload = uploads.receive(self.path, "food", "application/json", b'{"text": "lunch"}', NOW)
        with self.conn:
            self.conn.execute(
                "UPDATE uploads SET result_json=? WHERE id=?",
                (json.dumps({"title": "Lunch", "items": list(items)}), upload),
            )
            self.conn.execute(
                "UPDATE coach_runs SET status='done' WHERE id="
                "(SELECT coach_run_id FROM uploads WHERE id=?)",
                (upload,),
            )
        return upload

    def meal_items(self) -> list[tuple]:
        with closing(open_reader(self.path)) as reader:
            return [
                tuple(row)
                for row in query(
                    reader,
                    "SELECT m.title, m.local_date, m.source, i.name, i.portion, i.grams, i.kcal,"
                    " i.protein_g, i.carbs_g, i.fat_g, i.confidence FROM coach_v1_meals m"
                    " JOIN coach_v1_meal_items i USING (meal_id) ORDER BY i.seq",
                )["rows"]
            ]


class FoodTest(FoodBase):
    def test_confirm_saves_the_rows_with_doubled_grams_scaled(self) -> None:
        # GIVEN an estimate of 2 items
        upload = self.estimate(SALMON, TOAST)
        # WHEN the person doubles item 1 from 150 g to 300 g and confirms
        status, saved = self.request(
            "POST",
            "/api/food/meals",
            {
                "upload": upload,
                "title": "Lunch",
                "eaten_at": "2026-12-05T12:10:00+13:00",
                "rows": [
                    {"row": 0, "name": "Salmon", "scale": 2},
                    {"row": 1, "name": "Toast", "scale": 1},
                ],
            },
        )
        # THEN item 1 has twice the kcal and macros, item 2 is unchanged and the coach sees it
        self.assertEqual((status, saved["date"]), (200, "2026-12-05"))
        self.assertEqual(
            self.meal_items(),
            [
                (
                    "Lunch",
                    "2026-12-05",
                    "text",
                    "Salmon",
                    "300 g",
                    300,
                    600,
                    60.0,
                    0.0,
                    39.0,
                    "high",
                ),
                (
                    "Lunch",
                    "2026-12-05",
                    "text",
                    "Toast",
                    "1 slice",
                    None,
                    80,
                    3.0,
                    14.0,
                    1.0,
                    "low",
                ),
            ],
        )
        self.assertEqual(self.request("GET", f"/api/uploads/{upload}")[1]["state"], "confirmed")
        # AND the same estimate cannot be confirmed twice
        status, _ = self.request(
            "POST",
            "/api/food/meals",
            {
                "upload": upload,
                "title": "Lunch",
                "eaten_at": "2026-12-05T12:10:00+13:00",
                "rows": [{"row": 0, "name": "Salmon", "scale": 1}],
            },
        )
        self.assertEqual(status, 409)

    def test_servings_rename_and_a_food_added_by_hand(self) -> None:
        # GIVEN an estimate with a portion but no grams
        upload = self.estimate(TOAST)
        # WHEN the person takes two servings, renames it and adds a food by hand
        status, _ = self.request(
            "POST",
            "/api/food/meals",
            {
                "upload": upload,
                "title": "Breakfast",
                "eaten_at": "2026-12-05T07:40:00+13:00",
                "rows": [
                    {"row": 0, "name": "Rye toast", "scale": 2},
                    {
                        "name": "Flat white",
                        "portion": "1 cup",
                        "grams": None,
                        "kcal": 120,
                        "protein_g": 7,
                        "carbs_g": 10,
                        "fat_g": 6,
                    },
                ],
            },
        )
        # THEN the portion shows the servings and the hand row has no confidence
        self.assertEqual(status, 200)
        self.assertEqual(
            [row[3:] for row in self.meal_items()],
            [
                (
                    "Rye toast",
                    "1 slice \N{MULTIPLICATION SIGN} 2",
                    None,
                    160,
                    6.0,
                    28.0,
                    2.0,
                    "low",
                ),
                ("Flat white", "1 cup", None, 120, 7.0, 10.0, 6.0, None),
            ],
        )

    def test_discard_saves_nothing(self) -> None:
        # GIVEN an estimate
        upload = self.estimate(SALMON)
        # WHEN the person discards it
        self.assertEqual(
            self.request("POST", f"/api/uploads/{upload}/discard"), (200, {"ok": True})
        )
        # THEN no meal exists, the upload is discarded and it can no longer be confirmed
        self.assertEqual(self.meal_items(), [])
        self.assertEqual(self.request("GET", f"/api/uploads/{upload}")[1]["state"], "discarded")
        status, _ = self.request(
            "POST",
            "/api/food/meals",
            {
                "upload": upload,
                "title": "Lunch",
                "eaten_at": "2026-12-05T12:10:00+13:00",
                "rows": [{"row": 0, "name": "Salmon", "scale": 1}],
            },
        )
        self.assertEqual(status, 409)

    def test_a_row_outside_the_estimate_or_an_estimate_still_working_is_refused(self) -> None:
        # GIVEN one finished estimate and one still being read
        upload = self.estimate(SALMON)
        working = uploads.receive(self.path, "food", "application/json", b'{"text": "x"}', NOW)
        body = {"title": "Lunch", "eaten_at": "2026-12-05T12:10:00+13:00"}
        # WHEN rows point past the estimate, or at the working one
        past = self.request(
            "POST",
            "/api/food/meals",
            {**body, "upload": upload, "rows": [{"row": 3, "name": "Salmon", "scale": 1}]},
        )
        early = self.request(
            "POST",
            "/api/food/meals",
            {**body, "upload": working, "rows": [{"row": 0, "name": "Salmon", "scale": 1}]},
        )
        # THEN both are refused and nothing is saved
        self.assertEqual((past[0], early[0]), (400, 409))
        self.assertEqual(self.meal_items(), [])

    def test_a_refused_body_comes_back_as_one_line_the_screen_can_show(self) -> None:
        # GIVEN an estimate
        upload = self.estimate(SALMON)
        # WHEN a row asks for more than 20 times the estimate
        row = {"row": 0, "name": "Salmon", "scale": 30}
        status, body = self.request(
            "POST",
            "/api/food/meals",
            {
                "upload": upload,
                "title": "Lunch",
                "eaten_at": "2026-12-05T12:10:00+13:00",
                "rows": [row],
            },
        )
        # THEN the error is plain text naming the field, and nothing is saved
        self.assertEqual(status, 422)
        self.assertIsInstance(body["error"], str)
        self.assertIn("scale", body["error"])
        self.assertEqual(self.meal_items(), [])

    def test_a_saved_meal_can_be_edited_and_deleted(self) -> None:
        # GIVEN a confirmed meal
        upload = self.estimate(SALMON, TOAST)
        _, saved = self.request(
            "POST",
            "/api/food/meals",
            {
                "upload": upload,
                "title": "Lunch",
                "eaten_at": "2026-12-05T12:10:00+13:00",
                "rows": [
                    {"row": 0, "name": "Salmon", "scale": 1},
                    {"row": 1, "name": "Toast", "scale": 1},
                ],
            },
        )
        # WHEN the person halves the salmon, drops the toast and moves it to yesterday
        status, edited = self.request(
            "POST",
            f"/api/food/meals/{saved['id']}",
            {
                "title": "Late lunch",
                "eaten_at": "2026-12-04T15:00:00+13:00",
                "rows": [{"row": 0, "name": "Salmon", "scale": 0.5}],
            },
        )
        # THEN the meal holds one smaller row on the new date
        self.assertEqual((status, edited["date"]), (200, "2026-12-04"))
        self.assertEqual(
            self.meal_items(),
            [
                (
                    "Late lunch",
                    "2026-12-04",
                    "text",
                    "Salmon",
                    "75 g",
                    75,
                    150,
                    15.0,
                    0.0,
                    9.8,
                    "high",
                )
            ],
        )
        # WHEN the person deletes it
        self.assertEqual(
            self.request("POST", f"/api/food/meals/{saved['id']}/delete"), (200, {"ok": True})
        )
        # THEN the coach no longer sees it, and a second delete finds nothing
        self.assertEqual(self.meal_items(), [])
        self.assertEqual(self.request("POST", f"/api/food/meals/{saved['id']}/delete")[0], 404)

    def test_recent_lists_each_title_once_and_logs_a_meal_again(self) -> None:
        def save(title: str, eaten_at: str) -> str:
            row = {**SALMON, "name": title}
            del row["confidence"], row["basis"]
            body = {"upload": None, "title": title, "eaten_at": eaten_at, "rows": [row]}
            return self.request("POST", "/api/food/meals", body)[1]["id"]

        # GIVEN Lunch eaten twice, then Toast, then a deleted Snack
        save("Lunch", "2026-12-03T12:00:00+13:00")
        lunch = save("lunch", "2026-12-04T12:00:00+13:00")
        save("Toast", "2026-12-05T08:00:00+13:00")
        snack = save("Snack", "2026-12-05T10:00:00+13:00")
        self.request("POST", f"/api/food/meals/{snack}/delete")

        # THEN Recent holds the latest of each title, newest first
        status, recent = self.request("GET", "/api/food/recent")
        self.assertEqual(
            (status, [(meal["title"], meal["eaten_at"]) for meal in recent]),
            (200, [("Toast", "2026-12-05T08:00:00+13:00"), ("lunch", "2026-12-04T12:00:00+13:00")]),
        )

        # WHEN the person logs lunch again now
        later = {"eaten_at": "2026-12-05T12:30:00+13:00"}
        status, saved = self.request("POST", f"/api/food/meals/{lunch}/again", later)

        # THEN a new meal on today holds the same food, and a missing meal is refused
        self.assertEqual((status, saved["date"]), (200, "2026-12-05"))
        self.assertIn(
            ("lunch", "2026-12-05", "manual", "lunch", "1 fillet", 150, 300, 30.0, 0.0, 19.5, None),
            self.meal_items(),
        )
        self.assertEqual(self.request("POST", "/api/food/meals/nope/again", later)[0], 404)


class EstimateSchemaTest(unittest.TestCase):
    def test_the_estimate_refuses_extra_fields_and_an_empty_meal(self) -> None:
        # GIVEN the food estimate model
        model = ESTIMATE.model
        # WHEN results have an extra field or no items
        # THEN both are refused, and a full result passes
        with self.assertRaises(ValueError):
            model.model_validate({"title": "Lunch", "items": [{**SALMON, "advice": "eat more"}]})
        with self.assertRaises(ValueError):
            model.model_validate({"title": "Lunch", "items": []})
        self.assertEqual(model.model_validate({"title": "Lunch", "items": [SALMON]}).title, "Lunch")
        self.assertTrue(ESTIMATE.web_search)


if __name__ == "__main__":
    unittest.main()


class FoodDayTest(FoodBase):
    def setUp(self) -> None:
        super().setUp()
        facts = [
            ("2026-12-03", "dietary_energy", 2100, "kcal"),
            ("2026-12-03", "protein", 120, "g"),
            ("2026-12-03", "carbohydrates", 250, "g"),
            ("2026-12-03", "fat", 70, "g"),
            ("2026-12-04", "dietary_energy", 2100, "kcal"),
            ("2026-12-04", "blood_glucose", 5.8, "mmol/L"),
        ]
        with self.conn:
            self.conn.executemany(
                "INSERT INTO day_facts (local_date, metric, value, unit, source, coverage,"
                " formula_version) VALUES (?, ?, ?, ?, 'garmin', 'full', '1')",
                facts,
            )
        for hour, kcal in (("08:00", 900), ("19:30", 750)):
            status, _ = self.request(
                "POST",
                "/api/food/meals",
                {
                    "upload": None,
                    "title": "Meal",
                    "eaten_at": f"2026-12-04T{hour}:00+13:00",
                    "rows": [
                        {
                            "name": "Food",
                            "portion": "1 plate",
                            "grams": None,
                            "kcal": kcal,
                            "protein_g": 40,
                            "carbs_g": 90,
                            "fat_g": 25,
                        }
                    ],
                },
            )
            self.assertEqual(status, 200)

    def test_an_imported_day_shows_the_app_total(self) -> None:
        # GIVEN imported 2,100 kcal and no meals on 3 Dec
        # WHEN the Food page reads 3 Dec
        status, day = self.request("GET", "/api/food?date=2026-12-03")
        # THEN it shows 2,100 kcal from the app, its macros and no glucose row
        self.assertEqual(status, 200)
        self.assertEqual(
            {key: day[key] for key in ("kcal", "protein_g", "carbs_g", "fat_g", "source")},
            {"kcal": 2100, "protein_g": 120, "carbs_g": 250, "fat_g": 70, "source": "Garmin"},
        )
        self.assertEqual((day["meals"], day["glucose_mmol"]), ([], None))

    def test_tfs_meals_replace_the_imported_total(self) -> None:
        # GIVEN imported 2,100 kcal and confirmed meals of 1,650 kcal on 4 Dec
        # WHEN the Food page reads 4 Dec
        _, day = self.request("GET", "/api/food?date=2026-12-04")
        # THEN it shows 1,650 from your TFS log, each meal in time order, and the glucose mean
        self.assertEqual((day["kcal"], day["source"]), (1650, "Your TFS log"))
        self.assertEqual((day["protein_g"], day["glucose_mmol"]), (80, 5.8))
        self.assertEqual(
            [(meal["time"], meal["kcal"], meal["photo"]) for meal in day["meals"]],
            [("08:00", 900, None), ("19:30", 750, None)],
        )

    def test_a_day_without_food_data_is_a_gap(self) -> None:
        # GIVEN no food data on 2 Dec or today
        # WHEN the trend reads the last 7 days
        status, trend = self.request("GET", "/api/food/trend?days=7")
        # THEN every day is listed and the empty ones are gaps, not zero
        self.assertEqual(status, 200)
        self.assertEqual(
            [(day["date"], day["kcal"], day["source"]) for day in trend["days"]],
            [
                ("2026-11-29", None, None),
                ("2026-11-30", None, None),
                ("2026-12-01", None, None),
                ("2026-12-02", None, None),
                ("2026-12-03", 2100, "Garmin"),
                ("2026-12-04", 1650, "Your TFS log"),
                ("2026-12-05", None, None),
            ],
        )

    def test_the_default_overview_shows_food_when_there_is_recent_food_data(self) -> None:
        # GIVEN food data on 3 and 4 Dec
        # WHEN the Overview builds the default layout on 4 Dec
        cards = read_overview(self.path, datetime(2026, 12, 4, 21, 0, tzinfo=NZ)).cards
        # THEN a Food card carries that day's totals
        (food,) = (card for card in cards if card.type == "food")
        self.assertEqual((food.data.kcal, food.data.source), (1650, "Your TFS log"))

    def test_the_default_overview_has_no_food_card_without_food_data(self) -> None:
        # GIVEN food data that is more than 28 days old
        later = datetime(2027, 1, 20, 9, 0, tzinfo=NZ)
        # WHEN the Overview builds the default layout
        cards = read_overview(self.path, later).cards
        # THEN no Food card shows
        self.assertNotIn("food", [card.type for card in cards])
