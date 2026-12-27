"""WR-800: a datetime2(n) or time(n) column keeps n digits of a second, rounded as T-SQL rounds a value converted
to datetime2(n) (data-types/datetime2-transact-sql, data-types/time-transact-sql). DuckDB holds 0, 3 and 6 digits
itself; a datetime2(1), (2), (4) or (5) column kept the digits it was given ('.123456' stayed .123456 in a
datetime2(4) column, where a Fabric Warehouse keeps .1235)."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData, tsql_precision


@pytest.fixture()
def engine(tmp_path):
    local = LocalData(tmp_path / "app" / "local-data")
    e = local.engine(local.create("datetime2(n) columns")["id"])
    e.execute("CREATE TABLE dbo.m (id INT, a DATETIME2(4), b DATETIME2(1), t TIME(2), c DATETIME2(6))", dialect="tsql")
    yield e
    local.close_all()


def run(engine, sql):
    return engine.execute(sql, dialect="tsql")


def rows(engine):
    return [list(r) for r in run(engine, "SELECT id, a, b, t, c FROM dbo.m ORDER BY id")["rows"]]


def test_insert_values_rounds_each_column_to_its_digits(engine):
    run(engine, "INSERT INTO dbo.m VALUES (1, '2024-01-01 00:00:00.123456', '2024-01-01 00:00:00.16', "
                "'12:00:00.126', '2024-01-01 00:00:00.123456')")
    assert rows(engine) == [[1, "2024-01-01 00:00:00.123500", "2024-01-01 00:00:00.200000", "12:00:00.130000",
                             "2024-01-01 00:00:00.123456"]]


def test_insert_select_with_a_column_list_rounds_and_carries_into_the_next_second(engine):
    run(engine, "INSERT INTO dbo.m (id, a) SELECT 2, CAST('2024-01-01 00:00:00.99996' AS DATETIME2(6))")
    assert rows(engine)[0][:2] == [2, "2024-01-01 00:00:01"]


def test_update_and_merge_round(engine):
    run(engine, "INSERT INTO dbo.m (id) VALUES (3)")
    run(engine, "UPDATE d SET b = CAST('2024-01-01 00:00:00.05' AS DATETIME2(6)) FROM dbo.m AS d WHERE id = 3")
    run(engine, "MERGE dbo.m AS d USING (SELECT 3 AS id, CAST('2024-01-01 00:00:00.777777' AS DATETIME2(6)) AS a) "
                "AS s ON d.id = s.id WHEN MATCHED THEN UPDATE SET a = s.a;")
    run(engine, "MERGE dbo.m AS d USING (SELECT 4 AS id) AS s ON d.id = s.id WHEN NOT MATCHED THEN "
                "INSERT (id, t) VALUES (s.id, CAST('01:02:03.555' AS TIME(6)));")
    assert rows(engine) == [[3, "2024-01-01 00:00:00.777800", "2024-01-01 00:00:00.100000", None, None],
                            [4, None, None, "01:02:03.560000", None]]


def test_a_write_that_isnt_rounded_here_stops_by_name(engine):
    with pytest.raises(Exception, match=r"The column ''?a''? is datetime2\(4\), which keeps 4 digits of a second"):
        run(engine, "INSERT INTO dbo.m (id, a) SELECT 5, CAST('2024-01-01 00:00:00.123456' AS DATETIME2(6)) "
                    "UNION ALL SELECT 6, NULL")
    assert rows(engine) == []


def test_alter_table_add_is_refused_and_a_column_rename_too(engine):
    with pytest.raises(ValueError, match=r"ALTER TABLE \.\.\. ADD of a datetime2\(4\) column \(z\) isn't mapped yet"):
        run(engine, "ALTER TABLE dbo.m ADD z DATETIME2(4)")
    with pytest.raises(ValueError, match=r"or use datetime2\(6\), datetime2\(3\) or datetime2\(0\)\."):
        run(engine, "ALTER TABLE dbo.m ADD z DATETIME2(4)")
    with pytest.raises(ValueError, match=r"time\(2\) column \(y\).*or use time\(6\), time\(3\) or time\(0\)\."):
        run(engine, "ALTER TABLE dbo.m ADD y TIME(2)")
    with pytest.raises(ValueError, match="its digits of a second names the column"):
        run(engine, "EXEC sp_rename 'dbo.m.a', 'a2', 'COLUMN'")


def test_a_renamed_table_keeps_rounding(engine):
    run(engine, "EXEC sp_rename 'dbo.m', 'm2'")
    run(engine, "INSERT INTO dbo.m2 (id, a) VALUES (7, '2024-01-01 00:00:00.123449')")
    assert run(engine, "SELECT a FROM dbo.m2")["rows"] == [["2024-01-01 00:00:00.123400"]]


@pytest.mark.parametrize("kind, n", [("DATETIME2(4)", 4), ("TIME(1)", 1), ("DATETIME2(3)", None), ("DATETIME2(6)", None),
                                     ("DATETIME2(0)", None), ("TIME(6)", None), ("DATETIME2", None)])
def test_only_digits_duckdb_has_no_type_for_are_held_here(kind, n):
    from sqlglot import exp
    assert tsql_precision.digits(exp.DataType.build(kind, dialect="tsql")) == n


def test_the_recorded_digits_are_read_back():
    text = ("CASE WHEN ((\"microsecond\"(a) % 100) != 0) THEN (\"error\"('"
            + tsql_precision.message("it's", "datetime2", 4).replace("'", "''") + "')) ELSE true END")
    assert tsql_precision.recorded(text) == ("it's", "DATETIME2(4)")


def test_a_table_of_only_such_columns_leaves_the_project_usable(engine):
    run(engine, "CREATE TABLE dbo.only (d DATETIME2(4))")
    run(engine, "CREATE TABLE dbo.both (d DATETIME2(2), t TIME(5))")
    assert run(engine, "SELECT 1")["rows"][0][0] == 1
    run(engine, "CREATE TABLE dbo.other (id INT)")
    run(engine, "DROP TABLE dbo.only")
    run(engine, "DROP TABLE dbo.both")


def test_the_column_is_typed_as_a_datetime2(engine):
    run(engine, "INSERT INTO dbo.m (id, a) VALUES (1, '2024-01-01 00:00:00.123456')")
    # typed: DATEADD on an untyped column has no 517 check
    with pytest.raises(Exception, match=r"Msg 517, Level 16: Adding a value to a 'datetime2' column"):
        run(engine, "SELECT DATEADD(year, 8000, a) FROM dbo.m")


def test_a_column_named_like_the_message_is_read_back_whole(tmp_path):
    local = LocalData(tmp_path / "app2" / "local-data")
    e = local.engine(local.create("odd names")["id"])
    try:
        e.execute("CREATE TABLE dbo.n (id INT, [x' is time(1), which keeps] TIME(2))", dialect="tsql")
        e.execute("INSERT INTO dbo.n VALUES (1, '01:02:03.456789')", dialect="tsql")
        assert str(e.execute("SELECT * FROM dbo.n", dialect="tsql")["rows"][0][1]).startswith("01:02:03.46")
    finally:
        local.close_all()


def test_seven_digit_text_rounds_on_insert_and_update(tmp_path):
    """Text with 7 digits of a second, written to a datetime2(n) or time(n) column, rounds to n as T-SQL rounds the
    text; DuckDB read only 6 digits and cut the rest (fuzz round 6)."""
    local = LocalData(tmp_path / "app3" / "local-data")
    e = local.engine(local.create("seven digits")["id"])
    try:
        e.execute("CREATE TABLE dbo.s (id INT, c DATETIME2(6), b DATETIME2(3), z DATETIME2(0), f DATETIME2(4), "
                  "tm TIME(6))", dialect="tsql")
        long = "'2024-03-10 12:30:05.1234567'"
        e.execute(f"INSERT INTO dbo.s VALUES (1, {long}, {long}, {long}, {long}, '12:30:05.1234567')", dialect="tsql")
        late = "'2024-12-31 23:59:59.9999996'"
        e.execute(f"INSERT INTO dbo.s VALUES (2, {late}, {late}, {late}, {late}, '23:59:59.9999996')", dialect="tsql")
        e.execute("INSERT INTO dbo.s (id, c) SELECT 3, '2024-03-10 12:30:05.1234565'", dialect="tsql")
        e.execute("UPDATE dbo.s SET b = '2024-03-10 12:30:05.9995001' WHERE id = 3", dialect="tsql")
        got = [[str(v) if v is not None else None for v in r]
               for r in e.execute("SELECT * FROM dbo.s ORDER BY id", dialect="tsql")["rows"]]
        assert [g[1:] for g in got] == [
            ["2024-03-10 12:30:05.123457", "2024-03-10 12:30:05.123000", "2024-03-10 12:30:05",
             "2024-03-10 12:30:05.123500", "12:30:05.123457"],
            ["2025-01-01 00:00:00", "2025-01-01 00:00:00", "2025-01-01 00:00:00", "2025-01-01 00:00:00", "00:00:00"],
            ["2024-03-10 12:30:05.123457", "2024-03-10 12:30:06", None, None, None],
        ]
    finally:
        local.close_all()


def test_default_eight_digits_five_digits_and_an_aliased_update(tmp_path):
    """Quality review: VALUES (DEFAULT) is left as it is (sqlglot reads it as a Var); text with 8 digits of a second
    is T-SQL's Msg 241, as CAST gives, not rounded; datetime2(5) rounds; an UPDATE through a FROM alias rounds."""
    local = LocalData(tmp_path / "app4" / "local-data")
    e = local.engine(local.create("review cases")["id"])
    try:
        e.execute("CREATE TABLE dbo.r (id INT, c DATETIME2(6), f DATETIME2(4), g DATETIME2(5), tm TIME(2))",
                  dialect="tsql")
        e.execute("INSERT INTO dbo.r VALUES (1, DEFAULT, DEFAULT, '2024-01-01 00:00:00.1234567', DEFAULT)",
                  dialect="tsql")
        assert [list(r) for r in e.execute("SELECT * FROM dbo.r", dialect="tsql")["rows"]] == [
            [1, None, None, "2024-01-01 00:00:00.123460", None]]
        e.execute("UPDATE x SET g = '2024-01-01 00:00:00.987654', f = '2024-01-01 00:00:00.98765' "
                  "FROM dbo.r AS x WHERE x.id = 1", dialect="tsql")
        assert list(e.execute("SELECT f, g FROM dbo.r", dialect="tsql")["rows"][0]) == [
            "2024-01-01 00:00:00.987700", "2024-01-01 00:00:00.987650"]
        for sql in ("INSERT INTO dbo.r (id, c) VALUES (2, '2024-03-10 12:30:05.12345678')",
                    "INSERT INTO dbo.r (id, c) SELECT 3, '2024-03-10 12:30:05.12345678'",
                    "UPDATE dbo.r SET tm = '12:00:00.123456789'"):
            with pytest.raises(Exception, match=r"Msg 241, Level 16: Conversion failed when converting date and/or "
                                                r"time from character string\."):
                e.execute(sql, dialect="tsql")
    finally:
        local.close_all()
