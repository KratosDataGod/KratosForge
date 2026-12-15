"""Background threads a test module must not leave running (WR-967).

Each name is a thread the engine starts for one object: a notebook kernel's reader, limit watcher and
call threads, an awake clock's ticker or timer, a cell's OneLake write workers. A module that starts
one stops it at teardown, with the object's own close or stop, never by killing the thread. The
process's own awake clock (awake_timer._CLOCK) is the one ticker kept for the whole run. OneLake write
workers end on their own once idle for write_queue's 5 s, so a module gets that long for them."""
from __future__ import annotations

import threading
import time

# name prefix -> seconds a thread of that kind may take to end after its owner was closed. A passing
# module never waits these out (leftovers returns as soon as none is left), so they are wide, for a
# loaded runner.
GRACE = {
    "kernel-reader": 10.0,
    "kernel-limits": 10.0,  # it checks every kernel_proc.WATCH_SECONDS (1 s)
    "kernel-call": 10.0,
    "awake-clock": 10.0,  # one awake_timer.STEP (1 s) after close
    "awake-timer": 10.0,
    "onelake-write": 15.0,  # write_queue.Queue._work ends 5 s after its last write, which may be at teardown
}


def _kind(thread: threading.Thread) -> str | None:
    return next((k for k in GRACE if thread.name.startswith(k)), None)


def _kept(thread: threading.Thread) -> bool:
    # Thread._target is private and CPython drops it once run() returns; the kept ticker never returns.
    from fabric_desktop import awake_timer
    return getattr(getattr(thread, "_target", None), "__self__", None) is awake_timer._CLOCK


def watched() -> set[threading.Thread]:
    """The guarded threads running now, but the process's own awake clock."""
    return {t for t in threading.enumerate() if _kind(t) and not _kept(t)}


def leftovers(before: set[threading.Thread], sleep=time.sleep, clock=time.monotonic) -> list[str]:
    """Names of guarded threads started since ``before`` still running once each kind's grace is over."""
    started = clock()
    while True:
        left = [t for t in watched() - before if t.is_alive()]
        if not left or all(clock() - started >= GRACE[_kind(t)] for t in left):
            return sorted(t.name for t in left)
        sleep(0.05)
