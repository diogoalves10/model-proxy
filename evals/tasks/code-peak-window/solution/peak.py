"""Peak-window check: is a UTC instant inside a configured peak window?

Rules (see the task prompt):
- naive datetimes are UTC; aware datetimes are converted to UTC first;
- normal windows are [start, end): end-exclusive;
- a window with end < start crosses midnight and belongs to the day it
  starts on; end == start is an empty window;
- missing/empty days or hours, or any malformed config, means not peak.
Everything malformed returns False instead of raising.
"""
from datetime import datetime, time, timezone

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _parse_hm(value):
    """Parse a strict "HH:MM" string to a time, or None when malformed."""
    if not isinstance(value, str):
        return None
    parts = value.split(":")
    if len(parts) != 2:
        return None
    hh, mm = parts
    if len(hh) != 2 or len(mm) != 2 or not hh.isdigit() or not mm.isdigit():
        return None
    hours, minutes = int(hh), int(mm)
    if hours > 23 or minutes > 59:
        return None
    return time(hours, minutes)


def _to_utc(now):
    """Return `now` as UTC (naive means already UTC), or None if invalid."""
    if not isinstance(now, datetime):
        return None
    if now.tzinfo is None or now.utcoffset() is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def is_peak(peak, now=None):
    """True if `now` (default: current UTC time) is in a peak window."""
    try:
        if now is None:
            now = datetime.now(timezone.utc)
        utc_now = _to_utc(now)
        if utc_now is None:
            return False
        if not isinstance(peak, dict):
            return False
        days = peak.get("days")
        hours = peak.get("hours")
        if not isinstance(days, list) or not isinstance(hours, list):
            return False
        if any(not isinstance(d, str) or d not in DAYS for d in days):
            return False
        windows = []
        for window in hours:
            if not isinstance(window, (list, tuple)) or len(window) != 2:
                return False
            start = _parse_hm(window[0])
            end = _parse_hm(window[1])
            if start is None or end is None:
                return False
            windows.append((start, end))
        if not days or not windows:
            return False
        today = DAYS[utc_now.weekday()]
        yesterday = DAYS[(utc_now.weekday() - 1) % 7]
        moment = utc_now.time()
        for start, end in windows:
            if start < end:
                if today in days and start <= moment < end:
                    return True
            elif end < start:
                if today in days and moment >= start:
                    return True
                if yesterday in days and moment < end:
                    return True
        return False
    except Exception:
        return False
