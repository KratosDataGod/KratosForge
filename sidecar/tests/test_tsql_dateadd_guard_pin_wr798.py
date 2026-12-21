"""WR-798's DATEADD range check reads a datetime2 value as TIMESTAMP before comparing it with DATE bounds. Only
DuckDB 2.0.1 stops without that cast (on a TIMESTAMP_NS, such as a Delta table's timestamp column), and CI runs
1.5.6 and 2.0.0, so the SQL the check writes is pinned here as text."""

from __future__ import annotations

from fabric_desktop.localdata import tsql


def test_the_check_reads_a_datetime2_value_as_timestamp():
    sql = tsql.translate("SELECT DATEADD(ms, 1, CAST('2024-01-01' AS datetime2))")[0][-1]
    assert sql.count("CAST(kf_value AS TIMESTAMP) <") == 1 and sql.count("CAST(kf_value AS TIMESTAMP) >=") == 1


def test_a_date_value_is_compared_as_it_is():
    sql = tsql.translate("SELECT DATEADD(day, 1, CAST('2024-01-01' AS date))")[0][-1]
    assert "CASE WHEN kf_value < CAST('0001-01-01' AS DATE)" in sql and "CAST(kf_value AS TIMESTAMP)" not in sql
