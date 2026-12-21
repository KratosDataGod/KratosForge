"""A local-first notebook write still waiting for OneLake when the engine ends is said at the next
start, once, and never replayed (pending_writes.py)."""

from __future__ import annotations

import functools
import json
import subprocess
import sys
import threading
import time

import pytest

from fabric_desktop import app_settings, jsonfile, lakehouse, pending_writes, publish

LH = {"workspace_id": "ws1", "lakehouse_id": "lh1", "name": "LH_Gold"}
CODE = ("import pyarrow as pa\nfrom fabric_desktop import lakehouse\n"
        "lakehouse.write_table(pa.table({{'id': [1, 2, 3], 'secret': ['a', 'b', 'c']}}), '{table}', mode='append')\n")


class Ref:
    def __init__(self, uri):
        self.uri, self.schema, self.table = uri, "dbo", "t"


@pytest.fixture
def service(tmp_path, monkeypatch):
    from fabric_desktop.service import Service
    gate, uploading = threading.Event(), threading.Event()

    def local_publish(data, ref, mode, token, schema_mode="auto", rows=None, skip_unchanged=False):
        uploading.set()
        assert gate.wait(10)
        if ref.table == "broken":
            raise OSError("connection reset by peer")
        return publish.publish(data, Ref(str(tmp_path / "onelake" / ref.table)), mode, token, schema_mode, rows, skip_unchanged)
    monkeypatch.setattr(lakehouse, "publish", local_publish)
    monkeypatch.setattr(app_settings, "user_path", lambda: tmp_path / "settings.json")
    svc = Service(client_id="x", root=tmp_path)
    svc._auth = type("Auth", (), {"storage_token": lambda self: "tok"})()
    svc._schema_cache = {LH["lakehouse_id"]: True}
    svc.gate, svc.uploading, svc.folder = gate, uploading, tmp_path / pending_writes.FOLDER
    return svc


def notes(folder):
    return sorted(folder.glob("*.json")) if folder.is_dir() else []


@pytest.mark.parametrize("table, status", [("sales", "ok"), ("broken", "error")])
def test_a_queued_write_leaves_a_note_until_it_commits_or_fails(service, table, status):
    out: dict = {}
    cell = threading.Thread(target=lambda: out.update(service.run_cell(CODE.format(table=table), LH)))
    cell.start()
    assert service.uploading.wait(10)
    waiting = notes(service.folder)
    assert len(waiting) == 1
    record = json.loads(waiting[0].read_text(encoding="utf-8"))
    assert record["table"] == f"LH_Gold.dbo.{table}" and record["mode"] == "append" and record["rows"] == 3
    assert record["queued_at"].endswith("Z") and "secret" not in waiting[0].read_text(encoding="utf-8")  # no rows
    service.gate.set()
    cell.join(10)
    assert out["status"] == status, out
    deadline = time.monotonic() + 5  # the note goes in the future's done callback, just after the cell sees it
    while notes(service.folder) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert notes(service.folder) == []
    assert service.pending_writes_left() == {"notes": []}  # nothing to say: it went in, or the cell said it failed


@functools.cache
def ended_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def leave(folder, **record):
    base = {"notebook": "Daily sales", "table": "LH_Gold.dbo.sales", "mode": "append", "rows": 1200,
            "queued_at": "2026-11-27T09:30:00Z", "pid": ended_pid(), "identity": None,
            "pc": pending_writes.socket.gethostname()}
    path = folder / pending_writes.FOLDER / f"{pending_writes.uuid.uuid4().hex}.json"
    jsonfile.write_json(path, base | record)
    return path


def test_a_write_left_waiting_when_the_engine_ended_is_said_once_and_not_replayed(service, monkeypatch):
    replayed = []
    monkeypatch.setattr(lakehouse, "publish", lambda *a, **k: replayed.append(a))
    leave(service.root)
    said = service.pending_writes_left()["notes"]
    assert len(said) == 1
    assert said[0].startswith('A write to LH_Gold.dbo.sales from notebook "Daily sales" (append, 1,200 rows, queued 2026-11-2')
    assert said[0].endswith(") was still waiting to reach OneLake when KratosForge or its Python engine stopped. It "
                            "may not have been written. Check the table's history before running the cell again. The "
                            "write wasn't retried, so nothing was written twice.")
    assert notes(service.folder) == [] and replayed == []
    assert service.pending_writes_left() == {"notes": []}
    from fabric_desktop.service import Service
    assert Service(client_id="x", root=service.root).pending_writes_left() == {"notes": []}  # the next start too


def test_a_note_whose_process_is_still_running_is_left_alone(tmp_path):
    path = leave(tmp_path, pid=pending_writes.os.getpid())  # this engine's own write, still uploading
    assert pending_writes.leftovers(tmp_path) == [] and path.exists()


def test_a_torn_note_or_a_save_cut_off_by_a_power_cut_doesnt_stop_the_start(tmp_path):
    folder = tmp_path / pending_writes.FOLDER
    folder.mkdir()
    (folder / "torn.json").write_bytes(b'{"notebook": "Da')
    (folder / "empty.json").write_bytes(b"")
    temp = folder / ".abc.json.x1.tmp"
    temp.write_bytes(b'{"note')
    old = time.time() - 2 * pending_writes.STALE_TEMP_SECONDS
    pending_writes.os.utime(temp, (old, old))
    said = pending_writes.leftovers(tmp_path)
    assert said == [pending_writes.message({})] * 2
    assert said[0].startswith("A write to a table from a notebook (write) was still waiting to reach OneLake")
    assert list(folder.iterdir()) == []


def test_many_notes_are_counted_after_the_first_ones(tmp_path):
    for _ in range(pending_writes.MAX_SAID + 3):
        leave(tmp_path)
    said = pending_writes.leftovers(tmp_path)
    assert len(said) == pending_writes.MAX_SAID + 1 and said[-1].startswith("3 more table writes")


def test_a_note_that_cant_be_saved_doesnt_stop_the_write(tmp_path, monkeypatch, caplog):
    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(jsonfile, "write_json", full)
    assert pending_writes.note(tmp_path, "nb", "dbo.t", "overwrite", 1) is None
    assert "Couldn't note the write" in caplog.text
    pending_writes.done(None)


def test_a_note_from_another_pc_is_said_even_when_its_pid_runs_here(tmp_path):
    """A data folder on a share is seen by two PCs: another PC's process number says nothing about this
    PC's processes, so its note is said and removed, never kept because some process here has that pid."""
    path = leave(tmp_path, pid=pending_writes.os.getpid(), pc="ANOTHER-PC")
    assert len(pending_writes.leftovers(tmp_path)) == 1 and not path.exists()


def test_a_note_being_saved_right_now_is_left_alone(tmp_path):
    """A fresh temporary file is a note being saved at this moment: it stays, and only one left by a save
    cut off long ago is removed."""
    folder = tmp_path / pending_writes.FOLDER
    folder.mkdir()
    temp = folder / ".abc.json.x1.tmp"
    temp.write_bytes(b'{"note')
    assert pending_writes.leftovers(tmp_path) == [] and temp.exists()


def test_the_engine_says_its_leftovers_once_even_when_a_new_note_comes_after(service):
    """Asked again in the same run (a second main window), nothing more is said: a write queued since
    then belongs to this run and is still on its way, so its note stays."""
    leave(service.root)
    assert len(service.pending_writes_left()["notes"]) == 1
    later = leave(service.root)
    assert service.pending_writes_left() == {"notes": []} and later.exists()
