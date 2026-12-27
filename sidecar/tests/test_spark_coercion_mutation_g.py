"""Kill tests for spark_coercion.py, from a whole-module score (docs/quality/mutation/batch-884.md). Answers are
PySpark 3.5.5's, with spark.sql.ansi.enabled false for Spark SQL and true for Databricks SQL."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _query(session, sql, dialect="spark"):
    result = session.execute(CellRequest(sql, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    rows = output.get("rows")
    assert rows is not None, output
    return [list(row) for row in rows]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_array_of_a_struct_beside_an_array_of_numbers_stops_by_name(session, dialect):
    # a struct's type is known by name only ("other"); inside an array it still has no common type with a number
    got = _query(session, "SELECT coalesce(array(CAST(named_struct('a', 1) AS STRUCT<a: INT>)), array(1))", dialect)
    assert got.startswith("error: coalesce() can't take array<struct<a: int>> and array<int> values together")
    assert "DATA_DIFF_TYPES" in got


def test_databricks_array_folds_text_first(session):
    # findWiderCommonType folds text first: '3' with 1 is a bigint, and a bigint with 2.5 a decimal(21,1); left to
    # right it would be 1 with 2.5 (a decimal(11,1)), then with '3' a double
    got = _query(session, "SELECT typeof(array(1, 2.5, '3')) AS t, CAST(array(1, 2.5, '3') AS STRING) AS a",
                 "databricks")
    assert got == [["array<decimal(21,1)>", "[1.0, 2.5, 3.0]"]]


@pytest.mark.parametrize("dialect, sql, names", [
    # the outer call holds an inner search, so it is written from its arguments' text and its values' marks are
    # carried over to the new call (spark_coercion.carry)
    ("spark", "SELECT array_contains(array(array_position(array(1), 1)), 'a')",
     "array_contains() can't take bigint and string values"),
    ("spark", "SELECT array_position(array(array_position(array(1), 1)), 'x')",
     "array_position() can't take bigint and string values"),
    ("databricks", "SELECT array_position(array(array_position(array(1), 1)), 1.5)",
     "array_position() can't take bigint and decimal(2,1) values"),
])
def test_search_around_a_search_still_stops_by_name(session, dialect, sql, names):
    got = _query(session, sql, dialect)
    assert got.startswith("error: " + names) and "ARRAY_FUNCTION_DIFF_TYPES" in got


@pytest.mark.parametrize("sql", [
    "SELECT array_contains(NULL, 1) AS a",
    "SELECT array_position(NULL, 1) AS a",
    "SELECT array_remove(NULL, 1) AS a",
    "SELECT array_except(NULL, array(1, 2)) AS a",
    "SELECT array_except(array(1, 2), NULL) AS a",
    "SELECT array_intersect(array(1, 2), NULL) AS a",
])
def test_a_bare_null_array_is_planned_no_casts(session, sql):
    # a NULL where the array goes has no element type to widen: nothing is cast, and no Python error leaks out
    # (the answer is NULL here; whichever way it goes, it is rows or Spark's own stop, never a Python error)
    got = _query(session, sql)
    assert got == [[None]] or "DATATYPE_MISMATCH" in got, got


@pytest.mark.parametrize("sql, want", [
    # a map beside a map of text is cast entry by entry, so a double is written as Spark writes it (1.0E20), not as
    # DuckDB's cast writes it (1e+20)
    (("SELECT CAST(coalesce(CAST(map(1.0E20D, 1) AS MAP<DOUBLE, INT>), CAST(map('a', 2) AS MAP<STRING, INT>)) "
      "AS STRING) AS m"), "{1.0E20 -> 1}"),
    (("SELECT CAST(coalesce(CAST(map(1, 1.0E20D) AS MAP<INT, DOUBLE>), CAST(map(2, 'a') AS MAP<INT, STRING>)) "
      "AS STRING) AS m"), "{1 -> 1.0E20}"),
])
def test_map_beside_a_map_of_text_writes_its_doubles_as_spark(session, sql, want):
    assert _query(session, sql) == [[want]]


@pytest.mark.parametrize("dialect, sql, want", [
    # VALUES in brackets under a set operation isn't a SELECT: the column is left as DuckDB types it
    ("spark", "SELECT 'a' AS x UNION ALL (VALUES (1))", [["a"], ["1"]]),
    ("databricks", "SELECT * FROM (SELECT 'a' AS x UNION ALL (VALUES ('b')))", [["a"], ["b"]]),
])
def test_values_in_brackets_under_a_union_still_answers(session, dialect, sql, want):
    assert _query(session, sql, dialect) == want


def test_a_map_whose_key_nests_deep_is_refused_by_name(session):
    # a map's depth counts its key as well as its value: an array four deep as the key, in a map, is five levels
    key = "ARRAY<ARRAY<ARRAY<ARRAY<{}>>>>"
    sql = (f"SELECT coalesce(CAST(map(array(array(array(array(1)))), 1) AS MAP<{key.format('INT')}, INT>), "
           f"CAST(map(array(array(array(array('a')))), 2) AS MAP<{key.format('STRING')}, INT>)) AS m")
    got = _query(session, sql)
    assert got.startswith("error: A map<array<array<array<array<int>>>>,int> value can't be given the type "
                          "map<array<array<array<array<string>>>>,int> on this PC")
    assert "nest more than 4 deep" in got


def test_union_of_three_types_its_pairs_first(session):
    # Spark types a UNION two SELECTs at a time: DAY with HOUR is DAY TO HOUR before text makes the column text, so
    # each interval is written as a DAY TO HOUR; typed all at once, each kept its own unit
    got = _query(session, "SELECT INTERVAL '1' DAY AS x UNION ALL SELECT INTERVAL '2' HOUR UNION ALL SELECT 'a'")
    assert got == [["INTERVAL '1 00' DAY TO HOUR"], ["INTERVAL '0 02' DAY TO HOUR"], ["a"]]


@pytest.mark.parametrize("sql, want", [
    # -1 is written anew (a cast of 1) before the search is written from its arguments' text, so it carries no mark
    # for spark_coercion.carry to pass on
    ("SELECT array_contains(array(1, 2), -1) AS a", [[False]]),
    ("SELECT array_contains(array(-1, 2), -1) AS a", [[True]]),
    ("SELECT array_position(array(-1, 2), -1) AS a", [[1]]),
])
def test_search_for_a_negative_number_answers(session, sql, want):
    assert _query(session, sql) == want


@pytest.mark.parametrize("sql, want", [
    # decimal(3,2) with decimal(2,1): one whole digit and two after the point
    ("SELECT typeof(array(1.25, 2.5)) AS t", "array<decimal(3,2)>"),
    # 0. is a decimal(1,0) in Spark (one digit, though every digit is a zero), so with 0.5 it is a decimal(2,1)
    ("SELECT typeof(array(0., 0.5)) AS t", "array<decimal(2,1)>"),
])
def test_decimals_widen_as_spark(session, sql, want):
    assert _query(session, sql) == [[want]]


def test_int_beside_a_decimal_just_wide_enough_is_its_tightest_type(session):
    # an int has 10 digits, so a decimal(10,0) holds every int: the tightest type of the two is the decimal
    got = _query(session, "SELECT array_position(array(CAST(1 AS DECIMAL(10,0)), CAST(2 AS DECIMAL(10,0))), 2) AS p")
    assert got == [[2]]


def test_a_star_that_cannot_be_expanded_leaves_the_other_union_typed(session):
    # the cell's own new table can't be expanded when the query is typed, so its star gives one column, not two; the
    # second column of that set operation is left alone, and the other set operation is still typed as Spark types it
    sql = ("CREATE TABLE star_g AS SELECT 'a' AS p, 'b' AS q; "
           "SELECT DISTINCT y.c FROM (SELECT 'p' AS a, INTERVAL '1' DAY AS b UNION ALL SELECT * FROM star_g) x "
           "CROSS JOIN (SELECT INTERVAL '2' DAY AS c UNION ALL SELECT * FROM (SELECT 'z' AS c)) y ORDER BY 1")
    assert _query(session, sql) == [["INTERVAL '2' DAY"], ["z"]]
