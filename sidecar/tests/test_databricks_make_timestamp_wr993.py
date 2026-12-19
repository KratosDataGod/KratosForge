"""WR-993: Databricks SQL (ANSI on) stops on make_timestamp's field out of range or a date that doesn't exist,
with Spark's message (as make_date does here), where it was NULL: make_timestamp(2024, 2, 30, 1, 0, 0) and
minute 60. 60 seconds with no fraction is the next minute; with a fraction it stops (INVALID_FRACTION_OF_SECOND).
try() keeps NULL. Answers are PySpark 3.5.5's with ANSI on, session time zone UTC."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, code, dialect="databricks"):
    result = session.execute(CellRequest(f"SELECT {code} AS a", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output["rows"][0][0]


@pytest.mark.parametrize("code, message", [
    ("make_timestamp(2024, 2, 30, 1, 0, 0)", "Invalid date 'FEBRUARY 30'."),
    ("make_timestamp(2024, 4, 31, 1, 0, 0)", "Invalid date 'APRIL 31'."),
    ("make_timestamp(2023, 2, 29, 1, 0, 0)", "Invalid date 'February 29' as '2023' is not a leap year."),
    ("make_timestamp(2024, 13, 1, 1, 0, 0)", "Invalid value for MonthOfYear (valid values 1 - 12): 13."),
    ("make_timestamp(2024, 2, 0, 1, 0, 0)", "Invalid value for DayOfMonth (valid values 1 - 28/31): 0."),
    ("make_timestamp(2024, 2, 32, 1, 0, 0)", "Invalid value for DayOfMonth (valid values 1 - 28/31): 32."),
    ("make_timestamp(2024, 2, 1, 24, 0, 0)", "Invalid value for HourOfDay (valid values 0 - 23): 24."),
    ("make_timestamp(2024, 2, 1, -1, 0, 0)", "Invalid value for HourOfDay (valid values 0 - 23): -1."),
    ("make_timestamp(2024, 2, 1, 1, 60, 0)", "Invalid value for MinuteOfHour (valid values 0 - 59): 60."),
    ("make_timestamp(2024, 2, 1, 1, 0, 61)", "Invalid value for SecondOfMinute (valid values 0 - 59): 61."),
    ("make_timestamp(2024, 2, 1, 1, 0, -1)", "Invalid value for SecondOfMinute (valid values 0 - 59): -1."),
    ("make_timestamp(2024, 2, 1, 1, 0, 60.5)", "[INVALID_FRACTION_OF_SECOND] The fraction of sec must be zero."),
    ("make_timestamp(2024, 2, 30, 1, 0, 0, 'UTC')", "Invalid date 'FEBRUARY 30'."),
    ("make_timestamp_ntz(2024, 2, 30, 1, 0, 0)", "Invalid date 'FEBRUARY 30'."),
    ("make_timestamp_ltz(2024, 2, 1, 1, 60, 0)", "Invalid value for MinuteOfHour (valid values 0 - 59): 60."),
])
def test_databricks_make_timestamp_out_of_range_stops(session, code, message):
    got = _run(session, code)
    assert isinstance(got, str) and message in got, got


@pytest.mark.parametrize("code, want", [
    ("CAST(make_timestamp(2024, 2, 29, 1, 0, 0) AS STRING)", "2024-02-29 01:00:00"),
    ("CAST(make_timestamp(2024, 2, 1, 1, 0, 60) AS STRING)", "2024-02-01 01:01:00"),
    ("CAST(make_timestamp(2024, 2, 1, 1, 0, 59.999999) AS STRING)", "2024-02-01 01:00:59.999999"),
    ("CAST(make_timestamp(2024, 2, 1, 1, 0, 0, 'UTC') AS STRING)", "2024-02-01 01:00:00"),
    ("CAST(make_timestamp_ntz(2024, 12, 31, 23, 59, 59) AS STRING)", "2024-12-31 23:59:59"),
    ("make_timestamp(NULL, 2, 30, 1, 0, 0)", None),
    ("try(make_timestamp(2024, 2, 30, 1, 0, 0))", None),
])
def test_databricks_make_timestamp_answers(session, code, want):
    assert _run(session, code) == want


@pytest.mark.parametrize("code", ["make_timestamp(2024, 2, 30, 1, 0, 0)", "make_timestamp(2024, 2, 1, 1, 60, 0)",
                                  "make_timestamp(2024, 2, 1, 1, 0, 60.5)", "make_timestamp(2024, 2, 1, 24, 0, 0)",
                                  "make_timestamp('x', 2, 1, 1, 0, 0)"])
def test_spark_sql_make_timestamp_out_of_range_is_null(session, code):
    assert _run(session, code, "spark") is None
