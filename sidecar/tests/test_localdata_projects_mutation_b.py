"""The list of local data projects: paths the batch 580 mutation run showed no test pinned
(docs/quality/mutation/batch-580.md). Everything is in tmp_path."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
from pathlib import Path

import pytest

from fabric_desktop import known_folders
from fabric_desktop.localdata import projects as lp
from fabric_desktop.localdata.projects import Project, ProjectStore


@pytest.fixture
def store(tmp_path):
    return ProjectStore(tmp_path / "local-data")


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(data).encode("utf-8"))


@pytest.mark.parametrize(("raw", "why"), [
    ([1, 2], "it holds list, not one JSON object"),
    ({"id": "p", "name": "P", "sources": [1]}, "each of sources is one JSON object"),
    ({"id": "p", "sources": []}, "'name' is missing"),
    ({"id": "p", "name": 3}, "name is int, not str"),
])
def test_a_project_file_that_isnt_one_is_named_with_why(store, tmp_path, raw, why):
    folder = tmp_path / "elsewhere"
    _write(folder / "project.json", raw)
    with pytest.raises(ValueError) as caught:
        store._load(str(folder))
    assert str(caught.value).endswith(f"can be read: {why}")
    assert getattr(caught.value, "damaged_file", False)


def test_a_project_file_nested_too_deeply_says_so(store, tmp_path):
    folder = tmp_path / "deep"
    folder.mkdir()
    (folder / "project.json").write_bytes(b"[" * 200_000 + b"]" * 200_000)
    with pytest.raises(ValueError) as caught:
        store._load(str(folder))
    assert str(caught.value).endswith("can be read: it is nested too deeply")


def test_a_project_in_onedrive_spills_to_this_pcs_temp_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(known_folders, "in_onedrive", lambda path: "OneDrive" in str(path))
    root = tmp_path / "OneDrive" / "p"
    key = hashlib.sha256(os.path.normcase(os.path.abspath(root)).encode("utf-8")).hexdigest()[:16]
    got = Project(id="p", name="P", folder=str(root)).temp_dir
    assert got == Path(tempfile.gettempdir()) / "kratosforge-local" / key / "tmp"
    assert len(got.parent.name) == 16


def test_a_folder_onedrive_would_upload_is_refused_with_the_reason(store, tmp_path, monkeypatch):
    monkeypatch.setattr(known_folders, "onedrive_refusal", lambda target, what: f"No: {what} in OneDrive.")
    with pytest.raises(ValueError, match="^No: a local data project in OneDrive.$"):
        store.create("Sales", folder=str(tmp_path / "picked"))
    assert not (tmp_path / "picked").exists()


def test_an_entry_left_out_of_the_list_is_logged_cut_to_200_characters(store, caplog):
    store.root.mkdir(parents=True)
    store.index_file.write_bytes(json.dumps({"p": ["y" * 500]}).encode("utf-8"))
    with caplog.at_level(logging.WARNING, logger=lp.__name__):
        assert store._index() == {}
    entry = f"{'p'!r}: {['y' * 500]!r}"[:200]
    assert caplog.records[-1].getMessage().endswith(f": {entry}")
    assert len(entry) == 200


def test_a_rebuilt_list_keeps_only_folders_whose_project_has_the_named_id(store, tmp_path):
    inside = store.create("Inside")
    other = store.create("Other", folder=str(tmp_path / "other"))
    twin = tmp_path / "twin"   # a second project.json with Inside's id, kept elsewhere
    _write(twin / "project.json", {"id": inside.id, "name": "Twin"})
    damaged = (f'{{"{inside.id}": {json.dumps(str(twin))}, "renamed": {json.dumps(other.folder)}, '
               f'"{other.id}": {json.dumps(other.folder)}').encode("utf-8")
    store.index_file.write_bytes(damaged)   # cut off: no closing brace
    index = store._index()
    assert index == {inside.id: str(Path(inside.folder).resolve()), other.id: str(Path(other.folder).resolve())}


def test_a_rebuilt_list_skips_a_folder_named_under_the_wrong_id(store, tmp_path):
    other = store.create("Other", folder=str(tmp_path / "other"))
    store.index_file.write_bytes(f'{{"someone-else": {json.dumps(other.folder)}'.encode("utf-8"))
    assert store._index() == {}
