"""Temperature and UV index at the saved town, asked of Open-Meteo at most once an hour."""

from collections.abc import Callable
from datetime import datetime, timedelta
from math import isfinite
from threading import Lock
from urllib.parse import urlencode

from tfs.web.profile import fetch_json

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


def _number(value: object) -> float | None:
    if isinstance(value, int | float) and isfinite(value):
        return float(value)
    return None


class Weather:
    """Keeps the last answer in memory so both screen listeners share one request an hour."""

    def __init__(self, fetch: Callable[[str], dict] = fetch_json) -> None:
        self._fetch = fetch
        self._lock = Lock()
        self._last: (
            tuple[tuple[float, float], datetime, tuple[float | None, float | None]] | None
        ) = None

    def temperature(self, latitude: float, longitude: float, now: datetime) -> float | None:
        """Return the temperature in degrees Celsius, or None when Open-Meteo gave no answer."""
        return self.current(latitude, longitude, now)[0]

    def current(
        self, latitude: float, longitude: float, now: datetime
    ) -> tuple[float | None, float | None]:
        """Return degrees Celsius and the current UV index when available."""
        place = (latitude, longitude)
        with self._lock:
            if self._last and self._last[0] == place and now - self._last[1] < timedelta(hours=1):
                return self._last[2]
            query = urlencode(
                {"latitude": latitude, "longitude": longitude, "current": "temperature_2m,uv_index"}
            )
            try:
                current = self._fetch(f"{FORECAST_URL}?{query}")["current"]
            except (OSError, ValueError, KeyError, TypeError):
                current = {}
            if not isinstance(current, dict):
                current = {}
            uv = _number(current.get("uv_index"))
            values = (
                _number(current.get("temperature_2m")),
                uv if uv is not None and uv >= 0 else None,
            )
            self._last = (place, now, values)
            return values
