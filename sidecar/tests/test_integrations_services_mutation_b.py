"""Mutation batch 591 (docs/quality/mutation/batch-591.md): integrations/services.py's local data projects,
the default page sizes, lineage arguments, a metadata project that can't be read or isn't open, notebook
cell numbers and the wait for an execution. The engine is a stand-in."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from fabric_desktop.integrations import services
from fabric_desktop.integrations.core import CallContext, Caller, IntegrationError
from fabric_desktop.localdata import engine


@pytest.fixture(autouse=True)
def _own_folders(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


def _ctx() -> CallContext:
    return CallContext(Caller("tool-1", "test"))


class _Project:
    def __init__(self, pid: str, catalog: dict | None = None):
        self.id, self.catalog, self.refreshed = pid, catalog or {}, "r"

    def summary(self) -> dict:
        return {"id": self.id, "tables": 2}


class _Store:
    def __init__(self, catalog: dict | None = None):
        self.catalog = catalog

    def list(self):
        return [_Project("a"), _Project("b")]

    def load(self, project: str):
        if project == "missing":
            raise KeyError(project)
        return _Project(project, self.catalog)


def _svc(catalog: dict | None = None, **kw):
    return SimpleNamespace(local_data=SimpleNamespace(store=_Store(catalog)), **kw)


def test_list_local_projects_gives_each_projects_summary():
    assert services.list_local_projects(_svc(), _ctx()) == {"projects": [{"id": "a", "tables": 2},
                                                                           {"id": "b", "tables": 2}]}


def test_a_local_project_that_isnt_there_is_not_found():
    with pytest.raises(IntegrationError) as info:
        services.get_local_tables(_svc(), _ctx(), "missing")
    assert info.value.code == "not_found" and "'missing'" in info.value.message


def test_local_table_history_is_the_engines_answer_for_50_versions(monkeypatch):
    seen = []

    class _Engine:
        def __init__(self, project, store):
            seen.append(project.id)

        def delta_history(self, table, limit):
            return {"table": table, "limit": limit}

    monkeypatch.setattr(engine, "LocalEngine", _Engine)
    assert services.get_local_table_history(_svc(), _ctx(), "p1", "main.t") == {"table": "main.t", "limit": 50}
    assert seen == ["p1"]


def test_local_tables_page_100_from_the_start_and_keep_only_the_fields_there():
    catalog = {f"main.t{i:03}": {"schema": "main", "table": f"t{i:03}", "secret": "x"} for i in range(101)}
    out = services.get_local_tables(_svc(catalog), _ctx(), "p1")
    assert len(out["items"]) == 100 and out["offset"] == 0 and out["next_offset"] == 100 and out["total"] == 101
    assert out["items"][0] == {"schema": "main", "table": "t000", "kind": "file"}
    assert "unreadable" not in out and out["project"] == "p1"
    out = services.get_local_tables(_svc({"main.a": {"table": "a"}, "main.b": [1]}), _ctx(), "p1")
    assert out["unreadable"] == ["main.b"] and out["items"] == [{"table": "a", "kind": "file"}]


class _Meta:
    def __init__(self, project=None, error: Exception | None = None):
        self.project, self.error, self.lineage = project, error, []

    def meta_project(self):
        if self.error:
            raise self.error
        return self.project

    def meta_lineage(self, entity, column):
        self.lineage.append((entity, column))
        return {"entity": entity}

    def meta_runs(self, env, limit):
        return [{"id": f"r{i}", "steps": [1]} for i in range(60)]


def test_lineage_passes_the_column_or_none():
    m = _Meta({"path": "/p"})
    services.get_lineage(m, _ctx(), "e")
    services.get_lineage(m, _ctx(), "e", "c")
    assert m.lineage == [("e", None), ("e", "c")]


def test_lineage_without_an_open_project_is_not_found():
    m = _Meta({})
    with pytest.raises(IntegrationError) as info:
        services.get_lineage(m, _ctx(), "e")
    assert info.value.code == "not_found" and m.lineage == []


def test_project_runs_page_50_without_their_steps():
    out = services.list_project_runs(_Meta({"path": "/p"}), _ctx())
    assert len(out["items"]) == 50 and out["offset"] == 0 and out["env"] == "dev"
    assert out["items"][0] == {"id": "r0"}


def test_a_metadata_project_that_cant_be_read_is_still_listed_with_why():
    svc = _Meta(error=ValueError("bad toml"))
    svc.notebooks = SimpleNamespace(list=lambda: [], load=lambda n: {})
    out = services.list_projects(svc, _ctx())
    assert [p["id"] for p in out["projects"]] == ["notebooks", "metadata"]
    assert "bad toml" in out["projects"][1]["error"]


def test_status_asks_a_sign_in_already_made_with_no_cache_file():
    auth = SimpleNamespace(signed_in_user=lambda: "ana@contoso.com", signed_in_tenant=lambda: "t1")
    out = services.get_status(SimpleNamespace(_auth=auth, auth=auth), _ctx())
    assert out["signed_in"] is True and out["user"] == "ana@contoso.com" and out["tenant"] == "t1"


def test_notebook_cells_are_numbered_from_one():
    nb = {"cells": [{"source": "a"}, {"source": "b"}]}
    svc = SimpleNamespace(notebooks=SimpleNamespace(load=lambda n: nb))
    out = services.get_notebook(svc, _ctx(), "n")
    assert [c["number"] for c in out["cells"]] == [1, 2]


class _Mgr:
    def __init__(self, found=None, rows=()):
        self.found, self.rows = found, list(rows)

    def get(self, execution_id, client_id):
        return self.found

    def list(self, client_id, limit):
        return self.rows


def test_an_execution_is_waited_for_a_second_less_than_the_call_has(monkeypatch):
    waits = []
    found = SimpleNamespace(done=SimpleNamespace(wait=waits.append))
    monkeypatch.setattr(services, "_executions", lambda svc: _Mgr(found))
    monkeypatch.setattr(services, "_view", lambda f: {"id": "e1", "logs": []})
    ctx = _ctx()
    # A fixed remaining time: the real clock can overshoot 59 by a float rounding on Windows.
    monkeypatch.setattr(ctx, "remaining", lambda: 60.0)
    assert services.get_execution_status(None, ctx, "e1", wait_seconds=1000) == {"id": "e1"}
    assert waits == [59.0]


def test_executions_page_50(monkeypatch):
    rows = [{"id": f"e{i}", "target": {}} for i in range(51)]
    monkeypatch.setattr(services, "_executions", lambda svc: _Mgr(rows=rows))
    out = services.list_executions(None, _ctx())
    assert len(out["items"]) == 50 and out["next_offset"] == 50
