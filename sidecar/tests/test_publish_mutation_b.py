"""Kill tests for publish.py (docs/quality/mutation/batch-658.md).

A job whose data file upload keeps dropping is written three times in all, waiting 15 s and then
30 s between tries, and then says the table is as it was. Nothing reaches OneLake: the write is a
stand-in that always drops.
"""

from __future__ import annotations

import pytest

from fabric_desktop import publish as P
from tests.module_time import own_time
from tests.test_publish_edges import DATA_DROPPED, Fabric, Ref, job


def test_a_dropped_upload_is_tried_three_times_in_all_with_waits_of_15_and_30_seconds(tmp_path, monkeypatch):
    lake = tmp_path / "lake" / "orders"
    monkeypatch.setattr(P, "resolve_target", lambda j, fabric: Ref(lake))
    waits: list[float] = []
    monkeypatch.setattr(own_time(monkeypatch, P), "sleep", waits.append)
    tries = []

    def dropping(*a, **k):
        tries.append(1)
        raise OSError(DATA_DROPPED)
    monkeypatch.setattr(P, "publish", dropping)
    with pytest.raises(P.DataUploadDropped):
        P.run_job(job(tmp_path), Fabric(), lambda: "tok", tmp_path / "work", guard=lambda *a: None)
    assert len(tries) == 3 and P.JOB_UPLOAD_ATTEMPTS == 3
    assert waits == [15.0, 30.0]
    assert not lake.exists()
