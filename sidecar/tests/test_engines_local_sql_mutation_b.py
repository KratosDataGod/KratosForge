"""Kill tests for engines/local_sql.py (docs/quality/mutation/batch-652.md).

A cell's time, a DuckDB syntax error, Snowflake's missing-column wording, Unity Catalog volume
statements among other statements, and the rewrite of long chains of Databricks JSON paths.
"""

from __future__ import annotations

import threading
import time

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture
def duck():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def test_a_cell_that_runs_takes_no_longer_than_the_call_did(duck):
    start = time.perf_counter()
    result = duck.execute(CellRequest("SELECT 1 AS a", language="sql"))
    took = time.perf_counter() - start
    assert result.status == "ok"
    assert 0 <= result.seconds <= took


def test_a_duckdb_syntax_error_is_duckdbs_own(duck):
    result = duck.execute(CellRequest("SELEC 1", language="sql"))
    assert result.status == "error"
    assert result.outputs[-1]["ename"] == "ParserException"
    assert 'syntax error at or near "SELEC"' in result.outputs[-1]["evalue"]


def test_a_snowflake_column_that_isnt_there_is_named_as_missing(duck):
    result = duck.execute(CellRequest("SELECT nosuch FROM (SELECT 1 AS a)", language="sql", dialect="snowflake"))
    assert result.status == "error"
    evalue = result.outputs[-1]["evalue"]
    assert 'Referenced column "nosuch" not found in FROM clause!' in evalue
    assert "before it" not in evalue


@pytest.fixture
def volumes(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("USERNAME", "ana")
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, language="sql", dialect="databricks"))
        return result.status, result.outputs[-1]
    yield run
    session.close()


def test_a_volume_statement_runs_in_its_place_among_other_statements(volumes):
    status, out = volumes("SELECT 1 AS a; CREATE VOLUME v; SELECT 2 AS b")
    assert status == "ok", out
    assert out["rows"] == [[2]]
    status, out = volumes("SHOW VOLUMES")
    assert status == "ok", out
    assert out["rows"] == [["default", "v"]]


def test_a_cell_of_volume_statements_alone_runs_them(volumes):
    status, out = volumes("CREATE VOLUME v")
    assert status == "ok", out
    status, out = volumes("SHOW VOLUMES")
    assert out["rows"] == [["default", "v"]]


def _json_extracts(links: int) -> int:
    [statement] = local_sql._databricks_statements("SELECT x" + ":a" * links + " AS v FROM t")
    return statement.sql("duckdb").lower().count("json_extract(")


def _walk_ends(links: int) -> int:
    """_json_extracts, failing (not hanging) if the chain's walk never ends."""
    out: list[int] = []
    worker = threading.Thread(target=lambda: out.append(_json_extracts(links)), daemon=True)
    worker.start()
    worker.join(20)
    assert out, "the walk down a chain of JSON paths didn't end"
    return out[0]


@pytest.mark.parametrize(("links", "rewritten"), [(2, 0), (8, 0), (9, 1), (10, 2), (12, 4)])
def test_only_the_links_past_eight_of_a_json_path_chain_are_written_as_json_extract(links, rewritten):
    assert local_sql._PATH_CHAIN == 8
    assert _walk_ends(links) == rewritten
