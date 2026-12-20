"""WR-1110: a column DEFAULT is refused by name. "SQL analytics endpoint and Warehouse don't support default
constraints at this time" (fabric/data-warehouse/table-constraints); DuckDB took a DEFAULT, so a CREATE TABLE a
warehouse refuses ran here (and a time(n) DEFAULT with more digits than n then stopped in DuckDB's words)."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture()
def engine(tmp_path):
    local = LocalData(tmp_path / "app" / "local-data")
    yield local.engine(local.create("column defaults")["id"])
    local.close_all()


@pytest.mark.parametrize("sql, column", [
    ("CREATE TABLE dbo.a (b INT DEFAULT 1)", "b"),
    ("CREATE TABLE dbo.a (id INT, b TIME(2) CONSTRAINT df_b DEFAULT '01:02:03.456')", "b"),
    ("CREATE TABLE dbo.a (id INT NOT NULL, s VARCHAR(10) DEFAULT 'x' NOT NULL)", "s"),
    ("CREATE TABLE #a (b INT DEFAULT 1)", "b"),
])
def test_create_table_with_a_default_is_refused(engine, sql, column):
    with pytest.raises(ValueError, match=rf"A DEFAULT on a column \(column {column}\) isn't supported in a Fabric "
                                         r"Warehouse table, so it's refused here as the warehouse refuses it\."):
        engine.execute(sql, dialect="tsql")


def test_alter_table_add_with_a_default_is_refused_and_nothing_changes(engine):
    engine.execute("CREATE TABLE dbo.t (id INT)", dialect="tsql")
    with pytest.raises(ValueError, match=r"A DEFAULT on a column \(column d\)"):
        engine.execute("ALTER TABLE dbo.t ADD d INT DEFAULT 3", dialect="tsql")
    with pytest.raises(ValueError, match=r"A DEFAULT on a column \(column id\)"):
        engine.execute("ALTER TABLE dbo.t ALTER COLUMN id SET DEFAULT 2", dialect="tsql")
    engine.execute("ALTER TABLE dbo.t ADD d INT", dialect="tsql")  # the column wasn't added by the refused statement
    engine.execute("INSERT INTO dbo.t VALUES (1, NULL)", dialect="tsql")
    assert engine.execute("SELECT id, d FROM dbo.t", dialect="tsql")["rows"] == [[1, None]]


def test_a_table_without_defaults_still_runs(engine):
    engine.execute("CREATE TABLE dbo.ok (id INT NOT NULL, note VARCHAR(20))", dialect="tsql")
    engine.execute("INSERT INTO dbo.ok (id) VALUES (1)", dialect="tsql")
    assert engine.execute("SELECT id, note FROM dbo.ok", dialect="tsql")["rows"] == [[1, None]]
