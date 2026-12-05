"""The current temperature at the saved town, asked of Open-Meteo at most once an hour."""

from collections.abc import Callable
from datetime import datetime, timedelta
from threading import Lock
from urllib.parse import urlencode

from tfs.web.profile import fetch_json

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


class Weather:
    """Keeps the last answer in memory so both screen listeners share one request an hour."""

    def __init__(self, fetch: Callable[[str], dict] = fetch_json) -> None:
        self._fetch = fetch
        self._lock = Lock()
        self._last: tuple[tuple[float, float], datetime, float | None] | None = None

    def temperature(self, latitude: float, longitude: float, now: datetime) -> float | None:
        """Return the temperature in degrees Celsius, or None when Open-Meteo gave no answer."""
        place = (latitude, longitude)
        with self._lock:
            if self._last and self._last[0] == place and now - self._last[1] < timedelta(hours=1):
                return self._last[2]
            query = urlencode(
                {"latitude": latitude, "longitude": longitude, "current": "temperature_2m"}
            )
            try:
                value = float(self._fetch(f"{FORECAST_URL}?{query}")["current"]["temperature_2m"])
            except (OSError, ValueError, KeyError, TypeError):
                value = None
            self._last = (place, now, value)
            return value
