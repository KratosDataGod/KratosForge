"""typeof of an interval names Spark's interval type (WR-1365).

DuckDB has one INTERVAL type, so typeof said interval for every one. Spark names its fields: interval day for a
date minus a date, interval day to second for a timestamp minus a timestamp, interval year to month for
INTERVAL '1-2' YEAR TO MONTH. Expected values are Spark 3.5.3's.
"""
from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

SETUP = ("CREATE OR REPLACE TEMP VIEW t AS SELECT * FROM VALUES (DATE'2024-01-01', TIMESTAMP'2024-01-01 00:00:00', 7) "
         "AS t(dt, ts, i)")


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    for dialect in ("spark", "databricks"):
        assert session.execute(CellRequest(SETUP, "sql", dialect)).status == "ok"
    yield session
    session.close()


def _typeof(session, value, dialect):
    result = session.execute(CellRequest(f"SELECT typeof({value}) FROM t", "sql", dialect))
    assert result.status == "ok", result.outputs
    return result.outputs[-1]["rows"][0][0]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize(("value", "name"), [
    ("dt - dt", "interval day"),
    ("(dt - dt)", "interval day"),
    ("-(dt - dt)", "interval day"),
    ("dt - dt + INTERVAL '1' DAY", "interval day"),
    ("ts - ts", "interval day to second"),
    ("ts - dt", "interval day to second"),  # a timestamp and a date: Spark 3.5.3 gives day to second
    ("dt - ts", "interval day to second"),
    ("INTERVAL '1' DAY", "interval day"),
    ("INTERVAL 3 DAYS", "interval day"),
    ("INTERVAL '1' MONTH", "interval month"),
    ("INTERVAL '1' HOUR", "interval hour"),
    ("INTERVAL '1-2' YEAR TO MONTH", "interval year to month"),
    ("INTERVAL '1 2' DAY TO HOUR", "interval day to hour"),
    ("INTERVAL 1 DAY 2 HOURS", "interval day to hour"),
    ("INTERVAL 1 YEAR 2 MONTHS", "interval year to month"),
])
def test_an_interval_is_named_as_spark_names_it(session, dialect, value, name):
    assert _typeof(session, value, dialect) == name


@pytest.mark.parametrize(("value", "name"), [("dt - 1", "date"), ("i - i", "int"), ("dt", "date")])
def test_a_difference_that_is_not_of_dates_keeps_its_type(session, value, name):
    assert _typeof(session, value, "spark") == name


def test_nesting_grows_the_sql_linearly():
    from fabric_desktop import sql

    def size(depth: int) -> int:
        query = "SELECT typeof(" + "(dt - dt + " * depth + "INTERVAL '1' DAY" + ")" * depth + ") FROM t"
        return len(sql.duckdb_sql(sql.parse(query, "spark")[0]))
    small, middle, large = size(2), size(4), size(8)
    assert large - middle < 2.5 * (middle - small)


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_a_typeof_nested_in_a_difference_grows_the_session_s_sql_linearly(session, dialect):
    # typeof(date_add(dt, length(typeof(...dt - dt...))) - dt): each difference is named from its operands'
    # types, not by copying them, so each level adds about the same SQL
    def value(depth: int) -> str:
        text = "dt - dt"
        for _ in range(depth):
            text = f"date_add(dt, length(typeof({text}))) - dt"
        return text

    def size(depth: int) -> int:
        return len(session._sql(f"SELECT typeof({value(depth)}) FROM t", dialect))
    small, middle, large = size(2), size(4), size(8)
    assert large - middle < 2.5 * (middle - small)
    assert _typeof(session, value(3), dialect) == "interval day"  # Spark 3.5.3: typeof(date_add(...) - dt)
