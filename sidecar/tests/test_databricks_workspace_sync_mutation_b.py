"""engines/databricks_workspace_sync.py paths that mutation testing (batch 562, a re-score of batch 91)
showed no test checked: a get-status reply of the wrong shape, change times sent as digit strings and how
long one may be, a True change time, the state a push keeps for files it doesn't push, and a link to a file
beside it in the folder. The client is a stand-in that answers only the calls the sync makes."""

from __future__ import annotations

import os

import pytest

from fabric_desktop.engines import databricks_workspace_sync as sync

REMOTE = "/Workspace/Users/dev@contoso.com/sales-etl"


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))


class Fake:
    def __init__(self, listing=(), status=None):
        self.listing = list(listing)
        self.status = status
        self.imports = []

    def get(self, path, params):
        assert path == "/api/2.0/workspace/get-status"
        return self.status if self.status is not None else {"object_type": "DIRECTORY"}

    def list(self, path, key, params):
        return self.listing

    def workspace_import(self, body):
        self.imports.append(body)

    def workspace_mkdirs(self, path):
        pass


def _obj(name, modified_at):
    return {"path": f"{REMOTE}/{name}", "object_type": "NOTEBOOK", "modified_at": modified_at}


def test_a_status_reply_that_isnt_an_object_changes_nothing():
    with pytest.raises(sync.SyncError, match="answered in a shape this app can't read"):
        sync.remote_files(Fake(status=["DIRECTORY"]), REMOTE)


@pytest.mark.parametrize("when, read", [("1700000000000", 1700000000000), ("9" * 20, int("9" * 20)), (7, 7)])
def test_a_change_time_of_up_to_twenty_digits_as_text_is_read_as_a_number(when, read):
    found, _ = sync.remote_files(Fake([_obj("daily", when)]), REMOTE)
    assert found == {"daily": {"type": "NOTEBOOK", "modified_at": read}}


@pytest.mark.parametrize("when", ["9" * 21, True, "12a"])
def test_a_change_time_that_cant_be_read_stops_the_compare(when):
    with pytest.raises(sync.SyncError, match="listed daily with a change time this app can't read"):
        sync.remote_files(Fake([_obj("daily", when)]), REMOTE)


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "nb"
    root.mkdir()
    return root.resolve()


def test_a_push_keeps_the_state_of_files_it_doesnt_push(folder):
    (folder / "daily.py").write_text("print(1)\n", encoding="utf-8")
    other = {"hash": "h", "modified_at": 3}
    pair = {"name": "p", "connection": "c", "local": str(folder), "remote": REMOTE, "files": {"other.py": other}}
    out = sync.push(Fake(), pair, ["daily.py"])
    assert [d["file"] for d in out["done"]] == ["daily.py"]
    assert out["files"]["other.py"] == other


def test_a_link_to_a_file_beside_it_isnt_listed(folder):
    (folder / "daily.py").write_text("print(1)\n", encoding="utf-8")
    try:
        os.symlink(folder / "daily.py", folder / "again.py")
    except OSError:
        pytest.skip("no symbolic links here")
    assert sorted(sync.local_files(folder)) == ["daily.py"]
