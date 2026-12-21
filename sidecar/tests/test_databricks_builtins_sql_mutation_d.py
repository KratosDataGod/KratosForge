"""Mutation batch 838 (docs/quality/mutation/batch-838.md): the FLOAT widening of WR-984 and WR-985 in
databricks_builtins_sql.ansi_float_widening.

An array_contains whose array sqlglot can't type (array_repeat is an anonymous function to it) is left alone, and
the other FLOAT compares of the same statement are still widened: f = 0.1 is false, as in Spark, where a FLOAT
is compared with a decimal as a DOUBLE. Answers follow PySpark 3.5.5's for the same compares in
test_spark_float_compares_wr984."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT CAST(0.1 AS FLOAT) f, 3 i", "sql", "spark"))
    yield session
    session.close()


# the FLOAT compare sits deeper in the statement than the array_contains, so it is looked at after it
NESTED = "CAST(nvl(nvl(nvl(nvl(nvl(nvl(f = 0.1, false), false), false), false), false), false) AS STRING)"
CASES = [
    (f"CAST(array_contains(array_repeat(i, 2), 3) AS STRING) AS a, {NESTED} AS b FROM t", ["true", "false"]),
    ("CAST(f = 0.1 AS STRING) AS b FROM t WHERE array_contains(array_repeat(i, 2), 3)", ["false"]),
]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize(("query", "want"), CASES)
def test_an_untyped_array_in_array_contains_leaves_the_other_compares_widened(session, dialect, query, want):
    result = session.execute(CellRequest(f"SELECT {query}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output.get("evalue")
    assert [str(v) for v in output["rows"][0]] == want, output["rows"]
