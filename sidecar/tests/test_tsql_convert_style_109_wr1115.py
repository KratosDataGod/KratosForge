"""WR-1115: CONVERT styles 9 and 109, "mon dd yyyy hh:mi:ss:mmmAM (or PM)" in functions/cast-and-convert-transact-sql,
pad the day and the hour with a space as style 0 and 100 do, and write milliseconds with 3 digits as 13/113 do. sqlglot
wrote 'Jan 02 2024 10:11:12:123000AM'. Found reviving the lost WR-731."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData, tsql


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = local.engine(local.create("Style 109")["id"])
    e.execute("CREATE TABLE dbo.d (id INT, d DATETIME2(3))", dialect="tsql")
    e.execute("INSERT INTO dbo.d VALUES (1, '2024-01-02 03:04:05.007'), (2, NULL)", dialect="tsql")
    yield e
    local.close_all()


def one(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("style", [9, 109])
@pytest.mark.parametrize("value, expected", [
    ("2024-01-02 10:11:12.123", "Jan  2 2024 10:11:12:123AM"),
    ("2024-12-25 15:04:05.997", "Dec 25 2024  3:04:05:997PM"),
    ("2024-01-02 00:00:00", "Jan  2 2024 12:00:00:000AM"),
])
def test_a_datetime_in_style_109(engine, style, value, expected):
    assert one(engine, f"SELECT CONVERT(VARCHAR(40), CAST('{value}' AS DATETIME), {style})") == expected


def test_a_column_and_a_null(engine):
    rows = engine.execute("SELECT CONVERT(VARCHAR(40), CAST(d AS DATETIME), 109) FROM dbo.d ORDER BY id", dialect="tsql")["rows"]
    assert rows == [["Jan  2 2024  3:04:05:007AM"], [None]]


def test_a_smalldatetime_has_zero_seconds(engine):
    assert one(engine, "SELECT CONVERT(VARCHAR(40), CAST('2024-01-02 10:11:40' AS SMALLDATETIME), 109)") \
        == "Jan  2 2024 10:12:00:000AM"


def test_style_100_is_unchanged(engine):
    assert one(engine, "SELECT CONVERT(VARCHAR(40), CAST('2024-01-02 10:11:12.123' AS DATETIME), 100)") \
        == "Jan  2 2024 10:11AM"


def test_the_value_is_read_once():
    sql = tsql.translate("SELECT CONVERT(VARCHAR(40), DATEADD(day, 1, CAST('2024-01-02' AS DATETIME)), 109)", {})[0][-1]
    assert sql.count("2024-01-02") == 1
