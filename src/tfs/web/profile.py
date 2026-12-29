"""The person's first name, town, birth year, plate colour and the release notes they read, kept on this
computer, and the one town search."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, model_validator

from tfs.connectors.core.runner import http_get
from tfs.persistence.sqlite import connect, transaction

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
UNREACHABLE = "TFS could not reach Open-Meteo. Check your internet connection and try again."


class Profile(BaseModel):
    first_name: str | None = Field(default=None, max_length=40)
    place: str | None = Field(default=None, max_length=120)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    weather: bool = False
    birth_year: int | None = Field(default=None, ge=1900, le=2100)
    reference_sex: Literal["female", "male"] | None = None

    @model_validator(mode="after")
    def _coarse(self) -> "Profile":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Send both latitude and longitude, or neither.")
        self.first_name = (self.first_name or "").strip() or None
        self.place = (self.place or "").strip() or None
        if self.latitude is not None and self.longitude is not None:
            self.latitude, self.longitude = round(self.latitude, 1), round(self.longitude, 1)
        return self


PlateColourName = Literal["orange", "blue", "green", "purple"]


class PlateColour(BaseModel):
    """The plate colour the person picked. The goal's colour shows until they pick one."""

    colour: PlateColourName


Release = Annotated[str, Field(pattern=r"^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$")]


class SeenNotes(BaseModel):
    version: Release


class WhatsNew(BaseModel):
    show: bool


class TownSearch(BaseModel):
    town: str = Field(min_length=1, max_length=120)


class Town(BaseModel):
    place: str
    latitude: float
    longitude: float


def fetch_json(url: str) -> dict:
    """GET one Open-Meteo URL and return its JSON. Raises OSError or ValueError when that fails."""
    status, _, body = http_get(url, {"User-Agent": "TFS"}, timeout_s=3)
    if status != 200:
        raise OSError(f"Open-Meteo answered {status}.")
    result = json.loads(body)
    if not isinstance(result, dict):
        raise ValueError("Open-Meteo did not answer with a JSON object.")
    return result


def read_profile(db_path: Path) -> Profile:
    """Return the saved profile, or an empty one."""
    with closing(connect(db_path, "read_only")) as conn:
        row = conn.execute(
            "SELECT first_name, place, latitude, longitude, weather, birth_year, reference_sex"
            " FROM profile"
        ).fetchone()
    return Profile.model_validate(dict(row)) if row else Profile()


def save_profile(db_path: Path, profile: Profile) -> None:
    """Replace the saved profile."""
    with closing(connect(db_path, "save")) as conn, transaction(conn):
        conn.execute(
            "INSERT INTO profile (id, first_name, place, latitude, longitude, weather,"
            " birth_year, reference_sex) VALUES (1, :first_name, :place, :latitude, :longitude,"
            " :weather, :birth_year, :reference_sex)"
            " ON CONFLICT (id) DO UPDATE SET first_name=excluded.first_name,"
            " place=excluded.place, latitude=excluded.latitude,"
            " longitude=excluded.longitude, weather=excluded.weather,"
            " birth_year=excluded.birth_year, reference_sex=excluded.reference_sex",
            profile.model_dump(),
        )


def picked_plate_colour(conn: sqlite3.Connection) -> PlateColourName | None:
    """Return the plate colour the person picked, or None while the goal's colour applies."""
    row = conn.execute("SELECT plate_colour FROM profile").fetchone()
    return row[0] if row else None


def read_plate_colour(db_path: Path) -> PlateColour:
    """Return the picked colour, else the saved goal plate's colour, else orange."""
    with closing(connect(db_path, "read_only")) as conn:
        picked = picked_plate_colour(conn)
        layout = conn.execute("SELECT layout_json FROM overview_layout").fetchone()
    goal = json.loads(layout[0])["plate"]["colour"] if layout else "orange"
    return PlateColour(colour=picked or goal)


def save_plate_colour(db_path: Path, picked: PlateColour) -> None:
    """Keep the picked plate colour, so it stays when the goal changes."""
    with closing(connect(db_path, "save")) as conn, transaction(conn):
        conn.execute(
            "INSERT INTO profile (id, plate_colour) VALUES (1, ?)"
            " ON CONFLICT (id) DO UPDATE SET plate_colour=excluded.plate_colour",
            (picked.colour,),
        )


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def whats_new_due(db_path: Path, newest: str) -> WhatsNew:
    """Show the dashboard's newest release notes until someone reads them on any device."""
    with closing(connect(db_path, "read_only")) as conn:
        row = conn.execute("SELECT seen_version FROM profile").fetchone()
    seen = row[0] if row else None
    return WhatsNew(show=seen is None or _number(newest) > _number(seen))


def mark_notes_seen(db_path: Path, version: str) -> None:
    """Remember the newest release notes read. An older dashboard never moves this back."""
    with closing(connect(db_path, "save")) as conn, transaction(conn):
        row = conn.execute("SELECT seen_version FROM profile").fetchone()
        if row and row[0] and _number(row[0]) >= _number(version):
            return
        conn.execute(
            "INSERT INTO profile (id, seen_version) VALUES (1, ?)"
            " ON CONFLICT (id) DO UPDATE SET seen_version=excluded.seen_version",
            (version,),
        )


def find_town(town: str, fetch: Callable[[str], dict]) -> list[Town]:
    """Ask Open-Meteo for up to five places with this name. Only the typed text is sent."""
    query = urlencode({"name": town.strip(), "count": 5, "language": "en", "format": "json"})
    found = []
    for result in fetch(f"{GEOCODING_URL}?{query}").get("results", []):
        parts = [result.get(key) for key in ("name", "admin1", "country")]
        label = ", ".join(dict.fromkeys(part for part in parts if part))
        found.append(
            Town(
                place=label,
                latitude=round(result["latitude"], 1),
                longitude=round(result["longitude"], 1),
            )
        )
    return found


def profile_router(db_path: Path, fetch: Callable[[str], dict] = fetch_json) -> APIRouter:
    """Routes for the person's name, town, weather choice, plate colour and release notes."""
    router = APIRouter()

    @router.get("/api/profile")
    async def get_profile() -> Profile:
        return await run_in_threadpool(read_profile, db_path)

    @router.post("/api/profile")
    async def post_profile(profile: Profile) -> Profile:
        await run_in_threadpool(save_profile, db_path, profile)
        return profile

    @router.get("/api/profile/plate-colour")
    async def get_plate_colour() -> PlateColour:
        return await run_in_threadpool(read_plate_colour, db_path)

    @router.post("/api/profile/plate-colour")
    async def post_plate_colour(picked: PlateColour) -> PlateColour:
        await run_in_threadpool(save_plate_colour, db_path, picked)
        return picked

    @router.get("/api/profile/whats-new")
    async def get_whats_new(newest: Release) -> WhatsNew:
        return await run_in_threadpool(whats_new_due, db_path, newest)

    @router.post("/api/profile/whats-new")
    async def post_whats_new(seen: SeenNotes) -> SeenNotes:
        await run_in_threadpool(mark_notes_seen, db_path, seen.version)
        return seen

    @router.post("/api/profile/find-town")
    async def post_find_town(search: TownSearch) -> list[Town]:
        try:
            return await run_in_threadpool(find_town, search.town, fetch)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise HTTPException(502, UNREACHABLE) from error

    return router
