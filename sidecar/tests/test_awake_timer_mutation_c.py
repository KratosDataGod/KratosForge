"""AwakeClock.close from WR-967 at its edges (docs/quality/mutation/batch-842.md): a clock never read has no
ticker to stop, and close returns only once the ticker has ended."""

from __future__ import annotations

import threading

from fabric_desktop.awake_timer import AwakeClock


class SlowToEnd(AwakeClock):
    """A clock whose ticker takes a moment to end once closed, well inside close's wait of STEP + 1 s."""

    def _tick(self) -> None:
        super()._tick()
        threading.Event().wait(0.3)


def test_closing_a_clock_never_read_does_nothing():
    clock = AwakeClock()
    clock.close()  # no ticker was started: nothing to join
    clock.close()
    assert clock._ticker is None


def test_close_waits_for_the_ticker_to_end():
    clock = SlowToEnd()
    clock.now()
    ticker = clock._ticker
    assert ticker is not None and ticker.is_alive()
    clock.close()
    assert not ticker.is_alive()  # joined, not left to end on its own
