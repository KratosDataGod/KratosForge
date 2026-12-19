"""WR-992: Databricks SQL (ANSI on) stops on text that isn't a timestamp inside from_utc_timestamp and
to_utc_timestamp (CAST_INVALID_INPUT), as Spark does; the functions read their argument with a TRY_CAST, so
to_utc_timestamp(to_timestamp('abc'), 'UTC') was NULL. Spark SQL (ANSI off) keeps NULL. Answers are PySpark
3.5.5's, session time zone UTC."""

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
    result = session.execute(CellRequest(f"SELECT {code} AS a FROM (SELECT 'abc' AS s)", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output["rows"][0][0]


_BAD = [
    "to_utc_timestamp(to_timestamp('abc'), 'UTC')", "from_utc_timestamp(to_timestamp('abc'), 'UTC')",
    "to_utc_timestamp('abc', 'UTC')", "to_utc_timestamp(CAST('abc' AS TIMESTAMP), 'UTC')",
    "from_utc_timestamp(s, 'UTC')", "to_utc_timestamp(s, 'GMT+2')", "from_utc_timestamp(s, 'America/Chicago')",
]


@pytest.mark.parametrize("code", _BAD)
def test_databricks_text_that_isnt_a_timestamp_stops(session, code):
    got = _run(session, code)
    assert isinstance(got, str) and "[CAST_INVALID_INPUT] The value 'abc'" in got and '"TIMESTAMP"' in got, got


@pytest.mark.parametrize("code", _BAD)
def test_spark_sql_text_that_isnt_a_timestamp_is_null(session, code):
    assert _run(session, code, "spark") is None


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code, want", [
    ("CAST(to_utc_timestamp(TIMESTAMP'2024-03-10 03:30:00', 'America/Chicago') AS STRING)", "2024-03-10 08:30:00"),
    ("CAST(from_utc_timestamp(TIMESTAMP'2024-03-10 03:30:00', 'America/Chicago') AS STRING)", "2024-03-09 21:30:00"),
    ("CAST(from_utc_timestamp('2024-03-10 03:30:00', 'Asia/Kolkata') AS STRING)", "2024-03-10 09:00:00"),
    ("CAST(to_utc_timestamp('2024-03-10', 'GMT+2') AS STRING)", "2024-03-09 22:00:00"),
    ("CAST(from_utc_timestamp(DATE'2024-03-10', '+05:30') AS STRING)", "2024-03-10 05:30:00"),
    ("CAST(from_utc_timestamp(CAST(NULL AS STRING), 'UTC') AS STRING)", None),
    ("CAST(from_utc_timestamp('2024-01-01T10:00:00Z', 'UTC') AS STRING)", "2024-01-01 10:00:00"),
])
def test_timestamps_convert_as_before(session, code, want, dialect):
    assert _run(session, code, dialect) == want
