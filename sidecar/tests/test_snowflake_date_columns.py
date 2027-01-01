"""WR-1074 (fuzz round 6): DATEADD by days or more, DATE_TRUNC and ADD_MONTHS of a DATE column gave a TIMESTAMP,
where Snowflake gives a DATE (a written DATE was already right), so DATEADD(day, 1, d)::STRING was
'2024-03-01 00:00:00.000' and ADD_MONTHS(d, 1) - d an interval. A DATE column of a table this session made is now
a DATE. And sqlglot wrote DATEADD inside another operator with no parentheses, so a - DATEADD(hour, 1, b) ran as
(a - b) + 1 hour."""

from __future__ import annotations

import datetime

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf

_SETUP = """CREATE TABLE t (d DATE, e DATE, n INT, ts TIMESTAMP_NTZ);
INSERT INTO t SELECT '2024-01-31'::DATE, '2024-02-29'::DATE, 1, '2024-01-01 10:00:00'::TIMESTAMP_NTZ;
"""


@pytest.fixture(scope="module")
def session() -> tuple[duckdb.DuckDBPyConnection, dict]:
    con = duckdb.connect()
    snowflake_udf.register(con)
    made = sf.translate(_SETUP)
    con.execute(made.duckdb_sql)
    return con, dict(made.tables)


@pytest.mark.parametrize("expression, want", [
    ("DATEADD(day, 1, d)::STRING", "2024-02-01"),
    ("ADD_MONTHS(d, 1) - d", 29),
    ("ADD_MONTHS(e, 1)", datetime.date(2024, 3, 31)),  # the last day of a month stays the last day
    ("e - DATEADD(year, n, ADD_MONTHS(e, 0))", -365),
    ("DATE_TRUNC('month', e)", datetime.date(2024, 2, 1)),
    ("DATE_TRUNC('month', e)::STRING", "2024-02-01"),
    ("DATEADD(month, n, DATE_TRUNC('year', d))", datetime.date(2024, 2, 1)),
    ("TYPEOF(DATEADD(week, 1, d)::VARIANT)", "DATE"),
    ("t.d + 1", datetime.date(2024, 2, 1)),
    # a unit shorter than a day gives a TIMESTAMP, as in Snowflake
    ("DATEADD(hour, 1, e)", datetime.datetime(2024, 2, 29, 1, 0)),
    # parentheses: each is the DATEADD first
    ("ts - DATEADD(hour, 1, ts)", datetime.timedelta(hours=-1)),
    ("DATEDIFF(minute, DATEADD(hour, n, ts), ts)", -60),
])
def test_date_columns_stay_dates(session, expression: str, want: object) -> None:
    con, tables = session
    translation = sf.translate(f"SELECT {expression} FROM t", tables=tables)
    assert translation.runnable, translation.first_refusal()
    assert con.execute(translation.duckdb_sql).fetchall() == [(want,)]


def test_dateadd_in_another_operator_keeps_its_place() -> None:
    sql = sf.translate("SELECT a - DATEADD(hour, n, b), DATEADD(hour, n, b) * 2 FROM t").duckdb_sql
    assert "a - (b + INTERVAL (n) HOUR)" in sql and "(b + INTERVAL (n) HOUR) * 2" in sql
