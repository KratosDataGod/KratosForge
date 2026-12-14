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
