"""App Studio's Node.js download (tools.py): what the main tools tests don't walk. The download reports its
progress as it goes; a release's folder entries are made; a release without node.exe is refused; and the folder
such a release left behind is replaced, not merged, by the next good download."""

from __future__ import annotations

import hashlib

import pytest

from fabric_desktop.fabricapps import tools
from tests.test_fabricapps_tools import GOOD, TOP, Resp, Session, _zip, leftovers


@pytest.fixture
def pinned(monkeypatch):
    def pin(body: bytes):
        monkeypatch.setitem(tools.NODE_SHA256, "x64", hashlib.sha256(body).hexdigest())
    return pin


def test_the_download_reports_its_size_as_it_goes(tmp_path, pinned):
    pinned(GOOD)
    seen = []
    tools.download_node(tmp_path, Session(Resp(GOOD)), "x64", progress=seen.append)
    assert seen == sorted(seen) and len(seen) > 1, "one report a chunk, growing"
    assert seen[-1] == len(GOOD)


def test_a_releases_folder_entries_are_made(tmp_path, pinned):
    body = _zip({f"{TOP}/": b"", f"{TOP}/node_modules/": b"", f"{TOP}/node_modules/corepack/": b"", f"{TOP}/node.exe": b"MZ node"})
    pinned(body)
    exe = tools.download_node(tmp_path, Session(Resp(body)), "x64")
    assert exe.read_bytes() == b"MZ node"
    assert (tmp_path / TOP / "node_modules" / "corepack").is_dir()
    assert leftovers(tmp_path) == []


def test_a_release_without_node_exe_is_refused_and_the_next_good_one_replaces_its_folder(tmp_path, pinned):
    empty = _zip({f"{TOP}/README.md": b"no node here", f"{TOP}/stale.txt": b"from the bad release"})
    pinned(empty)
    with pytest.raises(tools.ToolsError, match=r"^The Node\.js download didn't hold node\.exe\. Try again\.$"):
        tools.download_node(tmp_path, Session(Resp(empty)), "x64")
    assert tools.node_exe(tmp_path, "x64") is None and tools.status(tmp_path)["ready"] is False
    pinned(GOOD)
    exe = tools.download_node(tmp_path, Session(Resp(GOOD)), "x64")
    assert exe.read_bytes() == b"MZ node"
    assert not (tmp_path / TOP / "stale.txt").exists(), "nothing of the bad release is left in the folder"
    assert sorted(p.name for p in (tmp_path / TOP).iterdir()) == ["node.exe", "node_modules"]
    assert leftovers(tmp_path) == []
