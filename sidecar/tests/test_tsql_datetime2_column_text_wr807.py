"""WR-807: a datetime2(n) table column written as text kept DuckDB's digits, not its own n. DuckDB holds a
datetime2(3) column as TIMESTAMP_MS, so CAST(dt2 AS VARCHAR(30)) gave '2024-03-10 12:30:00' and CONVERT(VARCHAR(30),
dt2, 121) gave '...12:30:00.000000', where T-SQL writes '2024-03-10 12:30:00.000' for both (a literal
CAST(... AS DATETIME2(3)) was already right). CONCAT and CONCAT_WS write a datetime2(n) or time(n) with its n digits,
and a datetime in style 0, as a CAST to text does. Found by fuzz round 6."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    eng = local.engine(local.create("datetime2 column text")["id"])
    eng.execute("CREATE TABLE dbo.t (dt2 DATETIME2(3), d0 DATETIME2(0), d6 DATETIME2(6))", dialect="tsql")
    eng.execute("INSERT INTO dbo.t VALUES ('2024-03-10 12:30:00', '2024-03-10 12:30:00', '2024-03-10 12:30:00.5')",
                dialect="tsql")
    eng.execute("CREATE TABLE dbo.mix (id INT, b DATETIME2(3), c DATETIME2(6), z DATETIME2(0))", dialect="tsql")
    eng.execute("INSERT INTO dbo.mix VALUES (1, '2024-03-10 12:30:05.123456', '2024-03-10 12:30:05.123456', "
                "'2024-03-10 12:30:05')", dialect="tsql")
    yield eng
    local.close_all()


def one(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql, shown", [
    ("SELECT CAST(dt2 AS VARCHAR(30)) FROM dbo.t", "2024-03-10 12:30:00.000"),
    ("SELECT CONVERT(VARCHAR(30), dt2, 121) FROM dbo.t", "2024-03-10 12:30:00.000"),
    ("SELECT CONVERT(VARCHAR(30), dt2, 126) FROM dbo.t", "2024-03-10T12:30:00"),
    ("SELECT CAST(d0 AS VARCHAR(30)) FROM dbo.t", "2024-03-10 12:30:00"),
    ("SELECT CONVERT(VARCHAR(30), d0, 121) FROM dbo.t", "2024-03-10 12:30:00"),
    ("SELECT CAST(d6 AS VARCHAR(30)) FROM dbo.t", "2024-03-10 12:30:00.500000"),
    ("SELECT CONVERT(VARCHAR(30), d6, 126) FROM dbo.t", "2024-03-10T12:30:00.500000"),
    ("SELECT CAST(DATEADD(day, 1, dt2) AS VARCHAR(30)) FROM dbo.t", "2024-03-11 12:30:00.000"),
    ("SELECT CAST(x AS VARCHAR(30)) FROM (SELECT dt2 AS x FROM dbo.t) s", "2024-03-10 12:30:00.000"),
    ("SELECT CAST(dt2 AS VARCHAR(19)) FROM dbo.t", "2024-03-10 12:30:00"),
])
def test_a_column_is_written_with_its_own_digits(engine, sql, shown):
    assert one(engine, sql) == shown


@pytest.mark.parametrize("sql, shown", [
    ("SELECT CONCAT(dt2, '|') FROM dbo.t", "2024-03-10 12:30:00.000|"),
    ("SELECT CONCAT_WS(',', d0, d6) FROM dbo.t", "2024-03-10 12:30:00,2024-03-10 12:30:00.500000"),
    ("SELECT CONCAT(NULL, dt2) FROM dbo.t", "2024-03-10 12:30:00.000"),
    ("SELECT CONCAT(CAST('2024-03-10 12:30:00' AS DATETIME2(3)), '')", "2024-03-10 12:30:00.000"),
    ("SELECT CONCAT(CAST('12:30' AS TIME(2)), '')", "12:30:00.00"),
    ("SELECT CONCAT(CAST('2024-03-10 14:05:09.123' AS DATETIME), '|')", "Mar 10 2024  2:05PM|"),
    ("SELECT CONCAT(CAST('2024-03-10 14:05' AS SMALLDATETIME), '')", "Mar 10 2024  2:05PM"),
])
def test_concat_writes_dates_as_a_cast_to_text_does(engine, sql, shown):
    assert one(engine, sql) == shown


def test_a_null_column_stays_null(engine):
    engine.execute("INSERT INTO dbo.t (dt2) VALUES (NULL)", dialect="tsql")
    try:
        got = engine.execute("SELECT CAST(dt2 AS VARCHAR(30)), CONCAT(dt2, 'x') FROM dbo.t WHERE dt2 IS NULL",
                             dialect="tsql")["rows"]
        assert [list(r) for r in got] == [[None, "x"]]
    finally:
        engine.execute("DELETE FROM dbo.t WHERE dt2 IS NULL", dialect="tsql")


@pytest.mark.parametrize("sql, shown", [
    ("SELECT CAST(IIF(id = 2, b, c) AS VARCHAR(30)) FROM dbo.mix", ["2024-03-10 12:30:05.123456"]),
    ("SELECT CAST(CASE WHEN id = 2 THEN b ELSE c END AS VARCHAR(30)) FROM dbo.mix", ["2024-03-10 12:30:05.123456"]),
    ("SELECT CAST(CASE WHEN id = 1 THEN b ELSE c END AS VARCHAR(30)) FROM dbo.mix", ["2024-03-10 12:30:05.123000"]),
    ("SELECT CAST(x AS VARCHAR(30)) FROM (SELECT b AS x FROM dbo.mix UNION ALL SELECT c FROM dbo.mix) u ORDER BY 1",
     ["2024-03-10 12:30:05.123000", "2024-03-10 12:30:05.123456"]),
    ("SELECT CAST(COALESCE(b, z) AS VARCHAR(30)) FROM dbo.mix", ["2024-03-10 12:30:05.123"]),
    ("SELECT CAST(IIF(id = 1, z, b) AS VARCHAR(30)) FROM dbo.mix", ["2024-03-10 12:30:05.000"]),
    ("SELECT CONCAT(IIF(id = 2, b, c), '') FROM dbo.mix", ["2024-03-10 12:30:05.123456"]),
])
def test_mixed_digits_take_the_wider_type(engine, sql, shown):
    """A datetime2(3) with a datetime2(6) is a datetime2(6) in T-SQL (data type precedence keeps the larger scale)."""
    assert [r[0] for r in engine.execute(sql, dialect="tsql")["rows"]] == shown
