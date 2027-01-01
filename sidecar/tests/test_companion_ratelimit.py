"""companion/ratelimit.py: the per-minute limit holds and the table never grows past its cap."""

from __future__ import annotations

from fabric_desktop.companion import listener as L
from fabric_desktop.companion import relay as R
from fabric_desktop.companion.ratelimit import WINDOW, RateTable
from tests.cpu_time import gc_paused


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_limit_holds_within_a_minute_and_frees_after() -> None:
    clock = Clock()
    t = RateTable(3, 100, clock)
    assert [t.allow("a") for _ in range(4)] == [True, True, True, False]
    clock.now += WINDOW + 1
    assert t.allow("a")


def test_100k_new_keys_keep_the_table_at_its_cap_and_a_limited_key_stays_limited() -> None:
    import time
    clock = Clock()
    t = RateTable(2, 4096, clock)
    assert t.allow("phone") and t.allow("phone") and not t.allow("phone")
    with gc_paused():
        started = time.thread_time()
        refused = 0
        for i in range(100_000):
            refused += not t.allow(f"k{i}")
            clock.now += 0.0001  # all within one minute: every key is still in its window
        assert len(t) == 4096 and refused == 100_000 - 4095
        assert time.thread_time() - started < 5  # CPU on this thread: no check scans the table
    assert not t.allow("phone")  # the flood didn't reset it


def test_once_the_flood_ages_out_new_keys_get_in_again() -> None:
    clock = Clock()
    t = RateTable(2, 10, clock)
    for i in range(10):
        t.allow(f"old{i}")
    assert not t.allow("new")  # full: refused, not evicted
    clock.now += WINDOW + 1
    assert t.allow("new") and len(t) == 1


def test_the_relay_and_the_listener_keep_bounded_tables() -> None:
    clock = Clock()
    relay = R.Relay(clock=clock)
    for i in range(R.RATE_KEYS * 3):
        relay._ips.allow(f"10.0.{i // 256}.{i % 256}", R.PER_IP)
        relay._keys.allow(f"{i:064x}", R.PER_KEY)
    assert len(relay._ips) == R.RATE_KEYS and len(relay._keys) == R.RATE_KEYS
    lis = L.Listener.__new__(L.Listener)
    lis.clock = clock
    lis._attempts = RateTable(L.PER_IP, 1024, lambda: lis.clock())
    for i in range(5000):
        lis._allow(f"192.168.{i // 256}.{i % 256}")
    assert len(lis._attempts) <= 1024
