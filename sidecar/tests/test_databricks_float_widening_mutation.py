"""Mutation testing batch 799: ansi_float_widening (WR-982..985) read on its own, with the statement it returns.

A session hands this step a statement sql.parse has already written out (pmod is a CASE by then) and names its
columns again further on, so the session's answers did not change under these mutants. Calling the step itself
shows what it does: pmod with two values widens its FLOAT, any other call is left alone, and an unnamed value it
changed keeps the name DuckDB gave it before."""

from __future__ import annotations

import duckdb
import pytest
import sqlglot

from fabric_desktop.databricks_builtins_sql import ansi_float_widening


@pytest.fixture(scope="module")
def con():
    con = duckdb.connect()
    con.execute("CREATE TABLE t (f FLOAT, i INT)")
    yield con
    con.close()


def _widened(con, sql, ansi=True):
    return ansi_float_widening(sqlglot.parse_one(sql, read="spark"), con, ansi=ansi).sql("duckdb")


def test_pmod_with_two_values_widens_its_float(con):
    assert _widened(con, "SELECT pmod(f, 2) FROM t") == "SELECT PMOD(CAST(f AS DOUBLE), 2) FROM t"
    assert _widened(con, "SELECT pmod(f, 2) FROM t", ansi=False) == "SELECT PMOD(f, 2) FROM t"


def test_other_calls_keep_their_float(con):
    # only pmod is Spark's Remainder rule; a three-value pmod or any other call is not this step's to change
    assert _widened(con, "SELECT pmod(f, 2, 3) FROM t") == "SELECT PMOD(f, 2, 3) FROM t"
    assert _widened(con, "SELECT foo(f, 2) FROM t") == "SELECT FOO(f, 2) FROM t"


def test_an_unnamed_value_keeps_its_name_and_a_named_one_is_left(con):
    assert _widened(con, "SELECT f * 3 FROM t") == 'SELECT CAST(f AS DOUBLE) * 3 AS "(f * 3)" FROM t'
    assert _widened(con, "SELECT f * 3 AS x, i FROM t") == "SELECT CAST(f AS DOUBLE) * 3 AS x, i FROM t"


def test_a_maps_own_lists_are_left(con):
    # map('a', f, 'b', 1) is held as a list of keys and a list of values; neither is an array() of the query's own
    for sql, out in [("SELECT map('a', f, 'b', 1) FROM t", "SELECT MAP(['a', 'b'], [f, 1]) FROM t"),
                     ("SELECT map(f, 'a', 1, 'b') FROM t", "SELECT MAP([f, 1], ['a', 'b']) FROM t")]:
        assert _widened(con, sql) == out


def test_a_case_with_a_value_of_unknown_type_is_left(con):
    # only error(...) is passed over as a value that stops the query; foo(i)'s type is unknown, so the CASE's is too
    sql = "SELECT (CASE WHEN i > 0 THEN f ELSE foo(i) END) * 3 FROM t"
    assert _widened(con, sql) == "SELECT (CASE WHEN i > 0 THEN f ELSE FOO(i) END) * 3 FROM t"
    assert _widened(con, "SELECT (CASE WHEN i > 0 THEN f ELSE error('x') END) * 3 FROM t").startswith(
        "SELECT CAST((CASE WHEN i > 0 THEN f ELSE ERROR('x') END) AS DOUBLE) * 3 AS ")


def test_array_contains_on_a_value_of_unknown_type_leaves_the_rest_widened(con):
    # foo(i)'s type is unknown, so it has no element type to read; f * 3 beside it is still a DOUBLE
    sql = "SELECT array_contains(foo(i), 0.5), f * 3 FROM t"
    assert _widened(con, sql) == "SELECT ARRAY_CONTAINS(FOO(i), 0.5), CAST(f AS DOUBLE) * 3 FROM t"


@pytest.mark.parametrize("ansi", [True, False])
def test_an_in_list_of_three_casts_its_float_once(con, ansi):
    # only decode(...) is read as decode's search values; an IN list of three is an IN list
    sql = "SELECT CASE WHEN i IN (f, 1.5, 2) THEN 1 END FROM t"
    assert _widened(con, sql, ansi=ansi).startswith("SELECT CASE WHEN i IN (CAST(f AS DOUBLE), 1.5, 2) THEN 1 END AS ")
