"""WR-979: Databricks SQL (ANSI on) finds one type for the values of array(), map()'s keys and values, coalesce,
CASE, if, IN, greatest, least and concat of arrays, or stops with DATATYPE_MISMATCH. A boolean, a date or a binary
next to a number has no such type. Databricks SQL here answered array(1, true) as [1, 1], map(1, true, 2, 3) as
{1 -> 1, 2 -> 3}, true IN (1) as true and greatest(1, true) as 1. Text still takes the other value's type, as
ANSI's implicit cast does (array(1, '2') is [1, 2]).

Also the #4006 review carry: Spark SQL refuses a cast of a map's text keys to booleans only when the key is text
itself (Cast.forceNullable); MAP<ARRAY<STRING>, INT> to MAP<ARRAY<BOOLEAN>, INT> casts.

Answers are PySpark 3.5.5's, with spark.sql.ansi.enabled true for Databricks SQL and false for Spark SQL."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT 1 n, true b, DATE'2024-01-01' d, '2' s", "sql", "spark"))
    yield session
    session.close()


def _run(session, code, dialect="databricks"):
    result = session.execute(CellRequest(f"SELECT {code} AS a FROM t", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    rows = output.get("rows")
    assert rows is not None and len(rows) == 1, rows
    return rows[0][0]


@pytest.mark.parametrize("code, kind", [
    ("array(1, true)", "DATA_DIFF_TYPES"),
    ("array(n, b)", "DATA_DIFF_TYPES"),
    ("array(DATE'2024-01-01', 1)", "DATA_DIFF_TYPES"),
    ("array(d, n)", "DATA_DIFF_TYPES"),
    ("array(X'01', 1)", "DATA_DIFF_TYPES"),
    ("array(array(1), array(true))", "DATA_DIFF_TYPES"),
    ("map(1, true, 2, 3)", "CREATE_MAP_VALUE_DIFF_TYPES"),
    ("map(1, 'a', true, 'b')", "CREATE_MAP_KEY_DIFF_TYPES"),
    ("coalesce(array(1), array(true))", "DATA_DIFF_TYPES"),
    ("coalesce(1, true)", "DATA_DIFF_TYPES"),
    ("nvl(true, 0)", "DATA_DIFF_TYPES"),
    ("CASE WHEN true THEN array(1) ELSE array(true) END", "DATA_DIFF_TYPES"),
    ("CASE WHEN true THEN 1 ELSE true END", "DATA_DIFF_TYPES"),
    ("if(true, 1, DATE'2024-01-01')", "DATA_DIFF_TYPES"),
    ("concat(array(1), array(true))", "DATA_DIFF_TYPES"),
    ("true IN (1)", "DATA_DIFF_TYPES"),
    ("b IN (1.0D)", "DATA_DIFF_TYPES"),
    ("greatest(1, true)", "DATA_DIFF_TYPES"),
    ("least(1, '2')", "DATA_DIFF_TYPES"),  # greatest and least promote no string, ANSI on or off
])
def test_no_ansi_common_type_stops_as_databricks(session, code, kind):
    got = _run(session, f"CAST({code} AS STRING)")
    assert str(got).startswith("error") and kind in str(got), got


@pytest.mark.parametrize("code, want", [
    ("array(1, '2')", "[1, 2]"),  # text takes the number's type
    ("array(true, 'true')", "[true, true]"),
    ("array(X'01', 'a')", "[\x01, a]"),
    ("array(1, 2.5D)", "[1.0, 2.5]"),
    ("array(1.5, 2L)", "[1.5, 2.0]"),
    ("array(1.5BD, 2.5D)", "[1.5, 2.5]"),
    ("array(CAST(1 AS FLOAT), 2L)", "[1.0, 2.0]"),
    ("array(NULL, true)", "[null, true]"),
    ("map('a', 1, 'b', '2')", "{a -> 1, b -> 2}"),
    ("coalesce(1, '2')", "1"),
    ("1 IN ('1', 2)", "true"),
    ("concat('a', 1, true)", "a1true"),
    ("greatest(1, 2.5D)", "2.5"),
    ("greatest(1.5BD, 2)", "2.0"),
])
def test_an_ansi_common_type_answers_as_databricks(session, code, want):
    assert _run(session, f"CAST({code} AS STRING)") == want


@pytest.mark.parametrize("code", [
    "array('1 day', INTERVAL '1' DAY)",  # text and an interval have no type with ANSI on (main answered)
    "coalesce('1 day', INTERVAL '1' DAY)",
    "INTERVAL '1' DAY IN ('1 day')",
    "array(INTERVAL '1' DAY, INTERVAL '1' MONTH)",  # a day-time and a year-month interval
    "array(INTERVAL '1' DAY, 1)",
])
def test_an_interval_with_no_ansi_common_type_stops_as_databricks(session, code):
    got = _run(session, f"size({code})" if code.startswith("array") else f"{code} IS NULL")
    assert str(got).startswith("error") and "DATA_DIFF_TYPES" in str(got), got


@pytest.mark.parametrize("code", [
    "size(array(INTERVAL '1' DAY, INTERVAL '2' DAY))",
    "size(array(INTERVAL '1' DAY, INTERVAL '1' HOUR))",
    "size(array(INTERVAL '1' DAY, NULL))",
])
def test_intervals_of_one_kind_answer_as_databricks(session, code):
    assert _run(session, code) == 2


def test_spark_sql_intervals_are_left_as_before(session):
    # ANSI off, Spark makes text of these; that text isn't written here yet, so Spark SQL is left as it was
    assert _run(session, "size(array(INTERVAL '1' DAY, INTERVAL '2' DAY))", "spark") == 2


def test_text_that_isnt_a_number_still_stops_on_the_value(session):
    got = _run(session, "CAST(array(1, 'a') AS STRING)")
    assert str(got).startswith("error") and "CAST_INVALID_INPUT" in str(got), got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code, want", [
    ("CAST(map(array(' t'), 1) AS MAP<ARRAY<BOOLEAN>, INT>)", "{[true] -> 1}"),
    ("CAST(map(named_struct('a', ' t'), 1) AS MAP<STRUCT<a: BOOLEAN>, INT>)", "{{true} -> 1}"),
    ("try_cast(map(array(' t'), 1) AS MAP<ARRAY<BOOLEAN>, INT>)", "{[true] -> 1}"),
])
def test_text_inside_a_map_key_casts_to_boolean(session, dialect, code, want):
    assert _run(session, f"CAST({code} AS STRING)", dialect) == want


@pytest.mark.parametrize("code", [
    "CAST(map(' true', 1) AS MAP<BOOLEAN, INT>)",
    "CAST(map('k', map(' true', 1)) AS MAP<STRING, MAP<BOOLEAN, INT>>)",
])
def test_a_text_key_itself_is_still_refused_in_spark_sql(session, code):
    got = _run(session, f"CAST({code} AS STRING)", "spark")
    assert str(got).startswith("error") and "CAST_WITHOUT_SUGGESTION" in str(got), got
