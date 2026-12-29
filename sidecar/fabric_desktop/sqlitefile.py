"""SQLite store files the app keeps on its own disk: one way to open them, and what to do with one
SQLite can't read (EA-028).

``connect`` is a connection for one read or change, closed after it: one kept per thread was never
closed when its thread ended, and on Windows an open handle keeps the file locked. ``transaction`` is
the same for a group of changes that land together or not at all. Every store opens its file through
one of the two (tests/test_sqlite_durability.py fails on a ``sqlite3.connect`` anywhere else).

Both set ``synchronous=full``: a commit returns only once its row is on the disk, so a job that says
succeeded, an approval, a key or a notice marked sent is still there after a power cut. SQLite's own
default depends on how it was built (WAL files may default to ``normal``, which can lose the last
commits), so the stores don't rely on it. docs/quality/sqlite-stores.md lists each store and what it holds.

``open_store`` runs a store's first open (its schema, its pragmas) after ``check`` has read the whole
file. When the file is damaged or isn't a database it is moved aside to ``<name>.corrupt-<time>``,
with its -wal and -shm, and the store starts empty, or, for a store whose rows the person can't get
back by starting again, the open is refused with a message that says what to do. Each store says
which in a comment where it opens. A busy or locked file (OperationalError) is never moved.

``writer_lock`` gives a store's writers, in every process and thread, the file in turn (see there).

``busy_message`` is what the app says when a call gives up waiting for a SQLite file another
connection holds: SQLite's own "database is locked" says nothing about why or what to do.
"""

from __future__ import annotations

import errno
import os
import sqlite3
import sys
import threading
import time
from collections import deque
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import IO, Callable, Iterator

from . import jsonfile


def _open(path: Path, timeout: float, autocommit: bool) -> sqlite3.Connection:
    db = (sqlite3.connect(path, timeout=timeout, isolation_level=None) if autocommit
          else sqlite3.connect(path, timeout=timeout))
    try:
        db.execute("pragma synchronous=full")  # outside any transaction, which is where SQLite applies it
    except BaseException:
        db.close()
        raise
    return db


@contextmanager
def connect(path: Path, timeout: float = 30) -> Iterator[sqlite3.Connection]:
    """An autocommit connection with rows by name, closed after the block."""
    db = _open(path, timeout, autocommit=True)
    try:
        db.row_factory = sqlite3.Row
        yield db
    finally:
        db.close()


@contextmanager
def transaction(path: Path, timeout: float = 30, *, rows: bool = False) -> Iterator[sqlite3.Connection]:
    """A connection whose changes commit when the block ends and roll back when it raises; closed
    either way. ``with sqlite3.connect(...)`` alone commits or rolls back but leaves the connection
    open. ``rows``: rows by name (sqlite3.Row) instead of tuples."""
    db = _open(path, timeout, autocommit=False)
    try:
        if rows:
            db.row_factory = sqlite3.Row
        with db:
            yield db
    finally:
        db.close()


def _lock_file(f: IO[bytes], wait: bool) -> bool:
    """Take the OS lock on ``f`` (waiting in the OS when ``wait``); False when it is held and not ``wait``."""
    if sys.platform == "win32":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(f.fileno()))
        overlapped = (ctypes.c_byte * 32)()  # OVERLAPPED, all zero: lock byte 0
        flags = 0x2 | (0 if wait else 0x1)  # LOCKFILE_EXCLUSIVE_LOCK, LOCKFILE_FAIL_IMMEDIATELY
        if k32.LockFileEx(handle, flags, 0, 1, 0, ctypes.byref(overlapped)):
            return True
        if not wait and ctypes.get_last_error() == 33:  # ERROR_LOCK_VIOLATION: someone else has it
            return False
        raise ctypes.WinError(ctypes.get_last_error())
    import fcntl
    try:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    except BlockingIOError:
        return False
    return True


def _unlock_file(f: IO[bytes]) -> None:
    if sys.platform == "win32":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        overlapped = (ctypes.c_byte * 32)()
        k32.UnlockFileEx(wintypes.HANDLE(msvcrt.get_osfhandle(f.fileno())), 0, 1, 0, ctypes.byref(overlapped))
    else:
        import fcntl
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)


