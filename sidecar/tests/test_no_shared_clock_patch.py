"""No test sets a fake clock or sleep on the time module every thread shares. ``setattr(module.time,
"monotonic", fake)`` reaches every thread in the test process: a thread an earlier test left running
read a test's short list of ticks, which ran out (StopIteration) or moved on before the code under
test read it (seen on Windows CI). A fake ``sleep`` there is the same: one that records its waits
recorded a sleep from another thread too, and the test's exact list of waits failed. Use
``own_time(monkeypatch, module)`` from tests/module_time.py, which only that module sees."""

from __future__ import annotations

import ast
from pathlib import Path

TESTS = Path(__file__).resolve().parent
CLOCKS = {"monotonic", "monotonic_ns", "perf_counter", "perf_counter_ns", "time", "time_ns", "sleep"}
# Meant for the whole process: the computer waking from sleep (conftest's sleep_jump) and the wall
# clock set by hand mid-run. Both follow the real clock, so they never run out.
WHOLE_PROCESS = {("conftest.py", "sleep_jump"), ("test_clock_changes_mid_run.py", "wall")}


def _shared_clock_patches(path: Path) -> list[tuple[int, str]]:
    """(line, the function it is in) for each fake clock set on the shared time module."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    where: dict[int, str] = {}
    for fn in ast.walk(tree):  # outer functions first, so the innermost one is written last
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for node in ast.walk(fn):
                where[id(node)] = fn.name
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "setattr"
                and node.args):
            continue
        target, rest = node.args[0], node.args[1:]
        on_time = (isinstance(target, ast.Name) and target.id == "time") or (
            isinstance(target, ast.Attribute) and target.attr == "time")
        named = isinstance(target, ast.Constant) and isinstance(target.value, str) and \
            target.value.split(".")[-2:-1] == ["time"] and target.value.split(".")[-1] in CLOCKS
        if named or on_time and rest and isinstance(rest[0], ast.Constant) and rest[0].value in CLOCKS:
            found.append((node.lineno, where.get(id(node), "")))
    return sorted(found)


def test_no_test_sets_a_fake_clock_every_thread_reads():
    found = {}
    for path in sorted(TESTS.rglob("*.py")):
        lines = [line for line, fn in _shared_clock_patches(path) if (path.name, fn) not in WHOLE_PROCESS]
        if lines:
            found[path.name] = lines
    assert found == {}, found


def test_the_check_sees_each_way_of_writing_it(tmp_path):
    sample = tmp_path / "sample.py"
    sample.write_text(
        "def test_a(monkeypatch, mod):\n"
        "    monkeypatch.setattr(mod.time, 'monotonic', lambda: 1)\n"
        "    monkeypatch.setattr(time, 'time', lambda: 1)\n"
        "    monkeypatch.setattr('pkg.mod.time.perf_counter', lambda: 1)\n"
        "    monkeypatch.setattr(mod.time, 'sleep', lambda s: None)\n"
        "    monkeypatch.setattr(own_time(monkeypatch, mod), 'monotonic', lambda: 1)\n"
        "    monkeypatch.setattr(own_time(monkeypatch, mod), 'sleep', lambda s: None)\n", encoding="utf-8")
    assert _shared_clock_patches(sample) == [(2, "test_a"), (3, "test_a"), (4, "test_a"), (5, "test_a")]


def test_a_clock_set_through_own_time_is_that_modules_alone(monkeypatch):
    import sys
    import time
    import types

    from tests.module_time import own_time
    real, real_sleep = time.monotonic, time.sleep
    mod = types.ModuleType("mod")
    mod.time = time
    clock = iter([1.0])
    monkeypatch.setattr(own_time(monkeypatch, mod), "monotonic", lambda: next(clock))
    assert own_time(monkeypatch, mod) is mod.time and mod.time.sleep is time.sleep
    assert time.monotonic is real  # every other thread keeps the real clock
    assert mod.time.monotonic() == 1.0
    named = types.ModuleType("named_mod")
    named.time = time
    monkeypatch.setitem(sys.modules, "named_mod", named)
    monkeypatch.setattr(own_time(monkeypatch, "named_mod"), "sleep", lambda s: None)  # by its name too
    assert named.time.sleep(60) is None and time.sleep is real_sleep
