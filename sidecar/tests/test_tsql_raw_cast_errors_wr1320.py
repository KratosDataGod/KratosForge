"""Fuzz round 8, loud family: DuckDB errors that reached the user in DuckDB's words.

WR-1320: a date or time cast to a number. T-SQL gives a datetime's days since 1900-01-01 and refuses a date, datetime2
or time (Msg 529); the local engine can't tell a datetime from a datetime2 there, so it refuses both by name.
WR-1321: a date or time compared with a number, refused by name for the same reason (Msg 206 for a datetime2).
WR-1322: a float too big for a real is T-SQL's Msg 8115.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("wr1320") / "app" / "local-data")
    e = local.engine(local.create("Casts")["id"])
    e.execute("CREATE TABLE dbo.t (dt DATETIME2(3), d DATE, f FLOAT)", dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES ('2024-01-02', '2024-01-02', 1e39)", dialect="tsql")
    yield e
    local.close_all()


def stops(engine, sql, words):
    with pytest.raises(Exception, match=words) as caught:
        engine.execute(sql, dialect="tsql")
    assert "Conversion Error" not in str(caught.value) and "Binder Error" not in str(caught.value)


@pytest.mark.parametrize("sql", ["SELECT CAST(CAST('2024-01-02' AS DATETIME) AS FLOAT)",
                                 "SELECT CAST(dt AS FLOAT) FROM dbo.t", "SELECT CAST(d AS INT) FROM dbo.t",
                                 "SELECT CAST(dt AS DECIMAL(10, 2)) FROM dbo.t"])
def test_a_date_or_time_cast_to_a_number_is_refused_by_name(engine, sql):
    stops(engine, sql, r"a CAST of a date or time to a number isn't mapped yet\..*Msg 529.*DATEDIFF")


@pytest.mark.parametrize("sql", ["SELECT COUNT(*) FROM dbo.t WHERE dt > 20240101",
                                 "SELECT COUNT(*) FROM dbo.t WHERE 20240101 < dt"])
def test_a_date_or_time_compared_with_a_number_is_refused_by_name(engine, sql):
    stops(engine, sql, r"a date or time compared with a number isn't mapped yet\..*Msg 206.*'20240101'")


@pytest.mark.parametrize("sql", ["SELECT COUNT(*) FROM dbo.t WHERE d = 45000", "SELECT COUNT(*) FROM dbo.t WHERE d IN (45000)"])
def test_a_number_used_as_a_date_is_refused_by_name(engine, sql):
    stops(engine, sql, r"a number used as a date or time isn't mapped yet\..*Msg 206 or 529.*'20240101'")


def test_a_number_cast_to_a_datetime_still_runs(engine):
    [[value]] = engine.execute("SELECT CAST(45000 AS DATETIME)", dialect="tsql")["rows"]
    assert str(value).startswith("2023-03-17")


def test_a_date_compared_with_text_still_runs(engine):
    assert [list(r) for r in engine.execute("SELECT COUNT(*) FROM dbo.t WHERE dt >= '20240101'",
                                            dialect="tsql")["rows"]] == [[1]]


@pytest.mark.parametrize("sql", ["SELECT CAST(1e39 AS REAL)", "SELECT CAST(-1e39 AS REAL)",
                                 "SELECT CAST(f AS REAL) FROM dbo.t"])
def test_a_float_too_big_for_a_real_is_msg_8115(engine, sql):
    stops(engine, sql, r"Msg 8115, Level 16: Arithmetic overflow error converting expression to data type real\.")


def test_a_real_that_fits_still_runs(engine):
    [[value]] = engine.execute("SELECT CAST(1e38 AS REAL)", dialect="tsql")["rows"]
    assert value > 9e37