class _Turn:
    """One caller waiting in line for a lock file: told when the lock is theirs, or why it can't be."""

    def __init__(self) -> None:
        self.ready = threading.Event()
        self.done = threading.Event()
        self.given = False
        self.failed: BaseException | None = None


class _Line:
    """The callers in this process waiting for one lock file, and the one thread that waits in the OS
    for them. A caller that gives up only leaves the line, so a holder that never lets go (a hung
    process) costs one thread and one handle here, however many callers give up meanwhile."""

    def __init__(self, key: str, f: IO[bytes]) -> None:
        self.key, self.f = key, f
        self.turns: deque[_Turn] = deque()

    def run(self) -> None:
        while True:
            try:
                _lock_file(self.f, wait=True)
            except BaseException as exc:  # noqa: BLE001 - handed to every caller in line, who raise it
                with _lines_lock:
                    for turn in self.turns:
                        turn.failed = exc
                        turn.ready.set()
                    self.turns.clear()
                    self._end()
                return
            with _lines_lock:
                if not self.turns:  # all who were waiting gave up
                    _unlock_file(self.f)
                    self._end()
                    return
                turn = self.turns.popleft()
                turn.given = True
                turn.ready.set()
            turn.done.wait()  # the caller has had its turn and let the OS lock go
            with _lines_lock:
                if not self.turns:
                    self._end()
                    return

    def _end(self) -> None:  # under _lines_lock
        del _lines[self.key]
        self.f.close()


_lines: dict[str, _Line] = {}
_lines_lock = threading.Lock()


@contextmanager
def writer_lock(path: Path, timeout: float = 30) -> Iterator[None]:
    """The store's writers, in every process and thread, change ``path`` one at a time, in turn, through
    an OS lock on ``<path>.lock`` taken before ``begin immediate``.

    SQLite's own wait for a busy file sleeps and looks again (up to 100 ms between looks), so a writer
    that starts its next change as soon as its last one ends wins every time, and one that has been
    waiting runs out its whole timeout ("database is locked"): another process's writes, and other
    threads', were starved. The OS wakes the next waiter when the lock is let go instead. The wait is
    bounded as SQLite's was: after ``timeout`` seconds it is the same OperationalError, "database is
    locked". A process that ends lets its lock go.

    The OS's own wait can't be given a time limit, so in each process one thread (``_Line``) waits in
    it for every caller in line there, in the order they came, and the callers wait on it with theirs."""
    # A writer that has just let the lock go can take it again before the OS has woken the one waiting
    # for it: on a busy PC the woken thread may not run for a while, and the next try (_lock_file
    # without waiting) finds the lock free. A writer that keeps changing the file then keeps winning,
    # and one in another process waits out its whole timeout. So every writer first takes a second
    # lock, the gate, and keeps it while it waits for the first: a writer coming back finds the gate
    # held by the one waiting and gets in line behind it. ".gate.lock", so backups leave it out as
    # they do ".lock".
    deadline = time.monotonic() + timeout
    with ExitStack() as held:
        with _os_turn(Path(str(path) + ".gate.lock"), timeout):
            held.enter_context(_os_turn(Path(str(path) + ".lock"), max(0.0, deadline - time.monotonic())))
        yield


@contextmanager
def _os_turn(lock_path: Path, timeout: float) -> Iterator[None]:
    """The OS lock on ``lock_path``, in turn with the other callers in this process (_Line), within
    ``timeout`` seconds or "database is locked"."""
    key = os.path.abspath(lock_path)
    with _lines_lock:
        line = _lines.get(key)
        if line is None:
            f = open(lock_path, "a+b")
            try:
                held = _lock_file(f, wait=False)
            except BaseException:
                f.close()
                raise
            if not held:
                line = _lines[key] = _Line(key, f)
                threading.Thread(target=line.run, name="sqlite-writer-turn", daemon=True).start()
        if line is not None:  # someone has it: get in line behind those already waiting here
            turn = _Turn()
            line.turns.append(turn)
    if line is None:
        try:
            yield
        finally:
            try:
                _unlock_file(f)
            finally:
                f.close()
        return
    try:
        turn.ready.wait(timeout)
    except BaseException:  # interrupted while in line: leave it, or let go a turn just given
        with _lines_lock:
            if turn in line.turns:
                line.turns.remove(turn)
        if turn.given:
            try:
                _unlock_file(line.f)
            finally:
                turn.done.set()
        raise
    with _lines_lock:
        if not turn.given and turn.failed is None:  # out of time: leave the line
            line.turns.remove(turn)
            turn.failed = sqlite3.OperationalError("database is locked")
    if turn.failed is not None:
        raise turn.failed
    try:
        yield
    finally:
        try:
            _unlock_file(line.f)
        finally:
            turn.done.set()


