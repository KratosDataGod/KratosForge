"""WR-808: DATETRUNC(week, d) shown alone gave the Sunday that starts d's week (DATEFIRST 7), but a DATEPART or
DATEDIFF wrapped around it saw DuckDB's Monday start: for Sunday 2024-01-28, DATEPART(weekday, DATETRUNC(week, d))
gave 2 and DATEDIFF(week, DATETRUNC(week, d), d) gave 1. The outer rewrite copied the value it wrapped before the
inner DATETRUNC was rewritten. Date rewrites now run innermost first. Found by fuzz round 6."""

from __future__ import annotations

import datetime as dt

import pytest

from fabric_desktop.localdata import LocalData, tsql

_DAYS = [dt.date(2024, 1, 21) + dt.timedelta(days=i) for i in range(21)] + [dt.date(2023, 1, 1), dt.date(2024, 12, 31),
                                                                            dt.date(2022, 1, 1), dt.date(2028, 2, 29)]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    eng = local.engine(local.create("datetrunc week wrapped")["id"])
    eng.execute("CREATE TABLE dbo.days (d date)", dialect="tsql")
    eng.execute("INSERT INTO dbo.days VALUES " + ", ".join(f"('{d}')" for d in _DAYS), dialect="tsql")
    yield eng
    local.close_all()


def _sunday(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)


def _week_of_year(d: dt.date) -> int:  # DATEPART(week): 1 January is in week 1, weeks start on Sunday
    first = dt.date(d.year, 1, 1)
    return (d - _sunday(first)).days // 7 + 1


def test_functions_around_datetrunc_week_see_sunday(engine):
    rows = engine.execute(
        "SELECT d, DATEPART(weekday, DATETRUNC(week, d)), DATEDIFF(week, DATETRUNC(week, d), d), "
        "DATEPART(week, DATETRUNC(week, d)), DATEDIFF(day, DATETRUNC(week, d), d), "
        "DATEDIFF(year, DATETRUNC(week, d), d), DAY(DATETRUNC(week, d)) FROM dbo.days ORDER BY d",
        dialect="tsql")["rows"]
    assert len(rows) == len(_DAYS)
    for d, weekday, weeks, week, days, years, day in rows:
        d = d if isinstance(d, dt.date) else dt.date.fromisoformat(str(d)[:10])
        start = _sunday(d)
        assert (weekday, weeks, week, days, years, day) == (
            1, 0, _week_of_year(start), (d - start).days, d.year - start.year, start.day), d


@pytest.mark.parametrize("sql, want", [
    ("SELECT DATEPART(weekday, DATETRUNC(week, CAST('2024-01-28' AS date)))", 1),
    ("SELECT DATEPART(weekday, DATETRUNC(week, CAST('2024-01-31' AS date)))", 1),
    ("SELECT DATEDIFF(week, DATETRUNC(week, CAST('2024-01-28' AS date)), CAST('2024-01-28' AS date))", 0),
    ("SELECT DATEPART(week, DATETRUNC(week, CAST('2024-01-28' AS date)))", 5),
    ("SELECT DATEPART(weekday, DATETRUNC(week, CAST('2024-01-31 10:00' AS datetime2)))", 1),
    ("SELECT DATEDIFF(day, DATETRUNC(week, DATETRUNC(week, CAST('2024-02-03' AS date))), CAST('2024-02-03' AS date))", 6),
])
def test_literals(engine, sql, want):
    assert engine.execute(sql, dialect="tsql")["rows"][0][0] == want


def test_datetrunc_week_alone_is_unchanged(engine):
    got = engine.execute("SELECT DATETRUNC(week, CAST('2024-01-28' AS date)), "
                         "DATETRUNC(week, CAST('2024-02-03' AS date))", dialect="tsql")["rows"][0]
    assert [str(v)[:10] for v in got] == ["2024-01-28", "2024-01-28"]


@pytest.mark.parametrize("shape", [
    "DATEADD(day, DATEPART(week, DATETRUNC(week, {x})), d)",
    "DATEADD(day, DATEDIFF(week, DATETRUNC(week, {x}), d), d)",
    "DATEADD(day, DATEDIFF(day, DATETRUNC(week, {x}), d), d)",
    "DATEADD(day, DATEPART(weekday, DATETRUNC(week, {x})), d)",
])
def test_nesting_grows_the_sql_linearly(shape):
    def size(depth):
        x = "d"
        for _ in range(depth):
            x = shape.format(x=x)
        return len(tsql.translate(f"SELECT DATEDIFF(week, DATETRUNC(week, {x}), d) FROM t",
                                  {"dbo": {"t": {"d": "DATE"}}})[0][0])

    two, four, eight = size(2), size(4), size(8)
    assert eight / four < 2.2 and four / two < 2.2, (two, four, eight)
