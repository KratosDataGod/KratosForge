"""WR-809 follow-ups from fuzz round 6, on time(n) columns:

- An IIF, CASE, COALESCE or UNION of a time(0) and a time(6) is a time(6) in T-SQL (the larger scale); sqlglot gave it
  its first value's type, so 23:59:59.999999 was written as text as '23:59:59'.
- CONVERT styles 14/114 (hh:mi:ss:mmm) and 13/113 (dd mon yyyy hh:mi:ss:mmm) write 3 digits of milliseconds; they
  wrote 6, and 13 wrote the letters "ss" for the seconds.
- DATEDIFF of a time reads it on 1900-01-01; DATEDIFF(second, a, b) of two time columns stopped with DuckDB's
  "Unimplemented type for cast (TIME -> TIMESTAMP)".
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData, tsql


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = local.engine(local.create("time mixes")["id"])
    e.execute("CREATE TABLE dbo.t (id INT, a TIME(0), b TIME(3), c TIME(6), d DATETIME2(0))", dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES (1, '12:30:05', '12:30:06', '23:59:59.999999', '2024-01-01 00:00:00')",
              dialect="tsql")
    yield e
    local.close_all()


def values(engine, sql):
    return [list(r) for r in engine.execute(sql, dialect="tsql")["rows"]]


@pytest.mark.parametrize("sql, shown", [
    ("SELECT CAST(IIF(id = 1, a, c) AS VARCHAR(30)) FROM dbo.t", "12:30:05.000000"),
    ("SELECT CAST(IIF(id = 2, a, c) AS VARCHAR(30)) FROM dbo.t", "23:59:59.999999"),
    ("SELECT CAST(COALESCE(a, c) AS VARCHAR(30)) FROM dbo.t", "12:30:05.000000"),
    ("SELECT CAST(CASE WHEN id = 1 THEN a WHEN id = 3 THEN b ELSE NULL END AS VARCHAR(30)) FROM dbo.t", "12:30:05.000"),
    ("SELECT CAST(CASE WHEN id = 1 THEN a ELSE CAST('01:00' AS TIME) END AS VARCHAR(30)) FROM dbo.t",
     "12:30:05.0000000"),
    ("SELECT CONCAT(IIF(id = 1, a, b), '') FROM dbo.t", "12:30:05.000"),
    ("SELECT CONCAT(a, '|', b) FROM dbo.t", "12:30:05|12:30:06.000"),
])
def test_mixed_time_digits_take_the_larger_scale(engine, sql, shown):
    assert values(engine, sql) == [[shown]]


def test_a_union_of_time_columns_takes_the_larger_scale(engine):
    sql = "SELECT CAST(x AS VARCHAR(30)) FROM (SELECT a AS x FROM dbo.t UNION ALL SELECT c FROM dbo.t) u ORDER BY 1"
    assert values(engine, sql) == [["12:30:05.000000"], ["23:59:59.999999"]]


@pytest.mark.parametrize("sql, shown", [
    ("SELECT CONVERT(VARCHAR(20), b, 114) FROM dbo.t", "12:30:06:000"),
    ("SELECT CONVERT(VARCHAR(20), c, 14) FROM dbo.t", "23:59:59:999"),
    ("SELECT CONVERT(VARCHAR(40), CAST('2024-03-10 14:05:09.123' AS DATETIME2(3)), 113)", "10 Mar 2024 14:05:09:123"),
    ("SELECT CONVERT(VARCHAR(40), CAST('2024-03-10 14:05:09.123' AS DATETIME2(3)), 13)", "10 Mar 2024 14:05:09:123"),
    ("SELECT CONVERT(VARCHAR(40), CAST('2024-03-10 14:05:09.127' AS DATETIME), 114)", "14:05:09:127"),
])
def test_styles_with_milliseconds_write_three_digits(engine, sql, shown):
    assert values(engine, sql) == [[shown]]


def test_datediff_of_times_reads_them_on_1900_01_01(engine):
    got = values(engine, "SELECT DATEDIFF(second, a, b), DATEDIFF(millisecond, b, c), DATEDIFF(day, a, d), "
                         "DATEDIFF(minute, CAST('01:00' AS TIME), CAST('02:30' AS TIME)) FROM dbo.t")
    assert got == [[1, 41393999, 45290, 90]]


def test_nested_iif_of_times_grows_linearly():
    def size(depth):
        x = "a"
        for _ in range(depth):
            x = f"IIF(id = 1, {x}, c)"
        return len(tsql.translate(f"SELECT CAST({x} AS VARCHAR(30)) FROM dbo.t",
                                  {"dbo": {"t": {"id": "INTEGER", "a": "TIME(0)", "c": "TIME(6)"}}})[0][0])

    two, four, eight = size(2), size(4), size(8)
    assert eight / four < 2.2 and four / two < 2.2, (two, four, eight)
