"""WR-974: a map built by transform_values or transform_keys, cast to STRING, writes an array value as Spark does.

The first typing pass typed the rewritten map MAP<UNKNOWN, UNKNOWN> when its values were arrays, and the text cast
kept that over the text pass's full type, so each array was DuckDB's text: {a -> [1, NULL]} where Spark writes
{a -> [1, null]} (a silent wrong answer, Spark and Databricks SQL). The type with fewer unknown parts is kept now.
Answers are Spark 3.5.5's, with ANSI off (Spark SQL) and on (Databricks SQL), in UTC."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

SPARK = [
    ("CAST(transform_values(m, (k, v) -> v) AS STRING) FROM (SELECT map('a', array(1, NULL)) AS m)",
     '{a -> [1, null]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> v) AS STRING)",
     '{a -> [1, null]}'),
    ("CAST(transform_values(map('a', 1), (k, v) -> v + 1) AS STRING)",
     '{a -> 2}'),
    ("CAST(transform_values(map('a', 1.5D), (k, v) -> v) AS STRING)",
     '{a -> 1.5}'),
    ("CAST(transform_values(map('a', 1), (k, v) -> array(v)) AS STRING)",
     '{a -> [1]}'),
    ("CAST(transform_values(map('a', 1), (k, v) -> array(k)) AS STRING)",
     '{a -> [a]}'),
    ("CAST(transform_keys(map('a', array(1, NULL)), (k, v) -> k) AS STRING)",
     '{a -> [1, null]}'),
    ("CAST(map_filter(map('a', array(1, NULL)), (k, v) -> true) AS STRING)",
     '{a -> [1, null]}'),
    ("CAST(transform_values(map('a', 1), (k, v) -> named_struct('x', CAST(NULL AS INT))) AS STRING)",
     '{a -> {null}}'),
    ("CAST(transform_values(map('a', array(1.5D, NULL)), (k, v) -> v) AS STRING)",
     '{a -> [1.5, null]}'),
    ("CAST(transform_values(map('a', array('NULL', NULL)), (k, v) -> v) AS STRING)",
     '{a -> [NULL, null]}'),
    ("CAST(transform_values(map('a', map('b', array(1, NULL))), (k, v) -> v) AS STRING)",
     '{a -> {b -> [1, null]}}'),
    ("CAST(array(transform_values(map('a', array(1, NULL)), (k, v) -> v)) AS STRING)",
     '[{a -> [1, null]}]'),
    ("CAST(transform_values(map('a', array(CAST(1.50 AS DECIMAL(5,2)), NULL)), (k, v) -> v) AS STRING)",
     '{a -> [1.50, null]}'),
    ('CAST(transform_keys(map(array(1, NULL), 1), (k, v) -> k) AS STRING)',
     '{[1, null] -> 1}'),
    ("CAST(named_struct('m', transform_values(map('a', array(1, NULL)), (k, v) -> v)) AS STRING)",
     '{{a -> [1, null]}}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> reverse(v)) AS STRING)",
     '{a -> [null, 1]}'),
    ("CAST(transform_values(map('a', array(TIMESTAMP'2024-01-01 00:00:00', NULL)), (k, v) -> v) AS STRING)",
     '{a -> [2024-01-01 00:00:00, null]}'),
]


@pytest.fixture(scope="module", params=["spark", "databricks"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def answer(text: str) -> object:
        result = session.execute(CellRequest(f"SELECT {text}", "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        return output.get("rows")[0][0] if result.status == "ok" else "error: " + str(output.get("evalue"))
    yield answer
    session.close()


@pytest.mark.parametrize(("text", "want"), SPARK)
def test_a_built_map_is_written_as_spark_writes_it(run, text: str, want: str) -> None:
    assert run(text) == want
