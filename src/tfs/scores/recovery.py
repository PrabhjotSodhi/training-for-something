"""Recovery time: how long the last sessions take to fade, cardio and strength apart (metrics spec)."""

from datetime import datetime, timedelta
from math import ceil, exp, log
from statistics import median

from pydantic import BaseModel

from tfs.scores.readiness import coefficients

_SETTINGS = coefficients()["recovery"]


class Channel(BaseModel):
    """How far one kind of training has recovered. Both are null when TFS cannot say."""

    name: str
    percent: int | None
    hours_left: int | None


def _hours(loads: list[tuple[datetime, float]], tau: float, now: datetime) -> float:
    """Hours until what is left of every load falls to the recovered mark."""
    left = sum(load * exp(-(now - end).total_seconds() / 3600 / tau) for end, load in loads)
    rested = _SETTINGS["rested"]
    return min(tau * log(left / rested), _SETTINGS["max_hours"]) if left > rested else 0


def recovered(
    channel: str, loads: list[tuple[datetime, float]], now: datetime
) -> tuple[int, int] | None:
    """The percent recovered and the hours left, or None with too little history.

    Each load counts against the usual one, so two people with the same effort for them match.
    """
    window = now - timedelta(days=_SETTINGS["baseline_days"])
    recent = sorted((end, load) for end, load in loads if window <= end <= now and load > 0)
    if len(recent) < _SETTINGS["min_sessions"] or min(end for end, _ in loads) > window:
        return None
    usual = median(load for _, load in recent)
    shares = [(end, load / usual) for end, load in recent]
    tau = _SETTINGS[channel]["fade_h"]
    left = _hours(shares, tau, now)
    # The percent runs from the most tired moment since the last full recovery, so a short walk
    # after a hard run does not start it again.
    most, ready = left, now
    for index, (end, _) in enumerate(shares):
        if ready <= end:
            most = left
        most = max(most, tired := _hours(shares[: index + 1], tau, end))
        ready = end + timedelta(hours=tired)
    # Rounded so that 100 percent and no hours left always come together.
    return int(100 * (1 - left / most)) if left else 100, ceil(left)
