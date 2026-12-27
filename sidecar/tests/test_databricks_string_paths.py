"""WR-339: a : path on a STRING column is a STRING in Databricks ("Query JSON strings": the result of a path on a
STRING is a STRING). DuckDB's -> gave JSON, so s:a of {"a":"p"} was "p" in quotes and s:a = 'p' found nothing."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import databricks_builtins_sql, databricks_coverage, sql
from fabric_desktop.engines.local_sql import _databricks

TABLE = ("CREATE TABLE t AS SELECT '{\"a\":\"p\",\"n\":1,\"f\":1.5,\"b\":true,\"o\":{\"x\":1},\"r\":[1,2],\"z\":null}' AS s, "
         "parse_json('{\"a\":\"p\",\"n\":1}') AS v;\n")


def rows(code: str) -> list:
    return databricks_coverage.run(TABLE + code, databricks_coverage.connect())


@pytest.mark.parametrize("code, want", [
    ("SELECT s:a, s:n, s:f, s:b FROM t", [["p", "1", "1.5", "true"]]),
    ("SELECT s:o, s:r, s:o.x, s:r[0] FROM t", [['{"x":1}', "[1,2]", "1", "1"]]),
    ("SELECT s:z IS NULL, s:missing IS NULL FROM t", [[True, True]]),
    ("SELECT count(*) FROM t WHERE s:a = 'p'", [[1]]),
    ("SELECT s:n::int + 1 FROM t", [[2]]),
    ("SELECT x:a FROM (SELECT s AS x FROM t)", [["p"]]),
    ("SELECT DISTINCT s:a FROM t", [["p"]]),
    ("SELECT s:a FROM (SELECT '{\"a\":\"q\"}' AS s)", [["q"]]),
])
def test_a_path_on_a_string_is_a_string(code, want):
    assert rows(code) == want


def test_a_path_on_a_variant_stays_json():
    assert rows("SELECT v:a, v:n FROM t") == [['"p"', "1"]]


def test_an_unnamed_path_keeps_its_name():
    con = databricks_coverage.connect()
    con.execute(sql.duckdb_sql(_databricks(TABLE)[0]))
    statement = _databricks("SELECT s:a, v:a FROM t")[-1]
    before = con.sql(sql.duckdb_sql(statement.copy())).columns
    after = con.sql(sql.duckdb_sql(databricks_builtins_sql.string_paths(statement, con))).columns
    assert after == before


def test_a_path_whose_root_cant_be_typed_is_left_as_it_was():
    con = duckdb.connect()
    statement = _databricks("SELECT s:a FROM no_such_table")[-1]
    assert databricks_builtins_sql.string_paths(statement.copy(), con).sql() == statement.sql()


def test_a_databricks_cell_reads_a_path_on_a_string_table_column_as_a_string(tmp_path, monkeypatch):
    from fabric_desktop.engines.contract import CellRequest, SessionConfig
    from fabric_desktop.engines.local_sql import DuckDBSession
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    session = DuckDBSession(SessionConfig("nb"))
    try:
        def run(code):
            return session.execute(CellRequest(code, language="sql", dialect="databricks", result_rows=10))
        assert run("CREATE TABLE raw AS SELECT '{\"owner\":\"amy\",\"n\":2}' AS j").status == "ok"
        result = run("SELECT j:owner AS owner, j:n::int AS n FROM raw WHERE j:owner = 'amy'")
        assert result.status == "ok", result.outputs
        assert result.table.to_pylist() == [{"owner": "amy", "n": 2}]
    finally:
        session.close()
