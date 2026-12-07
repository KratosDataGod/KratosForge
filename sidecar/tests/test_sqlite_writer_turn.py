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
    # wall clock: waits on a lock another thread holds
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


def test_callers_that_give_up_on_a_holder_that_never_lets_go_dont_pile_up(tmp_path):
    """A hung process holding the lock costs this process one waiting thread and handle, however many
    callers give up on it; the next caller after it lets go gets the lock at once."""
    path = _file(tmp_path)
    outside = open(str(path) + ".lock", "a+b")  # another handle: excluded like another process
    assert sqlitefile._lock_file(outside, wait=False)
    before = sum(t.name == "sqlite-writer-turn" for t in threading.enumerate())
    try:
        for _ in range(20):
            with pytest.raises(sqlite3.OperationalError, match="database is locked"):
                with sqlitefile.writer_lock(path, timeout=0.02):
                    pass
        assert sum(t.name == "sqlite-writer-turn" for t in threading.enumerate()) - before == 1
        assert len(sqlitefile._lines) == 1
    finally:
        sqlitefile._unlock_file(outside)
        outside.close()
    with sqlitefile.writer_lock(path, timeout=5):
        pass
    deadline = time.monotonic() + 5
    while sqlitefile._lines and time.monotonic() < deadline:  # the waiting thread ends once no one is in line
        time.sleep(0.01)
    assert not sqlitefile._lines


def test_many_threads_all_get_their_turn_in_one_process(tmp_path):
    path = _file(tmp_path)
    errors: list[BaseException] = []

    def write(i: int) -> None:
        try:
            for _ in range(5):
                _change(path, f"w{i}", 10, turns=True)
        except BaseException as exc:  # noqa: BLE001 - checked below
            errors.append(exc)

    threads = [threading.Thread(target=write, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not errors
    db = _db(path, 5)
    try:
        assert db.execute("select count(*) from t").fetchone()[0] == 40
    finally:
        db.close()
    assert not sqlitefile._lines or all(not line.turns for line in sqlitefile._lines.values())


def test_a_writer_waits_at_the_gate_while_another_waits_for_the_file(tmp_path):
    # The gate is what keeps a writer coming back from taking the file before the one waiting for it:
    # while someone holds it, a writer can't reach the file's own lock, even when that lock is free.
    path = _file(tmp_path)
    holding, release = threading.Event(), threading.Event()

    def hold_the_gate() -> None:
        with sqlitefile._os_turn(Path(str(path) + ".gate.lock"), 5):
            holding.set()
            release.wait(10)

    holder = threading.Thread(target=hold_the_gate)
    holder.start()
    assert holding.wait(5)
    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        with sqlitefile.writer_lock(path, timeout=0.3):
            pass
    release.set()
    holder.join()
    with sqlitefile.writer_lock(path, timeout=5):
        pass
