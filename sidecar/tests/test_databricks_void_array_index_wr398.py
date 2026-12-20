"""WR-398: an index into a view's array() column stops in Databricks SQL as it does in Databricks.

DuckDB names an untyped NULL's type "NULL", quoted, so a view column built from array() in VALUES is "NULL"[],
which sqlglot can't read. The column had no known type, so element_at(b, -1) and b[0] skipped Databricks' ANSI
bounds check and gave NULL. The schema now reads it as NULL[], an array. Answers are Spark 3.5.5's, with ANSI off
(Spark SQL) and on (Databricks SQL)."""

from __future__ import annotations

import pytest

from fabric_desktop import spark_decimals
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

VIEW = ("CREATE OR REPLACE TEMP VIEW t AS SELECT * FROM VALUES (1, array(1, 2), array(), map(), NULL) "
        "AS v(id, a, b, mm, z)")


@pytest.fixture(scope="module", params=["spark", "databricks"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    assert session.execute(CellRequest(VIEW, "sql", request.param)).status == "ok"

    def answer(text: str) -> object:
        result = session.execute(CellRequest(text, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        return output.get("rows") if result.status == "ok" else "error: " + str(output.get("evalue"))
    answer.dialect = request.param  # type: ignore[attr-defined]
    answer.session = session  # type: ignore[attr-defined]
    yield answer
    session.close()


@pytest.mark.parametrize(("query", "error"), [
    ("SELECT element_at(b, -1) FROM t", "[INVALID_ARRAY_INDEX_IN_ELEMENT_AT] The index -1 is out of bounds"),
    ("SELECT element_at(b, 1) FROM t", "[INVALID_ARRAY_INDEX_IN_ELEMENT_AT] The index 1 is out of bounds"),
    ("SELECT b[0] FROM t", "[INVALID_ARRAY_INDEX] The index 0 is out of bounds"),
])
def test_an_index_into_an_empty_array_column_stops_in_databricks(run, query, error):
    got = run(query)
    if run.dialect == "databricks":
        assert error in str(got), got
    else:
        assert got == [[None]], got


@pytest.mark.parametrize(("query", "want"), [
    ("SELECT try_element_at(b, 1) FROM t", [[None]]),
    ("SELECT size(b), typeof(b) FROM t", [[0, "array<void>"]]),
    ("SELECT z, typeof(z), z + 1, coalesce(z, 1.5) FROM t", [[None, "void", None, "1.5"]]),
    ("SELECT array_contains(b, 1), array_remove(b, 1), concat(b, a) FROM t", [[False, "[]", "[1, 2]"]]),
    ("SELECT explode_outer(b) FROM t", [[None]]),
    ("SELECT element_at(a, 2) FROM t", [[2]]),
])
def test_the_view_s_untyped_columns_answer_as_in_spark(run, query, want):
    got = run(query)
    assert [[str(v) if isinstance(v, (list, float)) or type(v).__name__ == "Decimal" else v for v in row]
            for row in got] == want, got


def test_the_schema_reads_an_untyped_null_s_type(run):
    schema = spark_decimals._schema(run.session._con)
    assert schema.get_column_type("t", "b").sql("duckdb") == "NULL[]"
    assert schema.get_column_type("t", "a").sql("duckdb") == "INT[]"
