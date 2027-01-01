"""WR-644: array_distinct, array_union, array_intersect and array_except name their arrays several times in the
DuckDB SQL they become, so each nested call multiplied its argument: array_distinct five times a level (1 MB of
SQL and 12 s to read at depth 6), array_union three. An argument that isn't a column or literal is now read
once, through a lambda, and the answers stay Spark's."""

from __future__ import annotations

import time

import duckdb
import pytest

from fabric_desktop import sql
from fabric_desktop.engines.local_sql import _databricks
from tests.cpu_time import gc_paused

DIALECTS = ["databricks", "spark"]


def statements(query: str, dialect: str):
    return _databricks(query) if dialect == "databricks" else sql.parse(query, dialect)


def answer(query: str, dialect: str):
    return duckdb.connect().execute(sql.duckdb_sql(statements(query, dialect)[-1])).fetchone()[0]


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("query, want", [
    ("SELECT array_distinct(array_distinct(array(1, 1, NULL, NULL, 2)))", [1, None, 2]),
    ("SELECT array_distinct(array_distinct(CAST(NULL AS ARRAY<INT>)))", None),
    ("SELECT array_distinct(array_distinct(array(0.0D, -0.0D, 0.0D)))", [0.0, -0.0]),  # Spark keeps -0.0 apart
    ("SELECT array_distinct(collect_list(x)) FROM VALUES (1), (1), (2) AS t(x)", [1, 2]),
    ("SELECT array_union(array_distinct(array(1, 1)), array(2, 1))", [1, 2]),
    ("SELECT array_union(array_union(array(3, 1), array(1, 2)), array(2, 4))", [3, 1, 2, 4]),
    ("SELECT array_union(array(1), CAST(NULL AS ARRAY<INT>))", None),
    ("SELECT array_intersect(array_distinct(array(1, 2, 2, NULL)), array(NULL, 2))", [2, None]),
    ("SELECT array_except(array_distinct(array(3, 1, 3, 2)), array(1))", [3, 2]),
    ("SELECT array_except(array_union(array(1, 2), array(3)), CAST(NULL AS ARRAY<INT>))", None),
])
def test_nested_set_functions_answer_as_spark(query, want, dialect):
    got = answer(query, dialect)
    assert got == want
    if want and isinstance(want[0], float):
        assert [str(v) for v in got] == [str(v) for v in want]


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("call", ["array_distinct({})", "array_union({}, b)", "array_intersect({}, b)",
                                  "array_except({}, b)"])
def test_eight_nested_calls_read_small_and_quickly(call, dialect):
    inner = "a"
    for _ in range(8):
        inner = call.format(inner)
    query = f"SELECT {inner} FROM VALUES (array(1, 2, 2), array(2, 3)) AS t(a, b)"
    statements(query, dialect)  # imports are not the bound's
    with gc_paused():
        started = time.thread_time()
        text = sql.duckdb_sql(statements(query, dialect)[-1])
        took = time.thread_time() - started
    # Linear in depth: about 3 KB at depth 8. Five times a level was 199 KB at depth 5 and 1 MB at depth 6.
    assert len(text) < 20_000, f"{len(text)} characters of SQL"
    assert took < 5, f"took {took:.1f} s"
    assert duckdb.connect().execute(text).fetchone()[0] is not None
