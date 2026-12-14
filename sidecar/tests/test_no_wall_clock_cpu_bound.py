"""A test that bounds how long its own code takes measures CPU time, not the wall clock.

``assert time.perf_counter() - start < 2`` around a parser or a regex fails whenever another suite
shares the CPU (seen on the DuckDB 2 lane), though the code under test is as fast as ever. For work
done on the test's own thread, ``time.thread_time()`` keeps the same bound and counts only that
thread: other suites, other processes and threads a test left behind don't. The 300 s per-test
limit in conftest still catches a hang.

A bound on real waiting (a thread, a child process, a socket, a time limit, DuckDB on its own
threads) has to stay on the wall clock: CPU time leaves the waiting out, so a slow path would pass.
Mark such a bound with ``# wall clock: <why>`` on its line or the line above.

Elapsed wall time collected into a list counts too, whether appended as it is
(``times.append(time.perf_counter() - start)``) or through a name holding it (WR-951): the list's least is a
bound by another name, and two depth-ratio tests failed on a compat job that way while the guard looked only
at asserts (WR-949)."""

from __future__ import annotations

import ast
import warnings
from pathlib import Path

TESTS = Path(__file__).resolve().parent
WALL = {"monotonic", "monotonic_ns", "perf_counter", "perf_counter_ns", "time", "time_ns"}
MARK = "# wall clock:"


def _clocks(tree: ast.AST) -> tuple[set[str], set[str]]:
    """The names the time module goes by in a file (``import time as t``), and the wall clocks
    imported by name (``from time import perf_counter as pc``)."""
    modules, functions = {"time"}, set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {a.asname or a.name for a in node.names if a.name == "time"}
        elif isinstance(node, ast.ImportFrom) and node.module == "time":
            functions |= {a.asname or a.name for a in node.names if a.name in WALL}
    return modules, functions


def _wall(node: ast.AST, modules: set[str], functions: set[str]) -> bool:
    """A call of a wall clock: ``time.monotonic()``, ``t.perf_counter_ns()``, ``pc()``."""
    if not (isinstance(node, ast.Call) and not node.args):
        return False
    fn = node.func
    if isinstance(fn, ast.Attribute):
        return fn.attr in WALL and isinstance(fn.value, ast.Name) and fn.value.id in modules
    return isinstance(fn, ast.Name) and fn.id in functions


def _elapsed(node: ast.AST, names: set[str], modules: set[str], functions: set[str]) -> bool:
    """``<wall clock>() - start``, or a name assigned one (``took = time.monotonic() - t0``)."""
    if isinstance(node, ast.Name):
        return node.id in names
    return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub) and _wall(node.left, modules, functions)


def _bound(test: ast.AST, names: set[str], modules: set[str], functions: set[str]) -> bool:
    """An upper bound on elapsed wall time, as a whole assert or one part of one: ``elapsed < limit``
    or ``limit > elapsed`` (a lower bound is real time passing, not a budget)."""
    for c in ast.walk(test):
        if not isinstance(c, ast.Compare):
            continue
        sides = [c.left, *c.comparators]
        for op, left, right in zip(c.ops, sides[:-1], sides[1:], strict=True):
            if isinstance(op, (ast.Lt, ast.LtE)) and _elapsed(left, names, modules, functions):
                return True
            if isinstance(op, (ast.Gt, ast.GtE)) and _elapsed(right, names, modules, functions):
                return True
    return False


def _own_nodes(scope: ast.AST):
    """The nodes of ``scope``, leaving out the functions defined in it: each is a scope of its own, so a name
    one function assigns the elapsed wall time to doesn't make another function's same name count."""
    todo = list(ast.iter_child_nodes(scope))
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        yield node
        todo.extend(ast.iter_child_nodes(node))


def _collected(node: ast.AST, names: set[str], modules: set[str], functions: set[str]) -> bool:
    """``times.append(<wall clock>() - start)``, or of a name holding it (``took = ...; times.append(took)``):
    elapsed wall time kept for a best-of bound."""
    return (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == "append"
            and len(node.value.args) == 1 and _elapsed(node.value.args[0], names, modules, functions))


def unmarked_wall_clock_bounds(source: str) -> list[int]:
    lines = source.splitlines()
    with warnings.catch_warnings():  # a test file's own invalid escapes are its business, not this check's
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(source)
    modules, functions = _clocks(tree)
    found = set()
    scopes = [tree, *(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))]
    for scope in scopes:
        own = list(_own_nodes(scope))
        names = {t.id for n in own if isinstance(n, ast.Assign)
                 and _elapsed(n.value, set(), modules, functions) for t in n.targets if isinstance(t, ast.Name)}
        for node in own:
            if isinstance(node, ast.Assert) and _bound(node.test, names, modules, functions) or _collected(node, names, modules, functions):
                here = lines[node.lineno - 1]
                above = lines[node.lineno - 2] if node.lineno > 1 else ""
                if MARK not in here and MARK not in above:
                    found.add(node.lineno)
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
        "took = time.monotonic() - start",  # 17
        "assert took < 2",  # 18: a name holding the elapsed time
        "assert 2 > time.monotonic() - start",  # 19: reversed
        "assert took > 0.25",  # a lower bound
        "import time as t",
        "from time import perf_counter_ns as pc",
        "assert t.perf_counter() - start < 2",  # 23
        "assert pc() - start < 2",  # 24
        "spent = time.thread_time() - start",
        "assert spent < 2",
        "def a():",
        "    took = time.monotonic() - start",
        "    assert took < 2",  # 29
        "def b():",
        "    took = time.thread_time() - start",
        "    assert took < 2",  # another function's took, on thread CPU time
        "times = []",
        "times.append(time.perf_counter() - start)",  # 34: collected for a best of three
        "times.append(time.thread_time() - start)",
        "times.append(took)",  # 36: a name holding the elapsed wall time
        "times.append(spent)",  # thread CPU time
        "times.append(time.monotonic() - start)  # wall clock: waits on the disk",
    ])
    assert unmarked_wall_clock_bounds(sample) == [4, 5, 6, 7, 8, 18, 19, 23, 24, 29, 34, 36]
