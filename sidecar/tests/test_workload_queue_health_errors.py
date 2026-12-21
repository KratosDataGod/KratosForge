"""The queue (workloads/queue.py) and health (workloads/health.py) on input the other tests don't send:
agent status fields of the wrong type or missing, times that can't be read, have no zone, are far off
or sit on a boundary, the same agent in two environments, Fabric jobs and schedules with odd states
or names, and health sources that couldn't be read or answered with junk. Agent status records come
from other machines and schedules from Fabric, so nothing here may stop the list from being built."""

import datetime as dt
import time

import pytest

from fabric_desktop.fabric_run import TERMINAL
from fabric_desktop.workloads.health import assess, findings
from fabric_desktop.workloads.queue import build

UTC = dt.timezone.utc
NOW = dt.datetime(2027, 1, 15, 8, 0, tzinfo=UTC)
SOON = "2027-01-15T09:00:00Z"
OWNED = {"technical_owner": {"value": "dana@contoso.com"}}


def iso(t):
    return t.isoformat().replace("+00:00", "Z")


@pytest.fixture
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


def queue(*records, env="prod", **kw):
    return build({env: list(records)}, [], [], [], {}, NOW, **kw)


def dep(obs=None, run=None, **kw):
    return {
        "env": "dev",
        "env_label": "Dev",
        "location": {"label": "This PC"},
        "observation": obs,
        "latest_run": run,
        **kw,
    }


# ---- queue: agent status records


@pytest.mark.parametrize("name", [None, "", 0])
def test_an_agent_record_without_a_usable_name_adds_no_rows(name):
    assert (
        queue(agent(name, counts={"queued": 2}, schedules=[{"id": "h", "next": SOON}]))
        == []
    )


def test_an_agent_named_by_a_number_is_shown_by_that_number_as_text():
    [row] = queue(agent(42, counts={"queued": 1}))
    assert (
        row["where"] == {"kind": "agent", "name": "42"} and row["owner"] == "42's queue"
    )


@pytest.mark.parametrize(
    "stale_after",
    [
        None,
        "",
        "not a time",
        "2027-01-15T09:00:00",
        99999999999,
        ["2027-01-15T09:00:00Z"],
        iso(NOW),
    ],
    ids=[
        "missing",
        "empty",
        "unreadable",
        "no zone",
        "a number",
        "a list",
        "exactly now",
    ],
)
def test_an_agent_whose_next_report_time_cant_be_read_or_is_now_is_treated_as_not_reporting(
    stale_after,
):
    [row] = queue(agent("etl-01", counts={"queued": 1}, stale_after=stale_after))
    assert row["state"] == "unknown" and row["note"] == "From its last report"


def test_an_agent_that_says_no_state_is_judged_by_its_next_report_time_alone():
    [row] = queue(agent("etl-01", counts={"queued": 1}, state=None))
    assert row["state"] == "queued"


def test_a_running_job_with_no_fields_is_every_table_with_no_start_time_or_source():
    [row] = queue(agent("etl-01", running=[{}]))
    assert (row["state"], row["what"], row["at"], row["started_by"]) == (
        "running",
        "Every table",
        None,
        "",
    )


def test_entities_that_arent_a_list_name_no_tables():
    [run, sched] = queue(
        agent(
            "etl-01",
            running=[{"entities": "gold_sales"}],
            schedules=[{"id": "h", "next": SOON, "entities": "gold_sales"}],
        )
    )
    assert run["what"] == "Every table"
    assert sched["what"] == "Tables not named (an older agent)"


@pytest.mark.parametrize("counts", [None, {}, {"queued": 0}, {"queued": None}])
def test_no_queued_count_or_a_zero_one_adds_no_queued_row(counts):
    assert queue(agent("etl-01", counts=counts)) == []


@pytest.mark.parametrize(
    "nxt",
    [
        "",
        "tomorrow",
        "Z",
        "2027-02-30T00:00:00Z",
        1736928000,
        ["2027-01-15T09:00:00Z"],
        None,
        False,
    ],
    ids=[
        "empty",
        "words",
        "only a zone",
        "no such day",
        "a number",
        "a list",
        "null",
        "false",
    ],
)
def test_a_schedule_whose_next_time_cant_be_read_is_left_out(nxt):
    rec = agent(
        "etl-01", live=False, schedules=[{"id": "h", "next": nxt, "entities": ["x"]}]
    )
    assert queue(rec) == []


