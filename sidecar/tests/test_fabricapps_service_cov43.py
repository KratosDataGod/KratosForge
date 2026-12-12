"""App Studio > Fabric App's engine methods (fabricapps_service.py): the branches the other tests leave. A new app
whose packages don't install, getting the app tools with and without the Rayfin CLI, a trusted project's sign-in
status, how many proposed changes are kept and for how long, and a folder that can't be resolved. The Rayfin CLI,
Node.js and the AI are stand-ins; nothing is downloaded or run, and every name is made up."""

from __future__ import annotations

from pathlib import Path

import pytest

from fabric_desktop import fabricapps_service, http_session
from fabric_desktop.fabricapps import builder, rayfin_cli, tools

from tests.module_time import own_time
from tests.test_fabricapps_service import Svc, app
from tests.test_fabricapps_source_edit import Svc as AskingSvc, _app, sent  # noqa: F401 - sent is a fixture


class Cli:
    """RayfinCli as the methods use it."""

    def __init__(self, root, install=None, status=None):
        self.root, self._install, self._status = Path(root), install, status

    def install(self):
        if isinstance(self._install, Exception):
            raise self._install
        return {}

    def versions(self):
        return {"node": "22.11.0", "git": None, "rayfin": "0.4.1"}

    def login_status(self):
        if isinstance(self._status, Exception):
            raise self._status
        return self._status


def made(monkeypatch, tmp_path):
    folder = tmp_path / "data" / "fabric-apps" / "gifts"
    monkeypatch.setattr(builder, "create", lambda data, troot, name, template: {"folder": str(folder), "name": name})
    return folder


def test_a_new_app_whose_packages_dont_install_is_kept_and_says_why(tmp_path, monkeypatch):
    folder = made(monkeypatch, tmp_path)
    refused = rayfin_cli.CliError("npm couldn't reach the package registry.")
    monkeypatch.setattr(Svc, "_fabricapps_cli", lambda self, f: Cli(f, install=refused))
    got = Svc(tmp_path / "data").fabricapps_create_app("Gifts", "todoapp")
    assert got == {"folder": str(folder), "name": "Gifts", "installed": False,
                   "problem": "npm couldn't reach the package registry."}

    monkeypatch.setattr(Svc, "_fabricapps_cli", lambda self, f: Cli(f))  # the contrast: it installs
    assert Svc(tmp_path / "data").fabricapps_create_app("Gifts", "todoapp")["installed"] is True


@pytest.mark.parametrize("cli_there", [False, True])
def test_getting_the_app_tools_installs_the_cli_only_when_it_isnt_there(tmp_path, monkeypatch, cli_there):
    svc = Svc(tmp_path / "data")
    troot = svc._fabricapps_tools_root()
    asked = []
    monkeypatch.setattr(http_session, "session", lambda: "a session")
    monkeypatch.setattr(tools, "download_node", lambda root, session: asked.append(("node", root, session)) or root / "node.exe")
    monkeypatch.setattr(tools, "install_cli", lambda root, node: asked.append(("cli", root, node)))
    monkeypatch.setattr(tools, "status", lambda root: {"node": True, "rayfin": cli_there})
    got = svc.fabricapps_get_app_tools()
    assert asked[0] == ("node", troot, "a session")
    assert asked[1:] == ([] if cli_there else [("cli", troot, str(troot / "node.exe"))])
    assert got["node"] is True and got["node_version"] == tools.NODE_VERSION and got["cli_version"] == tools.CLI_VERSION


def trusted(monkeypatch):
    class Store:
        def trusted(self, root):
            return True
    monkeypatch.setattr(Svc, "_fabricapps_trust_store", lambda self: Store())


def test_a_trusted_projects_sign_in_status_is_read(tmp_path, monkeypatch):
    trusted(monkeypatch)
    monkeypatch.setattr(Svc, "_fabricapps_cli", lambda self, f: Cli(f, status={"signed_in": True, "identity": "user"}))
    got = Svc(tmp_path / "data").fabricapps_tools(str(app(tmp_path)))
    assert got["signed_in"] is True and got["identity"] == "user" and got["problem"] is None


def test_a_sign_in_status_the_cli_cant_give_is_said_and_the_versions_stay(tmp_path, monkeypatch):
    trusted(monkeypatch)
    refused = rayfin_cli.CliError("The Rayfin CLI's sign-in status reply wasn't the JSON it documents, so it wasn't used.")
    monkeypatch.setattr(Svc, "_fabricapps_cli", lambda self, f: Cli(f, status=refused))
    got = Svc(tmp_path / "data").fabricapps_tools(str(app(tmp_path)))
    assert got["signed_in"] is None and got["problem"] == str(refused) and got["versions"]["rayfin"] == "0.4.1"


def propose(svc, root):
    return svc.fabricapps_change_plan(str(root), "add gifts", send_files=svc.fabricapps_change_files(str(root), "add gifts")["files"])


def test_only_the_newest_proposed_changes_are_kept(tmp_path, sent, monkeypatch):  # noqa: F811
    root = _app(tmp_path)
    svc = AskingSvc(tmp_path)
    clock = [1000.0]
    monkeypatch.setattr(own_time(monkeypatch, fabricapps_service), "monotonic", lambda: clock[0])
    ids = []
    for _ in range(fabricapps_service.MAX_CHANGES + 2):
        clock[0] += 1
        ids.append(propose(svc, root)["change_id"])
    kept = svc._fabricapps_changes()
    assert len(kept) == fabricapps_service.MAX_CHANGES and set(kept) == set(ids[2:])  # the two oldest went


def test_a_change_past_its_hour_goes_when_the_next_one_is_proposed(tmp_path, sent, monkeypatch):  # noqa: F811
    root = _app(tmp_path)
    svc = AskingSvc(tmp_path)
    clock = [1000.0]
    monkeypatch.setattr(own_time(monkeypatch, fabricapps_service), "monotonic", lambda: clock[0])
    old = propose(svc, root)["change_id"]
    clock[0] += fabricapps_service.CHANGE_MINUTES * 60 - 1
    recent = propose(svc, root)["change_id"]
    clock[0] += 2  # the first is now past its hour, the second isn't
    newest = propose(svc, root)["change_id"]
    assert set(svc._fabricapps_changes()) == {recent, newest} and old not in svc._fabricapps_changes()


def test_a_folder_that_cant_be_resolved_is_keyed_as_given(monkeypatch):
    def refused(self, *a, **k):
        raise OSError(1920, "The file cannot be accessed by the system")
    monkeypatch.setattr(Path, "resolve", refused)
    assert fabricapps_service._dry_run_key("C:/Apps/Gifts", "AAAA-1") == (str(Path("C:/Apps/Gifts")).lower(), "aaaa-1")
    assert fabricapps_service._dry_run_key("C:/Apps/Gifts", None)[1] == ""
