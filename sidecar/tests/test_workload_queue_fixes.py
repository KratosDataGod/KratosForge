"""Three bugs the queue error tests found, each fixed with the test that pins it."""

import datetime as dt

import pytest

from fabric_desktop.workloads.queue import build

UTC = dt.timezone.utc
NOW = dt.datetime(2027, 1, 15, 8, 0, tzinfo=UTC)


def iso(t):
    return t.isoformat().replace("+00:00", "Z")


def agent(name, live=True, **kw):
    beat = NOW - (dt.timedelta(seconds=30) if live else dt.timedelta(minutes=20))
    return {
        "kind": "agent_status",
        "agent": name,
        "state": "running",
        "heartbeat_at": iso(beat),
        "stale_after": iso(beat + dt.timedelta(minutes=3)),
        **kw,
    }


# Bug 1: an agent status record (from another machine; read_status only checks it is a dict with
# kind agent_status) whose running/counts/schedules fields have the wrong shape made build() raise,
# so queue_list fails for every source, not just that agent.
@pytest.mark.parametrize(
    "fields",
    [
        {"running": {"entities": ["x"]}},
        {"running": "job-1"},
        {"running": [None]},
        {"running": ["job-1"]},
        {"counts": [1]},
        {"counts": "3"},
        {"schedules": {"id": "h", "next": "2027-01-15T09:00:00Z"}},
        {"schedules": ["h"]},
        {"schedules": [None]},
    ],
)
def test_an_agent_record_with_fields_of_the_wrong_shape_doesnt_stop_the_queue_being_built(
    fields,
):
    good = agent("etl-02", counts={"queued": 1})
    rows = build({"prod": [agent("etl-01", **fields), good]}, [], [], [], {}, NOW)
    assert ("etl-02's queue", "1 job") in [(r["owner"], r["what"]) for r in rows]


# Bug 2: a schedule time at the edge of what datetime can hold made build() raise
# (ValueError "year 0 is out of range" / "year 10000 is out of range" from astimezone() on a time with
# no zone, OverflowError from _iso on a time with an offset).
@pytest.mark.parametrize(
    "nxt", ["0001-01-01T00:00:00", "9999-12-31T23:59:59", "0001-01-01T00:00:00+01:00"]
)
def test_a_schedule_time_at_the_edge_of_the_calendar_doesnt_stop_the_queue_being_built(
    nxt,
):
    rec = agent(
        "etl-01", live=False, schedules=[{"id": "h", "next": nxt, "entities": ["x"]}]
    )
    build(
        {"prod": [rec]}, [], [], [], {}, NOW
    )  # expected: no exception (row left out or shown missed)


# Bug 3: a shared schedule's as_of was the max of the heartbeats compared as text, so a heartbeat
# that isn't a time, or one written with an offset, beat the real latest heartbeat.
@pytest.mark.parametrize(
    "other_beat",
    ["not a time", 5, "2027-01-15T08:59:00+02:00"],
    ids=["words", "a number", "earlier, with offset"],
)
def test_a_shared_schedules_as_of_is_the_latest_readable_heartbeat(other_beat):
    sched = {
        "id": "h",
        "next": "2027-01-15T09:00:00Z",
        "entities": ["x"],
        "shared": True,
    }
    a = agent("a", schedules=[sched], heartbeat_at="2027-01-15T07:59:30Z")
    b = agent("b", schedules=[sched], heartbeat_at=other_beat)
    [row] = build({"prod": [a, b]}, [], [], [], {}, NOW)
    assert row["as_of"] == "2027-01-15T07:59:30Z"
