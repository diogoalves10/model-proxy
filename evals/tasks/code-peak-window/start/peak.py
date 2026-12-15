"""Peak-window check for the proxy's off-peak routing."""
from datetime import datetime, time, timezone

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _hm(value):
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def is_peak(peak, now=None):
    """True when `now` falls inside a configured peak window."""
    now = now or datetime.now(timezone.utc)
    if DAYS[now.weekday()] not in peak.get("days", []):
        return False
    moment = now.time()
    for start, end in peak.get("hours", []):
        if _hm(start) <= moment <= _hm(end):
            return True
    return False
