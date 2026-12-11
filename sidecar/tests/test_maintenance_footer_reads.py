"""WR-691: a one-file table's V-Order footer (WR-677) is read without loading its log again, with the
storage options health was given, and once on a Fabric step's results, which read every footer anyway."""

from __future__ import annotations

import types

import pytest
from deltalake import DeltaTable

from fabric_desktop import maintenance
from test_cloud_service_mutation import GUID_LH, GUID_WS, TokenService
from test_maintenance_one_file_vorder import _one_file


def test_health_given_a_loaded_table_reads_its_footer_without_loading_the_log_again(tmp_path, monkeypatch):
    table = DeltaTable(_one_file(tmp_path, True))
    monkeypatch.setattr(maintenance, "DeltaTable", lambda *a, **k: pytest.fail("loaded the log again"))
    h = maintenance.health(table.table_uri, table=table)
    assert h["files"] == 1 and h["v_ordered"] is True and h["status"] == "healthy"


def test_the_footer_is_read_with_the_storage_options_health_was_given(tmp_path, monkeypatch):
    table = DeltaTable(_one_file(tmp_path, True))
    seen = []
    monkeypatch.setattr(maintenance, "vorder_files", lambda uri, options=None, limit=200, table=None:
                        seen.append((uri, options, limit, table)) or {"files": 1, "checked": 1, "v_ordered": 1})
    options = {"bearer_token": "tok", "use_fabric_endpoint": "true"}
    assert maintenance.health("abfss://ws@onelake/lh/Tables/t", options, table=table)["v_ordered"] is True
    assert seen == [("abfss://ws@onelake/lh/Tables/t", options, 1, table)]


def test_health_told_not_to_read_the_footer_says_what_the_log_says(tmp_path, monkeypatch):
    uri = _one_file(tmp_path, True)
    monkeypatch.setattr(maintenance, "vorder_files", lambda *a, **k: pytest.fail("read a footer"))
    assert maintenance.health(uri, read_footer=False)["v_ordered"] is False


def test_a_fabric_steps_results_read_a_one_file_tables_footer_once(tmp_path, monkeypatch):
    from fabric_desktop import cloud_service

    class Files:
        def __init__(self, token):
            pass

        def read_bytes(self, *a):
            return b"{}"

    s = TokenService(root=tmp_path)
    monkeypatch.setattr(TokenService, "auth", property(lambda self: types.SimpleNamespace(storage_token=lambda: "tok")))
    monkeypatch.setattr(cloud_service, "FileStore", Files)
    monkeypatch.setattr(s, "_schemas_enabled", lambda ws, lh: True, raising=False)
    reads = []
    real = maintenance._footer_v_ordered
    monkeypatch.setattr(maintenance, "_footer_v_ordered", lambda *a: reads.append("health") or real(*a))
    monkeypatch.setattr(maintenance, "DeltaTable", lambda uri, storage_options=None: types.SimpleNamespace(
        get_add_actions=lambda flatten: _Actions(), version=lambda: 0, history=lambda limit=None: []))
    monkeypatch.setattr(cloud_service.maintenance, "vorder_files", lambda uri, opts: reads.append("step") or {
        "files": 1, "checked": 1, "v_ordered": 1})
    s._log_fabric_run({"kind": "Fabric step", "request_id": "r1", "job_id": "j1", "status": "Completed",
                       "workspace_id": GUID_WS, "item_id": "i", "lakehouse_id": GUID_LH, "tables": ["dbo.orders"]})
    (entry,) = s.notebook_fabric_step_result("r1")["tables"]
    assert reads == ["step"] and entry["v_ordered"] is True and entry["files"] == 1


class _Actions:
    """One file's add actions, as get_add_actions gives them."""
    num_rows = 1

    def column(self, name):
        return types.SimpleNamespace(to_pylist=lambda: [123])
