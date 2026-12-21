"""Every change to an activity's record is made under the run's lock (orchestration/runner.py).

to_json reads the records under that lock while the activities' threads are still running. A field a thread
added outside it (output, error, attempts, executed_by) while to_json copied the record was "dictionary
changed size during iteration" (a run polled from the Pipelines page on Windows CI). Here each record is a
dict that notes any change made without the lock held; a full run must note none. No network and no Fabric."""

from __future__ import annotations

import time
from typing import Any

from fabric_desktop.orchestration import loads
from fabric_desktop.orchestration import runner as R
from fabric_desktop.orchestration.activities import default_registry
from fabric_desktop.orchestration.runner import ActivityFailed, PipelineRun

from test_pipeline_runs import act, fail, pipeline, wait


class _Watched(dict):
    """A record that notes each change made while its run's lock isn't held by this thread."""

    run: Any = None
    unlocked: list[str]

    def _check(self, what: str) -> None:
        if self.run is not None and not self.run._lock._is_owned():
            self.unlocked.append(f"{self.get('name')}: {what}")

    def __setitem__(self, key, value):
        self._check(f"set {key}")
        super().__setitem__(key, value)

    def pop(self, key, *default):
        self._check(f"pop {key}")
        return super().pop(key, *default)

    def update(self, *args, **kwargs):
        self._check("update")
        super().update(*args, **kwargs)


def _watched_records(monkeypatch) -> list[str]:
    unlocked: list[str] = []
    real = R.PipelineRun._record

    def record(self, *args, **kwargs):
        rec = real(self, *args, **kwargs)
        watched = _Watched(rec)
        watched.unlocked = unlocked
        with self._lock:
            self.records[next(i for i, r in enumerate(self.records) if r is rec)] = watched
            watched.run = self
        return watched
    monkeypatch.setattr(R.PipelineRun, "_record", record)
    return unlocked


def test_every_change_to_an_activity_record_holds_the_run_s_lock(monkeypatch):
    unlocked = _watched_records(monkeypatch)
    text = pipeline(
        wait("W"),
        act("Ok", "Copy", source={}, sink={}),
        act("Bad", "Copy", source={}, sink={}) | {"policy": {"retry": 1, "retryIntervalInSeconds": 0}},
        fail("F"),
        wait("Off", 60) | {"state": "Inactive", "onInactiveMarkAs": "Skipped"},
    )
    mocks = {"Ok": {"output": {"rows": 1}}, "Bad": {"status": "Failed", "error": {"errorCode": "E9", "message": "no"},
                                                     "output": {"rows": 0}}}
    r = PipelineRun(loads(text), mocks=mocks, wait_scale=0).run()
    rows = {a["name"]: a for a in r.to_json()["activities"]}
    # each kind of change happened: output, error, attempts, executed_by, the final state
    assert rows["Ok"]["output"] == {"rows": 1} and rows["Bad"]["attempts"] == 2 and rows["Bad"]["error"]["errorCode"] == "E9"
    assert rows["F"]["error"]["errorCode"] == "E1" and rows["Off"]["executed_by"] == "inactive"
    assert unlocked == []


def test_the_watch_sees_a_change_made_without_the_lock(monkeypatch):
    unlocked = _watched_records(monkeypatch)
    r = PipelineRun(loads(pipeline(wait("W"))), wait_scale=0)
    rec = r._record(r.pipeline.activities[0], "", None, "succeeded")
    rec["output"] = 1
    assert unlocked == ["W: set output"]


def test_an_until_timeout_and_an_adapter_crash_change_records_under_the_lock(monkeypatch):
    unlocked = _watched_records(monkeypatch)
    adapter = default_registry().get("Wait").adapter

    def fails_after_the_until_s_timeout(activity, ctx):
        time.sleep(1.5)
        raise ActivityFailed("no", "E")
    monkeypatch.setattr(adapter, "execute", fails_after_the_until_s_timeout)
    # stopped by the Until's timeout, not by a failure of its own: the error is dropped and it ends cancelled
    text = pipeline(act("U", "Until", expression="@false", timeout="0.00:00:01", activities=[wait("Late")]))
    rows = {a["name"]: a for a in PipelineRun(loads(text), wait_scale=0).run().to_json()["activities"]}
    assert rows["Late"]["state"] == "cancelled" and "error" not in rows["Late"]

    def crash(activity, ctx):
        raise RuntimeError("bug")
    monkeypatch.setattr(adapter, "execute", crash)
    r = PipelineRun(loads(pipeline(wait("W"))), wait_scale=0).run()
    assert r.to_json()["activities"][0]["error"]["errorCode"] == "LocalAdapterError"
    assert unlocked == []
