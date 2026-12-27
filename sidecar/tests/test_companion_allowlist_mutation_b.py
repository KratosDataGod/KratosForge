"""companion/allowlist.py paths its first mutation run (batch 729, docs/quality/mutation/batch-729.md) left
untested: the pipeline folder's limits at their edges (500 files, 50 MiB), a folder that is gone, an
unreadable list file, what allow answers, the hash's own form, and the state of an item that is gone or
can't be read any more. The schedule service is test_companion_channel's stand-in."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from fabric_desktop.companion import allowlist as al

from test_companion_channel import ScheduleService


@pytest.fixture
def ssvc(tmp_path: Any) -> ScheduleService:
    s = ScheduleService(tmp_path / "data")
    s.notebooks.save("daily", ["print(1)"])
    s.schedules["s1"] = {"id": "s1", "target": {"kind": "notebook", "name": "daily"}, "config": {}}
    pipe = tmp_path / "pipe"
    pipe.mkdir()
    (pipe / "pipeline-content.json").write_bytes(b"{}")
    s.schedules["s2"] = {"id": "s2", "target": {"kind": "pipeline", "path": str(pipe), "name": "p"}, "config": {}}
    return s


def test_a_pipeline_folder_of_500_files_is_hashed_and_501_is_too_many(tmp_path):
    folder = tmp_path / "many"
    folder.mkdir()
    for i in range(500):
        (folder / f"f{i:03}.json").write_bytes(b"{}")
    assert len(al._folder_hash(folder)) == 64
    (folder / "one-more.json").write_bytes(b"{}")
    with pytest.raises(al.NotAllowed) as e:
        al._folder_hash(folder)
    assert e.value.code == "too_large" and "more than 500 files" in e.value.message


def test_a_pipeline_folder_of_exactly_50_mib_is_hashed_and_one_byte_more_is_too_large(tmp_path):
    folder = tmp_path / "big"
    folder.mkdir()
    (folder / "a.bin").write_bytes(b"\0" * (50 * 1024 * 1024 - 1))
    (folder / "b.bin").write_bytes(b"\0")
    assert len(al._folder_hash(folder)) == 64
    (folder / "b.bin").write_bytes(b"\0\0")
    with pytest.raises(al.NotAllowed) as e:
        al._folder_hash(folder)
    assert e.value.code == "too_large" and "too large to check" in e.value.message


def test_a_pipeline_folder_that_is_gone_is_missing(tmp_path):
    with pytest.raises(al.NotAllowed) as e:
        al._folder_hash(tmp_path / "gone")
    assert e.value.code == "missing"


def test_the_hash_ignores_key_order_and_keeps_text_as_utf8():
    assert al._digest({"a": 1, "b": "é"}) == al._digest({"b": "é", "a": 1})
    # Saved entries keep their hash across versions: the JSON is sorted and not ASCII-escaped.
    want = hashlib.sha256('{"a": 1, "b": "é"}'.encode()).hexdigest()
    assert al._digest({"b": "é", "a": 1}) == want


def test_allow_answers_the_entry_it_kept(ssvc):
    entry = al.AllowList(ssvc).allow("s1")
    assert entry["id"] == "s1" and entry["kind"] == "schedule" and len(entry["hash"]) == 64
    assert json.loads(al.AllowList(ssvc).file.read_text(encoding="utf-8"))["items"]["s1"] == entry


def test_a_list_file_whose_items_arent_a_mapping_is_an_empty_list(ssvc):
    allow = al.AllowList(ssvc)
    allow.file.parent.mkdir(parents=True)
    allow.file.write_bytes(b'{"items": [1, 2]}')
    assert allow.runnable() == []
    allow.allow("s2")
    assert [e["id"] for e in allow.runnable()] == ["s2"]


def test_an_allowed_pipeline_whose_folder_is_gone_is_missing(ssvc, tmp_path):
    allow = al.AllowList(ssvc)
    allow.allow("s2")
    (tmp_path / "pipe" / "pipeline-content.json").unlink()
    (tmp_path / "pipe").rmdir()
    assert allow.runnable()[0]["state"] == "missing"
    with pytest.raises(al.NotAllowed) as e:
        allow.check("s2")
    assert e.value.code == "missing"


def test_an_allowed_pipeline_grown_too_large_is_changed(ssvc, tmp_path, monkeypatch):
    allow = al.AllowList(ssvc)
    allow.allow("s2")
    monkeypatch.setattr(al, "MAX_FILES", 0)
    assert allow.runnable()[0]["state"] == "changed"


@pytest.mark.parametrize("damage", ["delete", "garble"])
def test_an_allowed_notebook_that_cant_be_read_is_changed(ssvc, damage):
    allow = al.AllowList(ssvc)
    allow.allow("s1")
    path = ssvc.notebooks.path("daily")
    if damage == "delete":
        path.unlink()
    else:
        path.write_bytes(b"{not json")
    assert allow.runnable()[0]["state"] == "changed"
    with pytest.raises(al.NotAllowed) as e:
        allow.check("s1")
    assert e.value.code == "changed"


def test_allow_makes_the_data_folder_when_it_isnt_there_yet(ssvc, tmp_path):
    ssvc.root = tmp_path / "fresh" / "data"     # neither folder exists yet
    al.AllowList(ssvc).allow("s2")
    assert [e["id"] for e in al.AllowList(ssvc).runnable()] == ["s2"]
