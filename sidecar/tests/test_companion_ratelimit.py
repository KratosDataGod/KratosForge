"""companion/ratelimit.py: the per-minute limit holds and the table never grows past its cap."""

from __future__ import annotations

from fabric_desktop.companion import listener as L
from fabric_desktop.companion import relay as R
from fabric_desktop.companion.ratelimit import WINDOW, RateTable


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


def test_many_new_keys_never_grow_the_table_past_its_cap() -> None:
    clock = Clock()
    t = RateTable(3, 50, clock)
    for i in range(10_000):
        t.allow(f"k{i}")
        clock.now += 0.001  # all within one minute: every key is still busy
        assert len(t) <= 50
    assert len(t) == 50


def test_quiet_keys_go_first_and_a_limited_key_is_remembered() -> None:
    clock = Clock()
    t = RateTable(2, 10, clock)
    for i in range(8):
        t.allow(f"old{i}")
    clock.now += WINDOW + 1  # the old keys have nothing left in the window
    assert t.allow("busy") and t.allow("busy") and not t.allow("busy")
    for i in range(5):
        t.allow(f"new{i}")  # 14 keys: past the cap of 10
    assert len(t) <= 10
    assert not any(f"old{i}" in t._seen for i in range(8))
    assert not t.allow("busy")  # still limited: it wasn't forgotten


def test_the_relay_and_the_listener_keep_bounded_tables() -> None:
    clock = Clock()
    relay = R.Relay(clock=clock)
    for i in range(R.RATE_KEYS * 3):
        relay._ips.allow(f"10.0.{i // 256}.{i % 256}", R.PER_IP)
        relay._keys.allow(f"{i:064x}", R.PER_KEY)
    assert len(relay._ips) <= R.RATE_KEYS and len(relay._keys) <= R.RATE_KEYS
    lis = L.Listener.__new__(L.Listener)
    lis.clock = clock
    lis._attempts = RateTable(L.PER_IP, 1024, lambda: lis.clock())
    for i in range(5000):
        lis._allow(f"192.168.{i // 256}.{i % 256}")
    assert len(lis._attempts) <= 1024
