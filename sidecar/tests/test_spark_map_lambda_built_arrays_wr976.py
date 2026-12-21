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


@pytest.mark.parametrize("lambda_", ["x * 2.5", "x + 1.5"])
def test_arithmetic_with_a_decimal_is_still_refused_by_name(run, lambda_: str) -> None:
    # Spark gives a decimal of its own precision and scale (x * 2.5 is a decimal(13,1)); it is never typed a double here
    answer = run(f"CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> {lambda_})) AS STRING)")
    assert isinstance(answer, str) and answer.startswith("error: ") and "decimal" in answer, answer


def test_an_element_of_a_wider_type_still_stops(run) -> None:
    # Spark stops on array_append(array<int>, 1.5) (ARRAY_FUNCTION_DIFF_TYPES); it is never written as int text here
    answer = run("CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_append(v, 1.5)) AS STRING)")
    assert isinstance(answer, str) and answer.startswith("error: "), answer


# Widening, as Spark widens: the wider of two whole numbers, floats and doubles (an int with a bigint is a bigint, a
# float with a double a double), a double for /, the wider element in array_append and the rest, and text with text.
WIDENED = [
    ('spark', "CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> transform(v, x -> x + 1)) AS STRING)",
     '{a -> [2.1, null]}'),
    ('spark', "CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> transform(v, x -> x * 2)) AS STRING)",
     '{a -> [2.2, null]}'),
    ('spark', "CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> transform(v, x -> x + CAST(1 AS FLOAT))) AS STRING)",
     '{a -> [2.1, null]}'),
    ('databricks', "CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> transform(v, x -> x + CAST(1 AS FLOAT))) AS STRING)",
     '{a -> [2.1, null]}'),
    ('spark', "CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> transform(v, x -> x + 1D)) AS STRING)",
     '{a -> [2.100000023841858, null]}'),
    ('databricks', "CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> transform(v, x -> x + 1D)) AS STRING)",
     '{a -> [2.100000023841858, null]}'),
    ('spark', "CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> transform(v, x -> x - CAST(1 AS BIGINT))) AS STRING)",
     '{a -> [0.100000024, null]}'),
    ('spark', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x + CAST(1 AS FLOAT))) AS STRING)",
     '{a -> [2.0, null]}'),
    ('spark', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x * 1D)) AS STRING)",
     '{a -> [1.0, null]}'),
    ('databricks', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x * 1D)) AS STRING)",
     '{a -> [1.0, null]}'),
    ('spark', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x + 2147483647L)) AS STRING)",
     '{a -> [2147483648, null]}'),
    ('databricks', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x + 2147483647L)) AS STRING)",
     '{a -> [2147483648, null]}'),
    ('spark', "CAST(transform_values(map('a', array(CAST(1 AS TINYINT), NULL)), (k, v) -> transform(v, x -> x + 1)) AS STRING)",
     '{a -> [2, null]}'),
    ('databricks', "CAST(transform_values(map('a', array(CAST(1 AS TINYINT), NULL)), (k, v) -> transform(v, x -> x + 1)) AS STRING)",
     '{a -> [2, null]}'),
    ('spark', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x / 2)) AS STRING)",
     '{a -> [0.5, null]}'),
    ('databricks', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> x / 2)) AS STRING)",
     '{a -> [0.5, null]}'),
    ('spark', "CAST(transform_values(map('a', array(1.5D, NULL)), (k, v) -> transform(v, x -> x / 2)) AS STRING)",
     '{a -> [0.75, null]}'),
    ('databricks', "CAST(transform_values(map('a', array(1.5D, NULL)), (k, v) -> transform(v, x -> x / 2)) AS STRING)",
     '{a -> [0.75, null]}'),
    ('spark', "CAST(transform_values(map('a', array('p', NULL)), (k, v) -> array_append(v, 'q')) AS STRING)",
     '{a -> [p, null, q]}'),
    ('databricks', "CAST(transform_values(map('a', array('p', NULL)), (k, v) -> array_append(v, 'q')) AS STRING)",
     '{a -> [p, null, q]}'),
    ('spark', "CAST(transform_values(map('a', array('p', NULL)), (k, v) -> array_prepend(v, 'q')) AS STRING)",
     '{a -> [q, p, null]}'),
    ('databricks', "CAST(transform_values(map('a', array('p', NULL)), (k, v) -> array_prepend(v, 'q')) AS STRING)",
     '{a -> [q, p, null]}'),
    ('spark', "CAST(transform_values(map('a', array(1.5D, NULL)), (k, v) -> array_append(v, 9)) AS STRING)",
     '{a -> [1.5, null, 9.0]}'),
    ('databricks', "CAST(transform_values(map('a', array(1.5D, NULL)), (k, v) -> array_append(v, 9)) AS STRING)",
     '{a -> [1.5, null, 9.0]}'),
    ('spark', "CAST(transform_values(map('a', array(1.5D, NULL)), (k, v) -> array_prepend(v, 7)) AS STRING)",
     '{a -> [7.0, 1.5, null]}'),
    ('databricks', "CAST(transform_values(map('a', array(1.5D, NULL)), (k, v) -> array_prepend(v, 7)) AS STRING)",
     '{a -> [7.0, 1.5, null]}'),
    ('spark', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_append(v, 9.5D)) AS STRING)",
     '{a -> [1.0, null, 9.5]}'),
    ('databricks', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_append(v, 9.5D)) AS STRING)",
     '{a -> [1.0, null, 9.5]}'),
    ('spark', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_append(v, CAST(9 AS BIGINT))) AS STRING)",
     '{a -> [1, null, 9]}'),
    ('databricks', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_append(v, CAST(9 AS BIGINT))) AS STRING)",
     '{a -> [1, null, 9]}'),
    ('spark', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_append(v, CAST(9 AS FLOAT))) AS STRING)",
     '{a -> [1.0, null, 9.0]}'),
    ('databricks', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_append(v, CAST(9 AS FLOAT))) AS STRING)",
     '{a -> [1.0, null, 9.0]}'),
    ('spark', "CAST(transform_values(map('a', array(CAST(1.5 AS FLOAT), NULL)), (k, v) -> array_append(v, 9)) AS STRING)",
     '{a -> [1.5, null, 9.0]}'),
    ('databricks', "CAST(transform_values(map('a', array(CAST(1.5 AS FLOAT), NULL)), (k, v) -> array_append(v, 9)) AS STRING)",
     '{a -> [1.5, null, 9.0]}'),
    ('spark', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_insert(v, 1, 9.5D)) AS STRING)",
     '{a -> [9.5, 1.0, null]}'),
    ('databricks', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_insert(v, 1, 9.5D)) AS STRING)",
     '{a -> [9.5, 1.0, null]}'),
    ('spark', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_remove(v, CAST(1 AS BIGINT))) AS STRING)",
     '{a -> [null]}'),
    ('databricks', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_remove(v, CAST(1 AS BIGINT))) AS STRING)",
     '{a -> [null]}'),
    ('spark', "CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> array_append(v, 9)) AS STRING)",
     '{a -> [1.1, null, 9.0]}'),
    ('databricks', "CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> array_append(v, 9)) AS STRING)",
     '{a -> [1.1, null, 9.0]}'),
    ('spark', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_append(v, CAST(1.1 AS FLOAT))) AS STRING)",
     '{a -> [1.0, null, 1.1]}'),
    ('databricks', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> array_append(v, CAST(1.1 AS FLOAT))) AS STRING)",
     '{a -> [1.0, null, 1.1]}'),
    ('spark', "CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> array_except(v, array(2))) AS STRING)",
     '{a -> [1.1, null]}'),
    ('databricks', "CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> array_except(v, array(2))) AS STRING)",
     '{a -> [1.1, null]}'),
    ('spark', "CAST(transform_values(map('a', array(1, NULL)), (k, v) -> transform(v, x -> CAST(1.1 AS FLOAT) + x)) AS STRING)",
     '{a -> [2.1, null]}'),
    ('spark', "CAST(transform_values(map('a', array(CAST(1 AS TINYINT), NULL)), (k, v) -> transform(v, x -> x + x)) AS STRING)",
     '{a -> [2, null]}'),
    ('databricks', "CAST(transform_values(map('a', array(CAST(1 AS TINYINT), NULL)), (k, v) -> transform(v, x -> x + x)) AS STRING)",
     '{a -> [2, null]}'),
]


