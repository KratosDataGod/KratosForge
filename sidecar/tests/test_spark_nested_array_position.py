"""WR-374: array_contains and array_position were written outermost first, each from its arguments' text, so an
inner array_position or array_contains stayed DuckDB's. array_position gave NULL for "not found" where Spark gives
0, so array_contains(array(0), array_position(a, 9)) was NULL where Spark says true. They are now written innermost
first, each inner tree put in place as it is and read once, so nesting grows the SQL linearly. Answers are Spark
3.5.5's for the same queries."""

from __future__ import annotations

import time

import pytest

from fabric_desktop import sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from tests.cpu_time import gc_paused

TABLE = "CREATE TABLE t (a ARRAY<INT>, k INT); INSERT INTO t VALUES (array(1, 2, 3), 2)"


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run(TABLE)).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("code, want", [
    ("SELECT array_contains(array(0), array_position(a, 9)) FROM t", [[True]]),
    ("SELECT array_position(array(0), array_position(a, 9)) FROM t", [[1]]),
    ("SELECT array_position(array(0, 1), array_position(a, 1)) FROM t", [[2]]),
    ("SELECT array_contains(array(true), array_contains(a, 9)) FROM t", [[False]]),
    ("SELECT array_position(array(false), array_contains(array(1, NULL), 9)) FROM t", [[None]]),
    ("SELECT array_position(array(array_position(a, 9)), 0) FROM t", [[1]]),
    ("SELECT array_contains(array(1L), array_position(array(5, 6), array_position(a, 2) + 4)) FROM t", [[False]]),
    ("SELECT array_position(a, 9), array_position(a, 3), array_contains(a, 2) FROM t", [[0, 3, True]]),
])
def test_an_inner_call_answers_as_spark(run, code, want):
    assert run(code) == want


def test_a_volatile_value_is_still_read_once(run):
    assert run("SELECT array_contains(array(rand()), 2) FROM t") == [[False]]


@pytest.mark.parametrize("call", ["array_position(array(0), ", "array_contains(array(false), "])
def test_nesting_grows_the_sql_linearly(call):
    def written(depth: int) -> str:
        return sql.duckdb_sql(sql.parse("SELECT " + call * depth + "k" + ")" * depth + " FROM t", "spark")[0])
    sizes = [len(written(d)) for d in (4, 8, 16)]
    assert sizes[2] - sizes[1] < 2.5 * (sizes[1] - sizes[0])  # the same per level; reading twice doubled it
    assert written(20)  # read as deeply as before, where each outer one held the inner one's text

    def fastest(depth: int) -> float:  # best of three: a slow runner adds time, not a shape
        # Thread CPU time, so other suites sharing the runner's CPU don't count (WR-949).
        times = []
        for _ in range(3):
            with gc_paused():  # tests/cpu_time.py: a collection isn't this work's time
                start = time.thread_time()
                written(depth)
                times.append(time.thread_time() - start)
        return min(times)
    assert fastest(20) < max(fastest(5), 0.05) * 9
