"""WR-361: an element of an array that a function gives, read by an index that isn't a literal. sqlglot can't type
transform's, filter's, array_sort's or array_distinct's result as an array of arrays, so in transform(aa, x -> x)[0][n]
the outer index kept sqlglot's offset and read the element before (NULL for n = 0, where Spark gives aa[0][0]).
The same untyped result stopped a reverse of it inside another lambda with DuckDB's binder error."""

from __future__ import annotations

import time

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from tests.cpu_time import gc_paused

TABLE = ("CREATE TABLE q (aa ARRAY<ARRAY<INT>>, a ARRAY<INT>, n INT); INSERT INTO q VALUES "
         "(array(array(2, 3), array(0, 1), array(2, 3)), array(5, 6), 0)")


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    dialect = request.param

    def run(code):
        result = session.execute(CellRequest(code, "sql", dialect))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run(TABLE)).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("code, want", [
    ("SELECT transform(aa, x -> x)[0][n], transform(aa, x -> x)[n][n + 1] FROM q", [[2, 3]]),  # NULL and 2 before
    ("SELECT transform(aa, x -> reverse(x))[n][n], transform(aa, x -> x[n] * 2)[n + 1] FROM q", [[3, 0]]),
    ("SELECT filter(aa, x -> x[0] > 0)[n + 1][n] FROM q", [[2]]),
    ("SELECT array_sort(aa)[n][n], sort_array(aa)[n][n + 1], sort_array(aa, false)[n][n] FROM q", [[0, 1, 2]]),
    ("SELECT array_distinct(aa)[n + 1][n], reverse(array_sort(aa))[n][n] FROM q", [[0, 2]]),
    ("SELECT coalesce(aa, aa)[n][n], (CASE WHEN n = 0 THEN aa END)[n][n] FROM q", [[2, 2]]),
    ("SELECT transform(a, x -> x)[n], transform(aa, x -> x)[0][1] FROM q", [[5, 3]]),  # as before
    # a reverse of an element of such a result, inside another lambda: a binder error before
    ("SELECT transform(array(transform(aa, x -> x)[0]), x -> reverse(x))[0] FROM q", [["[3, 2]"]]),
    (("SELECT transform(array(transform(array(transform(aa, x -> x)[0]), x -> reverse(x))[0]), y -> reverse(y))[0] "
      "FROM q"), [["[2, 3]"]]),
])
def test_an_element_of_a_functions_array_is_read_from_zero(run, code, want):
    assert run(code) == want


def test_an_index_past_the_end_of_such_an_element_is_each_engines_answer(run):
    got = run("SELECT transform(aa, x -> x)[0][n - 1] FROM q")
    assert got == [[None]] or "[INVALID_ARRAY_INDEX] The index -1 is out of bounds" in str(got), got


def test_a_deep_transform_chain_stays_linear(run):
    def took(depth):
        value = "aa"
        for _ in range(depth):
            value = f"transform({value}, x -> x)"
        with gc_paused():  # tests/cpu_time.py: a collection isn't this work's time
            start = time.thread_time()
            got = run(f"SELECT {value}[n][n + 1] FROM q")
            assert got == [[3]], got
            return time.thread_time() - start
    took(2)
    # the best of three each: one slow read on a loaded CI runner failed a single run (RM, #3865's compat job: 1.79 s
    # against 6 x 0.06 s). The 0.05 s floor stays, so a quadratic read (9 times) still fails
    small, large = min(took(4) for _ in range(3)), min(took(12) for _ in range(3))
    assert large < max(small, 0.05) * 6  # 3 times as deep: well under the 9 times a quadratic read would take