def test_a_schedule_time_with_an_offset_is_shown_in_utc_and_judged_by_the_instant():
    rec = agent(
        "etl-01",
        live=False,
        schedules=[
            {"id": "a", "next": "2027-01-15T03:00:00-05:00", "entities": ["x"]},
            {"id": "b", "next": "2027-01-15T10:30:00+02:00", "entities": ["y"]},
        ],
    )
    assert [(r["what"], r["state"], r["at"]) for r in queue(rec)] == [
        ("x", "missed", "2027-01-15T08:00:00Z"),
        ("y", "next", "2027-01-15T08:30:00Z"),
    ]


def test_a_schedule_far_in_the_future_is_outside_the_window_and_doesnt_overflow():
    rec = agent(
        "etl-01",
        schedules=[{"id": "h", "next": "9999-12-31T23:59:59-05:00", "entities": ["x"]}],
    )
    assert queue(rec) == []


def test_a_window_of_zero_hours_still_shows_a_schedule_due_exactly_now():
    rec = agent(
        "etl-01",
        live=False,
        schedules=[{"id": "h", "next": iso(NOW), "entities": ["x"]}],
    )
    [row] = queue(rec, hours=0)
    assert (row["state"], row["at"]) == ("missed", "2027-01-15T08:00:00Z")


def test_a_pc_schedule_with_no_zone_is_read_in_this_pcs_own_zone(away_from_utc):
    local = dt.datetime(2027, 1, 15, 9, 0)
    pc = [
        {
            "id": "p1",
            "next_run": local.isoformat(),
            "target": {"kind": "meta", "env": "dev", "entities": []},
        }
    ]
    [row] = build({}, pc, [], [], {}, NOW, hours=48)
    assert row["at"] == iso(local.astimezone().astimezone(UTC))


def test_the_same_agent_reporting_in_two_environments_has_rows_in_each():
    rows = build(
        {
            "prod": [agent("etl-01", counts={"queued": 1})],
            "test": [agent("etl-01", counts={"queued": 2})],
        },
        [],
        [],
        [],
        {},
        NOW,
    )
    assert sorted((r["env"], r["what"]) for r in rows) == [
        ("prod", "1 job"),
        ("test", "2 jobs"),
    ]


def test_a_shared_schedule_listed_twice_by_one_agent_is_one_row_naming_it_once():
    sched = {"id": "h", "next": SOON, "entities": ["x"], "shared": True}
    [row] = queue(agent("etl-01", schedules=[sched, dict(sched)]))
    assert row["where"]["names"] == ["etl-01"] and row["owner"] == "shared schedule h"


def test_a_schedule_is_shared_only_when_its_record_says_true_not_a_truthy_value():
    sched = {"id": "h", "next": SOON, "entities": ["x"], "shared": "true"}
    rows = queue(agent("etl-01", schedules=[sched]), agent("etl-02", schedules=[sched]))
    assert sorted(r["owner"] for r in rows) == [
        "etl-01's schedule h",
        "etl-02's schedule h",
    ]


# ---- queue: Fabric jobs and schedules


@pytest.mark.parametrize("status", sorted(TERMINAL))
def test_a_fabric_job_in_any_finished_state_is_not_listed(status):
    assert build({}, [], [{"status": status, "name": "nb"}], [], {}, NOW) == []


@pytest.mark.parametrize("status", [None, "", "Paused", "Deduping"])
def test_a_fabric_job_with_a_missing_or_unrecognised_status_is_listed_as_unknown(
    status,
):
    [row] = build({}, [], [{"status": status, "name": "nb"}], [], {}, NOW)
    assert row["state"] == "unknown" and row["owner"] == "Fabric"


def test_a_fabric_job_whose_workspace_id_is_a_number_still_finds_its_environment():
    [row] = build(
        {}, [], [{"status": "NotStarted", "workspace_id": 5}], [], {"5": "prod"}, NOW
    )
    assert (row["state"], row["env"]) == ("queued", "prod")


@pytest.mark.parametrize("enabled", [None, False, 0, ""])
def test_a_fabric_schedule_not_plainly_enabled_or_without_the_field_is_left_out(
    enabled,
):
    scheds = [{"enabled": enabled, "name": "nb"}, {"name": "no field"}]
    assert build({}, [], [], scheds, {}, NOW) == []


