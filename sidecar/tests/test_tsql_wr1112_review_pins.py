"""WR-1111 and WR-1112: pins from Second's mutant pass on #4120. Each one kills a mutant that survived: the NULL
guard of binary-to-text decoding, the left cut of a too-short VARBINARY, style 2's whole bytes, the ROLLUP / CUBE /
GROUPING SETS guard (sqlglot 30 keeps those in GROUP BY's expressions), the GROUPING guard, and a subquery that names
a grouped column."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData, tsql

SCHEMA = {"dbo": {"g": {"v": "VARCHAR(10)", "n": "INT"}}}


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = local.engine(local.create("Review pins")["id"])
    e.execute("CREATE TABLE dbo.b (id INT, b VARBINARY(4))", dialect="tsql")
    e.execute("INSERT INTO dbo.b VALUES (1, NULL), (2, 0x41)", dialect="tsql")
    e.execute("CREATE TABLE dbo.g (v VARCHAR(10), n INT)", dialect="tsql")
    e.execute("INSERT INTO dbo.g VALUES ('a', 1), ('a ', 2), ('b', 3)", dialect="tsql")
    yield e
    local.close_all()


def rows(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"]


def notes(sql):
    return [n for n in tsql.translate(sql, SCHEMA)[1] if "trailing spaces" in n]


def test_a_null_binary_reads_as_null_text(engine):
    assert rows(engine, "SELECT CASE WHEN CAST(CAST(NULL AS VARBINARY(4)) AS VARCHAR(4)) IS NULL THEN 1 ELSE 0 END") == [[1]]
    assert rows(engine, "SELECT id, CAST(b AS VARCHAR(4)) FROM dbo.b ORDER BY id") == [[1, None], [2, "A"]]


def test_an_int_too_wide_for_varbinary_keeps_its_last_bytes(engine):
    # 123456 is 0x0001E240; VARBINARY(2) keeps the last two bytes, as T-SQL cuts a number on the left
    assert rows(engine, "SELECT CASE WHEN CAST(123456 AS VARBINARY(2)) = 0xE240 THEN 1 ELSE 0 END") == [[1]]


def test_style_2_takes_whole_bytes_only(engine):
    with pytest.raises(Exception, match="Msg 8114"):  # raised by DuckDB as the query runs
        rows(engine, "SELECT CONVERT(VARBINARY(4), '4E6', 2)")


@pytest.mark.parametrize("group", ["ROLLUP(v)", "CUBE(v)", "GROUPING SETS ((v), ())", "v, ROLLUP(n)"])
def test_rollup_cube_and_grouping_sets_are_left_as_written_with_the_note(engine, group):
    sql = f"SELECT v, SUM(n) FROM dbo.g GROUP BY {group}" if "n)" not in group else \
        f"SELECT v, n, SUM(n) FROM dbo.g GROUP BY {group}"
    assert "RTRIM" not in tsql.translate(sql, SCHEMA)[0][-1] and notes(sql)
    shown = [r[0] for r in rows(engine, sql)]
    assert "a" in shown and "a " in shown  # two groups, as the note says


def test_a_rollup_of_numbers_has_no_note():
    assert not notes("SELECT n, SUM(n) FROM dbo.g GROUP BY ROLLUP(n)")


def test_grouping_names_the_group_as_written(engine):
    sql = "SELECT v, GROUPING(v), SUM(n) FROM dbo.g GROUP BY v ORDER BY v"
    assert rows(engine, sql) == [["a", 0, 1], ["a ", 0, 2], ["b", 0, 3]] and notes(sql)


def test_a_subquery_naming_the_grouped_column_is_left_as_written(engine):
    sql = "SELECT v, (SELECT COUNT(*) FROM dbo.g AS x WHERE x.v = g.v) FROM dbo.g AS g GROUP BY v ORDER BY v"
    assert [r[0] for r in rows(engine, sql)] == ["a", "a ", "b"] and notes(sql)


def test_a_subquery_naming_other_columns_still_groups(engine):
    sql = "SELECT v, (SELECT MAX(x.n) FROM dbo.g AS x) FROM dbo.g GROUP BY v ORDER BY v"
    assert [[r[0].rstrip(), r[1]] for r in rows(engine, sql)] == [["a", 3], ["b", 3]] and not notes(sql)
