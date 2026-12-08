"""Meals the person logs from a photo, typed words or by hand, and the food days they make."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from tfs.connectors.core.contract import load_manifests, to_utc_text
from tfs.mcp.tool_access import open_reader
from tfs.persistence.sqlite import connect, transaction
from tfs.web import uploads

MACROS = ("protein_g", "carbs_g", "fat_g")
Name = Annotated[str, Field(min_length=1, max_length=80)]
Grams = Annotated[int, Field(ge=0, le=5000)]
Kcal = Annotated[int, Field(ge=0, le=10000)]
Macro = Annotated[float, Field(ge=0, le=1000)]
PROMPT = (
    "Estimate the energy and macros of each food in this meal. Estimate only what is visible"
    " in the photo or written in the text, and give no advice. For each food give its name,"
    " the portion in plain words, the grams when you can judge them, kcal, and protein, carbs"
    " and fat in grams. Confidence is high when a label or an exact amount is given, medium for"
    " a typical serving you can see, and low when the food or its portion is unclear. basis"
    " says how you judged it: label read, typical serving, or the link you used. Give the meal"
    " a short title."
)
GONE = "TFS has no meal with this number."
TFS_SOURCE = "Your TFS log"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EstimateItem(_Model):
    """One food as the person's AI estimated it."""

    name: Name
    portion: Annotated[str, Field(max_length=80)]
    grams: Grams | None
    kcal: Kcal
    protein_g: Macro
    carbs_g: Macro
    fat_g: Macro
    confidence: Literal["high", "medium", "low"]
    basis: Annotated[str, Field(max_length=300)]


class Estimate(_Model):
    """The foods the AI found in one photo or sentence."""

    title: Name
    items: Annotated[list[EstimateItem], Field(min_length=1, max_length=20)]


ESTIMATE = uploads.Extraction(PROMPT, Estimate, web_search=True)


class Picked(_Model):
    """A row from the estimate or saved meal, renamed and scaled by the person."""

    row: Annotated[int, Field(ge=0)]
    name: Name
    scale: Annotated[float, Field(gt=0, le=20)]


class Manual(_Model):
    """A food the person typed in by hand."""

    name: Name
    portion: Annotated[str, Field(max_length=80)]
    grams: Grams | None
    kcal: Kcal
    protein_g: Macro
    carbs_g: Macro
    fat_g: Macro


class MealChange(_Model):
    """A meal's title, the local time it was eaten and its rows."""

    title: Name
    eaten_at: AwareDatetime
    rows: Annotated[list[Picked | Manual], Field(min_length=1, max_length=30)]


class NewMeal(MealChange):
    """A meal to save from a finished estimate, or by hand when upload is null."""

    upload: int | None


class Saved(BaseModel):
    id: str
    date: str


class Done(BaseModel):
    ok: bool


class FoodRow(BaseModel):
    """One saved food. confidence is null for foods typed in by hand."""

    name: str
    portion: str
    grams: int | None
    kcal: int
    protein_g: float
    carbs_g: float
    fat_g: float
    confidence: Literal["high", "medium", "low"] | None
    basis: str | None


class MealRead(BaseModel):
    """A saved meal. time is local HH:MM; photo is the upload ID of its photo."""

    id: str
    title: str
    time: str
    eaten_at: str
    source: Literal["photo", "text", "manual"]
    photo: int | None
    kcal: int
    protein_g: float
    carbs_g: float
    fat_g: float
    items: list[FoodRow]


class Totals(BaseModel):
    """A day's food totals and where they came from. All null means no food data."""

    date: str
    kcal: float | None
    protein_g: float | None
    carbs_g: float | None
    fat_g: float | None
    source: str | None


class FoodDay(Totals):
    """One day on the Food page. glucose_mmol is the day's mean, null without readings."""

    today: str
    glucose_mmol: float | None
    meals: list[MealRead]


class FoodTrend(BaseModel):
    """Every day in the window, oldest first. Days without food data are all null."""

    days: list[Totals]


def _scaled(item: dict, row: Picked) -> dict:
    grams = None if item["grams"] is None else round(item["grams"] * row.scale)
    if row.scale == 1:
        portion = item["portion"]
    elif grams is not None:
        portion = f"{grams} g"
    else:
        portion = f"{item['portion']} \N{MULTIPLICATION SIGN} {row.scale:g}"
    return {
        **item,
        "name": row.name,
        "portion": portion,
        "grams": grams,
        "kcal": round(item["kcal"] * row.scale),
        **{macro: round(item[macro] * row.scale, 1) for macro in MACROS},
    }


