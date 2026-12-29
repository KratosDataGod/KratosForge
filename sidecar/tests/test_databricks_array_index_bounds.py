"""WR-360: a[i] with an index below 0, or past the end, in Databricks and Spark SQL. DuckDB reads a negative index
from the end, so a[-2] (or a[n - 1] with n = -1) gave the first element with no error. Spark 3.5 (ANSI off) gives
NULL for any index out of range; Databricks SQL (ANSI on) stops with INVALID_ARRAY_INDEX, as its docs say for the
bracket operator. element_at and get keep their own rules."""

from __future__ import annotations

import time

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from tests.cpu_time import gc_paused

TABLE = ("CREATE TABLE q (a ARRAY<INT>, n INT, z INT, aa ARRAY<ARRAY<INT>>, am ARRAY<MAP<INT, STRING>>, "
         "m MAP<INT, STRING>); INSERT INTO q VALUES (array(7, 8), -1, 0, array(array(1, 2), array(3, 4)), "
         "array(map(0, 'p'), map(-1, 'q')), map(-1, 'minus'))")
STOP = "[INVALID_ARRAY_INDEX] The index {i} is out of bounds. The array has {n} elements."


def _session(dialect):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", dialect))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run(TABLE)).startswith("error")
    return session, run


@pytest.fixture(scope="module")
def spark():
    session, run = _session("spark")
    yield run
    session.close()


@pytest.fixture(scope="module")
def databricks():
    session, run = _session("databricks")
    yield run
    session.close()


OUT_OF_RANGE = [
    # (query, the index Databricks names, the array's size)
    ("SELECT a[-1] FROM q", -1, 2),
    ("SELECT a[-2] FROM q", -2, 2),  # read the first element from the end before
    ("SELECT a[n] FROM q", -1, 2),
    ("SELECT a[n - 1] FROM q", -2, 2),
    ("SELECT a[2] FROM q", 2, 2),
    ("SELECT a[z + 2] FROM q", 2, 2),
    ("SELECT array(7, 8, 9)[n] FROM q", -1, 3),
    ("SELECT aa[n][0] FROM q", -1, 2),  # the outer index of a chain
    ("SELECT aa[0][n - 1] FROM q", -2, 2),  # the inner one
    ("SELECT reverse(a)[n] FROM q", -1, 2),
    ("SELECT transform(a, x -> a[n]) FROM q", -1, 2),  # inside a lambda
    ("SELECT transform(a, (x, i) -> a[i - 2]) FROM q", -2, 2),  # a lambda's index
    ("SELECT n FROM q WHERE a[n] = 8", -1, 2),
]


@pytest.mark.parametrize("code, index, size", OUT_OF_RANGE)
def test_spark_gives_null_for_an_index_out_of_range(spark, code, index, size):
    got = spark(code)
    assert got in ([[None]], [["[None, None]"]], []), got


@pytest.mark.parametrize("code, index, size", OUT_OF_RANGE)
def test_databricks_stops_on_an_index_out_of_range(databricks, code, index, size):
    got = databricks(code)
    assert STOP.format(i=index, n=size) in str(got), got
    assert "Use the SQL function `get()`" in str(got) and "ansi_mode to false" in str(got)


@pytest.mark.parametrize("code, want", [
    ("SELECT a[0], a[1], a[z], a[z + 1], a[n + 1], a[size(a) - 1] FROM q", [[7, 8, 7, 8, 7, 8]]),
    ("SELECT aa[z][z + 1], aa[n + 2][n + 1] FROM q", [[2, 3]]),
    ("SELECT am[z + 1][-1], am[1][n], m[-1], m[n] FROM q", [["q", "q", "minus", "minus"]]),  # a map's key stays a key
    ("SELECT a[NULL], CAST(NULL AS ARRAY<INT>)[0], CAST(NULL AS ARRAY<INT>)[n] FROM q", [[None, None, None]]),
    ("SELECT element_at(a, -1), element_at(a, n), get(a, -1), get(a, 5) FROM q", [[8, 8, None, None]]),
    ("SELECT get(a, 2), get(a, z + 2), get(a, n), get(a, z + 1) FROM q", [[None, None, None, 8]]),  # just past the end
    ("SELECT transform(a, (x, i) -> a[i]) FROM q", [["[7, 8]"]]),
    ("SELECT transform(aa, x -> x[z + 1]) FROM q", [["[2, 4]"]]),
    # a lambda variable that shadows another of the same name: each is typed from its own array
    ("SELECT transform(aa, x -> transform(x, x -> x * 2)[z]) FROM q", [["[2, 6]"]]),
    ("SELECT transform(a, x -> transform(aa, x -> x[z])) FROM q", [["[[1, 3], [1, 3]]"]]),
])
def test_an_index_in_range_and_a_maps_key_answer_as_before(spark, databricks, code, want):
    assert spark(code) == want
    assert databricks(code) == want


def test_a_column_named_as_the_rewrites_own_lambda_is_read_as_the_column(databricks):
    """DuckDB reads kf_ix in the rewrite's body as the lambda's own variable, never as a column of that name."""
    databricks("CREATE OR REPLACE TEMP VIEW kv AS SELECT array(7, 8) AS a, 1 AS kf_ix")
    assert databricks("SELECT a[0], kf_ix, a[kf_ix] FROM kv") == [[7, 1, 8]]
    assert databricks("SELECT kf_ix FROM kv WHERE a[kf_ix] = 8") == [[1]]
    assert "[INVALID_ARRAY_INDEX] The index 2 is out of bounds" in str(databricks("SELECT a[kf_ix + 1] FROM kv"))


def test_a_deep_index_chain_stays_linear(databricks):
    def took(depth):
        value = "aa"
        for _ in range(depth):
            value = f"array({value})"
        with gc_paused():  # tests/cpu_time.py: a collection isn't this work's time
            start = time.thread_time()
            got = databricks(f"SELECT {value}{'[z]' * depth}[z][z + 1] FROM q")
            assert got == [[2]], got
            return time.thread_time() - start
    took(2)
    # the best of three each: one slow read on a loaded CI runner failed a single run (RM, #3865's compat job: 1.79 s
    # against 6 x 0.06 s). The 0.05 s floor stays, so a quadratic read (9 times) still fails
    small, large = min(took(4) for _ in range(3)), min(took(12) for _ in range(3))
    assert large < max(small, 0.05) * 6  # 3 times as deep: well under the 9 times a quadratic read would take
