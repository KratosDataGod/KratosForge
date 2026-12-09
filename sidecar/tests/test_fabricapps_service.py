"""App Studio > Fabric App (WR-775): the engine methods behind the view, and the rule that only a click in the
app installs packages or signs in to Rayfin (Security's condition 4 for Chris's card tap 2026-12-04)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fabric_desktop import audit, fabricapps_service, server
from fabric_desktop.fabricapps import rayfin_project
from fabric_desktop.fabricapps_service import METHODS, READ_ONLY, FabricAppsMixin

from tests.module_time import own_time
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


WS_TEST = "22222222-3333-4444-5555-666666666666"
WS_PROD = "33333333-4444-5555-6666-777777777777"


class DeploySvc(Svc):
    def __init__(self, root, prod=()):
        super().__init__(root, [{"id": WS_TEST, "displayName": "kf_tenant_test", "capacityId": "c", "type": "Workspace"},
                                {"id": WS_PROD, "displayName": "eagle", "capacityId": "c", "type": "Workspace"}])
        self._prod = set(prod)
        self.deployed = []

    def _prod_marked(self, workspace_id):
        return workspace_id in self._prod

    def _fabricapps_cli(self, folder):
        svc = self

        class Cli:
            root = Path(folder)

            def dry_run(self, ws):
                return {"plan": {"status": "ok"}}

            def deploy(self, ws):
                svc.deployed.append(ws)
                return {"result": {"status": "ok"}}
        return Cli()


def test_deploy_runs_only_after_the_workspaces_name_is_typed_exactly(tmp_path):
    svc = DeploySvc(tmp_path)
    svc.fabricapps_dry_run("C:/x", WS_TEST)
    for typed in ("", "KF_TENANT_TEST", "kf_tenant_test ", "eagle"):
        got = svc.fabricapps_deploy("C:/x", WS_TEST, typed)
        assert got == {"needs_confirm": True, "confirm_text": "kf_tenant_test", "done": False}
    assert svc.deployed == []
    got = svc.fabricapps_deploy("C:/x", WS_TEST.upper(), "kf_tenant_test")
    assert got["done"] and got["workspace"] == "kf_tenant_test" and svc.deployed == [WS_TEST]


def test_deploy_refuses_prod_and_workspaces_the_person_cant_see(tmp_path):
    svc = DeploySvc(tmp_path, prod={WS_PROD})
    with pytest.raises(Exception, match="marked Prod"):
        svc.fabricapps_deploy("C:/x", WS_PROD, "eagle")
    with pytest.raises(Exception, match="isn't one you can see"):
        svc.fabricapps_deploy("C:/x", "44444444-5555-6666-7777-888888888888", "x")
    assert svc.deployed == []


def test_deploy_fails_closed_to_any_workspace_but_the_test_one(tmp_path):
    # eagle isn't marked Prod on this PC, and is still refused: only kf_tenant_test is known to be safe
    svc = DeploySvc(tmp_path)
    svc.fabricapps_dry_run("C:/x", WS_PROD)
    for typed in ("", "eagle"):
        with pytest.raises(Exception, match="deploys only to kf_tenant_test"):
            svc.fabricapps_deploy("C:/x", WS_PROD, typed)
    assert svc.deployed == []
    assert fabricapps_service.DEPLOY_WORKSPACES == ("kf_tenant_test",)


def test_deploy_needs_a_recent_dry_run_of_the_same_app_and_workspace(tmp_path, monkeypatch):
    svc = DeploySvc(tmp_path)
    with pytest.raises(Exception, match="Run a dry run for kf_tenant_test first"):
        svc.fabricapps_deploy("C:/x", WS_TEST, "kf_tenant_test")
    svc.fabricapps_dry_run("C:/other", WS_TEST)  # another app's dry run doesn't count
    with pytest.raises(Exception, match="Run a dry run"):
        svc.fabricapps_deploy("C:/x", WS_TEST, "kf_tenant_test")
    svc.fabricapps_dry_run("C:/x", WS_TEST)
    now = fabricapps_service.time.monotonic()
    clock = own_time(monkeypatch, fabricapps_service)
    monkeypatch.setattr(clock, "monotonic", lambda: now + fabricapps_service.DRY_RUN_MINUTES * 60 + 1)
    with pytest.raises(Exception, match="Run a dry run"):
        svc.fabricapps_deploy("C:/x", WS_TEST, "kf_tenant_test")
    monkeypatch.setattr(clock, "monotonic", lambda: now)
    assert svc.fabricapps_deploy("C:/x", WS_TEST, "kf_tenant_test")["done"]
    assert svc.deployed == [WS_TEST]


def test_deploy_is_audited_and_reached_only_from_the_app():
    assert "fabricapps_deploy" in METHODS and audit.audited("fabricapps_deploy")
    allowed = {SIDECAR / "fabricapps_service.py", SIDECAR / "fabricapps" / "rayfin_cli.py"}  # the method, and the driver's docstring
    assert not [p for p in SIDECAR.rglob("*.py") if p not in allowed and "fabricapps_deploy" in p.read_text(encoding="utf-8")]
    assert sorted(p.name for p in UI.glob("*.js") if '"fabricapps_deploy"' in p.read_text(encoding="utf-8")) == ["appstudio-fabric.js"]
