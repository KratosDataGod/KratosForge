"""Optimize's app calls (optimize_service.py): what the batch 543 re-score showed no test pinned. Why a
waiting item couldn't go, the seconds a sync records, a write with the policy off, a connection saved
without the schemas flag, the shared tables an older Optimize schema holds, and the queued count of a share
that went through. A local lakehouse folder and fakes only: nothing reaches Fabric or OneLake."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import requests

from fabric_desktop import optimize_service
from fabric_desktop.optimize import outbox as ob
from fabric_desktop.optimize import schema, setup
from fabric_desktop.service import Service
from tests.test_optimize_service import svc  # noqa: F401 - the fixture
from tests.test_optimize_share_analysis import records

WRITE = {"job": "Notebook write to Sales", "mode": "append", "rows": 120, "delta_version": 4, "seconds": 2.5,
         "table_uri": "abfss://w1@onelake.dfs.fabric.microsoft.com/lh-sales/Tables/dbo/orders",
         "finished_at": "2026-10-20T09:00:00Z"}
DROPPED = "Error performing PUT https://x/part-0.parquet: connection reset"


@pytest.fixture(autouse=True)
def _own_home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata-env"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


# ---- why a waiting item couldn't go


@pytest.mark.parametrize(("exc", "reason"), [
    (setup.SchemaMismatch(setup.UPGRADE, setup.CORE), ob.CONFLICT),
    (PermissionError("no"), ob.FAILED),
    (RuntimeError("403 Forbidden"), ob.FAILED),
    (ConnectionError("down"), ob.OFFLINE),
    (TimeoutError("slow"), ob.OFFLINE),
    (requests.Timeout("slow"), ob.OFFLINE),
    (RuntimeError(DROPPED), ob.OFFLINE),
    (RuntimeError("try later"), ob.PENDING),
])
def test_each_failure_is_given_its_reason(exc, reason):
    assert Service._optimize_sync_reason(exc) == reason


# ---- what a sync records


def test_a_sync_records_the_seconds_it_took(monkeypatch):
    seen = []

    class Shared:
        rows_sent, commits = 0, 0

        def record_local_executions(self, rows):
            return len(rows)

        def record_measurements(self, ms):
            seen.extend(ms)

    clock = iter([100.0, 102.5])
    monkeypatch.setattr(optimize_service, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    Service._optimize_send(Shared(), "local_executions", {"rows": [{}]})
    assert {m["metric"]: m["value"] for m in seen}["optimize_sync_seconds"] == 2.5


# ---- writes and the central lakehouse


def test_a_write_with_the_policy_off_says_to_connect_first(svc, tmp_path):  # noqa: F811
    (tmp_path / "policy.json").write_text(json.dumps({"allow_optimize_lakehouse": False}))
    with pytest.raises(ValueError, match="^Connect this PC to an optimization lakehouse first"):
        svc._optimize_write("local_executions", {"rows": []})


def test_the_shared_results_read_a_connection_without_the_schemas_flag_as_having_them(svc):  # noqa: F811
    svc.optimize_create("w1", workspace_name="Platform")
    reg = svc.optimize_registry
    data = reg._load()
    for c in data["connections"]:
        c.pop("schemas", None)
    reg._save(data)
    assert svc._optimize_shared().lake.schemas is True


def _family():
    import polars as pl
    return schema.Family("fdtst_", "Test", [schema.Migration(1, "Create", {
        "event": {"what": pl.String}, "schema_version": schema.TABLES_V1["schema_version"]})])


def test_only_the_shared_tables_of_an_older_optimize_schema_dont_hold_a_family_up(svc, monkeypatch):  # noqa: F811
    svc.optimize_create("w1", workspace_name="Platform")
    fam = _family()
    monkeypatch.setitem(schema.FAMILIES, fam.prefix, fam)
    states = {}
    monkeypatch.setattr(setup, "inspect", lambda lake, family=setup.CORE: {
        "state": states[family.prefix], "message": f"{family.prefix} needs an upgrade."})
    states.update({setup.CORE.prefix: setup.UPGRADE, fam.prefix: setup.READY})
    lake, me = svc.central_family(fam)  # no ask: Optimize's own upgrade is its own step
    assert me is not None
    with pytest.raises(PermissionError, match="needs an upgrade. Confirm"):
        svc.central_family(setup.CORE)  # Optimize itself asks
    states.update({setup.CORE.prefix: setup.READY, fam.prefix: setup.UPGRADE})
    with pytest.raises(PermissionError, match="fdtst_ needs an upgrade. Confirm"):
        svc.central_family(fam)  # the family's own older tables ask


# ---- shares that went through


def test_runs_shared_at_once_say_none_are_queued(svc):  # noqa: F811
    svc.optimize_create("w1", workspace_name="Platform")
    (svc.root / "history.jsonl").write_text(json.dumps(WRITE) + "\n", encoding="utf-8")
    with pytest.raises(PermissionError) as asked:
        svc.optimize_share_local_runs()
    out = svc.optimize_share_local_runs(approve=True, confirm=asked.value.would["confirm"])
    assert out["shared"] == 1 and out["queued"] == 0


def test_an_analysis_shared_at_once_says_none_is_queued(svc):  # noqa: F811
    svc.optimize_create("w1", workspace_name="Platform")
    with pytest.raises(PermissionError) as asked:
        svc._optimize_share_analysis(records(), "this assessment")
    out = svc._optimize_share_analysis(records(), "this assessment", approve=True, confirm=asked.value.would["confirm"])
    assert out["shared"] == 1 and out["queued"] == 0
