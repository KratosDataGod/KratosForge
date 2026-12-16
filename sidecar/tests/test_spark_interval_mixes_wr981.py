"""WR-981: Spark SQL (ANSI off) gives an interval next to text the type string, writing the interval as Spark writes
it (INTERVAL '1' DAY), compares the two as text, widens a DAY with an HOUR interval to DAY TO HOUR, and stops on a
day-time with a year-month interval or on an interval with a number. Here DuckDB read the text as an interval:
array('1 day', INTERVAL '1' DAY) was two intervals, INTERVAL '1' DAY IN ('1 day') was true, and
array(INTERVAL '1' DAY, INTERVAL '1' MONTH) answered. Answers are PySpark 3.5.5's, with spark.sql.ansi.enabled false
for Spark SQL and true for Databricks SQL (which stops on text with an interval, WR-979)."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, code, dialect="spark"):
    result = session.execute(CellRequest(f"SELECT {code} AS a", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    rows = output.get("rows")
    assert rows is not None and len(rows) == 1, rows
    return rows[0][0]


@pytest.mark.parametrize("code, want", [
    ("CAST(array('1 day', INTERVAL '1' DAY) AS STRING)", "[1 day, INTERVAL '1' DAY]"),
    ("size(array('1 day', INTERVAL '1' DAY))", 2),
    ("element_at(array('1 day', INTERVAL '1' DAY), 2)", "INTERVAL '1' DAY"),
    ("CAST(array('x', INTERVAL '-3' MONTH) AS STRING)", "[x, INTERVAL '-3' MONTH]"),
    ("CAST(concat(array('a'), array(INTERVAL '1' DAY)) AS STRING)", "[a, INTERVAL '1' DAY]"),
    ("INTERVAL '1' DAY IN ('1 day')", False),  # compared as text, as Spark compares them
    ("size(array(INTERVAL '1' DAY, INTERVAL '2' HOUR))", 2),  # DAY TO HOUR
    ("size(array(INTERVAL '1' DAY, NULL))", 2),
    ("size(array(INTERVAL '1' YEAR, INTERVAL '2' MONTH))", 2),
])
def test_interval_mixes_answer_as_spark_sql(session, code, want):
    assert _run(session, code) == want


@pytest.mark.parametrize("code, kind", [
    ("size(array(INTERVAL '1' DAY, INTERVAL '1' MONTH))", "DATA_DIFF_TYPES"),
    ("size(array(INTERVAL '1' DAY, 1))", "DATA_DIFF_TYPES"),
    ("size(map('a', INTERVAL '1' DAY, 'b', INTERVAL '1' YEAR))", "CREATE_MAP_VALUE_DIFF_TYPES"),
    # the tightest type has no DAY with HOUR: array_except of the two stops, in Spark too
    ("size(array_except(array(INTERVAL '1' DAY), array(INTERVAL '24' HOUR)))", "BINARY_ARRAY_DIFF_TYPES"),
])
def test_interval_mixes_with_no_type_stop_as_spark_sql(session, code, kind):
    got = _run(session, code)
    assert str(got).startswith("error") and kind in str(got), got


@pytest.mark.parametrize("code", [
    "size(array('1 day', INTERVAL '1' DAY))",
    "coalesce('1 day', INTERVAL '1' DAY) IS NULL",
    "INTERVAL '1' DAY IN ('1 day')",
    "size(array(INTERVAL '1' DAY, INTERVAL '1' MONTH))",
])
def test_databricks_still_stops_on_text_with_an_interval(session, code):
    got = _run(session, code, "databricks")
    assert str(got).startswith("error") and "DATA_DIFF_TYPES" in str(got), got


def test_databricks_widens_day_with_hour(session):
    assert _run(session, "size(array(INTERVAL '1' DAY, INTERVAL '2' HOUR))", "databricks") == 2
