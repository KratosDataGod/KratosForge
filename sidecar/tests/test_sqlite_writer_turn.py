"""sqlitefile.writer_lock: a store's writers take the file in turn, so one that has been waiting gets its
change in rather than running out SQLite's busy timeout while another keeps winning."""

from __future__ import annotations

import multiprocessing
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from fabric_desktop import sqlitefile
from fabric_desktop.integrations.store import IntegrationStore

HOLD = 0.02     # each of the busy writer's changes holds the file this long
WAIT = 1.0      # SQLite's busy timeout for the writer that has to wait


def _db(path: Path, timeout: float) -> sqlite3.Connection:
    return sqlite3.connect(path, timeout=timeout, isolation_level=None)


def _change(path: Path, value: str, timeout: float, turns: bool) -> None:
    lock = sqlitefile.writer_lock(path, timeout=timeout) if turns else _nothing()
    with lock:
        db = _db(path, timeout)
        try:
            db.execute("begin immediate")
            db.execute("insert into t values (?)", (value,))
            time.sleep(HOLD if value == "busy" else 0)
            db.execute("commit")
        finally:
            db.close()


class _nothing:
    def __enter__(self) -> None:
        return None

    def __exit__(self, *exc: object) -> None:
        return None


def _file(tmp_path: Path) -> Path:
    path = tmp_path / "s.sqlite"
    db = _db(path, 5)
    db.execute("pragma journal_mode=wal")
    db.execute("create table t (v text)")
    db.close()
    return path


def _waiting_writes(path: Path, turns: bool, tries: int, other_process: bool) -> list[bool]:
    """Each of ``tries`` single changes made while another writer changes the file back to back:
    whether it got in."""
    stop = threading.Event()

    def busy() -> None:
        while not stop.is_set():
            _change(path, "busy", 30, turns)

    hog = threading.Thread(target=busy)
    hog.start()
    try:
        time.sleep(0.1)
        if other_process:
            ctx = multiprocessing.get_context("spawn")
            with ctx.Pool(1) as pool:
                return pool.starmap(_one_write, [(path, turns)] * tries)
        return [_one_write(path, turns) for _ in range(tries)]
    finally:
        stop.set()
        hog.join()


def _one_write(path: Path, turns: bool) -> bool:
    try:
        _change(path, "waited", WAIT, turns)
    except sqlite3.OperationalError:
        return False
    return True


@pytest.mark.parametrize("other_process", [False, True], ids=["thread", "process"])
def test_a_writer_that_waits_gets_its_turn(tmp_path, other_process):
    path = _file(tmp_path)
    assert _waiting_writes(path, turns=True, tries=10, other_process=other_process) == [True] * 10


def test_a_writer_that_cant_get_its_turn_in_time_is_told_the_file_is_locked(tmp_path):
    path = _file(tmp_path)
    holding, release = threading.Event(), threading.Event()

    def hold() -> None:
        with sqlitefile.writer_lock(path):
            holding.set()
            release.wait(10)

    holder = threading.Thread(target=hold)
    holder.start()
    assert holding.wait(5)
    started = time.monotonic()
    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        with sqlitefile.writer_lock(path, timeout=0.3):
            pass
    assert time.monotonic() - started < 5
    release.set()
    holder.join()
    with sqlitefile.writer_lock(path, timeout=5):  # the one that gave up let its turn go
        pass


def test_every_change_to_the_integrations_store_takes_its_turn(tmp_path):
    store = IntegrationStore(tmp_path / "integrations.sqlite")
    holding, release = threading.Event(), threading.Event()

    def hold() -> None:
        with sqlitefile.writer_lock(store.path):
            holding.set()
            release.wait(10)

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert holding.wait(5)
        done = threading.Event()
        writer = threading.Thread(target=lambda: (_tx_write(store), done.set()))
        writer.start()
        assert not done.wait(0.3)  # waits for its turn
        release.set()
        assert done.wait(10)
        writer.join()
    finally:
        release.set()
        holder.join()


def _tx_write(store: IntegrationStore) -> None:
    with store._tx() as db:
        db.execute("select 1")
