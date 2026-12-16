"""WR-976: a map whose transform_values or transform_keys lambda builds a new array, cast to STRING, writes it as
Spark does.

After WR-974 a lambda that returned its array kept Spark's text, but one that built a new array (array_append,
array_prepend, array_insert, array_except, slice, or transform(v, x -> x + 1)) had no type here, so each array was
DuckDB's text: {a -> [1, NULL, 9]} where Spark writes {a -> [1, null, 9]} (a silent wrong answer, Spark and
Databricks SQL). Answers are Spark 3.5.5's, with ANSI off (Spark SQL) and on (Databricks SQL), in UTC."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

SPARK = [
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_append(v, 9)) AS STRING)",
     '{a -> [1, null, 9]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x + 1)) AS STRING)",
     '{a -> [2, null]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> concat(v, array(2))) AS STRING)",
     '{a -> [1, null, 2]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> slice(v, 1, 2)) AS STRING)",
     '{a -> [1, null]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> filter(v, x -> true)) AS STRING)",
     '{a -> [1, null]}'),
    ("CAST(transform_values(map('a', 1), (k, v) -> array(v, NULL)) AS STRING)",
     '{a -> [1, null]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> reverse(v)) AS STRING)",
     '{a -> [null, 1]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_prepend(v, 9)) AS STRING)",
     '{a -> [9, 1, null]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_insert(v, 1, 9)) AS STRING)",
     '{a -> [9, 1, null]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_except(v, array(5))) AS STRING)",
     '{a -> [1, null]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x * 2.5)) AS STRING)",
     '{a -> [2.5, null]}'),
    ("CAST(transform_values(map('a', array(1.5D, NULL)), (k, v) -> transform(v, x -> x + 1D)) AS STRING)",
     '{a -> [2.5, null]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_remove(v, 1)) AS STRING)",
     '{a -> [null]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x - 1L)) AS STRING)",
     '{a -> [0, null]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> array(x, NULL))) AS STRING)",
     '{a -> [[1, null], [null, null]]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x + 1.5D)) AS STRING)",
     '{a -> [2.5, null]}'),
    ("CAST(transform_values(map('a', array(CAST(1 AS TINYINT), NULL)), (k, v) -> transform(v, x -> x * x)) AS STRING)",
     '{a -> [1, null]}'),
    ("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x + CAST(1 AS FLOAT))) AS STRING)",
     '{a -> [2.0, null]}'),
    ('CAST(transform_keys(map(array(1, NULL), 1), (k, v) -> array_append(k, 3)) AS STRING)',
     '{[1, null, 3] -> 1}'),
    ("CAST(transform_values(map('a', array(1, 2)), (k, v) -> slice(array_append(v, NULL), 2, 2)) AS STRING)",
     '{a -> [2, null]}'),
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
def test_a_built_array_in_a_map_is_written_as_spark_writes_it(run, text: str, want: str) -> None:
    assert run(text) == want


def test_an_element_of_a_wider_type_still_stops(run) -> None:
    # Spark stops on array_append(array<int>, 1.5) (ARRAY_FUNCTION_DIFF_TYPES); it is never written as int text here
    answer = run("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_append(v, 1.5)) AS STRING)")
    assert isinstance(answer, str) and answer.startswith("error: "), answer
