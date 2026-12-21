"""Timing a test's own CPU work without the garbage collector's.

A ratio test times the same work at two sizes with ``time.thread_time()``. A full collection of a long test run's
heap (an xdist worker's, after thousands of tests) also runs on the test's thread, so it counts as the test's CPU
time, and it lands more often in the longer samples: a linear rewrite read 8.6 times as long at four times the
depth on CI, against its 8x bound. ``with gc_paused():`` around the timed work keeps the collector out of it.
"""

from __future__ import annotations

import gc
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def gc_paused() -> Iterator[None]:
    """Collection off for the block, then back as it was."""
    collecting = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if collecting:
            gc.enable()
