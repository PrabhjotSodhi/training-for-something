"""Invented meals, logged through the real food code."""

import json
import random
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from tfs.persistence.sqlite import connect
from tfs.web import food, uploads

# Name, portion, grams, kcal, protein, carbs, fat, confidence, how the estimate was made.
MEALS = {
    "Salmon rice bowl": [
        ("Salmon fillet", "1 fillet", 140, 290, 28, 0, 19, "high", "typical serving"),
        ("White rice", "1 cup", 180, 235, 4.3, 51, 0.5, "medium", "typical serving"),
        ("Broccoli", "4 florets", 80, 27, 2.3, 5.3, 0.3, "high", "typical serving"),
        ("Sesame dressing", "1 tbsp", None, 70, 0.5, 2, 7, "low", "usual amount for this bowl"),
    ],
    "Eggs on toast": [
        ("Fried eggs", "2 eggs", 100, 180, 13, 1, 14, "high", "typical serving"),
        ("Sourdough toast", "2 slices", 90, 230, 8, 44, 1.5, "medium", "typical serving"),
        ("Avocado", "1/4 avocado", 40, 64, 0.8, 3.4, 5.9, "medium", "typical serving"),
    ],
    "Spaghetti and meatballs": [
        ("Spaghetti", "1 plate", 220, 350, 13, 68, 2, "medium", "typical serving"),
        ("Beef meatballs", "3 meatballs", 120, 290, 20, 6, 21, "medium", "typical serving"),
        ("Tomato sauce", "1/2 cup", 125, 60, 2, 10, 1.5, "high", "typical serving"),
        ("Parmesan", "1 tbsp", 5, 21, 1.9, 0.2, 1.4, "low", "typical serving"),
    ],
    "Oats with berries": [
        ("Rolled oats", "1 cup cooked", 240, 160, 6, 27, 3, "high", "label read"),
        ("Blueberries", "1 handful", 70, 40, 0.5, 10, 0.2, "high", "typical serving"),
        ("Greek yoghurt", "3 tbsp", 60, 58, 5.5, 2.4, 3, "medium", "typical serving"),
    ],
    "Chicken wrap": [
        ("Grilled chicken", "1 breast", 150, 248, 46, 0, 5.4, "medium", "typical serving"),
        ("Wholemeal wrap", "1 wrap", 65, 190, 6, 31, 4.5, "high", "label read"),
        ("Salad and hummus", "1 handful", 90, 120, 3.5, 9, 8, "medium", "typical serving"),
    ],
    "Steak and potatoes": [
        ("Sirloin steak", "1 steak", 200, 410, 52, 0, 22, "medium", "typical serving"),
        ("Roast potatoes", "6 pieces", 220, 300, 5.5, 50, 9, "medium", "typical serving"),
        ("Green beans", "1 handful", 90, 30, 1.6, 6, 0.2, "high", "typical serving"),
    ],
    "Banana protein smoothie": [
        ("Whey protein", "1 scoop", 30, 120, 24, 3, 1.5, "high", "label read"),
        ("Banana", "1 banana", 120, 107, 1.3, 27, 0.4, "high", "typical serving"),
        ("Milk", "1 glass", 250, 160, 8.5, 12, 8.5, "high", "typical serving"),
    ],
}
FIELDS = (
    "name",
    "portion",
    "grams",
    "kcal",
    "protein_g",
    "carbs_g",
    "fat_g",
    "confidence",
    "basis",
)
BREAKFASTS = ["Eggs on toast", "Oats with berries"]
LUNCHES = ["Chicken wrap", "Salmon rice bowl", "Spaghetti and meatballs"]
DINNERS = ["Salmon rice bowl", "Spaghetti and meatballs", "Steak and potatoes"]


def finish_reading(db: Path, upload: int, result: str, done: datetime) -> None:
    """Store what the AI tool read in an upload."""
    with closing(connect(db)) as conn, conn:
        conn.execute("UPDATE uploads SET result_json = ? WHERE id = ?", (result, upload))
        conn.execute(
            "UPDATE coach_runs SET status = 'done', finished_at = ?"
            " WHERE id = (SELECT coach_run_id FROM uploads WHERE id = ?)",
            (done.isoformat(), upload),
        )


def _log(db: Path, title: str, eaten: datetime, scale: float = 1) -> None:
    items = [dict(zip(FIELDS, each, strict=True)) for each in MEALS[title]]
    text = json.dumps({"text": title}).encode()
    upload = uploads.receive(db, "food", "application/json", text, eaten)
    finish_reading(db, upload, json.dumps({"title": title, "items": items}), eaten)
    rows = [{"row": row, "name": each["name"], "scale": scale} for row, each in enumerate(items)]
    food.confirm(db, food.NewMeal(upload=upload, title=title, eaten_at=eaten, rows=rows), eaten)


def log_meals(db: Path, now: datetime) -> None:
    """Log three or four meals on each of the last 29 days, and breakfast today."""
    rng = random.Random(7)
    midnight = now.replace(hour=0, minute=0)
    for back in range(29, 0, -1):
        day = midnight - timedelta(days=back)
        late = timedelta(minutes=rng.randrange(40))
        _log(db, rng.choice(BREAKFASTS), day + timedelta(hours=7, minutes=10) + late)
        _log(db, rng.choice(LUNCHES), day + timedelta(hours=12, minutes=15) + late)
        if rng.random() < 0.7:
            _log(db, "Banana protein smoothie", day + timedelta(hours=16) + late)
        portion = rng.choice([1, 1.25, 1.5])
        _log(db, rng.choice(DINNERS), day + timedelta(hours=19) + late, portion)
    _log(db, "Eggs on toast", midnight + timedelta(hours=7, minutes=40))
