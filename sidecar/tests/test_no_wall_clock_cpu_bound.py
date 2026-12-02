"""A test that bounds how long its own code takes measures CPU time, not the wall clock.

``assert time.perf_counter() - start < 2`` around a parser or a regex fails whenever another suite
shares the CPU (seen on the DuckDB 2 lane), though the code under test is as fast as ever. For work
done on the test's own thread, ``time.thread_time()`` keeps the same bound and counts only that
thread: other suites, other processes and threads a test left behind don't. The 300 s per-test
limit in conftest still catches a hang.

A bound on real waiting (a thread, a child process, a socket, a time limit, DuckDB on its own
threads) has to stay on the wall clock: CPU time leaves the waiting out, so a slow path would pass.
Mark such a bound with ``# wall clock: <why>`` on its line or the line above."""

from __future__ import annotations

import ast
import warnings
from pathlib import Path

TESTS = Path(__file__).resolve().parent
WALL = {"monotonic", "perf_counter", "time"}
MARK = "# wall clock:"


def _wall(node: ast.AST) -> bool:
    """``time.monotonic()``, ``time.perf_counter()`` or ``time.time()``, or a bare ``perf_counter()``/``monotonic()``."""
    if not (isinstance(node, ast.Call) and not node.args):
        return False
    fn = node.func
    if isinstance(fn, ast.Attribute):
        return fn.attr in WALL and isinstance(fn.value, ast.Name) and fn.value.id == "time"
    return isinstance(fn, ast.Name) and fn.id in WALL - {"time"}


def _bound(node: ast.AST) -> bool:
    """``<wall clock>() - start < limit``, as a whole assert or one part of one."""
    return any(isinstance(c, ast.Compare) and isinstance(c.ops[0], (ast.Lt, ast.LtE))
               and isinstance(c.left, ast.BinOp) and isinstance(c.left.op, ast.Sub) and _wall(c.left.left)
               for c in ast.walk(node))


def unmarked_wall_clock_bounds(source: str) -> list[int]:
    lines = source.splitlines()
    found = []
    with warnings.catch_warnings():  # a test file's own invalid escapes are its business, not this check's
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert) and _bound(node.test):
            here = lines[node.lineno - 1]
            above = lines[node.lineno - 2] if node.lineno > 1 else ""
            if MARK not in here and MARK not in above:
                found.append(node.lineno)
    return sorted(found)


def test_no_test_bounds_its_own_work_by_the_wall_clock():
    found = [f"{path.relative_to(TESTS)}:{line}" for path in sorted(TESTS.rglob("*.py"))
             for line in unmarked_wall_clock_bounds(path.read_text(encoding="utf-8"))]
    assert not found, ("These bound a test's time by the wall clock. For work on the test's own thread use "
                       f"time.thread_time(); for real waiting, mark the line '{MARK} <why>':\n  "
                       + "\n  ".join(found))


def test_the_check_finds_each_form_and_accepts_the_marked_and_cpu_ones():
    sample = "\n".join([
        "import time",
        "from time import perf_counter",
        "start = time.monotonic()",
        "assert time.monotonic() - start < 2",  # 4
        "assert time.perf_counter() - start < 2, 'linear'",  # 5
        "assert time.time() - start <= 2",  # 6
        "assert perf_counter() - start < 2",  # 7
        "assert ok and time.monotonic() - start < 2",  # 8
        "assert time.monotonic() - start < 2  # wall clock: waits on a thread",
        "# wall clock: waits on a child process",
        "assert time.monotonic() - start < 2",
        "assert time.thread_time() - start < 2",
        "assert time.process_time() - start < 2",
        "assert time.monotonic() - start > 0.25",  # a lower bound is real time passing, not a budget
        "while time.monotonic() - start < 2:",
        "    pass",
    ])
    assert unmarked_wall_clock_bounds(sample) == [4, 5, 6, 7, 8]
