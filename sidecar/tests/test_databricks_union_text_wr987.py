"""WR-987: a UNION column with text beside another type. Databricks SQL (ANSI on) gives the column the other
type (AnsiTypeCoercion's string promotion): text with a whole number is a bigint, with any other number a
double, with a date, timestamp or boolean that type, so text that isn't one stops (CAST_INVALID_INPUT). Here
DuckDB made the column text: SELECT 1 UNION ALL SELECT 'a' answered and typeof was string. Spark SQL (ANSI off)
makes it text, but has no type for a boolean with text (INCOMPATIBLE_COLUMN_TYPE). Answers are PySpark 3.5.5's,
with spark.sql.ansi.enabled true for Databricks SQL and false for Spark SQL."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _query(session, sql, dialect="databricks"):
    result = session.execute(CellRequest(sql, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    rows = output.get("rows")
    assert rows is not None, output
    return [[str(v) for v in row] for row in rows]


@pytest.mark.parametrize("sql, to", [
    ("SELECT * FROM (SELECT 1 AS x UNION ALL SELECT 'a') ORDER BY x", "BIGINT"),
    ("SELECT * FROM (SELECT 'a' AS x UNION ALL SELECT 1) ORDER BY x", "BIGINT"),
    ("SELECT * FROM (SELECT 1 AS x UNION ALL SELECT '1.5') ORDER BY x", "BIGINT"),  # DuckDB read it as 2
    ("SELECT * FROM (SELECT 1.5D AS x UNION ALL SELECT 'a') ORDER BY x", "DOUBLE"),
    ("SELECT * FROM (SELECT DATE'2024-01-01' AS x UNION ALL SELECT 'a') ORDER BY x", "DATE"),
    ("SELECT * FROM (SELECT true AS x UNION ALL SELECT 'a') ORDER BY x", "BOOLEAN"),
])
def test_databricks_union_text_that_isnt_the_type_stops(session, sql, to):
    got = _query(session, sql)
    assert isinstance(got, str) and "CAST_INVALID_INPUT" in got, got
    if to == "BIGINT":
        assert '"BIGINT"' in got, got


@pytest.mark.parametrize("sql, want", [
    ("SELECT * FROM (SELECT 1 AS x UNION ALL SELECT '2') ORDER BY x", [["1"], ["2"]]),
    ("SELECT * FROM (SELECT 1 AS x UNION ALL SELECT ' 2 ') ORDER BY x", [["1"], ["2"]]),
    ("SELECT * FROM (SELECT 1.5 AS x UNION ALL SELECT '2') ORDER BY x", [["1.5"], ["2.0"]]),
    ("SELECT * FROM (SELECT CAST(1 AS FLOAT) AS x UNION ALL SELECT '2') ORDER BY x", [["1.0"], ["2.0"]]),
    ("SELECT * FROM (SELECT true AS x UNION ALL SELECT 'false') ORDER BY x", [["False"], ["True"]]),
    ("SELECT * FROM (SELECT 1 AS x UNION ALL SELECT NULL UNION ALL SELECT '3') ORDER BY x",
     [["None"], ["1"], ["3"]]),
    ("SELECT * FROM (SELECT 1 AS x, 'a' AS y UNION ALL SELECT '2', 'b') ORDER BY x", [["1", "a"], ["2", "b"]]),
    ("SELECT * FROM (SELECT 2147483648 AS x UNION ALL SELECT '1') ORDER BY x", [["1"], ["2147483648"]]),
    ("SELECT * FROM (SELECT 1 AS x UNION SELECT '1')", [["1"]]),
    ("SELECT * FROM (SELECT 1 AS x INTERSECT SELECT '1')", [["1"]]),
    ("SELECT * FROM (SELECT 1 AS x EXCEPT SELECT '1')", []),
    ("SELECT typeof(x) FROM (SELECT 1 AS x UNION ALL SELECT '2')", [["bigint"], ["bigint"]]),
    ("SELECT typeof(x) FROM (SELECT 1.5 AS x UNION ALL SELECT '2')", [["double"], ["double"]]),
    ("SELECT typeof(x) FROM (SELECT DATE'2024-01-01' AS x UNION ALL SELECT '2024-02-01')", [["date"], ["date"]]),
    ("SELECT count(x) FROM ((SELECT 1 AS x UNION ALL SELECT '2') UNION ALL SELECT '3')", [["3"]]),
])
def test_databricks_union_text_takes_the_other_type(session, sql, want):
    assert _query(session, sql) == want


@pytest.mark.parametrize("sql, want", [
    ("SELECT * FROM (SELECT 1 AS x UNION ALL SELECT 'a') ORDER BY x", [["1"], ["a"]]),
    ("SELECT * FROM (SELECT 1 AS x UNION ALL SELECT '1.5') ORDER BY x", [["1"], ["1.5"]]),
    ("SELECT * FROM (SELECT DATE'2024-01-01' AS x UNION ALL SELECT 'a') ORDER BY x", [["2024-01-01"], ["a"]]),
    ("SELECT typeof(x) FROM (SELECT 1 AS x UNION ALL SELECT '2')", [["string"], ["string"]]),
])
def test_spark_sql_union_with_text_is_text(session, sql, want):
    assert _query(session, sql, "spark") == want


@pytest.mark.parametrize("sql", [
    "SELECT * FROM (SELECT true AS x UNION ALL SELECT 'a')",
    "SELECT * FROM (SELECT true AS x UNION ALL SELECT 'false')",
])
def test_spark_sql_stops_on_boolean_with_text(session, sql):
    got = _query(session, sql, "spark")
    assert isinstance(got, str) and "INCOMPATIBLE_COLUMN_TYPE" in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_union_of_text_only_unchanged(session, dialect):
    sql = "SELECT * FROM (SELECT 'a' AS x UNION ALL SELECT 'b') ORDER BY x"
    assert _query(session, sql, dialect) == [["a"], ["b"]]


def _column(body):
    return f"SELECT typeof(c), CAST(c AS STRING) FROM ({body}) ORDER BY c"


@pytest.mark.parametrize("body, spark, databricks", [  # Spark types a set operation two SELECTs at a time
    ("SELECT 1 c UNION ALL SELECT '0.5' UNION ALL SELECT 2.5",  # '0.5' is cast to a bigint first
     [["string", "0.5"], ["string", "1"], ["string", "2.5"]], "BIGINT"),
    ("SELECT '0.5' c UNION ALL SELECT 1 UNION ALL SELECT 2.5",
     [["string", "0.5"], ["string", "1"], ["string", "2.5"]], "BIGINT"),
    ("SELECT 1 c UNION ALL SELECT 2.5 UNION ALL SELECT '0.5'",  # 1 is a decimal before it meets the text
     [["string", "0.5"], ["string", "1.0"], ["string", "2.5"]], [["double", "0.5"], ["double", "1.0"], ["double", "2.5"]]),
    ("SELECT 1 c UNION ALL (SELECT '0.5' UNION ALL SELECT 2.5)",  # the brackets' pair first
     [["string", "0.5"], ["string", "1"], ["string", "2.5"]], [["double", "0.5"], ["double", "1.0"], ["double", "2.5"]]),
    ("SELECT '7' c UNION ALL SELECT 1 UNION ALL SELECT 2.5",  # a bigint, then a decimal: not a double
     [["string", "1"], ["string", "2.5"], ["string", "7"]],
     [["decimal(21,1)", "1.0"], ["decimal(21,1)", "2.5"], ["decimal(21,1)", "7.0"]]),
    ("SELECT 1.5 c UNION ALL SELECT 2 UNION ALL SELECT '3'",
     [["string", "1.5"], ["string", "2.0"], ["string", "3"]], [["double", "1.5"], ["double", "2.0"], ["double", "3.0"]]),
    ("SELECT 1 c UNION ALL SELECT '2' UNION ALL SELECT CAST(0.5 AS FLOAT)",  # a bigint with a FLOAT is a DOUBLE
     [["string", "0.5"], ["string", "1"], ["string", "2"]], [["double", "0.5"], ["double", "1.0"], ["double", "2.0"]]),
    ("SELECT CAST(0.5 AS FLOAT) c UNION ALL SELECT '2'", [["string", "0.5"], ["string", "2"]],
     [["double", "0.5"], ["double", "2.0"]]),
    ("SELECT CAST(0.5 AS FLOAT) c UNION ALL SELECT 1 UNION ALL SELECT '2'",
     [["string", "0.5"], ["string", "1.0"], ["string", "2"]], [["double", "0.5"], ["double", "1.0"], ["double", "2.0"]]),
    ("SELECT NULL c UNION ALL SELECT 1 UNION ALL SELECT '2'",  # NULL takes the column's type, cast to nothing
     [["string", "1"], ["string", "2"], ["string", "None"]], [["bigint", "1"], ["bigint", "2"], ["bigint", "None"]]),
    ("SELECT 1 c UNION ALL SELECT NULL UNION ALL SELECT '2'",
     [["string", "1"], ["string", "2"], ["string", "None"]], [["bigint", "1"], ["bigint", "2"], ["bigint", "None"]]),
    ("SELECT 1 c UNION ALL SELECT 2 UNION ALL SELECT '3' UNION ALL SELECT '4.5'",
     [["string", "1"], ["string", "2"], ["string", "3"], ["string", "4.5"]], "BIGINT"),
])
def test_three_or_more_selects_are_typed_two_at_a_time(session, body, spark, databricks):
    """PySpark 3.5.5, ANSI off (Spark SQL) and on (Databricks SQL)."""
    got = _query(session, _column(body), "spark")
    assert sorted(got) == sorted(spark), got
    got = _query(session, _column(body))
    if isinstance(databricks, str):
        assert isinstance(got, str) and "CAST_INVALID_INPUT" in got and f'"{databricks}"' in got, got
    else:
        assert sorted(got) == sorted(databricks), got
