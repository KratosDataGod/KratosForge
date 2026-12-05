"""A per-key rate table for the companion listener and the relay: at most ``limit`` attempts per key
in a sliding ``WINDOW``, held in a table of at most ``cap`` keys.

Each check forgets the attempts that have aged out of the window. Every access moves its key to the
end of the table, so the oldest key is always first. Past ``cap`` the table first forgets keys with
no attempt left in the window, then, if many keys are all busy at once, the least recently seen.
That last step can forget a key that was being limited. Losing a few at the very edge of the table
is the price of a table that never grows, and the other limits (unauthenticated connections at
once, signatures) still hold."""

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
        recent = self._seen.pop(key, None) or deque()
        while recent and now - recent[0] > WINDOW:
            recent.popleft()
        self._seen[key] = recent  # now the most recently seen
        ok = len(recent) < (self.limit if limit is None else limit)
        if ok:
            recent.append(now)
        if len(self._seen) > self.cap:
            self._shrink(now)
        return ok

    def _shrink(self, now: float) -> None:
        for k in [k for k, v in self._seen.items() if not v or now - v[-1] > WINDOW]:
            del self._seen[k]
        while len(self._seen) > self.cap:
            del self._seen[next(iter(self._seen))]
