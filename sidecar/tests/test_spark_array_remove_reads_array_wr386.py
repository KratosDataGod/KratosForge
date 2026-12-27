"""WR-386 (found by Fuzz): array_remove reads its array even when the value to remove is NULL, as Spark does. In
Databricks SQL (ANSI), array_remove(array(1, element_at(b, -1)), n) on a row where b is empty and n is NULL gave NULL,
where Databricks stops with INVALID_ARRAY_INDEX_IN_ELEMENT_AT: the NULL check on n skipped the array. The array and
the value are now read once, together. Answers are Spark 3.5.5's, with ANSI off (Spark SQL) and on (Databricks SQL)."""

from __future__ import annotations

import pytest

from fabric_desktop import sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE t AS SELECT * FROM VALUES (1, array(1, 2), CAST(NULL AS INT)), "
         "(2, CAST(array() AS ARRAY<INT>), CAST(NULL AS INT)), (3, array(2, 3), 2) AS t(id, b, n)")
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


def test_the_array_is_read_when_the_value_is_null(run):
    got = run("SELECT array_remove(array(1, element_at(b, -1)), n) FROM t ORDER BY id")
    if run.dialect == "databricks":
        assert OUT_OF_RANGE in str(got), got
    else:
        assert got == [None, None, "[1, 3]"]


@pytest.mark.parametrize(("query", "want"), [
    ("SELECT array_remove(array(1, element_at(b, -1)), n) FROM t WHERE id <> 2 ORDER BY id", [None, "[1, 3]"]),
    ("SELECT array_remove(b, n) FROM t ORDER BY id", [None, None, "[3]"]),
    ("SELECT array_remove(array(1, NULL, 2, 1), 1) FROM t ORDER BY id", ["[None, 2]"] * 3),
    ("SELECT array_remove(CAST(NULL AS ARRAY<INT>), 1) FROM t ORDER BY id", [None] * 3),
    ("SELECT array_remove(b, CAST(rand() * 0 AS INT) + 2) FROM t ORDER BY id", ["[1]", "[]", "[3]"]),
])
def test_array_remove_answers_as_in_spark(run, query, want):
    assert run(query) == want


def test_nesting_grows_the_sql_linearly():
    def size(depth: int) -> int:
        query = "SELECT " + "array_remove(" * depth + "b" + ", n)" * depth + " FROM t"
        return len(sql.duckdb_sql(sql.parse(query, "spark")[0]))
    small, middle, large = size(2), size(4), size(8)
    assert large - middle < 2.5 * (middle - small)
