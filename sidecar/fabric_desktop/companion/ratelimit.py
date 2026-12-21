"""A per-key rate table for the companion listener and the relay: at most ``limit`` attempts per key
in a sliding ``WINDOW``, held in a table of at most ``cap`` keys.

Each check forgets that key's attempts older than the window and moves the key to the end, so the
table runs from least to most recently seen. Keys whose attempts have all aged out are forgotten from
the front, a few at a time, so no check scans the table. When the table is full of keys still inside
their window, a new key is refused (fails closed): nothing is evicted, so a flood of new keys can
never reset a key that is being limited. It only keeps other new keys out until the flood ages out."""

from __future__ import annotations

from collections import deque
from typing import Callable

WINDOW = 60.0


class RateTable:
    def __init__(self, limit: int, cap: int, clock: Callable[[], float]):
        self.limit, self.cap, self.clock = limit, cap, clock
        self._seen: dict[str, deque[float]] = {}

    def __len__(self) -> int:
        return len(self._seen)

    def allow(self, key: str, limit: int | None = None) -> bool:
        now = self.clock()
        self._forget_quiet(now)
        recent = self._seen.pop(key, None)
        if recent is None:
            if len(self._seen) >= self.cap:
                return False  # full of keys still in their window: refuse rather than evict
            recent = deque()
        while recent and now - recent[0] > WINDOW:
            recent.popleft()
        self._seen[key] = recent  # now the most recently seen
        if len(recent) >= (self.limit if limit is None else limit):
            return False
        recent.append(now)
        return True

    def _forget_quiet(self, now: float) -> None:
        while self._seen:
            first = next(iter(self._seen))
            recent = self._seen[first]
            if recent and now - recent[-1] <= WINDOW:
                return
            del self._seen[first]
