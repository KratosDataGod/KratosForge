"""WR-744: date parts and the current time on the local engine give T-SQL's documented answers.

Each expected value is from the function's Microsoft Learn page (each lists Warehouse in Microsoft Fabric) or
follows from the type's documented range and rounding; no Fabric Warehouse was called. The clock's own value
changes, so its checks compare one clock with another and read the type's shape: a datetime in 1/300-second
steps written with three digits, a datetime2(7) with seven.
"""

from __future__ import annotations

import re

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata.tsql import translate
from fabric_desktop.localdata.tsql_clock import MILLISECONDS_999

_INVALID = "Cannot construct data type datetime, some of the arguments have values which are not valid"


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("clock") / "app" / "local-data")
    e = local.engine(local.create("Clock")["id"])
    e.execute("CREATE TABLE dbo.times AS SELECT * FROM (VALUES (1, TIME '12:30:00', 2024, 2, 29, 999), "
              "(2, NULL, 2023, 2, 29, 0)) v(id, tm, y, m, d, ms)", dialect="duckdb")
    # tm is a datetime2 here, so a query reading both tables has a name that is a time in one and not the other
    e.execute("CREATE TABLE dbo.stamps AS SELECT * FROM (VALUES (1, TIMESTAMP '2024-02-29 13:05:07')) v(id, tm)",
              dialect="duckdb")
    yield e
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("DATETIMEFROMPARTS (Learn example)",
     "SELECT CONVERT(varchar(30), DATETIMEFROMPARTS(2010, 12, 31, 23, 59, 59, 0), 121)", "2010-12-31 23:59:59.000"),
    ("DATETIMEFROMPARTS rounds 2 ms to .003",
     "SELECT CONVERT(varchar(30), DATETIMEFROMPARTS(2010, 12, 31, 23, 59, 59, 2), 121)", "2010-12-31 23:59:59.003"),
    ("DATETIMEFROMPARTS rounds 998 ms to .997",
     "SELECT CONVERT(varchar(30), DATETIMEFROMPARTS(2010, 12, 31, 23, 59, 59, 998), 121)", "2010-12-31 23:59:59.997"),
    ("DATETIMEFROMPARTS first day",
     "SELECT CONVERT(varchar(30), DATETIMEFROMPARTS(1753, 1, 1, 0, 0, 0, 0), 121)", "1753-01-01 00:00:00.000"),
    ("DATETIMEFROMPARTS last day",
     "SELECT CONVERT(varchar(30), DATETIMEFROMPARTS(9999, 12, 31, 23, 59, 59, 997), 121)", "9999-12-31 23:59:59.997"),
    ("DATETIMEFROMPARTS default text",
     "SELECT CAST(DATETIMEFROMPARTS(2010, 12, 31, 23, 59, 59, 0) AS varchar(30))", "Dec 31 2010 11:59PM"),
    ("DATETIMEFROMPARTS NULL part", "SELECT DATETIMEFROMPARTS(2010, NULL, 1, 0, 0, 0, 0)", None),
    ("YEAR, MONTH, DAY of 0 (Learn example)", "SELECT CONCAT(YEAR(0), ',', MONTH(0), ',', DAY(0))", "1900,1,1"),
    ("YEAR of text (Learn example, without its offset)", "SELECT YEAR('2010-04-30T01:01:01.123')", 2010),
    ("YEAR of a time is the base year", "SELECT YEAR(CAST('12:00' AS time))", 1900),
    ("MONTH of a time", "SELECT MONTH(CAST('12:00' AS time))", 1),
    ("DAY of a time", "SELECT DAY(CAST('12:00' AS time))", 1),
    ("YEAR of a NULL time", "SELECT YEAR(CAST(NULL AS time))", None),
    ("DAY of the leap day", "SELECT DAY('2024-02-29')", 29),
    ("GETDATE and GETUTCDATE are the same clock", "SELECT DATEDIFF(minute, GETDATE(), GETUTCDATE())", 0),
    ("SYSDATETIME and SYSUTCDATETIME are the same clock",
     "SELECT DATEDIFF(minute, SYSDATETIME(), SYSUTCDATETIME())", 0),
    ("CURRENT_TIMESTAMP is GETDATE", "SELECT DATEDIFF(minute, CURRENT_TIMESTAMP, GETDATE())", 0),
    ("GETDATE is a datetime: three digits", "SELECT LEN(CONVERT(varchar(40), GETDATE(), 121))", 23),
    ("GETUTCDATE is a datetime: three digits", "SELECT LEN(CONVERT(varchar(40), GETUTCDATE(), 121))", 23),
    ("CURRENT_TIMESTAMP is a datetime: three digits",
     "SELECT LEN(CONVERT(varchar(40), CURRENT_TIMESTAMP, 121))", 23),
    ("SYSDATETIME is a datetime2(7): seven digits", "SELECT LEN(CONVERT(varchar(40), SYSDATETIME(), 121))", 27),
    ("SYSUTCDATETIME is a datetime2(7): seven digits",
     "SELECT LEN(CONVERT(varchar(40), SYSUTCDATETIME(), 121))", 27),
    ("GETDATE in 1/300-second steps",
     "SELECT CASE WHEN DATEPART(millisecond, GETDATE()) % 10 IN (0, 3, 7) THEN 1 ELSE 0 END", 1),
    ("GETUTCDATE in 1/300-second steps",
     "SELECT CASE WHEN DATEPART(millisecond, GETUTCDATE()) % 10 IN (0, 3, 7) THEN 1 ELSE 0 END", 1),
    ("DATEDIFF_BIG counts boundaries (Learn's DATEDIFF example)",
     "SELECT DATEDIFF_BIG(year, '2005-12-31 23:59:59.9999999', '2006-01-01 00:00:00.0000000')", 1),
    ("DATEDIFF_BIG past an int", "SELECT DATEDIFF_BIG(millisecond, '2000-01-01', '2100-01-01')", 3155760000000),
]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_documented_answer(engine, sql, want):
    assert first(engine, sql) == want


