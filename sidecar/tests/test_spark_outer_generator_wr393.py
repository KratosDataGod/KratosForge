"""WR-393: explode_outer, posexplode_outer and inline_outer of a big argument read it once inside their UNNEST.

The template reads its argument three times (NULL check, length check, value), so an argument past _BIND_ABOVE
is bound once. The binding put the whole UNNEST in a lambda's body, and DuckDB stopped with "UNNEST in lambda
expressions is not supported" (an 8-deep nested size(map(..., sequence(...))) reached it). The argument is now
bound inside the UNNEST. Expected answers follow Spark 3.5.5: each nested size(map('k', ...)) is 1.
"""

from __future__ import annotations

import pytest

from fabric_desktop import spark_builtins_sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


def _deep(leaf: str, depth: int) -> str:
    for _ in range(depth):
        leaf = f"size(map('k', sequence(1, {leaf})))"
    return leaf


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE OR REPLACE TEMP VIEW u AS SELECT map('a', 1, 'b', 2) AS m", "sql", "spark"))
    yield session
    session.close()


def _run(session, code: str, dialect: str):
    result = session.execute(CellRequest(code, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    return output.get("rows") if result.status == "ok" else "error: " + str(output.get("evalue"))


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("depth", [1, 6, 8])
@pytest.mark.parametrize("code, want", [
    ("SELECT explode_outer(sequence(1, {d})) FROM u", [[1]]),
    ("SELECT posexplode_outer(sequence(1, {d})) FROM u", [[0, 1]]),
    ("SELECT explode_outer(filter(sequence(1, {d}), x -> x > 5)) FROM u", [[None]]),  # empty: one NULL row
    ("SELECT explode_outer(IF(size(m) > 5, sequence(1, {d}), NULL)) FROM u", [[None]]),  # NULL: one NULL row
    ("SELECT inline_outer(transform(sequence(1, {d}), x -> struct(x AS a))) FROM u", [[1]]),
    ("SELECT x FROM u LATERAL VIEW OUTER explode(sequence(1, {d})) v AS x", [[1]]),
])
def test_an_outer_generator_of_a_deep_argument_answers(session, dialect, depth, code, want):
    got = _run(session, code.format(d=_deep("size(m)", depth)), dialect)
    assert got == want, got


def test_the_argument_is_bound_inside_the_unnest():
    big = spark_builtins_sql.sqlglot.parse_one(f"[{' + '.join(f'm{i}' for i in range(50))}]", read="duckdb")
    tree = spark_builtins_sql._with_args(spark_builtins_sql._EXPLODE_OUTER, [big])
    assert isinstance(tree, spark_builtins_sql.exp.Explode), tree.sql("duckdb")
    assert tree.find(spark_builtins_sql.exp.Lambda) is not None  # read once
    assert all(lam.find(spark_builtins_sql.exp.Explode) is None for lam in tree.find_all(spark_builtins_sql.exp.Lambda))
    assert tree.sql("duckdb").count("m49") == 1


def test_a_deep_outer_generator_grows_the_sql_linearly(session):
    sizes = [len(session._sql(f"SELECT explode_outer(sequence(1, {_deep('size(m)', d)})) FROM u", "databricks"))
             for d in (8, 10, 12)]  # all past the size where the argument is bound
    assert sizes[0] < sizes[1] < sizes[2] and sizes[2] - sizes[1] <= 1.5 * (sizes[1] - sizes[0]) + 100, sizes
