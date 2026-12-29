"""Times as the app keeps them: aware, in UTC, written to the second.

One rule for reading a time, so two times can always be compared or subtracted: a time without an
offset is UTC. Fabric's ``startTimeUtc`` and ``endTimeUtc`` carry no offset, and the app writes its
own times with ``+00:00``; read any other way, the two can't be subtracted (Python raises TypeError).
A missing or unreadable time is ``None``, never an error.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

UTC = dt.timezone.utc
# Fabric sends up to 7 fractional digits; keep the 6 a datetime holds.
_FRACTION = re.compile(r"(\.\d{6})\d+")


def now_iso() -> str:
    """Now, as the app writes times: ``2026-11-16T20:30:00+00:00``."""
    return dt.datetime.now(UTC).isoformat(timespec="seconds")


def parse_time(value: Any) -> dt.datetime | None:
    """``value`` as an aware time, or None when it's missing or unreadable.

    Takes an ISO 8601 string (``Z`` or an offset, or none, which is UTC), a datetime (naive is UTC),
    or epoch seconds."""
    if isinstance(value, dt.datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, bool) or not value:
        return None
    if isinstance(value, (int, float)):
        try:
            return dt.datetime.fromtimestamp(value, UTC)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        t = dt.datetime.fromisoformat(_FRACTION.sub(r"\1", str(value).strip(), count=1))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def iso(value: Any) -> str | None:
    """``value`` (anything parse_time reads) as the app writes times, in UTC; None when unreadable."""
    t = parse_time(value)
    return t.astimezone(UTC).isoformat(timespec="seconds") if t else None


def fabric_iso(value: Any) -> Any:
    """A time Fabric sent (``endTimeUtc``: no offset, up to 7 decimals) with its UTC offset, to the
    microsecond, so a reader that takes a time with no zone as local (JavaScript's Date) still reads
    UTC. Anything that isn't a readable time string comes back as it was."""
    t = parse_time(value) if isinstance(value, str) else None
    return t.astimezone(UTC).isoformat() if t else value


def seconds_between(start: Any, end: Any) -> float | None:
    """Seconds from ``start`` to ``end``, or None when either is missing or unreadable."""
    a, b = parse_time(start), parse_time(end)
    return (b - a).total_seconds() if a and b else None


def wall_time(day: dt.date, at: dt.time, like: dt.datetime) -> dt.datetime:
    """``at`` on ``day`` by the clock ``like`` is read on, with the offset that clock has at that moment.

    ``now.replace(hour=...)`` keeps now's offset, an hour out on the days the clocks change. When
    ``like`` is this PC's local time, the wall time is resolved as local_schedules.next_run resolves
    one: a time the clocks skip comes an hour later, a time they repeat is its first occurrence. Any
    other zone keeps its own tzinfo (a fixed zone like UTC has no changes); naive stays naive. "Local" is
    decided by ``like``'s offset matching this PC's at that instant, so a UTC ``like`` on a PC at UTC+0
    just then (London in winter) is read as local; callers pass local times."""
    naive = dt.datetime.combine(day, at)
    if like.tzinfo is None:
        return naive
    try:
        local = like.utcoffset() == like.astimezone().utcoffset()
        return naive.astimezone() if local else naive.replace(tzinfo=like.tzinfo)
    # Out of the platform's range (Windows raises OSError): read as before.
    except (OverflowError, OSError, ValueError):
        return naive.replace(tzinfo=like.tzinfo)
