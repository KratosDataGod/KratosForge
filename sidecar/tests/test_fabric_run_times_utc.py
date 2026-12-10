"""WR-441: Fabric's job-instance endTimeUtc has no zone and 7 fractional digits
(``2026-12-07T21:07:44.8566415``); it is UTC. Read as local time on a PC at UTC-6, a 27 s run
showed as "Took 6h 0m". The run log now stores it with its offset, and every duration reads it as UTC."""

from __future__ import annotations

import datetime as dt
import time

import pytest

from fabric_desktop import costs, timeutil
from fabric_desktop.cloud_service import CloudMixin, _seconds
from fabric_desktop.workloads import inventory

STARTED = "2026-12-07T21:07:17+00:00"  # the app's own time, when it started the job
FABRIC_END = "2026-12-07T21:07:44.8566415"  # Fabric's endTimeUtc: no zone, 7 decimals


@pytest.fixture(autouse=True)
def away_from_utc():
    """Run in a zone that isn't UTC, so reading a time with no zone as local time would show.

    Windows has no time.tzset, so there the test runs in the machine's own zone instead.
    """
    if not hasattr(time, "tzset"):
        yield
        return
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("TZ", "America/Chicago")
        time.tzset()
        yield
    time.tzset()  # back to the process's own TZ, set or not


class Runs(CloudMixin):
    def __init__(self):
        self.audited = []

    def _audit_finished(self, action, reason, seconds, params):
        self.audited.append((action, reason, seconds))


class Fabric:
    def job_instance(self, ws, item, job):
        return {"status": "Completed", "endTimeUtc": FABRIC_END}


def refreshed():
    svc = Runs()
    run = {"job_id": "j1", "workspace_id": "ws1", "item_id": "it1", "status": "InProgress",
           "started_at": STARTED, "finished_at": None}
    assert svc._refresh_fabric_runs(Fabric(), [run]) == set()
    return svc, run


def test_a_fabric_run_ending_with_a_naive_seven_digit_time_took_its_real_seconds():
    svc, run = refreshed()
    assert svc.audited == [("fabric_run_finished", "", 27.857)]
    assert _seconds(STARTED, run["finished_at"]) == 27.857
    assert costs._seconds(STARTED, run["finished_at"]) == pytest.approx(27.856641)
    # Fabric's own value, as older logs kept it, reads the same.
    assert _seconds(STARTED, FABRIC_END) == 27.857
    assert costs._seconds(STARTED, FABRIC_END) == pytest.approx(27.856641)


def test_the_logged_end_time_carries_its_utc_offset():
    _, run = refreshed()
    assert run["finished_at"] == "2026-12-07T21:07:44.856641+00:00"
    assert dt.datetime.fromisoformat(run["finished_at"]).utcoffset() == dt.timedelta(0)


@pytest.mark.parametrize(("value", "out"), [
    (FABRIC_END, "2026-12-07T21:07:44.856641+00:00"),
    ("2026-12-07T21:07:44", "2026-12-07T21:07:44+00:00"),
    ("2026-12-07T21:07:44.8Z", "2026-12-07T21:07:44.800000+00:00"),
    ("2026-12-07T15:07:44.8566415-06:00", "2026-12-07T21:07:44.856641+00:00"),
    (None, None), ("", ""), ("not a time", "not a time"), (5, 5),
])
def test_fabric_iso_writes_a_fabric_time_with_its_offset(value, out):
    assert timeutil.fabric_iso(value) == out


def test_a_fabric_job_in_workloads_carries_its_offsets():
    j = inventory.fabric_job({"id": "i", "startTimeUtc": "2026-12-07T21:07:17.1234567", "endTimeUtc": FABRIC_END})
    assert (j["started_at"], j["ended_at"]) == ("2026-12-07T21:07:17.123456+00:00", "2026-12-07T21:07:44.856641+00:00")
