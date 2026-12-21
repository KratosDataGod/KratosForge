"""WR-1011: a schedule on this PC that stopped firing (the PC was off, you were signed out, or its task
was turned off outside the app) is said to have missed its latest due time, on Schedules and in Queue,
rather than looking healthy with an old last run and a next run ahead. Task Scheduler is stood in for."""

from __future__ import annotations

import datetime as dt
import json

import pytest

from fabric_desktop import local_schedules
from fabric_desktop.local_schedules import LocalSchedules
from fabric_desktop.workloads import queue


@pytest.fixture(autouse=True)
def _own_app_data(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


class FakeScheduler:
    available = True

    def register(self, schedule, executable, workdir, launcher=None):
        pass

    def unregister(self, schedule_id):
        pass

    def set_enabled(self, schedule_id, enabled):
        pass

    def results(self):
        return {}


NOW = dt.datetime(2026, 12, 19, 12, 0)  # this PC's local time, as listing() takes it
DAILY = {"kind": "daily", "times": ["06:00"]}


def made(tmp_path, schedule=DAILY, created=NOW - dt.timedelta(days=30)):
    """A schedule added at ``created`` (local time)."""
    pcs = LocalSchedules(tmp_path / "app", FakeScheduler(), str(tmp_path / "python.exe"), True)
    s = pcs.add({"kind": "meta", "env": "prod", "entities": ["gold.sales"]}, schedule)
    data = json.loads(pcs.file.read_text(encoding="utf-8"))
    for item in data["schedules"]:
        item["created"] = created.astimezone(dt.timezone.utc).isoformat(timespec="seconds")
        item["config"]["startDateTime"] = created.strftime("%Y-%m-%dT%H:%M:%S")
    pcs.file.write_text(json.dumps(data), encoding="utf-8")
    return pcs, s["id"]


def ran(pcs, sid, started, seconds=120, status="ok"):
    pcs.log_run({"schedule_id": sid, "label": "x", "trigger": "schedule", "started": started.isoformat(),
                 "ended": (started + dt.timedelta(seconds=seconds)).isoformat(), "seconds": seconds, "status": status})


def rows(listing, now=NOW):
    nowu = now.astimezone(dt.timezone.utc)
    return queue.pc_rows(listing, nowu, nowu + dt.timedelta(hours=24))


def test_a_daily_schedule_last_run_four_days_ago_missed_its_latest_due_time(tmp_path):
    pcs, sid = made(tmp_path)
    started = dt.datetime(2026, 12, 15, 6, 0)
    ran(pcs, sid, started)
    row = pcs.listing(NOW)[0]
    assert row["missed"] == {"due": dt.datetime(2026, 12, 19, 6, 0).isoformat(), "since": started.isoformat()}
    assert row["next_run"] == dt.datetime(2026, 12, 20, 6, 0).isoformat()  # still the next one ahead
    out = rows(pcs.listing(NOW))
    missed = [r for r in out if r["state"] == "missed"]
    assert len(missed) == 1
    m = missed[0]
    assert m["at"] == queue._iso(dt.datetime(2026, 12, 19, 6, 0).astimezone())
    assert m["where"] == {"kind": "pc", "name": "This PC"} and m["owner"] == "Windows Task Scheduler"
    assert m["what"] == "gold.sales" and m["env"] == "prod"
    assert set(m) == {"state", "what", "env", "where", "owner", "at", "text", "started_by", "note"}
    assert [r["state"] for r in out] == ["missed", "next"]  # Task Scheduler still starts the next one


def test_a_schedule_that_never_ran_says_since_is_none(tmp_path):
    pcs, _ = made(tmp_path)
    assert pcs.listing(NOW)[0]["missed"] == {"due": dt.datetime(2026, 12, 19, 6, 0).isoformat(), "since": None}


def test_a_schedule_that_ran_at_its_latest_due_time_is_not_missed(tmp_path):
    pcs, sid = made(tmp_path)
    ran(pcs, sid, dt.datetime(2026, 12, 19, 6, 0, 3))
    assert "missed" not in pcs.listing(NOW)[0]
    assert [r["state"] for r in rows(pcs.listing(NOW))] == ["next"]


def test_a_run_started_now_by_hand_covers_the_missed_one(tmp_path):
    pcs, sid = made(tmp_path)
    ran(pcs, sid, dt.datetime(2026, 12, 15, 6, 0))
    ran(pcs, sid, dt.datetime(2026, 12, 19, 11, 0), status="failed")
    assert "missed" not in pcs.listing(NOW)[0]


def test_within_the_grace_period_the_due_run_is_not_missed_yet(tmp_path):
    pcs, sid = made(tmp_path)
    ran(pcs, sid, dt.datetime(2026, 12, 18, 6, 0))
    soon = dt.datetime(2026, 12, 19, 6, 0) + local_schedules.MISSED_GRACE - dt.timedelta(minutes=1)
    assert "missed" not in pcs.listing(soon)[0]
    late = dt.datetime(2026, 12, 19, 6, 0) + local_schedules.MISSED_GRACE + dt.timedelta(minutes=1)
    assert pcs.listing(late)[0]["missed"]["due"] == dt.datetime(2026, 12, 19, 6, 0).isoformat()


def test_a_run_still_going_holds_its_lock_and_is_not_missed(tmp_path):
    pcs, sid = made(tmp_path)
    ran(pcs, sid, dt.datetime(2026, 12, 15, 6, 0))
    (pcs.root / "schedule_locks").mkdir(parents=True)
    (pcs.root / "schedule_locks" / f"{sid}.lock").write_text("{}", encoding="utf-8")
    assert "missed" not in pcs.listing(NOW)[0]


def test_a_run_that_overran_the_due_time_covers_it(tmp_path):
    # Task Scheduler doesn't start a second run while one is going (IgnoreNew): that isn't missed.
    pcs, sid = made(tmp_path, {"kind": "cron", "every_minutes": 60})
    ran(pcs, sid, dt.datetime(2026, 12, 19, 10, 0), seconds=70 * 60)  # going at 11:00, the latest due time
    assert "missed" not in pcs.listing(NOW)[0]
    ran(pcs, sid, dt.datetime(2026, 12, 19, 9, 0), seconds=50 * 60)  # logged last, but the 10:00 run still counts
    assert "missed" not in pcs.listing(NOW)[0]


def test_a_schedule_paused_in_the_app_is_not_missed(tmp_path):
    pcs, sid = made(tmp_path)
    ran(pcs, sid, dt.datetime(2026, 12, 15, 6, 0))
    pcs.set_enabled(sid, False)
    assert "missed" not in pcs.listing(NOW)[0]
    assert rows(pcs.listing(NOW)) == []


def _set_resumed(pcs, sid, at):
    data = json.loads(pcs.file.read_text(encoding="utf-8"))
    for item in data["schedules"]:
        if item["id"] == sid:
            item["resumed"] = at.astimezone(dt.timezone.utc).isoformat(timespec="seconds")
    pcs.file.write_text(json.dumps(data), encoding="utf-8")


def test_a_schedule_resumed_after_a_due_time_that_passed_while_paused_is_not_missed(tmp_path):
    pcs, sid = made(tmp_path)
    ran(pcs, sid, NOW.replace(hour=6) - dt.timedelta(days=1))  # ran yesterday 06:00
    pcs.set_enabled(sid, False)
    pcs.set_enabled(sid, True)  # resumed now: today's 06:00 fell inside the pause
    saved = json.loads(pcs.file.read_text(encoding="utf-8"))["schedules"][0]
    assert saved["enabled"] is True and saved["resumed"]
    _set_resumed(pcs, sid, NOW)  # resumed at 12:00 today, after the 06:00 due time
    assert "missed" not in pcs.listing(NOW)[0]
    assert [r["state"] for r in rows(pcs.listing(NOW))] == ["next"]


def test_a_schedule_resumed_before_its_due_time_still_misses_it(tmp_path):
    pcs, sid = made(tmp_path)
    ran(pcs, sid, dt.datetime(2026, 12, 15, 6, 0))
    pcs.set_enabled(sid, False)
    pcs.set_enabled(sid, True)
    _set_resumed(pcs, sid, dt.datetime(2026, 12, 18, 12, 0))  # resumed yesterday; today's 06:00 didn't run
    assert pcs.listing(NOW)[0]["missed"]["due"] == dt.datetime(2026, 12, 19, 6, 0).isoformat()


def test_resuming_a_schedule_that_was_never_paused_records_nothing(tmp_path):
    pcs, sid = made(tmp_path)
    pcs.set_enabled(sid, True)
    assert "resumed" not in json.loads(pcs.file.read_text(encoding="utf-8"))["schedules"][0]


def test_a_run_that_starts_exactly_at_the_due_time_covers_it(tmp_path):
    pcs, sid = made(tmp_path)
    # Started on the second it was due and logged no end (the engine stopped): its start alone covers it.
    pcs.log_run({"schedule_id": sid, "label": "x", "trigger": "schedule",
                 "started": dt.datetime(2026, 12, 19, 6, 0).isoformat(), "ended": "", "status": "failed"})
    assert "missed" not in pcs.listing(NOW)[0]


def test_since_is_the_latest_start_before_the_missed_due_time(tmp_path):
    pcs, sid = made(tmp_path)
    ran(pcs, sid, dt.datetime(2026, 12, 17, 6, 0))
    ran(pcs, sid, dt.datetime(2026, 12, 15, 6, 0))  # logged last, but older
    assert pcs.listing(NOW)[0]["missed"]["since"] == dt.datetime(2026, 12, 17, 6, 0).isoformat()


def test_a_schedule_created_after_its_latest_due_time_is_not_missed(tmp_path):
    pcs, _ = made(tmp_path, created=dt.datetime(2026, 12, 19, 9, 0))
    assert "missed" not in pcs.listing(NOW)[0]


def test_an_every_few_minutes_schedule_is_judged_on_a_due_time_past_the_grace(tmp_path):
    pcs, sid = made(tmp_path, {"kind": "cron", "every_minutes": 5})
    ran(pcs, sid, NOW - dt.timedelta(hours=3), seconds=30)
    missed = pcs.listing(NOW)[0]["missed"]
    due = dt.datetime.fromisoformat(missed["due"])
    assert NOW - local_schedules.MISSED_GRACE - dt.timedelta(minutes=5) < due <= NOW - local_schedules.MISSED_GRACE
    ran(pcs, sid, NOW - dt.timedelta(minutes=4), seconds=30)
    assert "missed" not in pcs.listing(NOW)[0]


def test_a_weekly_schedule_shows_its_missed_run_though_its_next_is_days_away(tmp_path):
    pcs, sid = made(tmp_path, {"kind": "weekly", "times": ["06:00"], "weekdays": ["Friday"]})
    ran(pcs, sid, dt.datetime(2026, 12, 11, 6, 0))  # Saturday 19 Dec: Friday 18 Dec didn't run
    listing = pcs.listing(NOW)
    assert listing[0]["missed"]["due"] == dt.datetime(2026, 12, 18, 6, 0).isoformat()
    assert [r["state"] for r in rows(listing)] == ["missed"]  # its next run, on the 25th, is past the 24 hours shown
