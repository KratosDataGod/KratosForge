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