def _items(rows: list[Picked | Manual], base: list[dict]) -> list[dict]:
    """Turn the person's rows into foods. Scaling happens here, so the AI's numbers stay honest."""
    items = []
    for row in rows:
        if isinstance(row, Manual):
            items.append({**row.model_dump(), "confidence": None, "basis": None})
        elif row.row < len(base):
            items.append(_scaled(base[row.row], row))
        else:
            raise HTTPException(400, "A row points to a food that is not in this meal.")
    return items


def _write(conn: sqlite3.Connection, meal_id: str, items: list[dict]) -> None:
    conn.execute("DELETE FROM meal_items WHERE meal_id=?", (meal_id,))
    conn.executemany(
        "INSERT INTO meal_items (meal_id, seq, name, portion, grams, kcal, protein_g, carbs_g,"
        " fat_g, confidence, basis) VALUES (:meal, :seq, :name, :portion, :grams, :kcal,"
        " :protein_g, :carbs_g, :fat_g, :confidence, :basis)",
        [{**item, "meal": meal_id, "seq": seq} for seq, item in enumerate(items)],
    )


def _when(meal: MealChange) -> dict:
    offset = meal.eaten_at.utcoffset()
    return {
        "local_date": meal.eaten_at.date().isoformat(),
        "eaten_at": to_utc_text(meal.eaten_at),
        "utc_offset_min": round(offset.total_seconds() / 60) if offset else 0,
        "title": meal.title,
    }


def confirm(db_path: Path, meal: NewMeal, now: datetime) -> Saved:
    """Save a meal and close its estimate as confirmed, in one transaction."""
    base: list[dict] = []
    source = "manual"
    meal_id = uuid4().hex
    with closing(connect(db_path, "save")) as conn, transaction(conn):
        if meal.upload is not None:
            found = conn.execute(
                "SELECT path, result_json FROM uploads WHERE id=? AND kind='food'", (meal.upload,)
            ).fetchone()
            if found is None:
                raise HTTPException(404, uploads.GONE)
            if found["result_json"] is None or not uploads.close(
                conn, meal.upload, "confirmed", now
            ):
                raise HTTPException(409, "This estimate is not ready or is already closed.")
            base = json.loads(found["result_json"])["items"]
            source = "photo" if found["path"] else "text"
        items = _items(meal.rows, base)
        when = _when(meal)
        conn.execute(
            "INSERT INTO meals (id, local_date, eaten_at, utc_offset_min, title, source, upload_id,"
            " created_at) VALUES (:id, :local_date, :eaten_at, :utc_offset_min, :title, :source,"
            " :upload, :created_at)",
            {
                **when,
                "id": meal_id,
                "source": source,
                "upload": meal.upload,
                "created_at": to_utc_text(now),
            },
        )
        _write(conn, meal_id, items)
    return Saved(id=meal_id, date=when["local_date"])


def change(db_path: Path, meal_id: str, meal: MealChange) -> Saved:
    """Replace a saved meal's title, time and rows. Picked rows point at its saved foods."""
    with closing(connect(db_path, "save")) as conn, transaction(conn):
        if not conn.execute(
            "SELECT 1 FROM meals WHERE id=? AND deleted_at IS NULL", (meal_id,)
        ).fetchone():
            raise HTTPException(404, GONE)
        base = [
            dict(row)
            for row in conn.execute(
                "SELECT name, portion, grams, kcal, protein_g, carbs_g, fat_g, confidence, basis"
                " FROM meal_items WHERE meal_id=? ORDER BY seq",
                (meal_id,),
            )
        ]
        items = _items(meal.rows, base)
        when = _when(meal)
        conn.execute(
            "UPDATE meals SET local_date=:local_date, eaten_at=:eaten_at,"
            " utc_offset_min=:utc_offset_min, title=:title WHERE id=:id",
            {**when, "id": meal_id},
        )
        _write(conn, meal_id, items)
    return Saved(id=meal_id, date=when["local_date"])


