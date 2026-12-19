"""WR-996: a negated interval, make_dt_interval and a sum of intervals (INTERVAL 1 DAY 2 HOURS) are intervals
beside text too, as a bare interval literal was (WR-981, WR-986): Spark SQL (ANSI off) types them with the text
as text, and Databricks SQL (ANSI on) stops. Here DuckDB read the text as an interval: -INTERVAL '1' DAY IN
('-1 day') was true. Answers are PySpark 3.5.5's."""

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
    return [list(row) for row in output["rows"]]


@pytest.mark.parametrize("code, want", [
    ("-INTERVAL '1' DAY IN ('-1 day')", False),
    ("make_dt_interval(1) IN ('1 day')", False),
    ("INTERVAL 1 DAY 2 HOURS IN ('1 day 02:00:00')", False),
    ("typeof(array('1 day', -INTERVAL '1' DAY))", "array<string>"),
    ("typeof(array('1 day', make_dt_interval(1)))", "array<string>"),
    ("element_at(array('1 day', -INTERVAL '1' DAY), 2)", "INTERVAL '-1' DAY"),
    ("CAST(array('x', make_dt_interval(1, 2)) AS STRING)", "[x, INTERVAL '1 02:00:00' DAY TO SECOND]"),
    ("CAST(array('x', INTERVAL 1 DAY 2 HOURS) AS STRING)", "[x, INTERVAL '1 02' DAY TO HOUR]"),
    ("make_dt_interval(1) = make_dt_interval(1)", True),
])
def test_interval_forms_beside_text_in_spark_sql(session, code, want):
    assert _query(session, f"SELECT {code} AS a") == [[want]]


def test_negated_interval_in_union_with_text_is_text(session):
    sql = "SELECT * FROM (SELECT -INTERVAL '1' DAY AS x UNION ALL SELECT 'a') ORDER BY x"
    assert _query(session, sql) == [["INTERVAL '-1' DAY"], ["a"]]


@pytest.mark.parametrize("sql, kind", [
    ("SELECT -INTERVAL '1' DAY IN ('-1 day') AS a", "DATA_DIFF_TYPES"),
    ("SELECT make_dt_interval(1) IN ('1 day') AS a", "DATA_DIFF_TYPES"),
    ("SELECT element_at(array('1 day', -INTERVAL '1' DAY), 2) AS a", "DATA_DIFF_TYPES"),
    ("SELECT CAST(array('x', INTERVAL 1 DAY 2 HOURS) AS STRING) AS a", "DATA_DIFF_TYPES"),
    ("SELECT -INTERVAL '1' DAY = '1 day' AS a", "BINARY_OP_DIFF_TYPES"),
    ("SELECT * FROM (SELECT -INTERVAL '1' DAY AS x UNION ALL SELECT 'a')", "INCOMPATIBLE_COLUMN_TYPE"),
])
def test_databricks_stops_on_interval_forms_beside_text(session, sql, kind):
    got = _query(session, sql, "databricks")
    assert isinstance(got, str) and kind in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_date_plus_interval_beside_a_date_unchanged(session, dialect):
    sql = "SELECT CAST(coalesce(DATE'2024-01-01' + INTERVAL '1' DAY, DATE'2024-01-05') AS STRING) AS a"
    assert _query(session, sql, dialect) == [["2024-01-02"]]
