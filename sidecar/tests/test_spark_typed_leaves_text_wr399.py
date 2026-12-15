"""WR-399: a double cast, make_date or next_day inside a map or struct cast to STRING is written as Spark writes it.

Their rewrites (a timestamp-aware CAST AS DOUBLE, a NULL-safe make_date, Databricks' make_date and next_day) were
left untyped, as sqlglot can't type a lambda. A struct of one fell to DuckDB's own text ({'a': 1.5}, a silent wrong
answer) and a map of one was refused. Each is now typed for spark_complex_types. Answers are Spark 3.5.5's, with
ANSI off (Spark SQL) and on (Databricks SQL), in UTC."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

VIEW = "CREATE OR REPLACE TEMP VIEW t AS SELECT 1.5 AS d, 2 AS i, '3' AS s, DATE'2024-01-01' AS dt"


@pytest.fixture(scope="module", params=["spark", "databricks"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    assert session.execute(CellRequest(VIEW, "sql", request.param)).status == "ok"

    def answer(text: str) -> object:
        result = session.execute(CellRequest(f"SELECT CAST({text} AS STRING) FROM t", "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        return output.get("rows")[0][0] if result.status == "ok" else "error: " + str(output.get("evalue"))
    answer.dialect = request.param  # type: ignore[attr-defined]
    yield answer
    session.close()


@pytest.mark.parametrize(("value", "want"), [
    ("map('k', CAST(-0.0 AS DOUBLE), 'j', 0.0D)", "{k -> 0.0, j -> 0.0}"),
    ("array(array(map('k', CAST(-0.0 AS DOUBLE), 'j', 0.0D)))", "[[{k -> 0.0, j -> 0.0}]]"),
    ("map('k', make_date(1, 1, 1))", "{k -> 0001-01-01}"),
    ("array(map('k', make_date(1, 1, 1)))", "[{k -> 0001-01-01}]"),
    ("named_struct('a', CAST(-0.0 AS DOUBLE), 'd', make_date(1, 1, 1))", "{0.0, 0001-01-01}"),
    ("named_struct('a', CAST(d AS DOUBLE), 'b', CAST(s AS DOUBLE))", "{1.5, 3.0}"),
    ("named_struct('a', CAST(i AS DOUBLE))", "{2.0}"),
    ("map('k', CAST(i AS FLOAT))", "{k -> 2.0}"),
    ("map('k', next_day(dt, 'MON'))", "{k -> 2024-01-08}"),
    ("named_struct('d', next_day(dt, 'MON'))", "{2024-01-08}"),
    ("map('k', CAST(TIMESTAMP'2024-01-01 00:00:01.5' AS DOUBLE))", "{k -> 1.7040672015E9}"),
    ("map('k', -0.0D)", "{k -> -0.0}"),
])
def test_a_typed_leaf_inside_is_written_as_in_spark(run, value, want):
    assert run(value) == want


def test_make_date_of_a_day_that_doesn_t_exist(run):
    got = run("map('j', make_date(2024, 2, 30))")
    if run.dialect == "spark":
        assert got == "{j -> null}"
    else:  # Databricks stops (Spark's words differ: Invalid date 'FEBRUARY 30')
        assert str(got).startswith("error"), got
