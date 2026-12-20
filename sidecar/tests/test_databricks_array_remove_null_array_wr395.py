"""WR-395 (Second's follow-up on #3976): array_remove doesn't read the value when the array is NULL, as Spark
doesn't. In Databricks SQL (ANSI), array_remove(NULL array, element_at(b, -1)) with an empty b stopped with
INVALID_ARRAY_INDEX_IN_ELEMENT_AT, where Databricks gives NULL. The array is read first and the value only when the
array isn't NULL, each once. Answers are Spark 3.5.5's, with ANSI off (Spark SQL) and on (Databricks SQL)."""

from __future__ import annotations

import pytest

from fabric_desktop import spark_builtins_sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE t AS SELECT * FROM VALUES (1, array(1, 2), CAST(array() AS ARRAY<INT>), 2), "
         "(2, CAST(NULL AS ARRAY<INT>), CAST(array() AS ARRAY<INT>), CAST(NULL AS INT)) AS t(id, a, b, n)")
OUT_OF_RANGE = "[INVALID_ARRAY_INDEX_IN_ELEMENT_AT] The index -1 is out of bounds"


@pytest.fixture(scope="module", params=["spark", "databricks"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    assert session.execute(CellRequest(TABLE, "sql", request.param)).status == "ok"

    def answer(text: str) -> object:
        result = session.execute(CellRequest(text, "sql", request.param))
        return [r[0] for r in result.outputs[-1]["rows"]] if result.status == "ok" else str(result.outputs)
    answer.dialect = request.param  # type: ignore[attr-defined]
    yield answer
    session.close()


@pytest.mark.parametrize("query", [
    "SELECT array_remove(CAST(NULL AS ARRAY<INT>), element_at(array(), -1))",
    "SELECT array_remove(a, element_at(b, -1)) FROM t WHERE id = 2",
    "SELECT array_remove(IF(id = 2, NULL, a), element_at(b, -1)) FROM t WHERE id = 2",
])
def test_the_value_is_not_read_when_the_array_is_null(run, query):
    assert run(query) == [None]


def test_the_value_is_read_when_the_array_is_not(run):
    got = run("SELECT array_remove(a, element_at(b, -1)) FROM t ORDER BY id")
    if run.dialect == "databricks":
        assert OUT_OF_RANGE in str(got), got
    else:
        assert got == [None, None]


@pytest.mark.parametrize(("query", "want"), [
    ("SELECT array_remove(a, 2) FROM t ORDER BY id", ["[1]", None]),
    ("SELECT array_remove(a, n) FROM t ORDER BY id", ["[1]", None]),
    ("SELECT array_remove(array(1, NULL, 2, 2), 2)", ["[1, None]"]),
    ("SELECT array_remove(array(1, 2), CAST(NULL AS INT))", [None]),
    ("SELECT transform(array(1, 2), y -> array_remove(array(1, 2, 3), y))", ["[[2, 3], [1, 3]]"]),
    ("SELECT array_remove(a, max(n)) FROM t GROUP BY id, a ORDER BY id", ["[1]", None]),  # aggregate value
    ("SELECT array_remove(a, n) FROM t WHERE id IN (SELECT 1)", ["[1]"]),
])
def test_array_remove_answers_as_in_spark(run, query, want):
    got = run(query)
    assert [str(g) if isinstance(g, list) else g for g in got] == want, got


def test_an_aggregate_value_is_read_beside_the_array():
    agg = spark_builtins_sql.sqlglot.parse_one("SELECT array_remove(a, max(n)) FROM t", read="spark")
    node = agg.find(spark_builtins_sql.exp.ArrayRemove)
    tree = spark_builtins_sql._array_remove(node, [])
    body = [lam.this for lam in tree.find_all(spark_builtins_sql.exp.Lambda)]
    assert all(b.find(spark_builtins_sql.exp.AggFunc) is None for b in body), tree.sql("duckdb")


def test_nesting_grows_the_sql_linearly():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    try:
        def size(depth: int) -> int:
            query = "array(1, 2, 3)"
            for i in range(depth):
                query = f"array_remove({query}, {i})"
            return len(session._sql(f"SELECT {query}", "databricks"))
        sizes = [size(d) for d in (2, 4, 6)]
        assert sizes[2] - sizes[1] <= 1.5 * (sizes[1] - sizes[0]) + 50, sizes
    finally:
        session.close()
