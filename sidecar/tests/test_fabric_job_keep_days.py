"""The days of history Fabric's table maintenance job keeps, from Maintain > Optimize and Optimize after a run
(CloudMixin._maintain) and from a run on Fabric capacity (fabric_compute._optimize).

That job keeps history by days only, so each table's days are the longer of its layer's Keep history and its own
delta.deletedFileRetentionDuration (which is never lowered), raised for a commit dated out of step (a writer's
clock) so the job can't delete files a version inside them still reads. A skew past MAX_SKEW_DAYS, or a log that
can't be read, starts no job for that table, with the reason X-ray gives. Tables are real Delta tables in folders;
Fabric is a stand-in that records what it was asked."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pytest
from deltalake import DeltaTable, write_deltalake

from fabric_desktop import fabric_api, fabric_compute, maintenance
from fabric_desktop.cloud_service import CloudMixin
from tests.test_cloud import FolderOneLake
from tests.test_vacuum_retention_boundaries import _config, _own, _stamp

DAY = 24 * 3600
RISING = (50 * DAY, 40 * DAY, DAY)  # dates rising with the versions
SKEWED = (2 * DAY, 40 * DAY, DAY)  # version 1 dated 40 days ago, after version 0 two days ago
TOO_FAR = (2 * DAY, 400 * DAY, DAY)  # past MAX_SKEW_DAYS


def _table(store, table: str, ages: tuple[float, ...]) -> str:
    """dbo.``table`` in LH_Silver: one overwrite per age, commit v dated ``ages[v]`` seconds ago."""
    uri = store.uri("LH_Silver", "dbo", table)
    for i in range(len(ages)):
        write_deltalake(uri, pa.table({"id": [i]}), mode="overwrite")
    for v, age in enumerate(ages):
        _stamp(uri, v, age)
    return uri


def _unreadable(store, table: str) -> str:
    uri = _table(store, table, RISING)
    (Path(uri) / "_delta_log" / f"{2:020d}.json").write_text("not a commit")
    return uri


@pytest.fixture
def store(tmp_path):
    return FolderOneLake(tmp_path / "onelake", "test", ["LH_Silver"])


# ---- Maintain > Optimize, and Optimize after a run

def _maintain(store, tables: dict[str, int]):
    """CloudMixin._maintain over ``tables`` (name: the layer's Keep history days) on a running capacity."""
    jobs = []
    m = SimpleNamespace(
        fabric_jobs=SimpleNamespace(run_table_maintenance=lambda *a, **k: jobs.append((a, k)) or f"job-{a[2]}"),
        _log_fabric_run=lambda r: r | {"status": "NotStarted"}, _maintenance_gate=lambda *a: None)
    rows = [{"lakehouse": "LH_Silver", "schema": "dbo", "table": t, "retention_days": d} for t, d in tables.items()]
    return CloudMixin._maintain(m, store, rows, "test"), jobs


def test_maintain_keeps_the_tables_own_longer_retention_and_never_lowers_it(store):
    uri = _table(store, "orders", RISING)
    _own(uri, "interval 60 days")
    before = _config(uri)
    out, jobs = _maintain(store, {"orders": 7})
    assert [r["status"] for r in out] == ["NotStarted"]
    assert jobs == [(("ws-test", "id-LH_Silver", "orders", "dbo"), {"vacuum_retention": "60.01:00:00"})]
    assert _config(uri) == before  # still 60 days, not lowered to the layer's 7


def test_maintain_keeps_more_days_for_a_commit_dated_out_of_step(store):
    uri = _table(store, "orders", SKEWED)
    out, jobs = _maintain(store, {"orders": 7})
    assert [r["status"] for r in out] == ["NotStarted"]
    assert jobs[0][1] == {"vacuum_retention": "41.01:00:00"}
    assert _config(uri) == maintenance.retention_properties(7)  # the property keeps the layer's days


def test_maintain_starts_no_job_for_a_table_skewed_past_the_bound_and_the_others_go_on(store):
    skewed = _table(store, "orders", TOO_FAR)
    _table(store, "lines", RISING)
    out, jobs = _maintain(store, {"orders": 7, "lines": 7})
    by = {r["table"]: r for r in out}
    assert by["dbo.orders"]["status"] == "Failed" and by["dbo.lines"]["status"] == "NotStarted"
    assert [a[2] for a, _k in jobs] == ["lines"]
    need = maintenance.skew_safe_days(DeltaTable(skewed), 7)
    assert by["dbo.orders"] == {"table": "dbo.orders", "status": "Failed", "message": maintenance.skew_refusal(need)}
    assert "so it would remove nothing" in by["dbo.orders"]["message"] and need > maintenance.MAX_SKEW_DAYS
    assert "delta.deletedFileRetentionDuration" not in _config(skewed)  # the refused table isn't changed


def test_maintain_starts_nothing_for_a_table_whose_log_cant_be_read(store):
    _unreadable(store, "orders")
    _table(store, "lines", RISING)
    out, jobs = _maintain(store, {"orders": 7, "lines": 7})
    by = {r["table"]: r for r in out}
    assert by["dbo.orders"]["status"] == "Failed"
    assert by["dbo.orders"]["message"].startswith("Couldn't read the table's history (")
    assert "Nothing was started" in by["dbo.orders"]["message"]
    assert [a[2] for a, _k in jobs] == ["lines"]


@pytest.mark.parametrize("days", [7, 30])
def test_maintain_sends_an_ordinary_table_the_same_job_as_before(store, days):
    uri = _table(store, "orders", RISING)
    out, jobs = _maintain(store, {"orders": days})
    assert [r["status"] for r in out] == ["NotStarted"]
    assert jobs == [(("ws-test", "id-LH_Silver", "orders", "dbo"), {"vacuum_retention": f"{days}.01:00:00"})]
    assert _config(uri) == maintenance.retention_properties(days)


# ---- a run on Fabric capacity, then its tables' maintenance

def _optimize(store, tables: dict[str, int], monkeypatch):
    """fabric_compute._optimize after a run that wrote ``tables`` (name: its layer's Keep history days)."""
    jobs = []

    class Fabric:
        def __init__(self, token):
            pass

        def run_table_maintenance(self, ws, lh, table, schema=None, **kw):
            jobs.append(((ws, lh, table, schema), kw))
            return "job"

    monkeypatch.setattr(fabric_api, "FabricClient", Fabric)
    project = SimpleNamespace(
        entities={t: SimpleNamespace(layer=t, schema="dbo", table=t) for t in tables},
        layer=lambda name: SimpleNamespace(lakehouse="LH_Silver", retention_days=tables[name]))
    results = [{"entity": t, "status": "ok", "rows_written": 1} for t in tables]
    fabric_compute._optimize(project, {"lakehouse_ids": {"LH_Silver": "lh"}, "workspace_id": "ws"}, results,
                             lambda: "t", store)
    return {r["entity"]: r for r in results}, jobs


def test_a_fabric_run_keeps_the_tables_own_longer_retention(store, monkeypatch):
    uri = _table(store, "orders", RISING)
    _own(uri, "interval 60 days")
    before = _config(uri)
    by, jobs = _optimize(store, {"orders": 7}, monkeypatch)
    assert by["orders"]["maintenance"] == "queued"
    assert jobs == [(("ws", "lh", "orders", "dbo"), {"vacuum_retention": "60.01:00:00"})]
    assert _config(uri) == before


def test_a_fabric_run_keeps_more_days_for_a_commit_dated_out_of_step(store, monkeypatch):
    _table(store, "orders", SKEWED)
    by, jobs = _optimize(store, {"orders": 7}, monkeypatch)
    assert by["orders"]["maintenance"] == "queued" and jobs[0][1] == {"vacuum_retention": "41.01:00:00"}


def test_a_fabric_run_starts_no_job_for_a_table_skewed_past_the_bound_and_the_others_go_on(store, monkeypatch):
    skewed = _table(store, "orders", TOO_FAR)
    _table(store, "lines", RISING)
    by, jobs = _optimize(store, {"orders": 7, "lines": 7}, monkeypatch)
    assert by["orders"]["maintenance"] == "Failed"
    assert by["lines"]["maintenance"] == "queued" and [a[2] for a, _k in jobs] == ["lines"]
    need = maintenance.skew_safe_days(DeltaTable(skewed), 7)
    assert by["orders"]["maintenance_message"] == maintenance.skew_refusal(need)


def test_a_fabric_run_starts_nothing_for_a_table_whose_log_cant_be_read(store, monkeypatch):
    _unreadable(store, "orders")
    _table(store, "lines", RISING)
    by, jobs = _optimize(store, {"orders": 7, "lines": 7}, monkeypatch)
    assert by["orders"]["maintenance"] == "Failed"
    assert by["orders"]["maintenance_message"].startswith("Couldn't read the table's history (")
    assert by["lines"]["maintenance"] == "queued" and [a[2] for a, _k in jobs] == ["lines"]


@pytest.mark.parametrize("days", [7, 30])
def test_a_fabric_run_sends_an_ordinary_table_the_same_job_as_before(store, monkeypatch, days):
    _table(store, "orders", RISING)
    by, jobs = _optimize(store, {"orders": days}, monkeypatch)
    assert by["orders"]["maintenance"] == "queued"
    assert jobs == [(("ws", "lh", "orders", "dbo"), {"vacuum_retention": f"{days}.01:00:00"})]


def test_maintain_says_a_table_not_written_yet_has_nothing_to_optimize_and_the_others_go_on(store):
    _table(store, "lines", RISING)
    out, jobs = _maintain(store, {"orders": 7, "lines": 7})
    by = {r["table"]: r for r in out}
    assert by["dbo.orders"] == {"table": "dbo.orders", "status": "Skipped",  # nothing ran, nothing is wrong (WR-960)
                                "message": "dbo.orders isn't in OneLake yet, so there's nothing to optimize. "
                                           "Load it first, then run Optimize again."}
    assert [a[2] for a, _k in jobs] == ["lines"]
    assert not Path(store.uri("LH_Silver", "dbo", "orders")).exists()  # nothing was made for it


def test_a_history_error_is_named_without_its_credentials():
    exc = OSError("GET https://onelake.dfs.fabric.microsoft.com/ws/lh/Tables/t/_delta_log?sig=SECRETSIG123 failed")
    text = maintenance.history_unreadable(exc)
    assert "SECRETSIG123" not in text and text.startswith("Couldn't read the table's history (OSError: ")


def test_a_fabric_run_refuses_a_layer_keeping_fewer_than_7_days_even_when_the_table_keeps_more(store, monkeypatch):
    uri = _table(store, "orders", RISING)
    _own(uri, "interval 30 days")
    by, jobs = _optimize(store, {"orders": 3}, monkeypatch)
    assert by["orders"]["maintenance"] == "Failed" and jobs == []
    with pytest.raises(Exception) as refused:
        maintenance.check_retention(3)
    assert by["orders"]["maintenance_message"] == str(refused.value)


def test_a_fabric_run_says_a_table_not_in_onelake_yet_has_nothing_to_optimize(store, monkeypatch):
    _table(store, "lines", RISING)
    by, jobs = _optimize(store, {"orders": 7, "lines": 7}, monkeypatch)
    assert by["orders"] == {**by["orders"], "maintenance": "not_started", "maintenance_message":
                            "dbo.orders isn't in OneLake yet, so there's nothing to optimize. Load it first, then "
                            "run Optimize again."}
    assert [a[2] for a, _k in jobs] == ["lines"]


@pytest.mark.parametrize("code, said", [(fabric_api.MAINTENANCE_BUSY, "not_started"), ("Forbidden", "Failed")])
def test_a_fabric_run_says_a_busy_table_was_skipped_and_an_error_didnt_start(store, monkeypatch, code, said):
    """WR-960: another maintenance run on the table started nothing and nothing is wrong (the pill Optimize
    skipped); any other error is still Failed."""
    _table(store, "orders", RISING)

    class Fabric:
        def __init__(self, token):
            pass

        def run_table_maintenance(self, *a, **kw):
            raise fabric_api.FabricError("no start", code)

    monkeypatch.setattr(fabric_api, "FabricClient", Fabric)
    project = SimpleNamespace(entities={"orders": SimpleNamespace(layer="orders", schema="dbo", table="orders")},
                              layer=lambda name: SimpleNamespace(lakehouse="LH_Silver", retention_days=7))
    results = [{"entity": "orders", "status": "ok", "rows_written": 1}]
    fabric_compute._optimize(project, {"lakehouse_ids": {"LH_Silver": "lh"}, "workspace_id": "ws"}, results,
                             lambda: "t", store)
    assert results[0]["maintenance"] == said and results[0]["maintenance_message"] == "no start"
