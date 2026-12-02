"""A fake clock for one module only.

``monkeypatch.setattr(some_module.time, "monotonic", fake)`` patches the ``time`` module itself, which
every thread in the test process shares: a thread a test left running, or the test runner's own,
reads the fake too. A fake that is a short list of ticks then runs out (StopIteration) or hands the
code under test the wrong tick, and a fake ``sleep`` that records its waits records other threads' too. ``own_time(monkeypatch, some_module)`` gives that module its own view
of ``time`` instead; set the fake on it and only that module sees it::

    monkeypatch.setattr(own_time(monkeypatch, comments_service), "monotonic", lambda: next(clock))
"""

from __future__ import annotations

import importlib
import time
from types import ModuleType
from typing import Any


class ModuleTime:
    """The ``time`` module as one module sees it: whatever is set here is that module's own, and the
    rest is the real ``time``."""

    def __getattr__(self, name: str) -> Any:
        return getattr(time, name)


def own_time(monkeypatch: Any, module: ModuleType | str) -> ModuleTime:
    """``module``'s own ``time`` (a module, or its dotted name), put in place for this test (the same one
    again if it already has it)."""
    if isinstance(module, str):
        module = importlib.import_module(module)
    current = module.time
    if isinstance(current, ModuleTime):
        return current
    assert current is time, f"{module.__name__}.time isn't the time module"
    view = ModuleTime()
    monkeypatch.setattr(module, "time", view)
    return view
