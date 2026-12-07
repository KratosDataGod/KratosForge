"""notebook_table_versions: the latest Delta version of each table cells read, so the notebook
screen marks a cell stale when one of its tables gets a new version (PB-085, deps.js)."""

import pyarrow as pa
import pytest
from deltalake import DeltaTable, write_deltalake

from fabric_desktop import audit, lakehouse, prove_service
from fabric_desktop.service import Service

LH = {"workspace_id": "ws1", "lakehouse_id": "lh1", "name": "SalesLakehouse"}


def _service(tmp_path, monkeypatch):
    tables = tmp_path / "tables"
    write_deltalake(str(tables / "sales"), pa.table({"id": [1, 2]}))
    write_deltalake(str(tables / "regions"), pa.table({"id": [1]}))
    opened = []

    def open_table(name, record=True):
        opened.append((name, record))
        ref = lakehouse.table_ref(name)
        return DeltaTable(str(tables / ref.table))

    monkeypatch.setattr(lakehouse, "_open_table", open_table)
    service = Service(client_id="x", root=tmp_path)
    service._auth = type("Auth", (), {"storage_token": lambda self: "tok"})()
    service._schema_cache = {LH["lakehouse_id"]: False}
    return service, tables, opened


def test_versions_follow_new_commits_and_reads_are_not_recorded_for_a_replay(tmp_path, monkeypatch):
    service, tables, opened = _service(tmp_path, monkeypatch)
    first = service.notebook_table_versions(LH, ["dbo.sales", "dbo.regions"])
    assert first == {"versions": {"dbo.sales": 0, "dbo.regions": 0}, "problems": {}}
    write_deltalake(str(tables / "sales"), pa.table({"id": [3]}), mode="append")
    after = service.notebook_table_versions(LH, ["dbo.sales", "dbo.regions"])
    assert after["versions"] == {"dbo.sales": 1, "dbo.regions": 0}
    assert all(record is False for _, record in opened)  # checking a version isn't a read a replay bundle keeps


def test_a_missing_table_is_a_problem_beside_the_others_never_a_guess(tmp_path, monkeypatch):
    service, _, _ = _service(tmp_path, monkeypatch)
    out = service.notebook_table_versions(LH, ["dbo.sales", "dbo.gone", "dbo.sales", " "])
    assert out["versions"] == {"dbo.sales": 0}
    assert list(out["problems"]) == ["dbo.gone"]
    assert out["problems"]["dbo.gone"]


def test_nothing_asked_no_lakehouse_and_a_running_replay_open_nothing(tmp_path, monkeypatch):
    service, _, opened = _service(tmp_path, monkeypatch)
    assert service.notebook_table_versions(LH, []) == {"versions": {}, "problems": {}}
    none = service.notebook_table_versions(None, ["dbo.sales"])
    assert none["versions"] == {} and "No lakehouse" in none["problems"]["dbo.sales"]
    monkeypatch.setattr(lakehouse, "proof", object())
    replay = service.notebook_table_versions(LH, ["dbo.sales"])
    assert replay["versions"] == {} and "replay" in replay["problems"]["dbo.sales"]
    assert opened == []


def test_too_many_tables_are_refused_before_any_is_opened(tmp_path, monkeypatch):
    service, _, opened = _service(tmp_path, monkeypatch)
    names = [f"dbo.t{i}" for i in range(prove_service.MAX_VERSION_TABLES + 1)]
    with pytest.raises(ValueError, match="at most"):
        service.notebook_table_versions(LH, names)
    assert opened == []
    service.notebook_table_versions(LH, names[:prove_service.MAX_VERSION_TABLES])  # exactly the limit is checked
    assert len(opened) == prove_service.MAX_VERSION_TABLES


def test_version_checks_are_read_only_for_the_audit_log():
    assert "notebook_table_versions" in audit.READ_ONLY
