"""WR-1087: a LATERAL VIEW column was typed as the whole array (sqlglot's type), so a UNION or a call holding it
beside another value stopped with (INT, ARRAY<INT>) where Spark answers. Answers are PySpark 3.5's (ANSI off for
Spark SQL, on for Databricks SQL)."""

from __future__ import annotations

import pytest
from sqlglot import exp, parse_one
from sqlglot.optimizer.annotate_types import annotate_types
from sqlglot.optimizer.qualify import qualify

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from fabric_desktop.spark_decimals import lateral_view_types

SETUP = "CREATE OR REPLACE TEMP VIEW t AS SELECT * FROM VALUES (1, 7) AS v(id, i)"


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    for dialect in ("spark", "databricks"):
        assert session.execute(CellRequest(SETUP, "sql", dialect)).status == "ok"
    yield session
    session.close()


def _query(session, sql, dialect):
    result = session.execute(CellRequest(sql, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return [[None if v is None else str(v) for v in row] for row in output["rows"]]


BOTH = [
    ("SELECT x FROM (SELECT 1 AS x UNION ALL SELECT c FROM t LATERAL VIEW explode(array(2)) e AS c)", [["1"], ["2"]]),
    ("SELECT x FROM (SELECT 1 AS x UNION ALL SELECT c FROM t LATERAL VIEW OUTER explode(array(2)) e AS c)",
     [["1"], ["2"]]),
    ("SELECT x FROM (SELECT 1 AS x UNION ALL SELECT c FROM (SELECT array(5, 6) AS a) LATERAL VIEW explode(a) e AS c)",
     [["1"], ["5"], ["6"]]),
    ("SELECT x FROM (SELECT 1 AS x UNION ALL SELECT p FROM t LATERAL VIEW posexplode(array('a')) e AS p, c)",
     [["1"], ["0"]]),
    ("SELECT x FROM (SELECT 1 AS x UNION ALL SELECT v FROM t LATERAL VIEW explode(map('a', 2)) e AS k, v)",
     [["1"], ["2"]]),
    ("SELECT x FROM (SELECT array(1) AS x UNION ALL SELECT c FROM t LATERAL VIEW explode(array(array(2))) e AS c)",
     [["[1]"], ["[2]"]]),
    ("SELECT x FROM (SELECT 1.5 AS x UNION ALL SELECT c FROM t LATERAL VIEW explode(array(2)) e AS c)",
     [["1.5"], ["2.0"]]),
    ("SELECT typeof(x) FROM (SELECT 1 AS x UNION ALL SELECT c FROM t LATERAL VIEW explode(array(2.5)) e AS c)",
     [["decimal(11,1)"]] * 2),
    ("SELECT coalesce(c, i) FROM t LATERAL VIEW explode(array(2.5)) e AS c", [["2.5"]]),
    ("SELECT x FROM (SELECT 1 AS x UNION ALL SELECT y FROM (SELECT c AS y FROM t LATERAL VIEW explode(array(2)) e AS c))",
     [["1"], ["2"]]),
    ("SELECT x FROM (SELECT 1 AS x UNION ALL SELECT a FROM t LATERAL VIEW inline(array(struct(2, 'x'))) e AS a, b)",
     [["1"], ["2"]]),
]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql, want", BOTH)
def test_a_lateral_view_column_has_its_element_type(session, sql, want, dialect):
    assert _query(session, sql, dialect) == want


@pytest.mark.parametrize("sql, spark, databricks", [
    ("SELECT x FROM (SELECT 1 AS x UNION ALL SELECT c FROM t LATERAL VIEW explode(array('2')) e AS c)",
     [["1"], ["2"]], [["1"], ["2"]]),
    ("SELECT coalesce(c, 1) FROM t LATERAL VIEW explode(array('a')) e AS c", [["a"]], "CAST_INVALID_INPUT"),
    ("SELECT x FROM (SELECT INTERVAL '1' DAY AS x UNION ALL SELECT c FROM t LATERAL VIEW explode(array('a')) e AS c)",
     [["INTERVAL '1' DAY"], ["a"]], "INCOMPATIBLE_COLUMN_TYPE"),
    ("SELECT x FROM (SELECT 'z' AS x UNION ALL SELECT c FROM t LATERAL VIEW posexplode(array(true)) e AS p, c)",
     "INCOMPATIBLE_COLUMN_TYPE", "CAST_INVALID_INPUT"),
    ("SELECT x FROM (SELECT true AS x UNION ALL SELECT c FROM t LATERAL VIEW explode(array(2)) e AS c)",
     "INCOMPATIBLE_COLUMN_TYPE", "INCOMPATIBLE_COLUMN_TYPE"),
])
def test_a_lateral_view_column_beside_text_or_another_type_is_typed_as_spark(session, sql, spark, databricks):
    for dialect, want in (("spark", spark), ("databricks", databricks)):
        got = _query(session, sql, dialect)
        if isinstance(want, str):
            assert isinstance(got, str) and want in got, (dialect, got)
        else:
            assert got == want, dialect


def _typed(sql):
    copy = qualify(parse_one(sql, read="spark"), schema={"t": {"i": "INT"}}, dialect="spark",
                   validate_qualify_columns=False, quote_identifiers=False, identify=False)
    annotate_types(copy, schema={"t": {"i": "INT"}}, dialect="spark")
    lateral_view_types(copy, {"t": {"i": "INT"}})
    return {c.name: c.type.sql("spark") for c in copy.find_all(exp.Column) if c.table in ("e", "f")}


def test_lateral_view_types_reads_each_generator():
    assert _typed("SELECT c FROM t LATERAL VIEW explode(array(2)) e AS c") == {"c": "INT"}
    assert _typed("SELECT p, c FROM t LATERAL VIEW posexplode(array('a')) e AS p, c") == {"p": "INT", "c": "STRING"}
    assert _typed("SELECT k, v FROM t LATERAL VIEW explode(map('a', 1)) e AS k, v") == {"k": "STRING", "v": "INT"}
    # inline's columns, and an array of decimals sqlglot typed DOUBLE, are left unknown
    assert _typed("SELECT a, b FROM t LATERAL VIEW inline(array(struct(1, 'x'))) e AS a, b") == {
        "a": "UNKNOWN", "b": "UNKNOWN"}
    assert _typed("SELECT c FROM t LATERAL VIEW explode(array(2.5)) e AS c") == {"c": "UNKNOWN"}
    assert _typed("SELECT c, d FROM t LATERAL VIEW explode(array(2)) e AS c LATERAL VIEW explode(array('z')) f AS d"
                  ) == {"c": "INT", "d": "STRING"}
