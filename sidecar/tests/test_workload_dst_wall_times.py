"""Wall-clock times on the two daylight-saving change days (WR-1010).

Freshness "by HH:MM" promises and quiet hours name times on this PC's clock. On a change day the
offset at midnight, at the deadline and at the end of quiet hours isn't the offset now, so each wall
time has to be resolved for its own moment. Europe/Berlin changes on 2026-03-29 (02:00 CET -> 03:00
CEST) and 2026-10-25 (03:00 CEST -> 02:00 CET). A wall time the clocks skip is read an hour later and
one they repeat is its first occurrence, as local_schedules.next_run does.

The tests set the process's time zone with time.tzset, which Windows doesn't have, so they run on
the Linux job only.
"""

import datetime as dt
import time

import pytest

from fabric_desktop.local_schedules import next_run
from fabric_desktop.meta import freshness
from fabric_desktop.workloads.notify import Quiet

Z = dt.timezone.utc


@pytest.fixture(autouse=True)
def berlin():
    if not hasattr(time, "tzset"):
        pytest.skip(
            "needs time.tzset to set this process's time zone, which Windows doesn't have"
        )
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("TZ", "Europe/Berlin")
        time.tzset()
        yield
    time.tzset()  # back to the process's own TZ, set or not


def _ran(started_utc: str) -> list[dict]:
    return [
        {
            "entity": "t",
            "status": "ok",
            "run_id": "r",
            "started_at": started_utc,
            "seconds": 0,
        }
    ]


def test_autumn_a_load_at_half_past_midnight_local_counts_for_today():
    # 22:30Z Oct 24 is 00:30 CEST on Oct 25; now is 10:00 CET.
    out = freshness.status(
        {"within_hours": None, "by": "07:00"},
        _ran("2026-10-24T22:30:00+00:00"),
        dt.datetime(2026, 10, 25, 9, 0, tzinfo=Z),
    )
    assert out["status"] == "fresh", out["reasons"]
    # Next due: tomorrow 07:00 CET.
    assert dt.datetime.fromisoformat(out["due_at"]) == dt.datetime(
        2026, 10, 26, 6, 0, tzinfo=Z
    )


def test_the_day_before_autumn_the_next_deadline_is_tomorrows_seven_winter_time():
    # Loaded at 06:00 CEST on Oct 24 (04:00Z); now is noon CEST. Next due is 07:00 CET on Oct 25,
    # not today's 07:00 CEST plus 24 h (which would be 05:00Z).
    out = freshness.status(
        {"within_hours": None, "by": "07:00"},
        _ran("2026-10-24T04:00:00+00:00"),
        dt.datetime(2026, 10, 24, 10, 0, tzinfo=Z),
    )
    assert out["status"] == "fresh", out["reasons"]
    assert dt.datetime.fromisoformat(out["due_at"]) == dt.datetime(
        2026, 10, 25, 6, 0, tzinfo=Z
    )


def test_spring_a_load_at_half_past_eleven_the_night_before_is_not_today():
    # 22:30Z Mar 28 is 23:30 CET on Mar 28; now is 10:00 CEST on Mar 29.
    out = freshness.status(
        {"within_hours": None, "by": "07:00"},
        _ran("2026-03-28T22:30:00+00:00"),
        dt.datetime(2026, 3, 29, 8, 0, tzinfo=Z),
    )
    assert out["status"] == "late"
    assert out["reasons"] == ["not updated today, promised by 07:00"]
    # Due at 07:00 CEST that day.
    assert dt.datetime.fromisoformat(out["due_at"]) == dt.datetime(
        2026, 3, 29, 5, 0, tzinfo=Z
    )


