"""A fake for one module only.

``monkeypatch.setattr(some_module.time, "monotonic", fake)`` patches the ``time`` module itself, which
every thread in the test process shares: a thread a test left running, or the test runner's own,
reads the fake too. A fake that is a short list of ticks then runs out (StopIteration) or hands the
code under test the wrong tick, and a fake ``sleep`` that records its waits records other threads' too.
``os`` is the same: ``setattr(some_module.os, "replace", refused)`` refuses every thread's replace.
``own_time(monkeypatch, some_module)`` gives that module its own view of ``time`` instead, and
``own_module(monkeypatch, some_module, "os")`` (or ``"os.path"``) its own ``os``; set the fake on it
and only that module sees it::

    monkeypatch.setattr(own_time(monkeypatch, comments_service), "monotonic", lambda: next(clock))
    monkeypatch.setattr(own_module(monkeypatch, jsonfile, "os"), "replace", refused)
"""

from __future__ import annotations

import importlib
import time
from types import ModuleType
from typing import Any


class ModuleView:
    """A module as one module sees it: whatever is set here is that module's own, and the rest is the
    real module."""

    def __init__(self, real: ModuleType) -> None:
        object.__setattr__(self, "_real", real)

    def __getattr__(self, name: str) -> Any:
        return getattr(object.__getattribute__(self, "_real"), name)


class ModuleTime(ModuleView):
    """The ``time`` module as one module sees it."""

    def __init__(self) -> None:
        super().__init__(time)


def own_module(monkeypatch: Any, module: Any, name: str) -> ModuleView:
    """``module``'s own view of the module it calls ``name`` (``"os"``, or ``"os.path"`` through its own
    ``os``), put in place for this test (the same one again if it already has it). ``module`` is a module,
    its dotted name, or a view."""
    if isinstance(module, str):
        module = importlib.import_module(module)
    head, _, rest = name.partition(".")
    current = getattr(module, head)
    if not isinstance(current, ModuleView):
        assert isinstance(current, ModuleType), f"{getattr(module, '__name__', module)}.{head} isn't a module"
        view = ModuleTime() if current is time else ModuleView(current)
        monkeypatch.setattr(module, head, view)
        current = view
    return own_module(monkeypatch, current, rest) if rest else current


def own_time(monkeypatch: Any, module: ModuleType | str) -> ModuleView:
    """``module``'s own ``time`` (a module, or its dotted name), put in place for this test (the same one
    again if it already has it)."""
    if isinstance(module, str):
        module = importlib.import_module(module)
    assert isinstance(module.time, ModuleView) or module.time is time, f"{module.__name__}.time isn't the time module"
    return own_module(monkeypatch, module, "time")