def test_getdate_as_text_is_style_0(engine):
    """CAST of a datetime to text is T-SQL's style 0, mon dd yyyy hh:miAM."""
    style_0 = first(engine, "SELECT CAST(GETDATE() AS varchar(30))")
    assert re.fullmatch(r"[A-Z][a-z]{2} [ 0-9]\d \d{4} [ 0-9]\d:\d\d[AP]M", style_0)
    seven = first(engine, "SELECT CAST(SYSUTCDATETIME() AS varchar(30))")
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{7}", seven)


def test_getutcdate_plus_a_number_is_days(engine):
    """GETUTCDATE() is a datetime, so + 1 adds a day, as GETDATE() + 1 does (it stopped with DuckDB's error)."""
    assert first(engine, "SELECT DATEDIFF(hour, GETUTCDATE(), GETUTCDATE() + 1)") == 24


@pytest.mark.parametrize("sql", [
    "SELECT DATETIMEFROMPARTS(1752, 12, 31, 0, 0, 0, 0)",  # before datetime's range
    "SELECT DATETIMEFROMPARTS(2010, 2, 30, 0, 0, 0, 0)",
    "SELECT DATETIMEFROMPARTS(2010, 13, 1, 0, 0, 0, 0)",
    "SELECT DATETIMEFROMPARTS(2010, 2, 1, 24, 0, 0, 0)",  # DuckDB would give 2 February
    "SELECT DATETIMEFROMPARTS(2010, 2, 1, 0, 60, 0, 0)",
    "SELECT DATETIMEFROMPARTS(2010, 2, 1, 0, 0, 60, 0)",
    "SELECT DATETIMEFROMPARTS(2010, 2, 1, 0, 0, 0, 1000)",  # DuckDB would give the next second
    "SELECT DATETIMEFROMPARTS(2010, 2, 1, 0, 0, 0, -1)",
    "SELECT DATETIMEFROMPARTS(y, m, d, 0, 0, 0, 0) FROM dbo.times WHERE id = 2",  # 29 February 2023, from columns
])
def test_a_part_that_isnt_valid_is_tsqls_error(engine, sql):
    with pytest.raises(Exception, match=_INVALID):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql", [
    "SELECT DATETIMEFROMPARTS(2010, 12, 31, 23, 59, 59, 999)",
    "SELECT DATETIMEFROMPARTS(y, m, d, 0, 0, 0, ms) FROM dbo.times WHERE id = 1",
])
def test_999_milliseconds_is_refused_by_name(engine, sql):
    with pytest.raises(Exception, match=re.escape(MILLISECONDS_999[-60:])):
        engine.execute(sql, dialect="tsql")


