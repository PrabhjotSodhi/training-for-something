"""Recovery time: how long the last sessions take to fade, cardio and strength apart (metrics spec)."""

from datetime import datetime, timedelta
from math import exp, log
from statistics import median

from pydantic import BaseModel

from tfs.scores.readiness import coefficients

_SETTINGS = coefficients()["recovery"]


class Channel(BaseModel):
    """Hours until one kind of training has faded, as a range. Both are null when TFS cannot say."""

    name: str
    session: str | None
    ended: str
    low_h: int | None
    high_h: int | None


def _hours(loads: list[tuple[datetime, float]], tau: float, now: datetime) -> float:
    """Hours until what is left of every load falls to the recovered mark."""
    left = sum(load * exp(-(now - end).total_seconds() / 3600 / tau) for end, load in loads)
    rested = _SETTINGS["rested"]
    return tau * log(left / rested) if left > rested else 0


def recovery_range(
    channel: str, loads: list[tuple[datetime, float]], now: datetime
) -> tuple[int, int] | None:
    """The shortest and longest likely hours left, or None with too little history.

    Each load counts against the usual one, so two people with the same effort for them match.
    """
    window = now - timedelta(days=_SETTINGS["baseline_days"])
    recent = [(end, load) for end, load in loads if window <= end <= now and load > 0]
    if len(recent) < _SETTINGS["min_sessions"] or min(end for end, _ in loads) > window:
        return None
    usual = median(load for _, load in recent)
    shares = [(end, load / usual) for end, load in recent]
    low, high = (
        min(round(_hours(shares, tau, now)), _SETTINGS["max_hours"])
        for tau in (_SETTINGS[channel]["fast_h"], _SETTINGS[channel]["slow_h"])
    )
    return low, high
