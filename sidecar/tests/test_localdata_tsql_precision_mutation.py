"""Mutation tests for localdata/tsql_precision.py (WR-800: datetime2(n) and time(n) columns keep n digits of a
second). Each test kills a mutant that survived the existing tests; see docs/quality/mutation/batch-880.md."""

from __future__ import annotations

import pytest
import sqlglot
from sqlglot import exp

from fabric_desktop.localdata import LocalData, tsql_precision

_CHECK = r"The column ''?a''? is datetime2\(4\), which keeps 4 digits of a second"


@pytest.fixture()
def engine(tmp_path):
    local = LocalData(tmp_path / "app" / "local-data")
    e = local.engine(local.create("datetime2(n) mutation")["id"])
    e.execute("CREATE TABLE dbo.m (id INT, a DATETIME2(4))", dialect="tsql")
    e.execute("CREATE TABLE dbo.o (id INT, a DATETIME2(6))", dialect="tsql")
    e.execute("INSERT INTO dbo.o VALUES (1, '2024-01-01 00:00:00.123456')", dialect="tsql")
    yield e
    local.close_all()


def run(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"]


def m_rows(engine):
    return [list(r) for r in run(engine, "SELECT id, a FROM dbo.m ORDER BY id")]


def test_insert_select_of_plain_columns_is_rounded(engine):
    # a column reference isn't a star: the SELECT's values are rounded, not left to the check
    run(engine, "INSERT INTO dbo.m (id, a) SELECT id, a FROM dbo.o")
    assert m_rows(engine) == [[1, "2024-01-01 00:00:00.123500"]]


def test_a_rounded_projection_keeps_its_alias_for_order_by(engine):
    run(engine, "INSERT INTO dbo.m (id, a) SELECT id, a AS [Sort Key] FROM dbo.o ORDER BY [Sort Key]")
    run(engine, "INSERT INTO dbo.m (id, a) SELECT id + 1, a AS w FROM dbo.o ORDER BY w")
    assert m_rows(engine) == [[1, "2024-01-01 00:00:00.123500"], [2, "2024-01-01 00:00:00.123500"]]


@pytest.mark.parametrize("select", ["SELECT * FROM dbo.o", "SELECT 2, * FROM (SELECT a FROM dbo.o) AS s"])
def test_a_select_with_a_star_meets_the_check(engine, select):
    with pytest.raises(Exception, match=_CHECK):
        run(engine, f"INSERT INTO dbo.m (id, a) {select}")
    assert m_rows(engine) == []


def test_a_source_column_quoted_as_default_is_rounded(engine):
    # only a bare DEFAULT is the keyword; "DEFAULT" is a column name
    run(engine, "INSERT INTO dbo.m (id, a) SELECT 1, \"DEFAULT\" FROM (SELECT a AS \"DEFAULT\" FROM dbo.o) AS s")
    assert m_rows(engine) == [[1, "2024-01-01 00:00:00.123500"]]


def test_a_table_named_without_its_schema_is_dbo(engine):
    run(engine, "INSERT INTO m (id, a) VALUES (1, '2024-01-01 00:00:00.12345')")
    assert m_rows(engine) == [[1, "2024-01-01 00:00:00.123500"]]


def test_a_table_of_another_schema_is_not_dbo(engine):
    run(engine, "CREATE SCHEMA s")
    run(engine, "CREATE TABLE s.m (id INT, a DATETIME2(6))")
    run(engine, "INSERT INTO s.m (id, a) VALUES (1, '2024-01-01 00:00:00.123456')")
    assert [list(r) for r in run(engine, "SELECT id, a FROM s.m")] == [[1, "2024-01-01 00:00:00.123456"]]


def test_update_from_another_table_rounds_the_target(engine):
    run(engine, "INSERT INTO dbo.m (id) VALUES (1)")
    run(engine, "UPDATE m SET a = '2024-01-01 00:00:00.44444' FROM dbo.o AS o WHERE o.id = m.id")
    assert m_rows(engine) == [[1, "2024-01-01 00:00:00.444400"]]


def test_update_whose_joined_table_is_aliased_as_the_target_name(engine):
    # the target is dbo.m, aliased x; the joined dbo.o's alias m is not the table changed
    run(engine, "INSERT INTO dbo.m (id) VALUES (1)")
    run(engine, "UPDATE x SET a = '2024-01-01 00:00:00.66666' FROM dbo.m AS x JOIN dbo.o AS m ON m.id = x.id")
    assert m_rows(engine) == [[1, "2024-01-01 00:00:00.666700"]]


def test_merge_into_a_missing_table_says_it_is_missing(engine):
    with pytest.raises(Exception, match=r"Invalid object name 'dbo\.nope'"):
        run(engine, "MERGE dbo.nope AS d USING (SELECT 1 AS id) AS s ON d.id = s.id "
                    "WHEN NOT MATCHED THEN INSERT (id) VALUES (s.id);")


def test_round_writes_finds_the_table_behind_an_update_alias():
    # the engine folds this form before round_writes; called on its own, the alias still leads to dbo.m
    columns = {"dbo": {"m": {"id": "INTEGER", "a": "DATETIME2(4)"}, "o": {"id": "INTEGER", "a": "TIMESTAMP"}}}
    tree = sqlglot.parse_one("UPDATE d SET a = '2024-01-01 00:00:00.55555' FROM dbo.m AS d", read="tsql")
    tsql_precision.round_writes(tree, columns)
    value = tree.expressions[0].expression
    assert isinstance(value, exp.Cast) and value.to.sql(dialect="tsql") == "DATETIME2(4)"


def test_digits_reads_only_a_whole_number():
    assert tsql_precision.digits(exp.DataType.build("DATETIME2(4)", dialect="tsql")) == 4
    assert tsql_precision.digits(exp.DataType.build("DATETIME2('4')", dialect="tsql")) is None
