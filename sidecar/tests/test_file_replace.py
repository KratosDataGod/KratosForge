"""Swapping a finished file into place waits out Windows refusing it while something has the file open.

On Windows, os.replace fails with PermissionError (WinError 5) while a reader, a virus scanner or an
indexer has the old or the new file open, often just after the new file is written. Every such swap
goes through jsonfile.replace, which tries again for about 1.5 s before giving up.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest

from fabric_desktop import jsonfile
from tests.module_time import own_module, own_time

PACKAGE = Path(__file__).resolve().parents[1] / "fabric_desktop"

# Files that call os.replace themselves, each for a reason of its own.
OWN = {
    "jsonfile.py": "the shared helper",
    "leases.py": "retries a shared lease file for longer (_while_shared)",
    "meta/snapshot.py": "moves a whole folder of release files into place",
    # These two run only in an Academy learner's process (kf_learner, academy/learner_pkg.py), which can't
    # import jsonfile; the files are in the exercise's own folder, which nothing else holds open.
    "academy/notebookutils_lab.py": "notebookutils.fs.mv in a learner's exercise folder",
    "academy/pyspark_stream.py": "a stream's checkpoint in a learner's exercise folder",
}


def test_every_swap_into_place_waits_out_a_busy_file():
    bare = []
    for path in sorted(PACKAGE.rglob("*.py")):
        rel = path.relative_to(PACKAGE).as_posix()
        if rel in OWN:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("replace", "rename")
                    and isinstance(node.func.value, ast.Name)):
                continue
            name = node.func.value.id
            # os.replace(a, b), or a temporary file's own Path.replace(b) / rename(b)
            if name == "os" or (len(node.args) == 1 and ("tmp" in name.lower() or "partial" in name.lower())):
                bare.append(f"{rel}:{node.lineno}")
    assert not bare, f"Use jsonfile.write_text or jsonfile.replace, or add the file to OWN with its reason: {bare}"


def test_replace_tries_again_while_windows_refuses_it(tmp_path, monkeypatch):
    src, dst = tmp_path / "new", tmp_path / "old"
    src.write_text("new")
    dst.write_text("old")
    real, calls, waits = os.replace, [], []

    def busy_twice(a, b):
        calls.append(1)
        if len(calls) <= 2:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        real(a, b)

    monkeypatch.setattr(own_module(monkeypatch, jsonfile, "os"), "replace", busy_twice)
    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", waits.append)
    jsonfile.replace(src, dst)
    assert dst.read_text() == "new" and not src.exists()
    assert len(calls) == 3 and waits == [0.05, 0.1]


def test_replace_gives_up_with_the_error_after_about_one_and_a_half_seconds(tmp_path, monkeypatch):
    waits = []

    def busy(a, b):
        raise PermissionError(13, "busy")

    monkeypatch.setattr(own_module(monkeypatch, jsonfile, "os"), "replace", busy)
    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", waits.append)
    with pytest.raises(PermissionError):
        jsonfile.replace(tmp_path / "a", tmp_path / "b")
    assert len(waits) == 5 and 1.5 <= sum(waits) <= 1.6


def test_other_errors_are_not_waited_out(tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", waits.append)
    with pytest.raises(FileNotFoundError):
        jsonfile.replace(tmp_path / "missing", tmp_path / "b")
    assert waits == []


def test_a_local_data_project_is_on_disk_before_it_is_swapped_in(tmp_path, monkeypatch):
    """Projects and their index are written by jsonfile.write_json, so each is fsynced before the swap."""
    from fabric_desktop.localdata import projects
    events: list[str] = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (events.append("fsync"), real_fsync(fd))[1])
    monkeypatch.setattr(os, "replace", lambda a, b: (events.append("replace"), real_replace(a, b))[1])
    store = projects.ProjectStore(tmp_path)
    store._save_index({"p1": str(tmp_path / "p1")})
    assert events == ["fsync", "replace"] and store._index() == {"p1": str(tmp_path / "p1")}


def test_a_notebook_save_waits_out_windows_refusing_the_swap(tmp_path, monkeypatch):
    """A reader or a virus scanner holding the notebook for a moment doesn't fail the save."""
    from fabric_desktop import notebook
    target = tmp_path / "nb.ipynb"
    target.write_text("old")
    real, calls, waits = os.replace, [], []

    def busy_twice(a, b):
        calls.append(1)
        if len(calls) <= 2:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        real(a, b)

    monkeypatch.setattr(os, "replace", busy_twice)
    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", waits.append)
    notebook._write_atomic(target, "new")
    assert target.read_text() == "new" and len(calls) == 3 and len(waits) == 2
    assert [p.name for p in tmp_path.iterdir()] == ["nb.ipynb"]  # no temporary file left


