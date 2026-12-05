"""Sunrise and sunset worked out on this computer with the NOAA solar formula."""

import math
from datetime import UTC, date, datetime, time, timedelta, tzinfo

# The sun's centre 0.833 degrees below the horizon allows for refraction and its disc.
_ZENITH = math.radians(90.833)


def _minutes_utc(rise: bool, julian_day: float, latitude: float, longitude: float) -> float:
    t = (julian_day - 2451545.0) / 36525.0
    mean_long = math.radians((280.46646 + t * (36000.76983 + t * 0.0003032)) % 360)
    anomaly = math.radians(357.52911 + t * (35999.05029 - 0.0001537 * t))
    eccentricity = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    centre = (
        math.sin(anomaly) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + math.sin(2 * anomaly) * (0.019993 - 0.000101 * t)
        + math.sin(3 * anomaly) * 0.000289
    )
    omega = math.radians(125.04 - 1934.136 * t)
    apparent = math.radians(math.degrees(mean_long) + centre - 0.00569 - 0.00478 * math.sin(omega))
    seconds = 21.448 - t * (46.8150 + t * (0.00059 - t * 0.001813))
    obliquity = math.radians(23 + (26 + seconds / 60) / 60 + 0.00256 * math.cos(omega))
    declination = math.asin(math.sin(obliquity) * math.sin(apparent))
    y = math.tan(obliquity / 2) ** 2
    equation = 4 * math.degrees(
        y * math.sin(2 * mean_long)
        - 2 * eccentricity * math.sin(anomaly)
        + 4 * eccentricity * y * math.sin(anomaly) * math.cos(2 * mean_long)
        - 0.5 * y * y * math.sin(4 * mean_long)
        - 1.25 * eccentricity**2 * math.sin(2 * anomaly)
    )
    lat = math.radians(latitude)
    hour_angle = math.degrees(
        math.acos(
            math.cos(_ZENITH) / (math.cos(lat) * math.cos(declination))
            - math.tan(lat) * math.tan(declination)
        )
    )
    return 720 - 4 * (longitude + (hour_angle if rise else -hour_angle)) - equation


def _event_on(rise: bool, utc_day: date, latitude: float, longitude: float, tz: tzinfo) -> datetime:
    midnight = datetime.combine(utc_day, time(), UTC)
    julian_day = midnight.timestamp() / 86400 + 2440587.5
    minutes = _minutes_utc(rise, julian_day, latitude, longitude)
    minutes = _minutes_utc(rise, julian_day + minutes / 1440, latitude, longitude)
    return (midnight + timedelta(minutes=minutes)).astimezone(tz)


def _event(rise: bool, day: date, latitude: float, longitude: float, tz: tzinfo) -> datetime:
    local = _event_on(rise, day, latitude, longitude, tz)
    if local.date() == day:
        return local
    return _event_on(rise, day + (day - local.date()), latitude, longitude, tz)


def sun_times(
    latitude: float, longitude: float, day: date, tz: tzinfo
) -> tuple[datetime, datetime] | None:
    """Return the local sunrise and sunset on `day`, or None during polar day or night."""
    try:
        return (
            _event(True, day, latitude, longitude, tz),
            _event(False, day, latitude, longitude, tz),
        )
    except ValueError:
        return None
