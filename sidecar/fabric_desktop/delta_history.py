"""A Delta table's commit history as a list, on every deltalake this app supports.

deltalake 1.6 returns ``DeltaTable.history()`` as a list. deltalake 1.7 returns a generator, which
can be read once: indexing it raises TypeError, and a second pass over it (one ``next()`` per
operation looked for, say) silently finds nothing. Every reader here goes through ``history`` below,
so the commits can be indexed and read as many times as needed whichever version is installed.
"""

from __future__ import annotations

from typing import Any


def history(table: Any, limit: int | None = None) -> list[dict[str, Any]]:
    """The table's commits, newest first, at most ``limit`` of them (None: all of them)."""
    return list(table.history() if limit is None else table.history(limit))
