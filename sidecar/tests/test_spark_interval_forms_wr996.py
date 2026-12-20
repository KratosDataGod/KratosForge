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


@pytest.mark.parametrize("code, spark", [  # PySpark 3.5.5: Spark SQL's answer; Databricks SQL stops on each
    ("-make_dt_interval(1) IN ('-1 days')", False),  # a negation around make_dt_interval
    ("INTERVAL '1' DAY * 2 IN ('2 days')", False),
    ("INTERVAL '2' DAY - INTERVAL '1' DAY IN ('1 days')", False),
    ("INTERVAL '1' YEAR * 2 IN ('2 years')", False),  # a year-month interval times a number: was true
    ("CAST(array(-make_dt_interval(1), 'x') AS STRING)", "[INTERVAL '-1 00:00:00' DAY TO SECOND, x]"),
    ("CAST(array(INTERVAL '1' DAY * 2, 'x') AS STRING)", "[INTERVAL '2 00:00:00' DAY TO SECOND, x]"),
    ("CAST(array(INTERVAL '2' DAY - INTERVAL '1' DAY, 'x') AS STRING)", "[INTERVAL '1' DAY, x]"),
    ("CAST(array(INTERVAL '1' YEAR * 2, 'x') AS STRING)", "[INTERVAL '2-0' YEAR TO MONTH, x]"),
    ("CAST(array(INTERVAL '3' DAY * 1.5, 'x') AS STRING)", "[INTERVAL '4 12:00:00' DAY TO SECOND, x]"),
    ("CAST(array((INTERVAL '1' DAY * 2) / 2, 'x') AS STRING)", "[INTERVAL '1 00:00:00' DAY TO SECOND, x]"),
    ("CAST(array(INTERVAL '1' YEAR * 2 * 3, 'x') AS STRING)", "[INTERVAL '6-0' YEAR TO MONTH, x]"),  # a chain
    ("CAST(array(3 * INTERVAL '1' MONTH, 'x') AS STRING)", "[INTERVAL '0-3' YEAR TO MONTH, x]"),
])
def test_scaled_negated_and_subtracted_intervals_beside_text(session, code, spark):
    assert _query(session, f"SELECT {code} AS a") == [[spark]]
    got = _query(session, f"SELECT {code} AS a", "databricks")
    assert isinstance(got, str) and "DATA_DIFF_TYPES" in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code", ["(1 * 2) IN ('2')", "(2 - 1) IN ('1')", "-(1) IN ('-1')"])
def test_numbers_are_not_taken_for_intervals(session, code, dialect):
    """Only a day-time or year-month interval is typed as one: sums and negations of numbers compare as before."""
    assert _query(session, f"SELECT {code} AS a", dialect) == [[True]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code", ["INTERVAL '3' MONTH / 2", "INTERVAL '5' MONTH * 0.5"])
def test_year_month_interval_by_a_fraction_beside_text_still_stops(session, code, dialect):
    """Spark rounds the months half up (0-2, 0-3); DuckDB keeps the rest as days, so its YEAR TO MONTH text would be
    0-1, 0-2. It isn't typed, and stops on the text as before, rather than writing the wrong months."""
    got = _query(session, f"SELECT CAST(array({code}, 'x') AS STRING) AS a", dialect)
    assert isinstance(got, str) and got.startswith("error"), got
