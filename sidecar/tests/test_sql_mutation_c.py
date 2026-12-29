"""sql.py at the lines #4045 (WR-988, WR-989) and #4060 (WR-937..939) changed (docs/quality/mutation/batch-866.md).

A '+' before the year of a date or timestamp written in the query is dropped, as Spark reads it, and a read-once
form (a division's zero check or pmod) whose operand lost its mark stops by name rather than with an IndexError."""

from __future__ import annotations

import datetime

import pytest
from sqlglot import exp

from fabric_desktop import sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("mutation-866"))
    session._con.execute("SET TimeZone = 'UTC'")
    yield session
    session.close()


def _one(session, query, dialect):
    value = session._con.sql(session._sql(query, dialect)).fetchall()[0][0]
    return value.replace(tzinfo=None) if isinstance(value, datetime.datetime) else value


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("query", [
    "SELECT CAST('+2024-02-03' AS DATE)",
    "SELECT DATE '+2024-02-03'",
    "SELECT CAST('+2024-02-03 ' AS DATE)",
])
def test_a_plus_before_a_full_dates_year_is_dropped(session, dialect, query):
    """spark_date_text: only a year, or a year and month, is rebuilt; a full date loses only its '+' (and edges)."""
    assert _one(session, query, dialect) == datetime.date(2024, 2, 3)


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_a_plus_before_a_full_timestamps_year_is_dropped(session, dialect):
    """spark_stamp_text: '+2024-02-03 10:30:00' matches neither the year-month nor the hour-only form."""
    got = _one(session, "SELECT CAST('+2024-02-03 10:30:00' AS TIMESTAMP)", dialect)
    assert got == datetime.datetime(2024, 2, 3, 10, 30)


def test_the_text_helpers_leave_what_duckdb_reads_alone():
    assert sql.spark_date_text("+2024-02-03") == "2024-02-03"
    assert sql.spark_date_text("2024-02-03") is None
    assert sql.spark_stamp_text("+2024-02-03 10:30:00") == "2024-02-03 10:30:00"
    assert sql.spark_stamp_text("2024-02-03 10:30:00") is None


_LOST = r"can't write a division or pmod here"


def test_a_read_once_operand_that_lost_its_mark_stops_by_name():
    """_read_once_forms finds pmod's divisor by its mark; without it the CASE can't be written, and says so."""
    written = sql._pmod(exp.column("a"), exp.column("n"))
    assert "NULLIF" in sql.duckdb_sql(exp.select(written.copy()).from_("t"))
    for node in written.walk():
        node.meta.pop("kf_pmod_n", None)
    with pytest.raises(ValueError, match=_LOST):
        sql.duckdb_sql(exp.select(written).from_("t"))


def test_a_read_once_form_with_no_operation_stops_by_name():
    written = sql._pmod(exp.column("a"), exp.column("n"))
    written.set("default", None)
    with pytest.raises(ValueError, match=_LOST):
        sql.duckdb_sql(exp.select(written).from_("t"))
