"""The overnight check: last night's readings beside the person's normal."""

from collections import defaultdict
from datetime import date, timedelta

from pydantic import BaseModel

from tfs.connectors.core.contract import METRICS
from tfs.web.body import Normal, normal_of, vitals_of

# The columns, in order. HRV RMSSD stands in when no app sends SDNN.
_ORDER = (
    "sleep_asleep",
    "hrv_sdnn",
    "hrv_rmssd",
    "resting_hr",
    "respiratory_rate",
    "blood_oxygen",
    "wrist_temperature",
)
_LEAST_READINGS = 3
_LOOK_BACK = 7


class Vital(BaseModel):
    """One reading. Wrist temperature is the change from the nights before."""

    key: str
    value: float
    unit: str
    normal: Normal | None


class Vitals(BaseModel):
    """The latest night within a week that has three readings or more."""

    date: str
    readings: list[Vital]


def read_vitals(connection, today: date) -> Vitals | None:
    days: dict[str, dict[date, dict]] = defaultdict(dict)
    for day, metric, value, source in connection.execute(
        "SELECT local_date, metric, value, source FROM coach_v1_day_facts"
        " WHERE local_date BETWEEN ? AND ?",
        ((today - timedelta(days=60)).isoformat(), today.isoformat()),
    ):
        days[metric][date.fromisoformat(day)] = {"value": value, "source": source}
    for back in range(_LOOK_BACK):
        night = today - timedelta(days=back)
        found = {
            key: (vital.value, vital.normal)
            for key, vital in vitals_of(days, night).items()
            if key in _ORDER
        }
        if asleep := days["sleep_asleep"].get(night):
            normal = normal_of("sleep_asleep", days["sleep_asleep"], night)
            found["sleep_asleep"] = (asleep["value"], normal)
        if len(found) >= _LEAST_READINGS:
            return Vitals(
                date=night.isoformat(),
                readings=[
                    Vital(key=key, value=value, unit=METRICS[key].unit, normal=normal)
                    for key in _ORDER
                    if key in found
                    for value, normal in [found[key]]
                ],
            )
    return None
