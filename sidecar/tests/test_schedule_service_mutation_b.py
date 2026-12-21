"""Mutation tests for schedule_service.py's local pipeline runs (WR-1009), from
docs/quality/mutation/batch-876.md: a scheduled run that stopped on an unexpected error says why with the
run's last problem, the error itself, not an earlier one."""

from __future__ import annotations

from fabric_desktop.schedule_service import ScheduleMixin

from test_pipeline_runs import Svc, no_network  # noqa: F401 - fixture


class Scheduled(Svc, ScheduleMixin):
    pass


def test_a_run_stopped_by_an_error_is_explained_by_its_last_problem(tmp_path):
    svc = Scheduled(tmp_path)
    svc.pipeline_run_start = lambda **kw: {"ok": True, "run_id": "a1b2c3d4-run"}
    svc.pipeline_run_status = lambda rid, values=True: {
        "state": "failed", "stop_reason": "error", "pipeline": "Load", "activities": [],
        "problems": [{"code": "unknown_mock", "message": "An earlier warning."},
                     {"code": "run_error", "message": "The run stopped on an unexpected error: boom"}]}
    out = svc._run_pipeline_here({"path": "p"})
    assert out == {"status": "failed", "run_id": "a1b2c3d4-run",
                   "message": "Load failed: 0 activities. The run stopped on an unexpected error: boom"}
