"""A local pipeline run says how much of it ran for real (WR-1290): of the activities that ran, how many
ran on this PC and which used a mock, plus those marked inactive. Pass or fail doesn't change. No network
and no Fabric."""

from __future__ import annotations

import socket

import pytest

from fabric_desktop.orchestration import loads
from fabric_desktop.orchestration import runner as R
from fabric_desktop.orchestration.runner import PipelineRun

from test_pipeline_runs import act, fail, pipeline, run, wait


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("local pipeline runs must not open network connections")
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


def copy(name, depends=()):
    return act(name, "Copy", depends)


def test_a_run_with_mocks_says_how_many_ran_for_real_and_names_the_mocked_ones():
    text = pipeline(copy("Ingest orders"), wait("Settle", depends=("Ingest orders",)),
                    act("Refresh model", "RefreshDataflow", ("Settle",)))
    r = run(text, mocks={"Ingest orders": {"output": {"rowsCopied": 3}}, "Refresh model": {}})
    record = r.to_json()
    assert r.state == "succeeded"  # a mock still passes: the count doesn't change pass or fail
    assert record["real"] == {"ran": 3, "real": 1, "mocked": ["Ingest orders", "Refresh model"], "inactive": [], "skipped": 0}
    assert ("1 of 3 activities ran for real on this PC. Mocked, so they didn't run: Ingest orders, Refresh model."
            in record["notes"])
    # Without values (metadata readers) the count is the same.
    assert r.to_json(values=False)["real"] == record["real"]


def test_a_run_with_no_mock_says_all_of_it_ran_for_real():
    record = run(pipeline(wait("A"), wait("B", depends=("A",)))).to_json()
    assert record["real"] == {"ran": 2, "real": 2, "mocked": [], "inactive": [], "skipped": 0}
    assert "2 of 2 activities ran for real on this PC." in record["notes"]
    # The first note is still where the run happened.
    assert record["notes"][0] == "Ran on this PC; no Fabric job was started."


def test_a_failed_mock_still_counts_as_mocked_and_the_run_still_fails():
    r = run(pipeline(copy("Ingest")), mocks={"Ingest": {"status": "Failed", "error": {"message": "no"}}})
    assert r.state == "failed"
    assert r.to_json()["real"] == {"ran": 1, "real": 0, "mocked": ["Ingest"], "inactive": [], "skipped": 0}


def test_a_foreachs_iterations_count_once_and_skipped_steps_dont_count():
    inner = [copy("Each")]
    text = pipeline(act("Loop", "ForEach", items="@createArray(1, 2, 3)", isSequential=True, activities=inner),
                    fail("Only on failure", depends=("Loop",)) | {"dependsOn": [{"activity": "Loop", "dependencyConditions": ["Failed"]}]})
    record = run(text, mocks={"Each": {}}).to_json()
    # Loop ran here; Each ran 3 times, all mocked, and counts once; the step for a failure was skipped.
    assert record["real"] == {"ran": 2, "real": 1, "mocked": ["Each"], "inactive": [], "skipped": 1}
    # The skipped step is counted, so the numbers add up, but not named.
    assert ("1 of 2 activities ran for real on this PC. Mocked, so they didn't run: Each. "
            "Skipped by a condition or not reached: 1.") in record["notes"]


def test_an_inactive_activity_is_named_as_not_run():
    off = wait("Archive", 60) | {"state": "Inactive", "onInactiveMarkAs": "Succeeded"}
    record = run(pipeline(off, wait("On"))).to_json()
    assert record["real"] == {"ran": 1, "real": 1, "mocked": [], "inactive": ["Archive"], "skipped": 0}
    assert ("1 of 1 activity ran for real on this PC. Marked inactive, so they didn't run: Archive."
            in record["notes"])


def test_a_child_pipelines_activities_count_as_the_runs_own():
    child = pipeline(wait("Child A"), wait("Child B", depends=("Child A",)), name="c")
    text = pipeline(wait("First"), act("Run child", "ExecutePipeline", ("First",), pipeline={"referenceName": "c"},
                                       waitOnCompletion=True))
    r = PipelineRun(loads(text), children={"c": child}, wait_scale=0).run()
    assert r.state == "succeeded"
    assert r.to_json()["real"] == {"ran": 4, "real": 4, "mocked": [], "inactive": [], "skipped": 0}
    # A child's mocked and inactive steps are named with the run's own, once each.
    rec = {"name": "Run child", "path": "$/Run child", "executed_by": "adapter",
           "child_run": {"real": {"ran": 3, "real": 1, "mocked": ["Load", "Ingest"], "inactive": ["Old"], "skipped": 2}}}
    own = [{"name": "Ingest", "path": "$/Ingest", "executed_by": "mock"}, rec]
    own.append({"name": "Later", "path": "$/Later", "executed_by": "not_started"})
    assert R._how_real(own) == {"ran": 5, "real": 2, "mocked": ["Ingest", "Load"], "inactive": ["Old"], "skipped": 3}


def test_a_mocked_container_counts_once_and_its_inner_steps_dont():
    inner = [copy("Each")]
    text = pipeline(act("Loop", "ForEach", items="@createArray(1, 2)", activities=inner))
    record = run(text, mocks={"Loop": {}}).to_json()
    assert record["real"] == {"ran": 1, "real": 0, "mocked": ["Loop"], "inactive": [], "skipped": 0}


def test_a_run_where_nothing_ran_says_so():
    assert R.real_note({"ran": 0, "real": 0, "mocked": [], "inactive": [], "skipped": 0}) == "No activity ran."
    assert R.real_note({"ran": 0, "real": 0, "mocked": [], "inactive": ["Off"], "skipped": 0}) == (
        "No activity ran. Marked inactive, so they didn't run: Off.")
