"""A file that couldn't be reached is never taken for a file that isn't there, so nothing saves over it.

Python reports a network folder that stopped answering (WinError 53 ERROR_BAD_NETPATH, 67
ERROR_BAD_NET_NAME) as FileNotFoundError. jsonfile.read_json, the settings file, the list of local data
projects, the policy file and the data folder's format mark took that for a missing file: the default
was used, and a save that followed (a setting changed, a project added) replaced the whole file with
just the new entry once the share answered again. Now a read out of reach raises the plain message
(file_locks.unavailable) where a save follows, and falls back without saving where none does. These
simulate Windows' errors with ``winerror`` set; real shares on a pilot PC are UNVERIFIED.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from fabric_desktop import app_settings, data_format, jsonfile, server
from fabric_desktop.localdata.projects import ProjectStore

SHARE_DOWN = "stopped answering. Check you're connected to your organization's network (or VPN), then try again."


def _gone(code: int, path: Path) -> FileNotFoundError:
    exc = FileNotFoundError(2, "The network path was not found", os.fspath(path))
    exc.winerror = code  # type: ignore[attr-defined]  # what Python sets on Windows
    return exc


@pytest.fixture
def share_down(monkeypatch):
    """Paths in ``down`` read as a share that stopped answering (WinError 53); the rest as usual."""
    down: dict[str, int] = {}
    real_text, real_bytes = Path.read_text, Path.read_bytes

    def read_text(self, *a, **k):
        if os.fspath(self) in down:
            raise _gone(down[os.fspath(self)], self)
        return real_text(self, *a, **k)

    def read_bytes(self):
        if os.fspath(self) in down:
            raise _gone(down[os.fspath(self)], self)
        return real_bytes(self)

    monkeypatch.setattr(Path, "read_text", read_text)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    return down


@pytest.mark.parametrize("code", [53, 67, 64, 1231])
def test_read_json_raises_for_a_share_that_stopped_answering(tmp_path, share_down, code):
    path = tmp_path / "favorites.json"
    jsonfile.write_json(path, ["a"])
    share_down[os.fspath(path)] = code
    with pytest.raises(OSError) as raised:
        jsonfile.read_json(path, [])
    assert str(raised.value).startswith("favorites.json couldn't be read because the network folder it's in (")
    assert str(raised.value).endswith(SHARE_DOWN)


@pytest.mark.parametrize("code", [None, 2, 3])
def test_read_json_still_gives_the_default_for_a_missing_file(tmp_path, code):
    assert jsonfile.read_json(tmp_path / "none.json", ["default"]) == ["default"]
    if code is not None:
        assert jsonfile.missing(_gone(code, tmp_path / "x"))
    assert not jsonfile.missing(_gone(53, tmp_path / "x"))


@pytest.fixture
def dirs(monkeypatch, tmp_path):
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    for name in ("FABRIC_DESKTOP_CLIENT_ID", "FABRIC_DESKTOP_BUILTIN_CLIENT_ID"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "pd" / "FabricDesktop").mkdir(parents=True)
    return tmp_path


def test_a_settings_save_after_the_share_went_down_doesnt_overwrite_the_file(dirs, share_down):
    path = app_settings.user_path()
    jsonfile.write_json(path, {"theme": "dark", "telemetry": False})
    before = path.read_text(encoding="utf-8")
    share_down[os.fspath(path)] = 53
    assert app_settings._read(path) == {}  # loading still works, on the defaults
    with pytest.raises(OSError, match="network folder it's in"):
        app_settings.save({"show_preview": True})
    del share_down[os.fspath(path)]
    assert path.read_text(encoding="utf-8") == before  # the other settings are all still there


def test_a_settings_save_with_no_file_yet_still_makes_one(dirs):
    app_settings.save({"show_preview": True})
    assert json.loads(app_settings.user_path().read_text(encoding="utf-8")) == {"show_preview": True}


def test_a_policy_file_out_of_reach_isnt_taken_as_removed(dirs, share_down, monkeypatch):
    monkeypatch.setattr(app_settings, "saved_policy_path", lambda: dirs / "la" / "policy-last-good.json")
    policy, saved = app_settings.policy_path(), app_settings.saved_policy_path()
    policy.write_text(json.dumps({"telemetry": False}), encoding="utf-8")
    saved.parent.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps({"telemetry": False}), encoding="utf-8")
    share_down[os.fspath(policy)] = 53
    data, reason, from_copy = app_settings._file_policy()
    assert saved.exists()  # a removed policy's copy is deleted; this one is kept
    assert data == {"telemetry": False} and from_copy
    assert reason and "can't be reached (the network folder or drive it is on isn't answering)" in reason


def test_adding_or_forgetting_a_project_while_the_list_is_out_of_reach_doesnt_drop_the_others(tmp_path, share_down):
    projects = ProjectStore(tmp_path / "local-data")
    projects.create("Sales")
    projects.create("Finance")
    before = projects.index_file.read_text(encoding="utf-8")
    share_down[os.fspath(projects.index_file)] = 53
    assert projects.list() == []  # the list falls back to empty, and nothing is saved
    for change in (lambda: projects.create("Ops"), lambda: projects.forget("sales")):
        with pytest.raises(OSError, match="network folder it's in"):
            change()
    del share_down[os.fspath(projects.index_file)]
    assert projects.index_file.read_text(encoding="utf-8") == before
    assert sorted(p.name for p in projects.list()) == ["Finance", "Sales"]


def test_a_data_folder_out_of_reach_isnt_marked_again(tmp_path, share_down):
    mark = tmp_path / data_format.MARK
    mark.write_text(json.dumps({"format": 99}), encoding="utf-8")  # a newer build's
    share_down[os.fspath(mark)] = 53
    with pytest.raises(OSError) as raised:
        data_format.check(tmp_path)
    del share_down[os.fspath(mark)]
    assert json.loads(mark.read_text(encoding="utf-8")) == {"format": 99}  # not lowered to this build's
    refused = str(server._data_folder_refused(raised.value))
    assert refused.startswith("KratosForge can't open its data folder (")
    assert "data-format.json couldn't be read because the network folder it's in (" in refused
    assert refused.endswith("stopped answering. Check you're connected to your organization's network (or VPN), "
                            "then restart KratosForge.")  # one next step, not "then try again. Then restart"
