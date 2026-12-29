"""The recovery card: hours until the last sessions have faded, cardio and strength apart."""

from datetime import UTC, datetime, timedelta

from pydantic import BaseModel

from tfs.scores.recovery import Channel, recovery_range

_CHANNELS = (("cardio", "Cardio", "load_cardio"), ("strength", "Strength", "load_strength"))
# Two baselines, so the oldest load in the baseline still has history before it.
_WINDOW_DAYS = 90


class Recovery(BaseModel):
    channels: list[Channel]


def _feeds(channel: str, family: str | None, avg_hr: float | None) -> bool:
    """Cardio load comes from every session with a heart rate, strength load from lifting."""
    return family == "strength" if channel == "strength" else bool(avg_hr) or family != "strength"


def read_recovery(connection, now: datetime) -> Recovery | None:
    """Each kind of training done in the last week. A session with no load leaves its hours empty."""
    now = now.astimezone(UTC)
    since = (now - timedelta(days=_WINDOW_DAYS)).date().isoformat()
    loads = {
        (score, day): value
        for day, score, value in connection.execute(
            "SELECT local_date, score, value FROM coach_v1_scores"
            " WHERE score IN ('load_cardio', 'load_strength') AND local_date >= ?",
            (since,),
        )
        if value
    }
    sessions = [
        (day, family, label, avg_hr, end)
        for day, family, label, avg_hr, start, minutes in connection.execute(
            "SELECT local_date, family, label, avg_hr, start_utc, duration_min"
            " FROM coach_v1_workouts WHERE local_date >= ? ORDER BY start_utc",
            (since,),
        )
        if (end := datetime.fromisoformat(start) + timedelta(minutes=minutes or 0)) <= now
    ]
    channels = []
    for key, name, score in _CHANNELS:
        own = [each for each in sessions if _feeds(key, each[1], each[3])]
        if not own or now - own[-1][4] > timedelta(days=7):
            continue
        day, _, label, _, ended = own[-1]
        # A day's load counts from its last session.
        ends = {day: end for day, *_, end in own}
        known = [(end, loads[score, day]) for day, end in ends.items() if (score, day) in loads]
        hours = recovery_range(key, known, now) if known and (score, day) in loads else None
        low, high = hours or (None, None)
        channels.append(
            Channel(name=name, session=label, ended=ended.isoformat(), low_h=low, high_h=high)
        )
    if all(channel.high_h is None for channel in channels):
        return None
    return Recovery(channels=channels)