def test_a_notebook_save_is_on_disk_before_it_is_swapped_in(tmp_path, monkeypatch):
    """A power cut right after the swap leaves the old notebook or the new one, never an empty one."""
    from fabric_desktop import notebook
    events: list[str] = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (events.append("fsync"), real_fsync(fd))[1])
    monkeypatch.setattr(os, "replace", lambda a, b: (events.append("replace"), real_replace(a, b))[1])
    notebook._write_atomic(tmp_path / "nb.ipynb", "{}")
    assert events == ["fsync", "replace"] and (tmp_path / "nb.ipynb").read_text() == "{}"


def test_write_text_takes_open_s_newline(tmp_path):
    jsonfile.write_text(tmp_path / "a.txt", "x\ny\n", newline="\r\n")
    assert (tmp_path / "a.txt").read_bytes() == b"x\r\ny\r\n"
    jsonfile.write_text(tmp_path / "b.txt", "x\ny\n", newline="\n")
    assert (tmp_path / "b.txt").read_bytes() == b"x\ny\n"


def test_a_saved_sql_template_keeps_lf_and_is_on_disk_before_it_is_swapped_in(tmp_path, monkeypatch):
    from fabric_desktop.sql_templates_service import SqlTemplatesMixin
    events: list[str] = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (events.append("fsync"), real_fsync(fd))[1])
    monkeypatch.setattr(os, "replace", lambda a, b: (events.append("replace"), real_replace(a, b))[1])
    target = tmp_path / "t.sql"
    target.write_text("old")
    SqlTemplatesMixin._write_over(target, "-- a\nselect 1\n")
    assert events == ["fsync", "replace"] and target.read_bytes() == b"-- a\nselect 1\n"
    assert [p.name for p in tmp_path.iterdir()] == ["t.sql"]


def test_unlink_waits_out_a_brief_hold_then_says_so(tmp_path, monkeypatch):
    from pathlib import Path
    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", lambda s: None)
    target, real, refused = tmp_path / "copy.json", Path.unlink, []
    target.write_text("{}")

    def held(self, missing_ok=False):
        if self == target and len(refused) < limit[0]:
            refused.append(1)
            raise PermissionError(32, "being used by another process")
        return real(self, missing_ok=missing_ok)
    limit = [jsonfile.REPLACE_ATTEMPTS - 1]
    monkeypatch.setattr(Path, "unlink", held)
    jsonfile.unlink(target)  # refused on every try but the last
    assert not target.exists() and len(refused) == jsonfile.REPLACE_ATTEMPTS - 1
    jsonfile.unlink(target)  # already gone: nothing to do
    target.write_text("{}")
    refused.clear()
    limit[0] = jsonfile.REPLACE_ATTEMPTS
    with pytest.raises(PermissionError):
        jsonfile.unlink(target)
    assert target.exists()


def test_rename_tries_again_while_windows_refuses_it_and_never_gives_up_early(tmp_path, monkeypatch):
    src, dst = tmp_path / "Report.ipynb", tmp_path / "Sales report.ipynb"
    src.write_text("{}")
    real, calls, waits = Path.rename, [], []

    def scanned_twice(self, target):
        calls.append(1)
        if len(calls) <= 2:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return real(self, target)

    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", waits.append)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Path, "rename", scanned_twice)
        jsonfile.rename(src, dst)
    assert dst.read_text() == "{}" and not src.exists()
    assert len(calls) == 3 and waits == [0.05, 0.1]