def busy_message(exc: BaseException) -> str | None:
    """The message for a call that gave up waiting on a SQLite file another connection held (SQLITE_BUSY,
    worded "database is locked"), or None when ``exc`` is something else."""
    seen: set[int] = set()
    e: BaseException | None = exc
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        if isinstance(e, sqlite3.OperationalError) and str(e).strip().lower() == "database is locked":
            return ("A database file stayed busy with another change for too long, so this didn't finish. "
                    "Try again in a moment. If it keeps happening, a scheduled run or the agent may "
                    "be in the middle of a long change, or antivirus or backup software may be holding the file.")
        e = e.__cause__ or e.__context__
    return None


def named(exc: BaseException) -> str:
    """``exc``'s text with SQLite's extended result code when it has one ("disk I/O error
    (SQLITE_IOERR_SHMMAP)"): the text alone doesn't say which of the I/O, lock or shared-memory
    failures behind one message it was."""
    text = str(exc)
    name = getattr(exc, "sqlite_errorname", None)
    return f"{text} ({name})" if isinstance(exc, sqlite3.Error) and name and name not in text else text


def check(db: sqlite3.Connection) -> None:
    """Read every page now: a damaged file can open and fail only later, on a page a query reaches."""
    result = db.execute("pragma quick_check").fetchone()[0]
    if result != "ok":
        raise sqlite3.DatabaseError(f"quick_check: {result}")


def set_aside(path: Path, then: str) -> Path:
    """Move ``path`` and its -wal and -shm to ``<name>.corrupt-<time>`` and log ``then`` (what happens next)."""
    from .jsonfile import replace
    from .jsonfile import set_aside as move
    dest = move(path, then)
    for suffix in ("-wal", "-shm"):
        side = path.with_name(path.name + suffix)
        if side.exists():
            replace(side, dest.with_name(dest.name + suffix))
    return dest


def open_store(path: Path, first_open: Callable[[], None], *, then: str | None = None,
               refuse: str | None = None) -> Path | None:
    """Run ``first_open``. When SQLite can't read the file: with ``then``, move it aside, log ``then``
    and open again (empty), returning where it went; with ``refuse``, raise ValueError(refuse).
    Returns None when the file opened as it was."""
    if (then is None) == (refuse is None):
        raise TypeError("give open_store one of then= or refuse=")
    with too_long_named(path):  # its folder past Windows' 260 without long paths: named
        path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with too_long_named(path):
            first_open()
        return None
    except sqlite3.DatabaseError as exc:
        if isinstance(exc, sqlite3.OperationalError) or not path.exists():
            raise  # busy or locked, or no disk: not a damaged file, so nothing is moved
        if refuse is not None:
            raise ValueError(refuse.format(path=path, reason=exc)) from None
        from .redact import describe
        dest = set_aside(path, f"{then} ({describe(exc)})")
    with too_long_named(path):
        first_open()
    return dest


@contextmanager
def too_long_named(path: Path, doing: str = "opened") -> Iterator[None]:
    """A SQLite file whose path is past Windows' 260 characters on a PC where long paths are turned
    off: SQLite says only "unable to open database file", and Windows "cannot find the path". Either
    is raised as jsonfile.path_too_long's error, naming the file and the setting, with the original
    as its cause. Any other failure, or a path within the limit, is raised as it is."""
    try:
        yield
    except sqlite3.OperationalError as exc:
        if "unable to open database file" not in str(exc):
            raise
        # SQLite gives no OS error: ask as Windows would have answered (WinError 3, the path not found).
        probe = FileNotFoundError(errno.ENOENT, str(exc), os.fspath(path))
        probe.winerror = 3  # type: ignore[attr-defined]  # Windows' errors carry it; this one stands in
        refused = jsonfile.path_too_long(probe, path, doing)
        if refused is None:
            raise
        raise refused from exc
    except OSError as exc:
        refused = jsonfile.path_too_long(exc, path, doing)
        if refused is None:
            raise
        raise refused from exc
