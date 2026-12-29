"""A local pipeline run that hits an unexpected error ends as failed (not "running" for good), and a
PC schedule following a run stops waiting once nothing is running it."""

from __future__ import annotations

import json
import threading
import time

from fabric_desktop import schedule_service
from fabric_desktop.orchestration import runner
from fabric_desktop.schedule_service import ScheduleMixin

from test_pipeline_runs import MOCKS, REFERENCE, Svc, finish, pipeline, saved, wait, no_network  # noqa: F401 - fixture


class Scheduled(Svc, ScheduleMixin):
    pass


def _boom(self, *args, **kwargs):
    raise RuntimeError("unexpected bug in an adapter")


def _in_thread(call, limit=10.0):
    out: dict = {}
    t = threading.Thread(target=lambda: out.update(result=call()), daemon=True)
    t.start()
    t.join(limit)
    assert not t.is_alive(), "still waiting on a run that can't end"
    return out["result"]


def test_an_unexpected_error_ends_the_run_as_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.PipelineRun, "_run_list", _boom)
    svc = Svc(tmp_path)
    rid = svc.pipeline_run_start(path=str(REFERENCE), mocks=MOCKS, wait_scale=0)[
        "run_id"
    ]
    record = finish(svc, rid, limit=5.0)
    assert record["state"] == "failed" and record["stop_reason"] == "error"
    assert record["ended"] and record["seconds"] >= 0
    assert any(
        "unexpected bug in an adapter" in p["message"] for p in record["problems"]
    )
    on_disk = saved(tmp_path, rid, limit=5.0)
    assert on_disk["state"] == "failed" and on_disk["stop_reason"] == "error"
    _store, live = svc._runs()
    assert (
        sum(1 for r in live.values() if r.state in ("pending", "running")) == 0
    )  # its slot is free


def test_a_scheduled_run_that_hits_an_unexpected_error_is_a_failed_run(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(runner.PipelineRun, "_run_list", _boom)
    monkeypatch.setattr(schedule_service, "_PIPELINE_POLL", 0.02)
    svc = Scheduled(tmp_path)
    out = _in_thread(
        lambda: svc._run_pipeline_here({"path": str(REFERENCE), "mocks": MOCKS})
    )
    assert out["status"] == "failed" and out["run_id"]
    assert "unexpected bug in an adapter" in out["message"]


def test_the_schedule_stops_waiting_when_no_thread_runs_the_run(tmp_path, monkeypatch):
    # A record that says running for good (whatever left it so): with no run thread, it isn't going.
    monkeypatch.setattr(schedule_service, "_PIPELINE_POLL", 0.01)
    svc = Scheduled(tmp_path)
    svc.pipeline_run_start = lambda **kw: {"ok": True, "run_id": "dead0000-run"}
    svc.pipeline_run_status = lambda rid, values=True: {
        "state": "running",
        "pipeline": "Load",
        "activities": [],
    }
    out = _in_thread(lambda: svc._run_pipeline_here({"path": "p"}))
    assert out["status"] == "failed" and out["run_id"] == "dead0000-run"
    assert "Load" in out["message"]


def test_the_schedule_keeps_waiting_while_the_run_thread_lives(tmp_path, monkeypatch):
    monkeypatch.setattr(schedule_service, "_PIPELINE_POLL", 0.01)
    svc = Scheduled(tmp_path)
    done = threading.Event()
    worker = threading.Thread(
        target=done.wait, name="pipeline-run-live0000-run", daemon=True
    )
    worker.start()
    svc.pipeline_run_start = lambda **kw: {"ok": True, "run_id": "live0000-run"}
    svc.pipeline_run_status = lambda rid, values=True: (
        {
            "state": "succeeded" if done.is_set() else "running",
            "pipeline": "Load",
            "activities": [],
        }
    )
    threading.Timer(0.3, done.set).start()
    started = time.monotonic()
    out = _in_thread(lambda: svc._run_pipeline_here({"path": "p"}))
    assert out["status"] == "ok" and time.monotonic() - started >= 0.25
    json.dumps(out)


def _rec(rid, state):
    return {"id": rid, "name": rid, "type": "Wait", "path": rid, "parent": None, "label": rid, "state": state,
            "status": runner.FABRIC_STATUS[state], "executed_by": "", "started": runner._now() if state != "pending" else "",
            "ended": "", "attempts": 0}


def test_an_unexpected_error_fails_the_running_activity_and_cancels_a_queued_one(tmp_path, monkeypatch):
    def boom_mid_run(self, *args, **kwargs):
        with self._lock:
            self.records.extend([_rec("going", "running"), _rec("queued", "pending"), _rec("done", "succeeded")])
        raise RuntimeError("unexpected bug in an adapter")

    monkeypatch.setattr(runner.PipelineRun, "_run_list", boom_mid_run)
    svc = Svc(tmp_path)
    rid = svc.pipeline_run_start(path=str(REFERENCE), mocks=MOCKS, wait_scale=0)["run_id"]
    record = finish(svc, rid, limit=5.0)
    acts = {a["id"]: a for a in record["activities"] if a["id"] in ("going", "queued", "done")}
    assert (acts["going"]["state"], acts["going"]["status"]) == ("failed", "Failed")
    assert (acts["queued"]["state"], acts["queued"]["status"]) == ("cancelled", "Cancelled")
    assert acts["going"]["ended"] == record["ended"] and acts["queued"]["ended"]
    assert acts["done"]["state"] == "succeeded" and acts["done"]["ended"] == ""  # left as it was


def test_an_error_after_the_run_reached_its_own_end_keeps_that_end(tmp_path, monkeypatch):
    def cancelled_then_boom(self, *args, **kwargs):
        with self._lock:
            self.state, self.stop_reason = "cancelled", "cancelled"
        raise RuntimeError("unexpected bug in an adapter")

    monkeypatch.setattr(runner.PipelineRun, "_run_list", cancelled_then_boom)
    svc = Svc(tmp_path)
    rid = svc.pipeline_run_start(path=str(REFERENCE), mocks=MOCKS, wait_scale=0)["run_id"]
    record = finish(svc, rid, limit=5.0)
    assert (record["state"], record["stop_reason"]) == ("cancelled", "cancelled")
    assert any("unexpected bug in an adapter" in p["message"] for p in record["problems"])


def test_another_live_run_sharing_the_id_prefix_doesnt_keep_a_dead_run_waiting(tmp_path, monkeypatch):
    # Run ids are uuid4s, so two can share their first 8 characters. Only the run's own thread counts.
    monkeypatch.setattr(schedule_service, "_PIPELINE_POLL", 0.01)
    svc = Scheduled(tmp_path)
    live = svc.pipeline_run_start(text=pipeline(wait("W", 30)))["run_id"]
    try:
        dead = live[:8] + "-0000-4000-8000-000000000000"
        svc.pipeline_run_start = lambda **kw: {"ok": True, "run_id": dead}
        svc.pipeline_run_status = lambda rid, values=True: {"state": "running", "pipeline": "Load", "activities": []}
        out = _in_thread(lambda: svc._run_pipeline_here({"path": "p"}), limit=5.0)
        assert out["status"] == "failed" and out["run_id"] == dead
    finally:
        Scheduled.pipeline_run_cancel(svc, live)