def test_spring_a_by_time_in_the_skipped_hour_falls_due_an_hour_later_like_a_schedule():
    p = {"within_hours": None, "by": "02:30"}
    yesterday = _ran("2026-03-28T12:00:00+00:00")
    # 02:30 doesn't exist on Mar 29: due at 03:30 CEST (01:30Z), where a 02:30 schedule runs too.
    assert next_run(
        {"type": "Daily", "times": ["02:30"]}, dt.datetime(2026, 3, 29, 0, 0)
    ).astimezone(Z) == dt.datetime(2026, 3, 29, 1, 30, tzinfo=Z)
    before = freshness.status(p, yesterday, dt.datetime(2026, 3, 29, 1, 15, tzinfo=Z))
    assert before["status"] == "fresh"
    assert dt.datetime.fromisoformat(before["due_at"]) == dt.datetime(
        2026, 3, 29, 1, 30, tzinfo=Z
    )
    assert (
        freshness.status(p, yesterday, dt.datetime(2026, 3, 29, 1, 45, tzinfo=Z))[
            "status"
        ]
        == "late"
    )


def test_autumn_a_by_time_in_the_repeated_hour_is_its_first_occurrence_like_a_schedule():
    p = {"within_hours": None, "by": "02:30"}
    yesterday = _ran("2026-10-24T12:00:00+00:00")
    # 02:30 happens twice on Oct 25; the first is 02:30 CEST (00:30Z), where a 02:30 schedule runs.
    assert next_run(
        {"type": "Daily", "times": ["02:30"]}, dt.datetime(2026, 10, 25, 0, 0)
    ).astimezone(Z) == dt.datetime(2026, 10, 25, 0, 30, tzinfo=Z)
    before = freshness.status(p, yesterday, dt.datetime(2026, 10, 25, 0, 15, tzinfo=Z))
    assert before["status"] == "fresh"
    assert dt.datetime.fromisoformat(before["due_at"]) == dt.datetime(
        2026, 10, 25, 0, 30, tzinfo=Z
    )
    assert (
        freshness.status(p, yesterday, dt.datetime(2026, 10, 25, 0, 45, tzinfo=Z))[
            "status"
        ]
        == "late"
    )


def test_spring_quiet_hours_end_at_six_summer_time():
    now = dt.datetime(
        2026, 3, 29, 0, 30, tzinfo=Z
    ).astimezone()  # 01:30 CET, as the agent passes it
    end = Quiet.parse("22:00-06:00").until(now, "high")
    assert end == dt.datetime(2026, 3, 29, 4, 0, tzinfo=Z)  # 06:00 CEST
    assert end.astimezone().strftime("%H:%M %Z") == "06:00 CEST"


def test_autumn_quiet_hours_end_at_six_winter_time():
    now = dt.datetime(2026, 10, 24, 23, 30, tzinfo=Z).astimezone()  # 01:30 CEST
    end = Quiet.parse("22:00-06:00").until(now, "high")
    assert end == dt.datetime(2026, 10, 25, 5, 0, tzinfo=Z)  # 06:00 CET
    assert end.astimezone().strftime("%H:%M %Z") == "06:00 CET"


def test_quiet_hours_starting_the_evening_before_a_change_end_at_six_on_the_change_day():
    # 23:00 CET on Mar 28: the end is tomorrow, after the change.
    now = dt.datetime(2026, 3, 28, 22, 0, tzinfo=Z).astimezone()
    assert Quiet.parse("22:00-06:00").until(now, "high") == dt.datetime(
        2026, 3, 29, 4, 0, tzinfo=Z
    )
    # 23:00 CEST on Oct 24.
    now = dt.datetime(2026, 10, 24, 21, 0, tzinfo=Z).astimezone()
    assert Quiet.parse("22:00-06:00").until(now, "high") == dt.datetime(
        2026, 10, 25, 5, 0, tzinfo=Z
    )


def test_quiet_hours_ending_in_the_skipped_hour_end_an_hour_later_like_a_schedule():
    now = dt.datetime(2026, 3, 29, 0, 30, tzinfo=Z).astimezone()  # 01:30 CET
    assert Quiet.parse("01:00-02:30").until(now, "high") == dt.datetime(
        2026, 3, 29, 1, 30, tzinfo=Z
    )  # 03:30 CEST


def test_quiet_hours_given_in_a_fixed_zone_keep_that_zones_clock():
    # A time that isn't this PC's local time (UTC here, Berlin is +01:00) is read on its own clock, as before.
    now = dt.datetime(2026, 3, 29, 1, 30, tzinfo=Z)
    assert Quiet.parse("22:00-06:00").until(now, "high") == dt.datetime(
        2026, 3, 29, 6, 0, tzinfo=Z
    )
