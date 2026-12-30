"""Sleep needed tonight: a base night plus part of what recent nights fell short (metrics spec)."""

from datetime import date, timedelta
from statistics import median

from pydantic import BaseModel

from tfs.scores.readiness import coefficients

_SETTINGS = coefficients()["sleep_need"]


class SleepNeed(BaseModel):
    """Hours to sleep tonight, and the two parts they add up from."""

    hours: float
    base_h: float
    extra_h: float
    base: str


def tonight(nights: dict[date, float], target_h: float | None, today: date) -> SleepNeed | None:
    """Return tonight's sleep need, or None when too few of the last nights are known."""
    recent = [
        nights[day]
        for offset in range(_SETTINGS["nights"])
        if (day := today - timedelta(days=offset)) in nights
    ]
    if len(recent) < _SETTINGS["min_nights"]:
        return None
    usual = [hours for day, hours in nights.items() if 0 <= (today - day).days < 42]
    own = target_h or median(usual)
    least = _SETTINGS["least_h"]
    base = max(own, least)
    # A long night pays back a short one.
    short = max(0, sum(base - hours for hours in recent))
    most = max(0, _SETTINGS["most_h"] - base)
    extra = min(short * _SETTINGS["payback"], most)
    # To the nearest 5 minutes.
    base, extra = round(base * 12) / 12, round(extra * 12) / 12
    return SleepNeed(
        hours=round(base + extra, 2),
        base_h=round(base, 2),
        extra_h=round(extra, 2),
        base="Healthy minimum" if own < least else "Your target" if target_h else "Last 6 weeks",
    )
