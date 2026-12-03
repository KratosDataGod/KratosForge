"""WR-344: the stop by name on a Databricks VARIANT compare (WR-335, WR-338) is taken out where the session's tables
give the column a type, as it can never stop there. error() is volatile, so with it in place DuckDB 2.0 couldn't
decorrelate NOT EXISTS (SELECT 1 FROM b WHERE b.id = a.id) and ran it row by row. A VARIANT, or a column whose type
isn't known from a table, keeps its stop."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

STOP = "can't compare a VARIANT value on this PC"


@pytest.fixture()
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    # j is a VARIANT as parse_json gives one here (DuckDB JSON)
    session.execute(CellRequest("CREATE TABLE a AS SELECT * FROM VALUES (1, 'x', parse_json('10')), "
                                "(2, 'y', parse_json('9')) AS t(id, s, j); "
                                "CREATE TABLE b AS SELECT * FROM VALUES (2, parse_json('10.0')) AS t(id, j)",
                                "sql", "databricks"))
    yield session
    session.close()


def _run(session, code):
    result = session.execute(CellRequest(code, "sql", "databricks"))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output.get("rows")


@pytest.mark.parametrize("code, want", [
    ("SELECT id FROM a WHERE NOT EXISTS (SELECT 1 FROM b WHERE b.id = a.id)", [[1]]),
    ("SELECT id FROM a WHERE EXISTS (SELECT 1 FROM b WHERE b.id = a.id)", [[2]]),
    ("SELECT id FROM a WHERE id IN (SELECT id FROM b)", [[2]]),
    ("SELECT id FROM a WHERE NOT EXISTS (SELECT 1 FROM b AS x WHERE x.id <=> a.id AND x.id <> 5)", [[1]]),
    ("SELECT a.id FROM a JOIN b ON a.id = b.id", [[2]]),
    ("SELECT id FROM main.default.a t WHERE t.id = 1", [[1]]),
])
def test_a_typed_column_compares_with_no_stop(session, code, want):
    assert "error(" not in session._sql(code, "databricks").lower()
    assert _run(session, code) == want


@pytest.mark.parametrize("code", [
    "SELECT id FROM a WHERE NOT EXISTS (SELECT 1 FROM b WHERE b.j = a.j)",
    "SELECT id FROM a WHERE a.j = parse_json('10')",
    "WITH a AS (SELECT parse_json('1') AS id) SELECT * FROM a WHERE a.id = a.id",
    "SELECT * FROM (SELECT parse_json('1') AS id) AS a WHERE a.id = a.id",
    "SELECT * FROM a WHERE exists(array(parse_json('{\"a\": 1}')), id -> id:a = 1)",
    "CREATE OR REPLACE TABLE b AS SELECT parse_json('1') AS id; SELECT * FROM b WHERE b.id = b.id",
])
def test_a_variant_or_an_untyped_column_still_stops(session, code):
    assert STOP in _run(session, code)


def test_a_lambda_variable_named_as_a_column_keeps_its_stop(session):
    from sqlglot import parse_one

    from sqlglot import exp

    from fabric_desktop.databricks_builtins_sql import _no_variant, typed_stops
    stop = _no_variant(exp.column("id"), "x").sql("duckdb")
    statement = parse_one(f"SELECT list_filter([json('1')], id -> {stop} = 1) FROM a", read="duckdb")
    assert "error(" in typed_stops(statement, session._con).sql("duckdb").lower()
    statement = parse_one(f"SELECT {stop} = 1 FROM a", read="duckdb")
    assert "error(" not in typed_stops(statement, session._con).sql("duckdb").lower()


def test_an_unknown_table_keeps_its_stop(session):
    assert "error(" in session._sql("SELECT * FROM nowhere n WHERE n.id = 1", "databricks").lower()


def test_unnamed_outputs_keep_their_names(session):
    result = session.execute(CellRequest("SELECT a.id = 1, a.id <> a.id FROM a ORDER BY a.id", "sql", "databricks"))
    output = result.outputs[-1]
    assert output["rows"] == [[True, False], [False, False]]
    assert [c["name"] if isinstance(c, dict) else c for c in output["columns"]] == ["(id = 1)", "(NOT (id = id))"]


@pytest.mark.parametrize("code", [
    "SELECT a.id FROM s2.t a JOIN s2.t b ON a.v = b.v",
    "SELECT a.id FROM main.s2.t a JOIN main.s2.t b ON a.v = b.v",
    "USE s2; SELECT a.id FROM t a JOIN t b ON a.v = b.v",
])
@pytest.mark.parametrize("first", [True, False])
def test_a_table_is_typed_by_its_whole_name(session, code, first):
    """Review: a VARIANT column of s2.t keeps its stop though the default schema's t has a STRING v, whichever
    of the two was made first."""
    plain = "CREATE TABLE t AS SELECT 1 AS id, 'x' AS v"
    variant = ("CREATE SCHEMA s2; CREATE TABLE s2.t AS SELECT * FROM VALUES (1, parse_json('10')), "
               "(2, parse_json('10.0')) AS x(id, v)")
    for made in ([plain, variant] if first else [variant, plain]):
        _run(session, made)
    assert STOP in _run(session, code)
    assert STOP in _run(session, "SELECT v = v FROM s2.t")
    assert "order a VARIANT" in _run(session, "SELECT id FROM s2.t ORDER BY v")


def test_a_typed_column_of_another_schema_has_no_stop(session):
    _run(session, "CREATE SCHEMA s3; CREATE TABLE s3.t AS SELECT 1 AS id, parse_json('1') AS v")
    code = "SELECT id FROM a WHERE NOT EXISTS (SELECT 1 FROM s3.t WHERE s3.t.id = a.id)"
    assert "error(" not in session._sql(code, "databricks").lower()
    assert _run(session, code) == [[2]]


def test_a_bare_name_after_an_earlier_use_is_typed_in_that_schema(session):
    _run(session, "CREATE TABLE t AS SELECT 1 AS id, 'x' AS v; CREATE SCHEMA s2; "
                  "CREATE TABLE s2.t AS SELECT * FROM VALUES (1, parse_json('10')), (2, parse_json('10.0')) AS x(id, v)")
    _run(session, "USE s2")
    assert STOP in _run(session, "SELECT a.id FROM t a JOIN t b ON a.v = b.v")
