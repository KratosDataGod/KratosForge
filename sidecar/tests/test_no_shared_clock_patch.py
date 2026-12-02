"""No test sets a fake clock or sleep on the time module every thread shares. ``setattr(module.time,
"monotonic", fake)`` reaches every thread in the test process: a thread an earlier test left running
read a test's short list of ticks, which ran out (StopIteration) or moved on before the code under
test read it (seen on Windows CI). A fake ``sleep`` there is the same: one that records its waits
recorded a sleep from another thread too, and the test's exact list of waits failed. Use
``own_time(monkeypatch, module)`` from tests/module_time.py, which only that module sees.

``setattr(module.os, "replace", refused)`` is the same: named for one module, it refuses every thread's
replace. Use ``own_module(monkeypatch, module, "os")`` (or ``"os.path"``). A patch on bare ``os`` is
allowed: it says it is for the whole process, as it must be for code reached through the standard
library (pathlib, shutil, tempfile)."""

from __future__ import annotations

import ast
from pathlib import Path

TESTS = Path(__file__).resolve().parent
CLOCKS = {"monotonic", "monotonic_ns", "perf_counter", "perf_counter_ns", "time", "time_ns", "sleep"}
# Meant for the whole process: the computer waking from sleep (conftest's sleep_jump) and the wall
# clock set by hand mid-run. Both follow the real clock, so they never run out.
WHOLE_PROCESS = {("conftest.py", "sleep_jump"), ("test_clock_changes_mid_run.py", "wall")}


def _named_for_one_module_but_shared_os(target: ast.expr) -> bool:
    """``some_module.os``, ``some_module.os.path`` or ``"pkg.mod.os.x"``: named for one module, but it is
    the ``os`` every thread shares. A patch on bare ``os`` (or ``os.path``) says it is for the whole
    process, and stays allowed for code reached through the standard library (pathlib, shutil, tempfile)."""
    if isinstance(target, ast.Attribute) and target.attr == "os":
        return True
    if isinstance(target, ast.Attribute) and target.attr == "path" and isinstance(target.value, ast.Attribute):
        return target.value.attr == "os"
    if isinstance(target, ast.Constant) and isinstance(target.value, str):
        return "os" in target.value.split(".")[1:-1]
    return False


def _patched(node: ast.AST) -> tuple[ast.expr, list[ast.expr]] | None:
    """(what is patched, the name and value after it) for ``monkeypatch.setattr(target, name, value)``
    (by position or keyword), ``mock.patch("pkg.mod.attr")`` and ``mock.patch.object(target, name)``;
    None for any other node."""
    if not isinstance(node, ast.Call):
        return None
    func, kw = node.func, {k.arg: k.value for k in node.keywords if k.arg}
    if isinstance(func, ast.Attribute) and func.attr == "setattr" or isinstance(func, ast.Attribute) and \
            func.attr == "object" and _is_patch(func.value):
        first = node.args[0] if node.args else kw.get("target")
        rest = list(node.args[1:]) or [v for k, v in kw.items() if k in ("name", "attribute")]
        return (first, rest) if first is not None else None
    if _is_patch(func):
        first = node.args[0] if node.args else kw.get("target")
        return (first, []) if first is not None else None
    return None


def _is_patch(func: ast.expr) -> bool:
    return isinstance(func, ast.Name) and func.id == "patch" or isinstance(func, ast.Attribute) and func.attr == "patch"


def _shared_clock_patches(path: Path) -> list[tuple[int, str]]:
    """(line, the function it is in) for each fake clock or sleep set on the shared time module, and each
    fake set on the shared os through a module's name."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    where: dict[int, str] = {}
    for fn in ast.walk(tree):  # outer functions first, so the innermost one is written last
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for node in ast.walk(fn):
                where[id(node)] = fn.name
    found = []
    for node in ast.walk(tree):
        patched = _patched(node)
        if patched is None:
            continue
        target, rest = patched
        on_time = (isinstance(target, ast.Name) and target.id == "time") or (
            isinstance(target, ast.Attribute) and target.attr == "time")
        named = isinstance(target, ast.Constant) and isinstance(target.value, str) and \
            target.value.split(".")[-2:-1] == ["time"] and target.value.split(".")[-1] in CLOCKS
        os_named = _named_for_one_module_but_shared_os(target)
        if named or os_named or on_time and rest and isinstance(rest[0], ast.Constant) and rest[0].value in CLOCKS:
            found.append((node.lineno, where.get(id(node), "")))
    return sorted(found)


def test_no_test_sets_a_fake_clock_every_thread_reads():  # nor a fake os named for one module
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
        "    monkeypatch.setattr(own_time(monkeypatch, mod), 'sleep', lambda s: None)\n"
        "    monkeypatch.setattr(mod.os, 'replace', None)\n"
        "    monkeypatch.setattr(pkg.mod.os.path, 'exists', None)\n"
        "    monkeypatch.setattr('pkg.mod.os.replace', None)\n"
        "    monkeypatch.setattr(os, 'replace', None)\n"
        "    monkeypatch.setattr(os.path, 'exists', None)\n"
        "    monkeypatch.setattr('os.replace', None)\n"
        "    monkeypatch.setattr(own_module(monkeypatch, mod, 'os.path'), 'exists', None)\n"
        "    monkeypatch.setattr(target=mod.os, name='replace', value=None)\n"
        "    mock.patch('pkg.mod.time.monotonic')\n"
        "    patch.object(mod.os, 'replace')\n"
        "    mock.patch.object(mod.time, 'sleep')\n"
        "    mock.patch('pkg.mod.os.path.exists')\n"
        "    mock.patch('os.replace')\n"
        "    mock.patch.object(os, 'replace')\n", encoding="utf-8")
    assert _shared_clock_patches(sample) == [(n, "test_a") for n in (2, 3, 4, 5, 8, 9, 10, 15, 16, 17, 18, 19)]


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


def test_an_os_fake_set_through_own_module_is_that_modules_alone(monkeypatch):
    import os
    import types

    from tests.module_time import own_module
    real_replace, real_exists = os.replace, os.path.exists
    mod = types.ModuleType("mod")
    mod.os = os
    monkeypatch.setattr(own_module(monkeypatch, mod, "os"), "replace", lambda a, b: "fake")
    monkeypatch.setattr(own_module(monkeypatch, mod, "os.path"), "exists", lambda p: "fake")
    assert mod.os.replace(1, 2) == "fake" and mod.os.path.exists("x") == "fake"
    assert own_module(monkeypatch, mod, "os") is mod.os and mod.os.sep == os.sep and mod.os.path.join("a", "b") == os.path.join("a", "b")
    assert os.replace is real_replace and os.path.exists is real_exists  # every other module keeps the real ones
