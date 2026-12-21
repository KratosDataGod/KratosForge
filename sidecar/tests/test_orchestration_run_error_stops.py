"""A run that stops on an unexpected error stops its running activities first (orchestration/runner.py).

When run() raises (here a thread that won't start, as when a PC is out of threads), the caller ends the run as
failed with end_on_error. An activity already running used to go on after that end: it kept doing its work and
then wrote its own end over the record end_on_error had marked failed. No network and no Fabric."""

from __future__ import annotations

import threading
import time

import pytest

from fabric_desktop.orchestration import loads
from fabric_desktop.orchestration import runner as R
from fabric_desktop.orchestration.runner import PipelineRun

from test_pipeline_runs import pipeline, wait
from tests.module_time import own_module


def test_a_run_that_stops_on_an_error_cancels_and_waits_for_its_running_activities(monkeypatch):
    class Unstartable(threading.Thread):
        def start(self):
            if self.name == "pipeline-Late":
                raise RuntimeError("can't start new thread")
            super().start()
    monkeypatch.setattr(own_module(monkeypatch, R, "threading"), "Thread", Unstartable)
    run = PipelineRun(loads(pipeline(wait("Long", 30), wait("Late"))), wait_scale=1)
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="can't start new thread") as raised:
        run.run()
    # wall clock: Long is cancelled at once rather than waiting out its 30 s
    assert time.monotonic() - started < 10
    assert not [t for t in threading.enumerate() if t.name == "pipeline-Long"]
    run.end_on_error(raised.value)
    rows = {a["name"]: a for a in run.to_json()["activities"]}
    assert run.state == "failed" and run.stop_reason == "error"
    assert rows["Long"]["state"] == "cancelled" and rows["Long"]["ended"]
