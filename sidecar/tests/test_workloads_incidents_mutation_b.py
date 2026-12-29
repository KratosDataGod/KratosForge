"""workloads/incidents.py: a stored time read as seconds since the epoch (mutation batch 708,
docs/quality/mutation/batch-708.md). A time with a zone keeps it; only a time with no zone is read as UTC."""

from __future__ import annotations

import datetime as dt

from fabric_desktop.workloads import incidents


def test_a_stored_time_keeps_its_zone_and_one_without_a_zone_is_utc():
    midnight = dt.datetime(2026, 1, 1, tzinfo=dt.UTC).timestamp()
    assert incidents._epoch("2026-01-01T02:00:00+02:00") == midnight
    assert incidents._epoch("2025-12-31T19:00:00-05:00") == midnight
    assert incidents._epoch("2026-01-01T00:00:00Z") == midnight
    assert incidents._epoch("2026-01-01T00:00:00") == midnight
    assert incidents._epoch("not a time") == 0.0
