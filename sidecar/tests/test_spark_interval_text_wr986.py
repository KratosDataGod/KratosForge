"""WR-986: an interval beside text in a UNION column, an interval compared with text, and an interval array joined
from DAY and HOUR parts. Spark SQL (ANSI off) gives the UNION column the type string and writes the interval as
Spark writes it (INTERVAL '1' DAY); here DuckDB read the text as an interval or wrote its own text. Spark (both
dialects) stops on an interval compared with text (BINARY_OP_DIFF_TYPES), and Databricks SQL stops on the UNION
(INCOMPATIBLE_COLUMN_TYPE). concat/flatten of DAY and HOUR arrays is DAY TO HOUR in Spark; DuckDB wrote
[1 day, 02:00:00], so it now stops by name. Answers are PySpark 3.5.5's, with spark.sql.ansi.enabled false for
Spark SQL and true for Databricks SQL."""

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


@pytest.mark.parametrize("sql, want", [
    ("SELECT * FROM (SELECT INTERVAL '1' DAY AS x UNION ALL SELECT 'a') ORDER BY x",
     [["INTERVAL '1' DAY"], ["a"]]),
    ("SELECT * FROM (SELECT 'a' AS x UNION ALL SELECT INTERVAL '1' DAY) ORDER BY x",
     [["INTERVAL '1' DAY"], ["a"]]),
    ("SELECT * FROM (SELECT INTERVAL '1' DAY AS x, 1 AS y UNION ALL SELECT 'a', 2) ORDER BY y",
     [["INTERVAL '1' DAY", 1], ["a", 2]]),
    ("SELECT * FROM (SELECT INTERVAL '2' HOUR AS x UNION SELECT 'b' UNION SELECT 'c') ORDER BY x",
     [["INTERVAL '02' HOUR"], ["b"], ["c"]]),
    ("SELECT * FROM (SELECT INTERVAL '1' DAY AS x INTERSECT SELECT 'a')", []),
    ("SELECT * FROM (SELECT INTERVAL '1' DAY AS x EXCEPT SELECT 'a')", [["INTERVAL '1' DAY"]]),
    # the text '1 day' is text, not an interval: the two rows stay apart
    ("SELECT count(*) FROM (SELECT INTERVAL '1' DAY AS x UNION SELECT '1 day')", [[2]]),
])
def test_union_of_interval_and_text_is_text_in_spark_sql(session, sql, want):
    assert _query(session, sql) == want


@pytest.mark.parametrize("sql", [
    "SELECT * FROM (SELECT INTERVAL '1' DAY AS x UNION ALL SELECT 'a')",
    "SELECT * FROM (SELECT 'a' AS x UNION ALL SELECT INTERVAL '1' DAY)",
    "SELECT * FROM (SELECT INTERVAL '1' DAY AS x, 1 AS y UNION ALL SELECT 'a', 2)",
    "SELECT * FROM (SELECT INTERVAL '2' HOUR AS x UNION SELECT 'b' UNION SELECT 'c')",
    "SELECT * FROM (SELECT INTERVAL '1-2' YEAR TO MONTH AS x UNION ALL SELECT 'a')",
])
def test_databricks_stops_on_union_of_interval_and_text(session, sql):
    got = _query(session, sql, "databricks")
    assert isinstance(got, str) and "INCOMPATIBLE_COLUMN_TYPE" in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code", [
    "INTERVAL '1' DAY = '1 day'",
    "'1 day' < INTERVAL '1' DAY",
    "INTERVAL '1' DAY <=> '1 day'",
    "INTERVAL '1' DAY != 'x'",
])
def test_interval_compared_with_text_stops(session, code, dialect):
    got = _query(session, f"SELECT {code} AS a", dialect)
    assert isinstance(got, str) and "BINARY_OP_DIFF_TYPES" in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code", [
    "INTERVAL '1' DAY = INTERVAL '24' HOUR",
    "INTERVAL '1' DAY > INTERVAL '2' HOUR",
])
def test_interval_compared_with_interval_still_answers(session, code, dialect):
    assert _query(session, f"SELECT {code} AS a", dialect) == [[True]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code", [
    "CAST(concat(array(INTERVAL '1' DAY), array(INTERVAL '2' HOUR)) AS STRING)",
    "CAST(flatten(array(array(INTERVAL '1' DAY), array(INTERVAL '2' HOUR))) AS STRING)",
])
def test_joined_interval_array_text_stops_by_name(session, code, dialect):
    got = _query(session, f"SELECT {code} AS a", dialect)
    assert isinstance(got, str) and "CAST of an interval to string" in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code, want", [
    ("CAST(named_struct('interval', 1) AS STRING)", "{1}"),
    ("CAST(array(named_struct('intervals', 1)) AS STRING)", "[{1}]"),
    ("CAST(array(1, 2) AS STRING)", "[1, 2]"),
])
def test_names_like_interval_are_not_refused(session, code, want, dialect):
    assert _query(session, f"SELECT {code} AS a", dialect) == [[want]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_union_without_interval_unchanged(session, dialect):
    sql = "SELECT * FROM (SELECT 1 AS x UNION ALL SELECT 2) ORDER BY x"
    assert _query(session, sql, dialect) == [[1], [2]]


_NESTED = [
    "(SELECT INTERVAL '1' DAY AS x UNION ALL SELECT 'a') UNION ALL SELECT 'b'",
    "((SELECT INTERVAL '1' DAY AS x UNION ALL SELECT 'a')) UNION ALL SELECT 'b'",
    "SELECT 'b' AS x UNION ALL (SELECT INTERVAL '1' DAY UNION ALL SELECT 'a')",
]


@pytest.mark.parametrize("query", _NESTED)
def test_set_operation_in_parentheses_is_typed_once(session, query):
    # typed at both levels, the interval's text was read back as an interval: NULL, so count(x) was 2
    assert _query(session, f"SELECT count(x), count_if(x IS NULL) FROM ({query})") == [[3, 0]]
    assert _query(session, f"SELECT x FROM ({query}) ORDER BY x") == [["INTERVAL '1' DAY"], ["a"], ["b"]]


def test_set_operation_in_parentheses_then_except(session):
    query = "(SELECT INTERVAL '1' DAY AS x UNION SELECT 'a') EXCEPT SELECT 'a'"
    assert _query(session, f"SELECT x FROM ({query})") == [["INTERVAL '1' DAY"]]


@pytest.mark.parametrize("query", _NESTED)
def test_databricks_stops_on_set_operation_in_parentheses(session, query):
    got = _query(session, f"SELECT count(x) FROM ({query})", "databricks")
    assert isinstance(got, str) and "INCOMPATIBLE_COLUMN_TYPE" in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_union_with_unequal_columns_beside_an_interval_still_stops(session, dialect):
    # its columns aren't typed (Spark stops too, NUM_COLUMNS_MISMATCH): DuckDB's own error, not a crash
    got = _query(session, "SELECT * FROM (SELECT INTERVAL '1' DAY AS x, 1 AS y UNION ALL SELECT 'a')", dialect)
    assert isinstance(got, str) and "same number of result columns" in got, got


def test_databricks_union_refusal_names_spark_error_class():
    got = _query_once("SELECT * FROM (SELECT INTERVAL '1' DAY AS x UNION ALL SELECT 'a')")
    assert "([INCOMPATIBLE_COLUMN_TYPE])" in got and "DATATYPE_MISMATCH" not in got, got


def _query_once(sql):
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    try:
        return _query(session, sql, "databricks")
    finally:
        session.close()