@pytest.fixture(scope="module")
def session():
    opened = local_sql.DuckDBSession(SessionConfig("nb"))
    yield opened
    opened.close()


def _answer(session, text: str, dialect: str) -> object:
    result = session.execute(CellRequest(f"SELECT {text}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    return output.get("rows")[0][0] if result.status == "ok" else "error: " + str(output.get("evalue"))


@pytest.mark.parametrize(("dialect", "text", "want"), WIDENED)
def test_a_widened_result_is_written_as_spark_writes_it(session, dialect: str, text: str, want: str) -> None:
    assert _answer(session, text, dialect) == want


@pytest.mark.parametrize(("lambda_", "want"), [
    ("x + 1", "2.100000023841858"),
    ("x * 2", "2.200000047683716"),
    ("x - CAST(1 AS BIGINT)", "0.10000002384185791"),
    ("CAST(1 AS TINYINT) + x", "2.100000023841858"),
])
def test_a_float_with_a_whole_number_isnt_written_as_a_float_in_databricks_sql(session, lambda_: str,
                                                                               want: str) -> None:
    # Spark's ANSI arithmetic adds them as doubles (2.100000023841858), where DuckDB adds floats; WR-982 widens the
    # float to a double in Databricks SQL, so the answer is Spark's
    text = f"CAST(transform_values(map('a', array(CAST(1.1 AS FLOAT), NULL)), (k, v) -> transform(v, x -> {lambda_})) AS STRING)"
    assert _answer(session, text, "spark").endswith(", null]}")
    assert _answer(session, text, "databricks") == f"{{a -> [{want}, null]}}"