def delete(db_path: Path, meal_id: str, now: datetime) -> bool:
    """Hide a saved meal. Its rows stay for the record."""
    with closing(connect(db_path, "save")) as conn, transaction(conn):
        return bool(
            conn.execute(
                "UPDATE meals SET deleted_at=? WHERE id=? AND deleted_at IS NULL",
                (to_utc_text(now), meal_id),
            ).rowcount
        )


def totals(reader: sqlite3.Connection, first: date, last: date) -> list[Totals]:
    """Return every day from first to last with its food totals, null where there are none."""
    labels = {name: manifest["label"] for name, manifest in load_manifests().items()}
    found = {
        row["local_date"]: row
        for row in reader.execute(
            "SELECT local_date, kcal, protein_g, carbs_g, fat_g, source FROM coach_v1_food_days"
            " WHERE local_date BETWEEN ? AND ?",
            (first.isoformat(), last.isoformat()),
        )
    }
    days = []
    for offset in range((last - first).days + 1):
        day = (first + timedelta(days=offset)).isoformat()
        row = found.get(day)
        source = row and (
            TFS_SOURCE if row["source"] == "tfs" else labels.get(row["source"], row["source"])
        )
        days.append(
            Totals(
                date=day,
                source=source,
                **{key: row and row[key] for key in ("kcal", *MACROS)},
            )
        )
    return days


def read_day(db_path: Path, day: date, today: date) -> FoodDay:
    """Return one day's totals, its meals in time order and its glucose mean."""
    with closing(open_reader(db_path)) as reader:
        (day_totals,) = totals(reader, day, day)
        meals = reader.execute(
            "SELECT meal_id, title, eaten_at, utc_offset_min, source, upload_id, kcal, protein_g,"
            " carbs_g, fat_g FROM coach_v1_meals WHERE local_date=? ORDER BY eaten_at",
            (day.isoformat(),),
        ).fetchall()
        items: dict[str, list[FoodRow]] = {}
        for row in reader.execute(
            "SELECT i.* FROM coach_v1_meal_items i JOIN coach_v1_meals m USING (meal_id)"
            " WHERE m.local_date=? ORDER BY i.seq",
            (day.isoformat(),),
        ):
            items.setdefault(row["meal_id"], []).append(FoodRow.model_validate(dict(row)))
        glucose = reader.execute(
            "SELECT value FROM coach_v1_day_facts WHERE local_date=? AND metric='blood_glucose'",
            (day.isoformat(),),
        ).fetchone()
    read = []
    for meal in meals:
        local = datetime.fromisoformat(meal["eaten_at"]).astimezone(
            timezone(timedelta(minutes=meal["utc_offset_min"]))
        )
        read.append(
            MealRead(
                id=meal["meal_id"],
                title=meal["title"],
                time=local.strftime("%H:%M"),
                eaten_at=local.isoformat(),
                source=meal["source"],
                photo=meal["upload_id"] if meal["source"] == "photo" else None,
                items=items[meal["meal_id"]],
                **{key: meal[key] for key in ("kcal", *MACROS)},
            )
        )
    return FoodDay(
        **day_totals.model_dump(),
        today=today.isoformat(),
        glucose_mmol=round(glucose["value"], 1) if glucose else None,
        meals=read,
    )


def food_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """Food routes. `now` gives the person's local time."""
    router = APIRouter()

    @router.get("/api/food")
    def day(date: date | None = None) -> FoodDay:
        today = now().date()
        return read_day(db_path, date or today, today)

    @router.get("/api/food/trend")
    def trend(days: Annotated[int, Query(ge=7, le=90)] = 30) -> FoodTrend:
        today = now().date()
        with closing(open_reader(db_path)) as reader:
            return FoodTrend(days=totals(reader, today - timedelta(days=days - 1), today))

    @router.post("/api/food/meals")
    def save(meal: NewMeal) -> Saved:
        return confirm(db_path, meal, now())

    @router.post("/api/food/meals/{meal_id}")
    def edit(meal_id: str, meal: MealChange) -> Saved:
        return change(db_path, meal_id, meal)

    @router.post("/api/food/meals/{meal_id}/delete")
    def remove(meal_id: str) -> Done:
        if not delete(db_path, meal_id, now()):
            raise HTTPException(404, GONE)
        return Done(ok=True)

    return router
