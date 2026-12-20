"""tests/thread_guard.py's grace at its edges (docs/quality/mutation/batch-842.md): the grace is counted from
when leftovers starts, on whatever clock it is given, and a thread is named once exactly its grace is over."""

from __future__ import annotations

import threading

from tests import thread_guard


def _named(name: str) -> tuple[threading.Thread, threading.Event]:
    stop = threading.Event()
    t = threading.Thread(target=stop.wait, name=name, daemon=True)
    t.start()
    return t, stop


def _left_running(before, clock_start: float, step: float) -> tuple[list[str], tuple[float, int]]:
    now = [clock_start]
    slept = []

    def sleep(s):
        slept.append(s)
        now[0] += step
    return thread_guard.leftovers(before, sleep=sleep, clock=lambda: now[0]), (now[0] - clock_start, len(slept))


def test_the_grace_is_counted_from_the_start_on_a_clock_far_from_zero():
    before = thread_guard.watched()
    t, stop = _named("kernel-reader")
    try:
        left, (waited, sleeps) = _left_running(before, 5000.0, 1.0)
        assert left == ["kernel-reader"]
        assert waited == thread_guard.GRACE["kernel-reader"]  # 10 s from the start, not at once
        assert sleeps == 10
    finally:
        stop.set()
        t.join(5)


def test_a_thread_is_named_as_soon_as_exactly_its_grace_is_over():
    before = thread_guard.watched()
    t, stop = _named("awake-timer")
    try:
        grace = thread_guard.GRACE["awake-timer"]
        left, (waited, sleeps) = _left_running(before, 0.0, grace)  # one sleep reaches the grace exactly
        assert left == ["awake-timer"]
        assert (waited, sleeps) == (grace, 1)
    finally:
        stop.set()
        t.join(5)
