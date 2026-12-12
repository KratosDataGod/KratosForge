"""Notes of notebook writes left waiting for OneLake (pending_writes.py): the branches the other tests leave.
A data folder with no notes yet, files that aren't notes, a note that finishes or can't be removed while it is
read, a note that isn't a JSON object, and how one note is put in words. Every name here is made up."""

from __future__ import annotations

import json
import logging
import time

from fabric_desktop import jsonfile, pending_writes

from tests.test_pending_writes import leave


def folder_of(root):
    return root / pending_writes.FOLDER


def test_a_data_folder_without_notes_says_nothing(tmp_path):
    assert pending_writes.leftovers(tmp_path) == []
    assert not folder_of(tmp_path).exists()  # reading creates nothing


def test_a_file_that_isnt_a_note_is_left_where_it_is(tmp_path):
    other = folder_of(tmp_path) / "readme.txt"
    other.parent.mkdir()
    other.write_text("not a note", encoding="utf-8")
    note = leave(tmp_path)
    assert len(pending_writes.leftovers(tmp_path)) == 1
    assert other.exists() and not note.exists()


def test_a_note_whose_write_finishes_while_it_is_read_is_not_said(tmp_path, monkeypatch):
    gone, kept = leave(tmp_path), leave(tmp_path, notebook="Kept")
    real = jsonfile.read_text

    def finished(path, *a, **k):
        if path == gone:
            raise FileNotFoundError(2, "No such file", str(path))
        return real(path, *a, **k)
    monkeypatch.setattr(jsonfile, "read_text", finished)
    said = pending_writes.leftovers(tmp_path)
    assert len(said) == 1 and 'notebook "Kept"' in said[0]
    assert gone.exists() and not kept.exists()  # the finished one is its own write's to remove


def test_a_note_that_isnt_a_json_object_is_said_as_an_unknown_write(tmp_path, caplog):
    path = folder_of(tmp_path) / "list.json"
    path.parent.mkdir()
    path.write_text(json.dumps(["Daily sales", "LH_Gold.dbo.sales"]), encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger=pending_writes._log.name):
        assert pending_writes.leftovers(tmp_path) == [pending_writes.message({})]
    assert "not a JSON object" in caplog.text and not path.exists()


def test_a_note_that_cant_be_removed_is_kept_for_a_later_start(tmp_path, monkeypatch, caplog):
    stuck, other = leave(tmp_path, notebook="Stuck"), leave(tmp_path, notebook="Other")
    real = jsonfile.unlink

    def locked(path, *a, **k):
        if path == stuck:
            raise PermissionError(13, "The file is in use", str(path))
        return real(path, *a, **k)
    monkeypatch.setattr(jsonfile, "unlink", locked)
    said = pending_writes.leftovers(tmp_path)
    assert len(said) == 1 and 'notebook "Other"' in said[0]  # said only once it is removed
    assert stuck.exists() and not other.exists()
    assert "Couldn't remove the pending-write note" in caplog.text

    monkeypatch.setattr(jsonfile, "unlink", real)
    again = pending_writes.leftovers(tmp_path)  # the next start says it
    assert len(again) == 1 and 'notebook "Stuck"' in again[0] and not stuck.exists()


def test_a_finished_writes_note_that_cant_be_removed_stays_and_is_logged(tmp_path, monkeypatch, caplog):
    path = leave(tmp_path)

    def locked(p, *a, **k):
        raise PermissionError(13, "The file is in use", str(p))
    monkeypatch.setattr(jsonfile, "unlink", locked)
    pending_writes.done(path)  # no error reaches the write that just finished
    assert path.exists() and "Couldn't remove the note" in caplog.text


def test_an_old_half_saved_note_that_cant_be_removed_is_tried_at_the_next_start(tmp_path, monkeypatch, caplog):
    temp = folder_of(tmp_path) / ".abc.json.x1.tmp"
    temp.parent.mkdir()
    temp.write_bytes(b'{"note')
    old = time.time() - 2 * pending_writes.STALE_TEMP_SECONDS
    pending_writes.os.utime(temp, (old, old))
    real = type(temp).unlink

    def locked(self, *a, **k):
        if self == temp:
            raise PermissionError(13, "The file is in use", str(self))
        return real(self, *a, **k)
    monkeypatch.setattr(type(temp), "unlink", locked)
    with caplog.at_level(logging.INFO, logger=pending_writes._log.name):
        assert pending_writes.leftovers(tmp_path) == []
    assert temp.exists() and f"Couldn't remove {temp.name}" in caplog.text


def test_one_note_in_words():
    one = pending_writes.message({"table": "LH.dbo.t", "notebook": "Load", "mode": "overwrite", "rows": 1,
                                  "queued_at": "2026-11-27T09:30:00Z"})
    assert one.startswith('A write to LH.dbo.t from notebook "Load" (overwrite, 1 row, queued ')
    many = pending_writes.message({"table": "LH.dbo.t", "mode": "append", "rows": 12000})
    assert "(append, 12,000 rows)" in many and "from a notebook" in many  # no time when there is none
    # a mode it doesn't know, rows that aren't a count (True is an int in Python) and a time it can't read
    odd = pending_writes.message({"mode": "merge", "rows": True, "queued_at": "yesterday"})
    assert "A write to a table from a notebook (write) was still waiting" in odd
