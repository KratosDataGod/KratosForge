"""WR-957 (UX): Optimize on the Maintain page says Skipped, not Failed, for a table it started nothing on because
another run has it (on this PC or in Fabric) or its capacity check stopped it. A real error is still Failed."""

from __future__ import annotations

import contextlib

import pytest

from fabric_desktop import cloud_service, maintenance
from fabric_desktop.leases import LeaseBusy
from fabric_desktop.meta.store import META_LAKEHOUSE, LocalStore

ROW = {"lakehouse": META_LAKEHOUSE, "schema": "meta", "table": "watermarks"}
BUSY = ("meta.watermarks is being optimized, vacuumed or restored by another process on this PC, so nothing was "
        "changed. Try again once the other run has finished.")


def _maintain(store):
    return cloud_service.CloudMixin._maintain(object(), store, [ROW], "dev")  # type: ignore[arg-type]


def test_a_table_another_process_on_this_pc_holds_is_skipped_with_its_plain_message(tmp_path, monkeypatch):
    store = LocalStore(tmp_path)

    @contextlib.contextmanager
    def held(*a, **k):
        raise LeaseBusy(BUSY)
        yield

    monkeypatch.setattr(store, "compaction_lease", held)
    monkeypatch.setattr(maintenance, "compact_local", lambda *a: pytest.fail("compacted a busy table"))
    assert _maintain(store) == [{"table": "meta.watermarks", "status": "Skipped", "busy": True, "message": BUSY}]


def test_a_real_error_is_still_failed(tmp_path, monkeypatch):
    store = LocalStore(tmp_path)

    def broken(*a):
        raise OSError("disk full")

    monkeypatch.setattr(maintenance, "compact_local", broken)
    assert _maintain(store) == [{"table": "meta.watermarks", "status": "Failed", "message": "OSError: disk full"}]


def test_after_a_run_a_busy_table_says_optimize_skipped_and_an_error_says_not_started(monkeypatch):
    """WR-960: run results tell a table nothing was started on ("not_started", the pill Optimize skipped) from one
    an error stopped ("Failed") and one a capacity warning left ("skipped")."""
    from types import SimpleNamespace

    from fabric_desktop.meta.store import OneLakeStore

    jobs = [{"table": "dbo.a", "status": "Skipped", "busy": True, "message": "busy"},
            {"table": "dbo.b", "status": "Failed", "message": "OSError: disk full"},
            {"table": "dbo.c", "status": "Skipped", "warning": True, "message": "warned"},
            {"table": "dbo.d", "status": "NotStarted"}]
    project = SimpleNamespace(entities={n: SimpleNamespace(schema="dbo", table=n) for n in "abcd"})
    svc = SimpleNamespace(_optimize_after_run=lambda p, e: True, _managed_tables=lambda p, include_meta: [],
                          _maintain=lambda store, rows, env: jobs)
    results = [{"entity": n, "status": "ok", "rows_written": 1} for n in "abcd"]
    store = OneLakeStore.__new__(OneLakeStore)
    cloud_service.CloudMixin._after_run(svc, project, "test", store, results)  # type: ignore[arg-type]
    assert [r["maintenance"] for r in results] == ["not_started", "Failed", "skipped", "queued"]



def test_after_a_run_an_error_on_a_warned_row_says_failed_not_capacity_warning():
    """WR-963 (Fourth's #3975 note): a warned row an error stopped (the acceptance couldn't be recorded) maps to
    "Failed", not the calm capacity-warning "skipped". After a run passes no risk ids today, so this pins the
    mapping in case one ever does."""
    from types import SimpleNamespace

    from fabric_desktop.meta.store import OneLakeStore

    jobs = [{"table": "dbo.a", "status": "Failed", "warning": True, "error": True, "message": "couldn't be recorded"}]
    project = SimpleNamespace(entities={"a": SimpleNamespace(schema="dbo", table="a")})
    svc = SimpleNamespace(_optimize_after_run=lambda p, e: True, _managed_tables=lambda p, include_meta: [],
                          _maintain=lambda store, rows, env: jobs)
    results = [{"entity": "a", "status": "ok", "rows_written": 1}]
    cloud_service.CloudMixin._after_run(svc, project, "test", OneLakeStore.__new__(OneLakeStore), results)  # type: ignore[arg-type]
    assert results[0]["maintenance"] == "Failed" and results[0]["maintenance_message"] == "couldn't be recorded"
