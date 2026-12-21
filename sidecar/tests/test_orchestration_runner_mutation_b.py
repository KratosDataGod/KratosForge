"""Mutation tests for PipelineRun.end_on_error in orchestration/runner.py (WR-1009), from
docs/quality/mutation/batch-876.md: a run that stops on an unexpected error records how long it ran, to the
millisecond, from its own start, and a run that never started records no time at all."""

from __future__ import annotations

import pytest

from fabric_desktop.orchestration import loads
from fabric_desktop.orchestration import runner as R
from fabric_desktop.orchestration.runner import PipelineRun

from tests.module_time import own_time
from test_pipeline_runs import pipeline, wait


@pytest.fixture
def clock(monkeypatch):
    now = {"t": 1000.0}
    monkeypatch.setattr(own_time(monkeypatch, R), "monotonic", lambda: now["t"])
    return now


def test_a_run_that_stops_on_an_error_records_its_own_seconds(clock):
    r = PipelineRun(loads(pipeline(wait("W"))), wait_scale=0)

    def boom(*args, **kwargs):
        clock["t"] = 1002.34567  # 2.34567 s after the run started
        raise RuntimeError("unexpected bug in an adapter")

    r._run_list = boom
    with pytest.raises(RuntimeError) as err:
        r.run()
    r.end_on_error(err.value)
    assert r.state == "failed" and r.stop_reason == "error"
    assert r.seconds == 2.346
    assert r.to_json()["seconds"] == 2.346


def test_a_run_that_never_started_records_no_seconds(clock):
    r = PipelineRun(loads(pipeline(wait("W"))), wait_scale=0)
    r.end_on_error(RuntimeError("it broke before starting"))
    assert r.state == "failed" and r.stop_reason == "error"
    assert r.ended and r.seconds == 0.0
