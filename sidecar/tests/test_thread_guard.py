"""The guard that fails a module leaving engine background threads running (tests/thread_guard.py, WR-967)."""
from __future__ import annotations

import threading
from pathlib import Path

from fabric_desktop import awake_timer
from fabric_desktop.awake_timer import AwakeClock
from tests import thread_guard


def _named(name: str) -> tuple[threading.Thread, threading.Event]:
    stop = threading.Event()
    t = threading.Thread(target=stop.wait, name=name, daemon=True)
    t.start()
    return t, stop


def test_a_thread_left_running_past_its_grace_is_named():
    before = thread_guard.watched()
    t, stop = _named("kernel-limits")
    now = [0.0]

    def sleep(s):
        now[0] += s
    try:
        assert thread_guard.leftovers(before, sleep=sleep, clock=lambda: now[0]) == ["kernel-limits"]
        assert now[0] >= thread_guard.GRACE["kernel-limits"]  # it was given its grace first
    finally:
        stop.set()
        t.join(5)
    assert thread_guard.leftovers(before) == []


def test_a_thread_that_ends_within_its_grace_passes():
    before = thread_guard.watched()
    t, stop = _named("onelake-write")
    now = [0.0]

    def sleep(s):
        now[0] += s
        if now[0] >= 1.0:
            stop.set()
            t.join(5)
    assert thread_guard.leftovers(before, sleep=sleep, clock=lambda: now[0]) == []


def test_threads_running_before_and_other_names_are_not_counted():
    t, stop = _named("awake-timer")
    try:
        before = thread_guard.watched()
        assert t in before
        other, other_stop = _named("some-other-thread")
        try:
            assert thread_guard.leftovers(before) == []
        finally:
            other_stop.set()
    finally:
        stop.set()


def test_the_process_awake_clock_is_kept_and_a_closed_one_stops():
    awake_timer.awake_monotonic()  # the process's clock, started for the whole run
    assert any(thread_guard._kept(t) for t in threading.enumerate())
    assert not any(thread_guard._kept(t) for t in thread_guard.watched())
    before = thread_guard.watched()
    clock = AwakeClock()
    clock.now()
    assert [t.name for t in thread_guard.watched() - before] == ["awake-clock"]
    clock.close()
    assert thread_guard.leftovers(before) == []
    clock.now()  # read after close: no new ticker
    assert thread_guard.watched() - before == set()


def test_conftest_runs_the_guard_for_every_module():
    text = (Path(__file__).parent / "conftest.py").read_text(encoding="utf-8")
    assert '@pytest.fixture(scope="module", autouse=True)\ndef no_background_threads_left_running():' in text
    assert "thread_guard.leftovers(before)" in text
