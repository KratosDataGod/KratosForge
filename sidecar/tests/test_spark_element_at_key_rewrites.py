"""WR-373: element_at's index was written from its SQL text, so a rewrite inside it was lost. element_at(m, a[k])
read a[k] from 1 (Spark's [] counts from 0) and gave a wrong answer, array_remove kept a NULL Spark drops, and
element_at(m, get(a, 0)) called a get DuckDB doesn't have. The index now goes in as its node. It is read once, so
nested element_at calls grow the SQL linearly. Answers are Spark 3.5.5's for the same queries."""

from __future__ import annotations

import time

import pytest

from fabric_desktop import sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from tests.cpu_time import gc_paused

TABLE = ("CREATE TABLE t (a ARRAY<INT>, m MAP<INT, STRING>, k INT); "
         "INSERT INTO t VALUES (array(1, 2, 3), map(1, 'a', 2, 'b'), 2)")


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
    ("SELECT element_at(m, a[k]) FROM t", [[None]]),  # a[2] is 3, not 2
    ("SELECT element_at(m, a[1]) FROM t", [["b"]]),
    ("SELECT element_at(m, get(a, 0)) FROM t", [["a"]]),
    ("SELECT element_at(m, array_position(array_remove(array(1, NULL, 2), 1), 2)) FROM t", [["b"]]),
    ("SELECT element_at(map(1, 'x', 2, 'y'), array_position(array_remove(array(1, NULL, 2), 1), 2)) FROM t",
     [["y"]]),
    ("SELECT element_at(m, element_at(a, k - 1)) FROM t", [["a"]]),
    ("SELECT element_at(a, element_at(a, 1)) FROM t", [[1]]),
    ("SELECT try_element_at(m, a[k - 2]) FROM t", [["a"]]),
    ("SELECT element_at(m, 1 + size(a) - 3) FROM t", [["a"]]),
    ("SELECT element_at(map('ab', 1), concat('a', 'b')) FROM t", [[1]]),
    ("SELECT element_at(map(0, 'z'), k - 2) FROM t", [["z"]]),  # a map's key 0 is a key, not an index
    ("SELECT element_at(a, k), element_at(a, -1) FROM t", [[2, 3]]),
])
def test_a_rewrite_inside_the_index_is_kept(run, code, want):
    assert run(code) == want


@pytest.mark.parametrize("code", [
    "SELECT element_at(a, k - 2) FROM t",
    "SELECT element_at(a, element_at(a, k - 2)) FROM t",  # the inner index 0 stops too
])
def test_an_arrays_index_0_still_stops(run, code):
    assert "The index 0 is invalid" in str(run(code))


def test_nested_calls_grow_the_sql_linearly():
    def written(depth: int) -> int:
        return len(sql.duckdb_sql(sql.parse("SELECT " + "element_at(m, " * depth + "k" + ")" * depth + " FROM t",
                                            "spark")[0]))
    sizes = [written(d) for d in (4, 8, 16)]
    assert sizes[2] - sizes[1] < 2.5 * (sizes[1] - sizes[0])  # each 4 levels add the same; doubling would be 2^n

    def fastest(depth: int) -> float:  # best of three: a slow runner adds time, not a shape
        # Thread CPU time, so other suites sharing the runner's CPU don't count (WR-949).
        times = []
        for _ in range(3):
            with gc_paused():  # tests/cpu_time.py: a collection isn't this work's time
                start = time.thread_time()
                written(depth)
                times.append(time.thread_time() - start)
        return min(times)
    assert fastest(32) < max(fastest(8), 0.05) * 9
