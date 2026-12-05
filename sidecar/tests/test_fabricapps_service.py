"""App Studio > Fabric App (WR-775): the engine methods behind the view, and the rule that only a click in the
app installs packages or signs in to Rayfin (Security's condition 4 for Chris's card tap 2026-12-04)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fabric_desktop import audit, server
from fabric_desktop.fabricapps import rayfin_project
from fabric_desktop.fabricapps_service import METHODS, READ_ONLY, FabricAppsMixin

from test_fabricapps_import import SANTA  # the santa-tracker layout



class Svc(FabricAppsMixin):
    def __init__(self, root, workspaces=()):
        self.root = str(root)
        self._ws = list(workspaces)

    def list_workspaces(self):
        return self._ws


def app(tmp_path):
    root = tmp_path / "santa"
    (root / "rayfin").mkdir(parents=True)
    (root / "rayfin" / "rayfin.yml").write_text(SANTA, encoding="utf-8")
    return root


def test_methods_are_served_and_reads_are_not_audited():
    assert METHODS <= server.METHODS
    assert READ_ONLY <= audit.READ_ONLY
    assert not (METHODS - READ_ONLY) & audit.READ_ONLY  # trust, install, sign-in and dry runs are audited


def test_open_reads_the_project_and_checks_it_for_the_kind(tmp_path):
    root = app(tmp_path)
    before = sorted(p.name for p in root.rglob("*"))
    svc = Svc(tmp_path / "data")
    got = svc.fabricapps_open(str(root), "pro")
    assert got["folder"] == str(root) and got["manifest"]["workspace_kind"] == "pro"
    assert got["trusted"] is False and got["cli_installed"] is False
    assert not got["preflight"]["ready"]  # functions and a public site need a capacity
    assert svc.fabricapps_open(str(root), "capacity")["preflight"]["ready"]
    assert sorted(p.name for p in root.rglob("*")) == before  # opening changes nothing in the folder


@pytest.mark.parametrize("folder", ["", "   ", None, 3, "relative/path"])
def test_open_refuses_a_missing_or_relative_folder(tmp_path, folder):
    with pytest.raises(ValueError, match="Pick the folder"):
        Svc(tmp_path).fabricapps_open(folder)


def test_open_refuses_an_unknown_kind(tmp_path):
    with pytest.raises(ValueError, match="Choose where"):
        Svc(tmp_path / "data").fabricapps_open(str(app(tmp_path)), "eagle")


def test_trust_needs_a_rayfin_project_and_is_remembered(tmp_path):
    svc = Svc(tmp_path / "data")
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(rayfin_project.ProjectError):
        svc.fabricapps_trust(str(empty))
    assert not svc._fabricapps_trust_store().trusted(empty)
    root = app(tmp_path)
    assert svc.fabricapps_trust(str(root)) == {"trusted": True}
    assert svc.fabricapps_open(str(root))["trusted"] is True
    assert (tmp_path / "data" / "appstudio" / "trusted-projects.json").is_file()


def test_untrusted_project_runs_nothing(tmp_path):
    svc = Svc(tmp_path / "data")
    root = str(app(tmp_path))
    for call in (svc.fabricapps_install, svc.fabricapps_login, lambda f: svc.fabricapps_dry_run(f, "11111111-2222-3333-4444-555555555555")):
        with pytest.raises(Exception, match="Trust this project"):
            call(root)


def test_tools_on_an_untrusted_project_skip_the_cli(tmp_path):
    got = Svc(tmp_path / "data").fabricapps_tools(str(app(tmp_path)))
    assert got["signed_in"] is None and got["versions"]["rayfin"] is None


def test_workspaces_carry_the_kind_preflight_needs(tmp_path):
    rows = [{"id": "b", "displayName": "kf_tenant_test", "capacityId": "c1", "type": "Workspace"},
            {"id": "a", "displayName": "Alpha", "type": "Workspace"},
            {"id": "m", "displayName": "My workspace", "type": "Personal"}, "junk"]
    got = Svc(tmp_path, rows).fabricapps_workspaces()["workspaces"]
    assert got == [{"id": "a", "name": "Alpha", "kind": "pro"}, {"id": "b", "name": "kf_tenant_test", "kind": "capacity"}]


SIDECAR = Path(__file__).resolve().parents[1] / "fabric_desktop"
UI = Path(__file__).resolve().parents[2] / "app" / "ui"


def test_only_a_click_in_the_app_installs_or_signs_in():
    """No MCP capability, local API, AI terminal or other engine code names install or sign-in: the app
    window's call (appstudio-fabric.js, after a button) is the only way in."""
    allowed = {SIDECAR / "fabricapps_service.py"}
    for path in SIDECAR.rglob("*.py"):
        if path in allowed:
            continue
        text = path.read_text(encoding="utf-8")
        assert "fabricapps_install" not in text and "fabricapps_login" not in text, path
        assert not re.search(r"\.(install|login)\(\)", text) or "rayfin" not in text.lower() or path.parent.name == "fabricapps", path
    callers = sorted(p.name for p in UI.glob("*.js") if re.search(r"fabricapps_(install|login)", p.read_text(encoding="utf-8")))
    assert callers == ["appstudio-fabric.js"]
    js = (UI / "appstudio-fabric.js").read_text(encoding="utf-8")
    assert re.search(r'btn\("Install packages", "arrowDownload", \(\) => appStudioFabricRun\("install"\)', js)
    assert re.search(r'btn\("Sign in to Rayfin…", "person", \(\) => appStudioFabricRun\("login"\)', js)
    assert js.count("appStudioFabricRun(") == 3  # its definition and the two buttons


def test_sign_in_wording_never_promises_safety():
    js = (UI / "appstudio-fabric.js").read_text(encoding="utf-8")
    assert "Rayfin's own tool from this project" in js
    assert not re.search(r"\bsafe(ly)?\b", js, re.IGNORECASE)
