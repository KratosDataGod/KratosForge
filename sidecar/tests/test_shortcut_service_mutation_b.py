"""Mutation batch 600 (docs/quality/mutation/batch-600.md): shortcut_service.py's request and change times,
the roles read for a shortcut, whose roles are asked for a target that isn't in OneLake, a stored health
detail, an unknown target kind, export notes, undo of a change it can't name, a 409 without a code, and an
environment's copy found by its name. Fabric and the platform are the fakes from test_shortcut_center."""

from __future__ import annotations

import datetime as dt

import pytest

from fabric_desktop import shortcut_service, shortcuts as shortcuts_mod
from fabric_desktop.central.client import LocalPlatform
from fabric_desktop.fabric_api import FabricError

from test_shortcut_center import LH, center_of, svc  # noqa: F401 - svc is the fixture

SRC = {"type": "oneLake", "workspace_id": "ws-dev2", "item_id": "lh-gold-dev", "path": "Tables/dbo/supplier"}
WANTED = {"oneLake": {"workspaceId": "ws-dev2", "itemId": "lh-gold-dev", "path": "Tables/dbo/supplier"}}
KEPT = "supplier was already in LH_Silver, pointing where this request asks, so it was kept"


@pytest.fixture(autouse=True)
def app_data(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))


def test_a_time_without_a_zone_is_utc_and_one_with_a_zone_keeps_it():
    assert shortcut_service._at("2026-11-14T16:01:58") == dt.datetime(2026, 11, 14, 16, 1, 58, tzinfo=dt.timezone.utc)
    two = dt.timezone(dt.timedelta(hours=2))
    at = shortcut_service._at("2026-11-14T16:01:58+02:00")
    assert at is not None and at.utcoffset() == dt.timedelta(hours=2) and at == dt.datetime(2026, 11, 14, 16, 1, 58, tzinfo=two)
    assert shortcut_service._at("not a time") is None


def test_the_roles_read_for_a_lakehouse_are_returned_and_cached(svc, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(shortcut_service.access_mod, "read_roles", lambda fetch: asked.append(1) or (["r1"], "p1"))
    problems: list[str] = []
    cache: dict = {}
    assert svc._sc_roles(svc.api, "ws", "lh", cache, problems) == ["r1"]
    assert svc._sc_roles(svc.api, "ws", "lh", cache, problems) == ["r1"]
    assert asked == [1] and problems == ["p1", "p1"]


def test_a_target_outside_onelake_has_no_roles_asked(svc, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(type(svc), "_sc_assignments", lambda self, ws, cache: asked.append(ws) or [])
    monkeypatch.setattr(type(svc), "_sc_roles", lambda self, api, ws, item, cache, problems: [])
    s = {"host_workspace_id": "ws-dev", "lakehouse_id": "lh-1", "full_path": "Files/raw/x", "target_type": "AdlsGen2",
         "workspace_id": "ws-x", "item_id": "lh-x", "target_path": "Files/y", "name": "x", "path": "Files/raw"}
    out = svc._sc_readers(s, svc.api, {})
    assert asked == ["ws-dev"] and out["partial"] is False


def test_a_stored_health_detail_is_shown(svc, monkeypatch):  # noqa: F811
    rows = center_of(svc)["rows"]
    sid = rows[0]["id"]
    real = LocalPlatform.call

    def call(self, name, **kwargs):
        if name == "list_seen_shortcuts":
            return [{"id": sid, "health": "broken", "health_detail": "the target is gone", "checked_at": "c",
                     "first_seen": "f"}]
        return real(self, name, **kwargs)
    monkeypatch.setattr(LocalPlatform, "call", call)
    row = next(r for r in center_of(svc, refresh=True)["rows"] if r["id"] == sid)
    assert (row["health"], row["health_detail"], row["checked_at"], row["first_seen"]) == (
        "broken", "the target is gone", "c", "f")


def test_an_unknown_target_kind_is_named_as_it_is(svc):  # noqa: F811
    assert svc._sc_new("ws-dev", "Sales Dev", {"type": "someStore"})["target_type"] == "someStore"


def test_an_export_has_a_note_only_for_protected_cells(svc, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(shortcut_service.known_folders, "downloads", lambda: tmp_path / "Downloads")
    center_of(svc)
    assert svc.shortcut_export([LH])["notes"] == []
    svc.api.items["lh-1"].append({"name": "=1+1", "path": "Files",
                                  "target": {"oneLake": {"workspaceId": "ws-x", "itemId": "lh-x", "path": "Files"}}})
    center_of(svc, refresh=True)
    out = svc.shortcut_export([LH])
    assert out["protected"] and len(out["notes"]) == 1


def test_undo_of_a_repoint_with_only_an_after_is_refused(svc, monkeypatch):  # noqa: F811
    real = LocalPlatform.call
    after = {"workspace_id": "ws-dev", "lakehouse_id": "lh-1", "path": "Files/raw", "name": "events", "target": {}}

    def call(self, name, **kwargs):
        if name == "shortcut_changes":
            return [{"id": "c1", "kind": "repointed", "before": None, "after": after, "undoable": True,
                     "workspace_name": "", "lakehouse_name": ""}]
        return real(self, name, **kwargs)
    monkeypatch.setattr(LocalPlatform, "call", call)
    before = [dict(s) for s in svc.api.items["lh-1"]]
    with pytest.raises(ValueError, match="Only an added, removed or repointed shortcut can be undone"):
        svc.shortcut_undo("c1")
    assert svc.api.items["lh-1"] == before


def test_a_409_without_a_code_is_taken_as_already_there(svc, monkeypatch):  # noqa: F811
    monkeypatch.setattr(type(svc), "_sc_make_twins", lambda self, req, why: [])
    real = svc.api.create_shortcut

    def create(ws, item, path, name, target):
        try:
            return real(ws, item, path, name, target)
        except RuntimeError as exc:
            if str(exc).startswith("409"):
                raise FabricError("Conflict", code="Conflict", status=409) from exc
            raise
    svc.api.create_shortcut = create
    req = svc.shortcut_request("ws-dev", "lh-1", "Tables/dbo", "supplier", SRC, "Need suppliers", "LH_Silver", "Sales Dev")
    svc.api.items["lh-1"].append({"name": "supplier", "path": "Tables/dbo", "target": WANTED})
    out = svc.platform_decide(req["id"], True)
    assert out["status"] == "approved" and out["next"] == [KEPT]


def test_an_environments_copy_is_found_by_its_folder_and_name(svc, monkeypatch):  # noqa: F811
    target = shortcuts_mod.target(SRC)
    listed = [{"path": "/Tables/dbo", "name": "other", "target": target}]
    monkeypatch.setattr(type(svc), "_scoped", lambda self, scopes: type("A", (), {
        "list_shortcuts": staticmethod(lambda ws, lh: listed)})())
    p = {"env": "prod", "workspace_id": "ws-p", "lakehouse_id": "lh-p", "source": SRC}
    d = {"where": "Tables/dbo", "name": "supplier"}
    assert svc._sc_twin_there(p, d, "LH_P").startswith("Not made in Prod: LH_P already has a shortcut")
    listed.append({"path": "Tables/dbo/", "name": "supplier", "target": target})
    assert svc._sc_twin_there(p, d, "LH_P") == "Prod already had it in LH_P, pointing at its Prod match, so it was kept"
