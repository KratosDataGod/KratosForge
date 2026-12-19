"""WR-806: a DATEADD amount past DuckDB's own date range, such as DATEADD(year, 300000, d) or
DATEADD(day, 2147483647, d), stopped with DuckDB's "Date and time not in timestamp range" or "Date out of range".
T-SQL gives Msg 517 for any sum outside 0001-01-01..9999-12-31, so the amount is now cut to just past that span
before DuckDB adds it, and the 517 check sees the sum. DATEADD on a datetime2 column had no 517 check at all, because
sqlglot types a TIMESTAMP column as TIMESTAMPNTZ; it has one now."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData, tsql


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    eng = local.engine(local.create("dateadd past range")["id"])
    eng.execute("CREATE TABLE dbo.t (k int, n int, b bigint, d date, t datetime2(6))", dialect="tsql")
    eng.execute("INSERT INTO dbo.t VALUES (1, 2147483647, 9000000000000, '2000-01-01', '2000-01-01'), "
                "(2, -2147483647, -9000000000000, '2000-01-01', '2000-01-01'), "
                "(3, NULL, NULL, '2000-01-01', '2000-01-01'), (4, 5, 5, '2000-01-01', '2000-01-01')", dialect="tsql")
    yield eng
    local.close_all()


def rows(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"]


def _517(kind):
    return rf"Msg 517, Level 16: Adding a value to a '{kind}' column caused an overflow\."


@pytest.mark.parametrize("sql, kind", [
    ("SELECT DATEADD(year, 300000, CAST('2000-01-01' AS date))", "date"),
    ("SELECT DATEADD(year, -300000, CAST('2000-01-01' AS date))", "date"),
    ("SELECT DATEADD(day, 2147483647, CAST('2000-01-01' AS date))", "date"),
    ("SELECT DATEADD(dd, -2147483647, CAST('2000-01-01' AS date))", "date"),
    ("SELECT DATEADD(month, 2147483647, CAST('2000-01-01' AS date))", "date"),
    ("SELECT DATEADD(week, 2147483647, CAST('2000-01-01' AS date))", "date"),
    ("SELECT DATEADD(year, 300000, CAST('2000-01-01' AS datetime2))", "datetime2"),
    ("SELECT DATEADD(hour, 2147483647, CAST('2000-01-01' AS datetime2))", "datetime2"),
    ("SELECT DATEADD(day, n, d) FROM dbo.t WHERE k = 1", "date"),
    ("SELECT DATEADD(day, n, d) FROM dbo.t WHERE k = 2", "date"),
    ("SELECT DATEADD(quarter, n, t) FROM dbo.t WHERE k = 1", "datetime2"),
    ("SELECT DATEADD(minute, b, t) FROM dbo.t WHERE k = 1", "datetime2"),
    ("SELECT DATEADD(second, b, t) FROM dbo.t WHERE k = 2", "datetime2"),
    ("SELECT DATEADD(year, 8000, t) FROM dbo.t WHERE k = 4", "datetime2"),
])
def test_far_past_the_range_is_517(engine, sql, kind):
    with pytest.raises(Exception, match=_517(kind)):
        engine.execute(sql, dialect="tsql")


def test_eomonth_far_past_the_range_stops_in_its_own_words(engine):
    with pytest.raises(Exception, match="EOMONTH's result is past 9999-12-31"):
        engine.execute("SELECT EOMONTH(CAST('2000-01-01' AS date), 2147483647)", dialect="tsql")


def test_amounts_in_range_and_null_are_unchanged(engine):
    got = rows(engine, "SELECT k, DATEADD(day, n, d), DATEADD(year, n, t) FROM dbo.t WHERE k IN (3, 4) ORDER BY k")
    assert got[0][1] is None and got[0][2] is None
    assert str(got[1][1]).startswith("2000-01-06")
    assert str(got[1][2]).startswith("2005-01-01")


@pytest.mark.parametrize("sql, shown", [
    ("SELECT DATEADD(year, 7999, CAST('2000-01-01' AS date))", "9999-01-01"),
    ("SELECT DATEADD(year, -1999, CAST('2000-01-01' AS date))", "0001-01-01"),
    ("SELECT DATEADD(day, 3652058, CAST('0001-01-01' AS date))", "9999-12-31"),
    ("SELECT DATEADD(day, -3652058, CAST('9999-12-31' AS date))", "0001-01-01"),
    ("SELECT DATEADD(month, 119987, CAST('0001-01-31' AS date))", "9999-12-31"),
])
def test_the_edges_of_the_range_still_answer(engine, sql, shown):
    assert str(rows(engine, sql)[0][0]).startswith(shown)


def test_a_far_amount_just_past_the_span_is_still_517(engine):
    with pytest.raises(Exception, match=_517("date")):
        engine.execute("SELECT DATEADD(day, 3652059, CAST('0001-01-01' AS date))", dialect="tsql")


def test_the_amount_is_read_once():
    def sql(depth):
        amount = "k"
        for _ in range(depth):
            amount = f"DATEADD(day, {amount}, CAST('2000-01-01' AS date))"
            amount = f"DATEDIFF(day, CAST('2000-01-01' AS date), {amount})"
        return tsql.translate(f"SELECT DATEADD(day, {amount}, CAST('2000-01-01' AS date)) FROM t")[0][0]

    sizes = [len(sql(depth)) for depth in (1, 2, 3, 4)]
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) <= min(steps) * 1.5, sizes
