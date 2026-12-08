"""dbutils_local.py paths that mutation testing (batch 556, a re-score of batch 83) showed no test checked:
/Volumes paths in dbutils.fs (the volume itself refused, its files given as file: paths and listed back as
volume paths), path keywords, a copy onto a file that exists, head's truncation note, put's and cp's defaults,
and the 48 KiB task value limit. notebookutils.fs is a stand-in that records its calls."""

from __future__ import annotations

import os
import types

import pytest

from fabric_desktop import databricks_volumes as volumes
from fabric_desktop import dbutils_local


class Entry(types.SimpleNamespace):
    pass


class Fs:
    """notebookutils.fs with one file (``a.txt``, 5 bytes) per folder; it records each call."""

    def __init__(self, listing=None):
        self.calls = []
        self.listing = listing

    def exists(self, path):
        return True

    def ls(self, path):
        self.calls.append(("ls", path))
        if self.listing is not None:
            return self.listing
        name = str(path).rstrip("/").rsplit("/", 1)[-1]
        return [Entry(path=path, name=name, isDir=False, size=5, modificationTime=0)]

    def head(self, path, max_bytes):
        self.calls.append(("head", path, max_bytes))
        return "Hello"[:max_bytes]

    def put(self, path, contents, overwrite):
        self.calls.append(("put", path, overwrite))
        return True

    def cp(self, src, dest, recurse):
        self.calls.append(("cp", src, dest, recurse))
        return True

    def mv(self, src, dest):
        self.calls.append(("mv", src, dest))
        return True

    def rm(self, path, recurse):
        self.calls.append(("rm", path, recurse))
        return True

    def mkdirs(self, dir):  # noqa: A002 - the name dbutils passes
        self.calls.append(("mkdirs", dir))
        return True


@pytest.fixture
def vol(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("USERNAME", "ana")
    volumes.create("default", "v")
    return volumes.local_path("/Volumes/main/default/v")


def test_the_volume_itself_isnt_removed_or_moved(vol):
    fs = dbutils_local._make_fs(Fs())
    with pytest.raises(ValueError, match="is the volume main.default.v itself"):
        fs.rm("/Volumes/main/default/v", True)
    with pytest.raises(ValueError, match="is the volume main.default.v itself"):
        fs.mv("/Volumes/main/default/v", "/Volumes/main/default/v/x")


def test_a_folder_holding_a_link_isnt_moved(vol, tmp_path):
    (vol / "raw").mkdir()
    try:
        os.symlink(tmp_path, vol / "raw" / "out")
    except OSError:
        pytest.skip("no symbolic links here")
    fs = dbutils_local._make_fs(Fs())
    with pytest.raises(ValueError, match="holds a link or junction"):
        fs.mv("/Volumes/main/default/v/raw", "/Volumes/main/default/v/raw2")


def test_a_volume_file_is_given_to_notebookutils_as_its_file_path(vol):
    assert dbutils_local.volume_arg("/Volumes/main/default/v/a.txt") == "file:" + str(vol / "a.txt")
    nbu = Fs()
    dbutils_local._make_fs(nbu).mkdirs(dir="/Volumes/main/default/v/raw")
    assert nbu.calls == [("mkdirs", "file:" + str(vol / "raw"))]


def test_a_path_keyword_is_checked_like_a_path():
    fs = dbutils_local._make_fs(Fs())
    with pytest.raises(ValueError, match="is a DBFS path"):
        fs.mkdirs(dir="/mnt/raw")


def test_a_file_and_a_folder_in_a_volume_list_as_volume_paths(vol):
    f = Entry(path="file:" + str(vol / "a.txt"), name="a.txt", isDir=False, size=5, modificationTime=1)
    d = Entry(path="file:" + str(vol / "raw"), name="raw", isDir=True, size=0, modificationTime=1)
    assert dbutils_local.volume_info(f).path == "dbfs:/Volumes/main/default/v/a.txt"
    assert dbutils_local.volume_info(d).path == "dbfs:/Volumes/main/default/v/raw/"


def test_a_copy_onto_a_file_that_exists_replaces_it_and_doesnt_go_inside():
    nbu = Fs()
    assert dbutils_local._make_fs(nbu).cp("Files/x/a.txt", "Files/y/b.txt") is True
    assert nbu.calls[-1] == ("cp", "Files/x/a.txt", "Files/y/b.txt", False)


def test_a_copy_onto_a_folder_goes_inside():
    two = [Entry(path="p", name=n, isDir=False, size=1, modificationTime=0) for n in ("a", "b")]
    nbu = Fs(listing=two)
    dbutils_local._make_fs(nbu).cp("Files/x/a.txt", "Files/y")
    assert nbu.calls[-1] == ("cp", "Files/x/a.txt", "Files/y/a.txt", False)


def test_head_notes_a_cut_and_reads_no_listing_for_zero_bytes(capsys):
    nbu = Fs()
    fs = dbutils_local._make_fs(nbu)
    assert fs.head("Files/a.txt", 1) == "H"
    assert capsys.readouterr().out == "[Truncated to first 1 bytes]\n"
    nbu.calls.clear()
    assert fs.head("Files/a.txt", 0) == ""
    assert capsys.readouterr().out == "" and nbu.calls == [("head", "Files/a.txt", 0)]


def test_put_doesnt_overwrite_by_default():
    nbu = Fs()
    dbutils_local._make_fs(nbu).put("Files/a.txt", "x")
    assert nbu.calls == [("put", "Files/a.txt", False)]


def test_a_task_value_of_just_over_48_kib_is_refused():
    host = types.SimpleNamespace(tasks=[], task_values={}, notebook_name=lambda: "nb")
    tv = dbutils_local._make_task_values(host)
    tv.set("ok", "x" * (48 * 1024 - 2))  # 48 KiB as JSON, with its quotes
    with pytest.raises(ValueError, match="is 49,153 bytes as JSON"):
        tv.set("big", "x" * (48 * 1024 - 1))
    assert list(host.task_values["nb"]) == ["ok"]
