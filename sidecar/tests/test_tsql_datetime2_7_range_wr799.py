"""WR-799: a datetime2(7) value covers 0001-01-01 to 9999-12-31, as datetime2 does. DuckDB read the written 7 as
TIMESTAMP_NS (1677-09-21 to 2262-04-11), so CAST('9999-06-01' AS datetime2(7)) stopped with a bigint conversion
error (Msg 245), and DATEADD past 9999-12-31 on one gave that 245 instead of T-SQL's Msg 517. datetime2(7) and
datetimeoffset(7) now run as datetime2 and datetimeoffset do, to the microsecond."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    yield local.engine(local.create("datetime2(7) range")["id"])
    local.close_all()


def one(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql", [
    "SELECT DATEADD(year, 1, CAST('9999-06-01' AS datetime2(7)))",
    "SELECT DATEADD(day, -1, CAST('0001-01-01' AS datetime2(7)))",
    "SELECT DATEADD(month, 1, DATETIME2FROMPARTS(9999, 12, 1, 0, 0, 0, 0, 7))",
])
def test_dateadd_out_of_range_is_517(engine, sql):
    with pytest.raises(Exception, match=r"Msg 517, Level 16: Adding a value to a 'datetime2' column caused an "
                                        r"overflow\."):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, shown", [
    ("SELECT CAST('9999-06-01' AS datetime2(7))", "9999-06-01 00:00:00"),
    ("SELECT CAST('0001-01-01' AS datetime2(7))", "0001-01-01 00:00:00"),
    ("SELECT DATEADD(day, 1, CAST('2300-01-01' AS datetime2(7)))", "2300-01-02 00:00:00"),
])
def test_dates_outside_1677_to_2262_are_kept(engine, sql, shown):
    assert str(one(engine, sql)).startswith(shown)


def test_text_of_a_datetime2_7_still_has_seven_digits(engine):
    sql = "SELECT CAST(CAST('2024-01-01 01:02:03.123456' AS datetime2(7)) AS varchar(40))"
    assert one(engine, sql) == "2024-01-01 01:02:03.1234560"


def test_a_seventh_digit_is_still_refused_by_name(engine):
    with pytest.raises(Exception, match="7th digit of a second"):
        engine.execute("SELECT CAST('2024-01-01 01:02:03.1234567' AS datetime2(7))", dialect="tsql")
