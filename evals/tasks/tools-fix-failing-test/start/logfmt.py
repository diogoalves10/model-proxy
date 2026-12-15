"""Timestamp formatting for the proxy call log."""

from datetime import datetime, timezone


def format_timestamp(epoch):
    """Return the UTC time of ``epoch`` as an ISO-8601 string.

    The result has exactly three millisecond digits and a "+00:00"
    offset, for example "1970-01-01T00:00:01.500+00:00". Sub-second
    fractions below one millisecond are truncated. Invalid input
    (None, a non-numeric value) returns None.
    """
    try:
        moment = datetime.fromtimestamp(float(epoch), tz=timezone.utc)
    except (TypeError, ValueError, OSError, OverflowError):
        return None
    return moment.strftime("%Y-%m-%dT%H:%M:%S+00:00")
