"""A small store whose file couldn't be read doesn't save over it: reading to show falls back as before,
reading to save refuses, and the file is left exactly as it was.

Each of these read its file, fell back to empty when the read failed for any reason (held open past the
wait, a network folder or drive gone, OneDrive offline), changed the empty copy and saved it: the git
repositories list, telemetry (with a new install id), incident history, control-plane environments,
the Optimize installation (a new installation id) and connections, and the run bundle records. A missing
file is still a new, empty store.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from fabric_desktop import jsonfile, telemetry
from fabric_desktop.controlplane.store import Cache
from fabric_desktop.git_service import GitMixin
from fabric_desktop.optimize.installation import Installation
from fabric_desktop.optimize.registry import Registry
from fabric_desktop.telemetry import Telemetry
from fabric_desktop.workloads.incident_history import Sent


def _held(path: Path) -> PermissionError:
    exc = PermissionError(13, "The process cannot access the file because it is being used by another process",
                          os.fspath(path))
    exc.winerror = 32  # type: ignore[attr-defined]  # what Python sets on Windows
    return exc


def _share_down(path: Path) -> FileNotFoundError:
    exc = FileNotFoundError(2, "The network path was not found", os.fspath(path))
    exc.winerror = 53  # type: ignore[attr-defined]
    return exc


@pytest.fixture
def unreadable(monkeypatch):
    """Paths in it can't be read: each maps to the error a read raises."""
    down: dict[str, OSError] = {}
    real = jsonfile.read_text

    def read_text(path):
        if os.fspath(path) in down:
            raise down[os.fspath(path)]
        return real(path)

    monkeypatch.setattr(jsonfile, "read_text", read_text)
    monkeypatch.setattr(jsonfile, "REPLACE_BACKOFF", 0)
    return down


def _unchanged(path: Path, unreadable: dict[str, OSError], change, show, empty) -> None:
    before = path.read_bytes()
    for make in (_held, _share_down):
        unreadable[os.fspath(path)] = make(path)
        assert show() == empty  # reading to show falls back, as before
        with pytest.raises(OSError):
            change()
        assert path.read_bytes() == before
    del unreadable[os.fspath(path)]


class _Git(GitMixin):
    def __init__(self, root: Path):
        self.root = root


def test_git_repositories(tmp_path, unreadable):
    git = _Git(tmp_path)
    jsonfile.write_json(git.git_repos_file, {"repos": [{"path": str(tmp_path / "a"), "name": "a"}], "current": None})
    _unchanged(git.git_repos_file, unreadable, lambda: git.git_forget(str(tmp_path / "a")),
               lambda: git._git_saved()["repos"], [])


def test_telemetry_keeps_its_install_id(tmp_path, unreadable, monkeypatch):
    usage = Telemetry(tmp_path)
    jsonfile.write_json(usage.path, {"install_id": "kept", "days": {"2026-11-01": {"features": {}, "errors": {}}}})
    monkeypatch.setattr(Telemetry, "enabled", lambda self: True)
    monkeypatch.setattr(telemetry.audit, "audited", lambda method: True)
    _unchanged(usage.path, unreadable, lambda: usage.record("publish", True, 1.0), usage._load, {})
    _unchanged(usage.path, unreadable, usage.new_install_id, usage._load, {})
    assert json.loads(usage.path.read_text(encoding="utf-8"))["install_id"] == "kept"


def test_incident_history(tmp_path, unreadable):
    sent = Sent(tmp_path / "sent.json")
    jsonfile.write_json(sent.path, {"lh-a": ["1", "2"]})
    _unchanged(sent.path, unreadable, lambda: sent.add("lh-b", ["3"]), sent._load, {})


def test_control_plane_environments(tmp_path, unreadable):
    cache = Cache(tmp_path)
    jsonfile.write_json(cache.path, {"active": "a", "environments": {"a": {"environment_id": "a", "name": "A"},
                                                                     "b": {"environment_id": "b", "name": "B"}}})
    _unchanged(cache.path, unreadable, lambda: cache.forget("b"), cache.all, [])


def test_optimize_installation_keeps_its_id(tmp_path, unreadable):
    inst = Installation(tmp_path)
    kept = inst.id
    inst.set_label("Build server")
    _unchanged(inst.path, unreadable, lambda: inst.id, lambda: inst.label, "")
    _unchanged(inst.path, unreadable, lambda: inst.set_label("x"), lambda: inst.label, "")
    assert inst.id == kept and inst.label == "Build server"


def test_optimize_connections(tmp_path, unreadable):
    reg = Registry(tmp_path)
    reg.add({"workspace_id": "w", "lakehouse_id": "a"})
    reg.add({"workspace_id": "w", "lakehouse_id": "b"})
    _unchanged(reg.path, unreadable, lambda: reg.forget("a"), reg.all, [])


def test_a_missing_file_is_still_a_new_store(tmp_path):
    assert jsonfile.read_store(tmp_path / "none.json", {"d": 1}, for_save=True) == {"d": 1}
    Sent(tmp_path / "sent.json").add("lh", ["1"])
    assert json.loads((tmp_path / "sent.json").read_text(encoding="utf-8")) == {"lh": ["1"]}
