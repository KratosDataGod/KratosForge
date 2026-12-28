"""WR-370: the MAP forms WR-367 and WR-369 missed in a Spark or Databricks SQL cell, each of which stopped with
DuckDB's binder error (ARRAY_LENGTH or UNNEST of a MAP):

- explode, posexplode, explode_outer and LATERAL VIEW explode of a map a function builds (map_filter, map_concat,
  transform_values): sqlglot can't type what those return, so the map is typed from its own form.
- a size inside another size's argument (size(map('x', size(m)))): the outer one was written from text, which
  dropped the inner one's mark.
- a size in arithmetic in a Spark cell (size(m) * 2): Spark's overflow-checked arithmetic puts it inside casts,
  and sqlglot doesn't type inside a cast.

Answers are Spark 3.5's for the same queries."""

from __future__ import annotations

import time

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from tests.cpu_time import gc_paused

TABLE = ("CREATE TABLE t (id INT, m MAP<STRING, INT>); INSERT INTO t VALUES "
         "(1, map('a', 1, 'b', 2)), (2, map()), (3, NULL)")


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
    ("SELECT id, explode(map_filter(m, (k, v) -> v > 1)) FROM t ORDER BY id", [[1, "b", 2]]),
    ("SELECT id, posexplode(map_filter(m, (k, v) -> v > 1)) FROM t ORDER BY id", [[1, 0, "b", 2]]),
    ("SELECT id, explode_outer(map_filter(m, (k, v) -> v > 1)) FROM t ORDER BY id",
     [[1, "b", 2], [2, None, None], [3, None, None]]),
    ("SELECT id, k, v FROM t LATERAL VIEW explode(map_filter(m, (k, v) -> v > 1)) x AS k, v ORDER BY id",
     [[1, "b", 2]]),
    ("SELECT id, k FROM t LATERAL VIEW OUTER explode(map_filter(m, (k, v) -> v > 1)) x AS k, v ORDER BY id",
     [[1, "b"], [2, None], [3, None]]),
    ("SELECT explode(map_concat(m, map('z', 9))) FROM t WHERE id = 1 ORDER BY key", [["a", 1], ["b", 2], ["z", 9]]),
    ("SELECT explode(transform_values(m, (k, v) -> v + 1)) FROM t WHERE id = 1 ORDER BY key", [["a", 2], ["b", 3]]),
])
def test_a_built_maps_explode(run, code, want):
    assert run(code) == want


@pytest.mark.parametrize("code, want", [
    ("SELECT id, size(map('x', size(m))) FROM t ORDER BY id", [[1, 1], [2, 1], [3, 1]]),
    ("SELECT id, size(map(size(m), 'v')) FROM t WHERE id < 3 ORDER BY id", [[1, 1], [2, 1]]),
    ("SELECT id, size(m) + size(m), size(m) * 2, size(m) - 1 FROM t WHERE id < 3 ORDER BY id",
     [[1, 4, 4, 1], [2, 0, 0, -1]]),
    ("SELECT id, size(map_filter(m, (k, v) -> v > 1)) * 10 FROM t WHERE id < 3 ORDER BY id", [[1, 10], [2, 0]]),
])
def test_a_size_inside_another_or_in_arithmetic(run, code, want):
    assert run(code) == want


def test_arrays_keep_their_forms(run):
    assert run("SELECT size(array(size(m), 1)) * 2 FROM t WHERE id = 1") == [[4]]
    assert run("SELECT explode(filter(array(1, 2, 3), x -> x > 1)) ORDER BY 1") == [[2], [3]]


def _nested(kind: str, depth: int) -> str:
    value = "m" if kind == "map" else "array(1, 2)"
    for i in range(depth):
        value = f"map('x{i}', size({value}))" if kind == "map" else f"array(size({value}))"
    return f"SELECT size({value}) FROM t WHERE id = 1"


@pytest.mark.parametrize("kind", ["map", "array"])
def test_nested_sizes_grow_linearly(run, kind):
    # Each size is put in the one around it as its tree and read once there, so the SQL grows by the same amount
    # each level; written from text, each level read the one inside twice and doubled.
    from fabric_desktop import sql
    sizes = [len(sql.duckdb_sql(sql.parse(_nested(kind, d), "spark")[0])) for d in (2, 4, 8)]
    assert sizes[2] - sizes[1] < 2.5 * (sizes[1] - sizes[0])

    def fastest(depth: int) -> float:  # the rewrite's own (Python) time, best of three: a slow runner adds time
        times = []
        for _ in range(3):
            with gc_paused():  # tests/cpu_time.py: a collection isn't this work's time
                start = time.thread_time()
                assert run(_nested(kind, depth)) == [[1]]
                times.append(time.thread_time() - start)
        return min(times)
    # 4x the depth: about 4x the time when linear, 16x when quadratic, and far more when it doubles per level
    assert fastest(8) < max(fastest(2), 0.05) * 9


def test_array_size_of_null_stays_null(run):
    # array_size is NULL for NULL in both dialects (as in Spark), unlike size's -1 with ANSI off
    assert run("SELECT array_size(CAST(NULL AS ARRAY<INT>)), array_size(array(size(m))) FROM t WHERE id = 1") == \
        [[None, 1]]