def test_year_month_day_of_a_time_column(engine):
    rows = engine.execute("SELECT YEAR(tm), MONTH(tm), DAY(tm) FROM dbo.times ORDER BY id", dialect="tsql")["rows"]
    assert rows == [[1900, 1, 1], [None, None, None]]


def test_year_month_day_of_a_datetime2_column_is_its_date(engine):
    """Only a time gives the base date: a datetime2 column named like a time column keeps its own date."""
    assert engine.execute("SELECT YEAR(tm), MONTH(tm), DAY(tm) FROM dbo.stamps", dialect="tsql")["rows"] == [
        [2024, 2, 29]]


def test_a_name_that_is_a_time_in_only_one_table_keeps_its_date(engine):
    """tm is a time in dbo.times and a datetime2 in dbo.stamps: it isn't taken as a time, so b.tm keeps its date."""
    rows = engine.execute("SELECT YEAR(b.tm), DAY(b.tm) FROM dbo.times a JOIN dbo.stamps b ON a.id = b.id",
                          dialect="tsql")["rows"]
    assert rows == [[2024, 29]]


def test_utc_forms_keep_their_type_inside_another_call(engine):
    """GETUTCDATE() and SYSUTCDATETIME() inside DATEDIFF were left unmapped, and stopped."""
    assert first(engine, "SELECT DATEDIFF(second, GETUTCDATE(), DATEADD(second, 5, GETUTCDATE()))") == 5
    assert first(engine, "SELECT YEAR(SYSUTCDATETIME()) - YEAR(GETDATE())") == 0


def test_a_clock_column_keeps_its_name(engine):
    """An unnamed clock column is named after the call, not after the rounding it is written as here."""
    got = engine.execute("SELECT GETDATE(), SYSUTCDATETIME(), DATEADD(ms, 1, SYSDATETIME())", dialect="tsql")
    names = [c.get("name") if isinstance(c, dict) else c for c in got["columns"]]
    assert names[:2] == ["GETDATE()", "SYSUTCDATETIME()"]
    assert len(names[2]) < 60


def test_dateadd_of_a_datetime2_clock(engine):
    """DATEADD on SYSDATETIME() runs and adds (it stopped on DuckDB 2.0.1 when the clock was a TIMESTAMP_NS)."""
    assert first(engine, "SELECT DATEDIFF(day, SYSUTCDATETIME(), DATEADD(day, 2, SYSUTCDATETIME()))") == 2
    assert first(engine, "SELECT DATEDIFF(millisecond, SYSDATETIME(), DATEADD(ms, 5, SYSDATETIME()))") in (5, 6)


def test_getutcdate_takes_no_arguments():
    with pytest.raises(ValueError, match="getutcdate function requires 0 argument"):
        translate("SELECT GETUTCDATE(1)")


def test_nesting_grows_linearly():
    """Each DATETIMEFROMPARTS reads its parts once, so nested calls grow the SQL by their own size."""
    def nested(n: int) -> str:
        inner = "1"
        for _ in range(n):
            inner = f"DATEPART(day, DATETIMEFROMPARTS(2024, 1, {inner}, 0, 0, 0, 0))"
        return f"SELECT {inner}"
    small, large = (len(translate(nested(n))[0][0]) for n in (4, 8))
    assert large < 2.5 * small