def test_rename_gives_up_after_about_one_and_a_half_seconds_and_other_errors_at_once(tmp_path, monkeypatch):
    waits = []

    def busy(self, target):
        raise PermissionError(13, "busy")

    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", waits.append)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Path, "rename", busy)
        with pytest.raises(PermissionError):
            jsonfile.rename(tmp_path / "a", tmp_path / "b")
    assert len(waits) == 5 and 1.5 <= sum(waits) <= 1.6

    waits.clear()
    with pytest.raises(FileNotFoundError):
        jsonfile.rename(tmp_path / "missing", tmp_path / "b")
    assert waits == [], "a missing file isn't waited for"


def test_renaming_a_notebook_waits_out_a_scanner_on_its_file_and_its_resources(tmp_path, monkeypatch):
    from fabric_desktop import notebook

    folder = tmp_path / "notebooks"
    folder.mkdir()
    (folder / "Old.ipynb").write_text('{"cells": [], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}')
    real, refused = Path.rename, []

    def scanned_once(self, target):
        if self.name not in refused:  # each file or folder is held once, as by a virus scanner
            refused.append(self.name)
            raise PermissionError(13, "being used by another process")
        return real(self, target)

    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", lambda s: None)
    res = folder / "Old.resources"
    if hasattr(notebook, "notebook_resources"):
        res = notebook.notebook_resources.folder_for(folder / "Old.ipynb")
        res.mkdir(parents=True)
        (res / "data.csv").write_text("a\n1\n")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Path, "rename", scanned_once)
        notebook._rename_with_resources(folder / "Old.ipynb", folder / "New.ipynb", "New")
    assert (folder / "New.ipynb").exists() and not (folder / "Old.ipynb").exists()
    assert "Old.ipynb" in refused, "the notebook's file was held once and still renamed"


def test_unlink_names_the_file_when_it_stays_held_and_can_insist_it_was_there(tmp_path, monkeypatch):
    target = tmp_path / "Sales.ipynb"
    target.write_text("{}")

    def held(self, missing_ok=False):
        exc = PermissionError(13, "being used by another process")
        exc.winerror = 32  # ERROR_SHARING_VIOLATION, as Windows sets it
        raise exc

    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", lambda s: None)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Path, "unlink", held)
        with pytest.raises(PermissionError, match="Sales.ipynb couldn't be deleted because"):
            jsonfile.unlink(target)
    assert target.exists()
    with pytest.raises(FileNotFoundError):
        jsonfile.unlink(tmp_path / "gone.sql", missing_ok=False)
    jsonfile.unlink(tmp_path / "gone.sql")  # missing is fine by default


def test_deleting_a_notebook_waits_out_a_scanner_on_its_file(tmp_path, monkeypatch):
    from fabric_desktop import notebook_files
    from fabric_desktop.notebook import NotebookShelf

    shelf = NotebookShelf(tmp_path / "app" / "notebooks")
    notebook_files.create(shelf, "Sales", None, [{"type": "code", "source": "x = 1"}], None, None, None)
    src, real, refused = shelf.folder / "Sales.ipynb", Path.unlink, []
    assert src.exists()

    def scanned_once(self, missing_ok=False):
        if self == src and not refused:
            refused.append(1)
            raise PermissionError(13, "being used by another process")
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", lambda s: None)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Path, "unlink", scanned_once)
        notebook_files.delete(shelf, "Sales", [])
    assert refused and not src.exists()
    assert [r["name"] for r in notebook_files.deleted(shelf)] == ["Sales"]



def test_deleting_a_saved_query_waits_out_a_scanner(tmp_path, monkeypatch):
    from fabric_desktop import sql_queries_service

    path, real, refused = tmp_path / "Sales.sql", Path.unlink, []
    path.write_text("select 1")

    def scanned_once(self, missing_ok=False):
        if self == path and not refused:
            refused.append(1)
            raise PermissionError(13, "being used by another process")
        return real(self, missing_ok=missing_ok)

    class Svc(sql_queries_service.SqlQueriesMixin):
        def _template_file(self, *args):
            return path

    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", lambda s: None)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Path, "unlink", scanned_once)
        assert Svc().sql_query_delete("mine", "Sales.sql")["deleted"]
    assert refused and not path.exists()