def test_rows_with_names_and_start_times_of_the_wrong_type_still_sort():
    runs = [
        {"status": "InProgress", "table": 5, "started_at": 1736928000},
        {"status": "InProgress", "name": "a", "started_at": "2027-01-15T07:00:00Z"},
    ]
    scheds = [{"enabled": True, "name": 7}, {"enabled": True, "name": "a"}]
    rows = build({}, [], runs, scheds, {}, NOW)
    assert [r["state"] for r in rows] == ["running", "running", "next", "next"]
    assert [r["what"] for r in rows[2:]] == [
        7,
        "a",
    ]  # no start time: by name, compared as text


# ---- health


@pytest.mark.parametrize(
    "obs",
    [
        None,
        {},
        [],
        {"state": None},
        {"state": 5},
        {"state": "Live"},
        {"state": "error", "detail": "HTTP 500"},
    ],
    ids=["missing", "empty", "a list", "no state", "a number", "wrong case", "error"],
)
def test_an_observation_that_is_missing_or_junk_is_an_unknown_source_never_a_failure(
    obs,
):
    out = assess({"deployments": [dep(obs)], "owners": OWNED})
    [f] = out["findings"]
    assert (f["level"], f["kind"], f["title"]) == (
        "unknown",
        "telemetry",
        "Dev not observed",
    )
    assert (
        f["next"] == []
        and out["health"] == "unknown"
        and out["readiness"]["state"] == "ready"
    )


@pytest.mark.parametrize(
    "state", ["error", "unauthorized", "offline", "not_found", "throttled"]
)
def test_a_source_that_failed_in_any_way_says_so_and_offers_sign_in_only_when_signed_out(
    state,
):
    [f] = findings(
        {
            "deployments": [dep({"state": state, "detail": "It failed."})],
            "owners": OWNED,
        }
    )
    assert (
        f["level"] == "unknown" and f["evidence"]["state"] == state and f["next"] == []
    )
    assert f["text"] == "It failed. This says nothing about the workload itself."


def test_a_stale_source_with_a_failed_last_run_is_failing_and_says_the_source_is_old():
    out = assess(
        {
            "deployments": [
                dep(
                    {"state": "stale", "collected_at": "2027-01-14T08:00:00Z"},
                    {"state": "failed"},
                )
            ],
            "owners": OWNED,
        }
    )
    assert out["health"] == "failing"
    assert [(f["level"], f["kind"]) for f in out["findings"]] == [
        ("failing", "run"),
        ("unknown", "telemetry"),
    ]


def test_a_last_run_of_unknown_status_with_no_native_status_has_empty_text():
    [f] = findings(
        {"deployments": [dep({"state": "live"}, {"state": "unknown"})], "owners": OWNED}
    )
    assert f["level"] == "unknown" and f["text"] == ""


def test_a_run_with_zero_mocked_activities_is_healthy_with_no_finding():
    out = assess(
        {
            "deployments": [dep({"state": "live"}, {"state": "ok", "mocked": 0})],
            "owners": OWNED,
        }
    )
    assert out["health"] == "healthy" and out["findings"] == []


def test_a_failed_run_with_no_listed_actions_offers_open_but_no_retry():
    [f] = findings(
        {
            "deployments": [dep({"state": "live"}, {"state": "failed"}, actions=None)],
            "owners": OWNED,
        }
    )
    assert f["next"] == [{"action": "open_run", "label": "Open run"}]


def test_an_empty_environment_label_falls_back_to_the_locations_label():
    [f] = findings(
        {
            "deployments": [dep({"state": "live"}, {"state": "failed"}, env_label="")],
            "owners": OWNED,
        }
    )
    assert f["title"] == "Last run in This PC failed"


def test_a_freshness_status_in_another_case_is_not_read_as_late():
    out = assess(
        {
            "deployments": [
                dep({"state": "live"}, {"state": "ok"}, freshness={"status": "LATE"})
            ],
            "owners": OWNED,
        }
    )
    assert out["health"] == "healthy" and out["findings"] == []


def test_an_empty_workload_record_is_not_observed_not_deployed_and_unowned():
    out = assess({})
    assert (
        out["health"],
        out["readiness"]["state"],
        out["unowned"],
        out["partial"],
    ) == (
        "unknown",
        "unknown",
        True,
        False,
    )
    assert [f["title"] for f in out["findings"]] == ["No owner"]


def test_an_owner_placeholder_with_no_value_reads_as_no_owner():
    [f] = findings(
        {"deployments": [], "owners": {"team": {"value": "", "placeholder": True}}}
    )
    assert f["title"] == "No owner"
