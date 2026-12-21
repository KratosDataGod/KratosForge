"""WR-1113: DATEADD and DATEPART of a date part (year to day, week, weekday) on a typed time are T-SQL's error 9810
(functions/datepart-transact-sql). DATEADD gave the time unchanged here, and DATEPART a DuckDB binder error. Text
written as the date is read as a datetime2, so its date parts are 1900-01-01's."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = local.engine(local.create("Time parts")["id"])
    e.execute("CREATE TABLE dbo.t (t TIME(3))", dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES ('10:11:12.123')", dialect="tsql")
    yield e
    local.close_all()


def rows(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"]


@pytest.mark.parametrize("function, part, shown", [
    ("DATEADD", "day", "day"), ("DATEADD", "dd", "day"), ("DATEADD", "year", "year"), ("DATEADD", "month", "month"),
    ("DATEADD", "quarter", "quarter"), ("DATEADD", "week", "week"), ("DATEADD", "dayofyear", "dayofyear"),
    ("DATEADD", "weekday", "weekday"),
    ("DATEPART", "day", "day"), ("DATEPART", "year", "year"), ("DATEPART", "dw", "weekday"),
    ("DATEPART", "isowk", "iso_week"), ("DATEPART", "dy", "dayofyear"), ("DATEPART", "week", "week"),
])
def test_a_date_part_of_a_time_column_is_9810(engine, function, part, shown):
    sql = f"SELECT {function}({part}, 1, t) FROM dbo.t" if function == "DATEADD" else f"SELECT {function}({part}, t) FROM dbo.t"
    with pytest.raises(ValueError) as err:
        rows(engine, sql)
    assert f'"The datepart {shown} is not supported by date function {function.lower()} for data type time."' \
        in str(err.value)


def test_a_cast_to_time_is_a_typed_time_too(engine):
    with pytest.raises(ValueError, match="not supported by date function dateadd for data type time"):
        rows(engine, "SELECT DATEADD(month, 1, CAST('10:11:12' AS TIME))")


@pytest.mark.parametrize("sql, expected", [
    ("SELECT DATEADD(hour, 1, t) FROM dbo.t", "11:11:12.123"),
    ("SELECT DATEADD(minute, 5, t) FROM dbo.t", "10:16:12.123"),
])
def test_a_time_part_still_adds(engine, sql, expected):
    assert str(rows(engine, sql)[0][0]).startswith(expected)


@pytest.mark.parametrize("part, expected", [("hour", 10), ("minute", 11), ("second", 12), ("millisecond", 123)])
def test_a_time_part_still_reads(engine, part, expected):
    assert rows(engine, f"SELECT DATEPART({part}, t) FROM dbo.t") == [[expected]]


def test_text_written_as_the_date_reads_1900_01_01(engine):
    # Learn's own example: DATEPART(year/month/day, '12:10:30.123') returns 1900, 1, 1
    assert rows(engine, "SELECT DATEPART(year, '12:10:30.123'), DATEPART(month, '12:10:30.123'), "
                        "DATEPART(day, '12:10:30.123')") == [[1900, 1, 1]]
