"""WR-356: a[i] counts from 0 in Databricks and Spark SQL and from 1 in DuckDB. sqlglot adds DuckDB's 1 only to an
index it can type as a whole number, on a base it types as an array or can't type, so two reads gave a wrong
answer with no error: an array read by a column (a[n] with n = 0 was NULL, a[n + 1] the first element) or by a
lambda's index (transform(a, (x, i) -> a[i])), and a map column's literal key (m[0] read key 1). Each bracket is
now typed from the session's tables before the SQL is written."""

from __future__ import annotations

import time

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from tests.cpu_time import gc_paused

TABLE = ("CREATE TABLE q (a ARRAY<INT>, m MAP<INT, STRING>, ms MAP<STRING, INT>, n INT, b BIGINT, "
         "aa ARRAY<ARRAY<INT>>, ma MAP<INT, ARRAY<INT>>, am ARRAY<MAP<INT, STRING>>); INSERT INTO q VALUES "
         "(array(7, 8), map(0, 'zero', 1, 'one'), map('k', 5), 0, 1, array(array(1, 2), array(3, 4)), "
         "map(0, array(5, 6)), array(map(0, 'p'), map(1, 'q')))")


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
    # an array read by a column or an expression
    ("SELECT a[n], a[n + 1], a[b] FROM q", [[7, 8, 8]]),
    ("SELECT array(7, 8)[n] FROM q", [[7]]),
    ("SELECT a[n] FROM q WHERE a[n] = 7", [[7]]),
    ("SELECT n FROM q ORDER BY a[n] DESC", [[0]]),
    ("SELECT aa[n][n + 1], aa[n + 1][n] FROM q", [[2, 3]]),
    ("SELECT ma[n][n + 1] FROM q", [[6]]),  # a map's key, then an array's index
    ("SELECT am[n + 1][1] FROM q", [["q"]]),  # an array's index, then a map's key
    ("SELECT reverse(a)[n], transform(a, x -> x * 2)[n], array_sort(a)[n + 1] FROM q", [[8, 14, 8]]),
    ("SELECT split('x,y', ',')[n] FROM q", [["x"]]),
    ("WITH c AS (SELECT a, n FROM q) SELECT a[n] FROM c", [[7]]),
    # a lambda's index, or its variable
    ("SELECT transform(a, (x, i) -> a[i]) FROM q", [["[7, 8]"]]),
    ("SELECT transform(a, (x, i) -> array(10, 20)[i]) FROM q", [["[10, 20]"]]),
    ("SELECT transform(aa, x -> x[n]) FROM q", [["[1, 3]"]]),
    ("SELECT transform(aa, (x, i) -> x[i]) FROM q", [["[1, 4]"]]),
    # a map's key, as written
    ("SELECT m[n], m[n + 1], m[0], m[1] FROM q", [["zero", "one", "zero", "one"]]),
    ("SELECT map(0, 'z')[n], map(0, 'z')[0] FROM q", [["z", "z"]]),
    ("SELECT ms['k'] FROM q", [[5]]),
    # as before: literals, size(a) - 1, element_at (from 1)
    ("SELECT a[0], a[1], a[size(a) - 1] FROM q", [[7, 8, 8]]),
    ("SELECT element_at(a, n + 1), element_at(m, 0), element_at(a, -1) FROM q", [[7, "zero", 8]]),
    ("SELECT named_struct('f', 1).f, named_struct('f', 1)['f']", [[1, 1]]),
])
def test_an_index_counts_from_zero_and_a_key_is_read_as_written(run, code, want):
    assert run(code) == want


def test_a_deep_index_chain_stays_linear(run):
    def took(depth):
        value = "aa"
        for _ in range(depth):
            value = f"array({value})"
        with gc_paused():  # tests/cpu_time.py: a collection isn't this work's time
            start = time.thread_time()
            got = run(f"SELECT {value}{'[n]' * depth}[n][n + 1] FROM q")
            assert got == [[2]], got
            return time.thread_time() - start
    took(2)
    # the best of three each: one slow read on a loaded CI runner failed a single run (RM, #3865's compat job: 1.79 s
    # against 6 x 0.06 s). The 0.05 s floor stays, so a quadratic read (9 times) still fails
    small, large = min(took(4) for _ in range(3)), min(took(12) for _ in range(3))
    assert large < max(small, 0.05) * 6  # 3 times as deep: well under the 9 times a quadratic read would take
