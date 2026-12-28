"""WR-978: array_except, array_intersect, array_union and arrays_overlap take the tightest common type of their two
arrays' elements in Spark 3.5.5 (ANSI on or off), so array_except of an int array and a double array is an
array<double>. Outside a lambda the call was typed already. Inside one, the lambda's variable (v in
transform_values(m, (k, v) -> array_except(v, array(2.0D))), x in array(x)) was left untyped, the call was left as
written, and DuckDB kept the first array's type: {k -> [1, 3]} where Spark writes {k -> [1.0, 3.0]}. Answers are
PySpark 3.5.5's, with spark.sql.ansi.enabled false for Spark SQL and true for Databricks SQL."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

DIALECTS = ("spark", "databricks")


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT map('k', array(1, 2, 3)) m, array(array(1, 2)) aa, "
                                "array('a', 'b') s", "sql", "spark"))
    yield session
    session.close()


def _run(session, code, dialect):
    result = session.execute(CellRequest(f"SELECT {code} AS a FROM t", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    rows = output.get("rows")
    assert rows is not None and len(rows) == 1, rows
    return rows[0][0]


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("code, want", [
    # the reported case: the map's int array less a double array, in a lambda (main wrote {k -> [1, 3]})
    ("CAST(transform_values(map('k', array(1,2,3)), (k, v) -> array_except(v, array(2.0D))) AS STRING)",
     "{k -> [1.0, 3.0]}"),
    ("CAST(transform_values(m, (k, v) -> array_except(v, array(2.0D))) AS STRING)", "{k -> [1.0, 3.0]}"),
    ("CAST(transform(array(1,2), x -> array_except(array(x), array(2.0D))) AS STRING)", "[[1.0], []]"),
    ("CAST(transform(array(1,2), x -> array_intersect(array(x, 3), array(1.0D))) AS STRING)", "[[1.0], []]"),
    (("CAST(transform(array(array(1L)), x -> transform(x, y -> array_except(array(y), array(CAST(1 AS FLOAT)))))"
      " AS STRING)"), "[[[]]]"),
    ("CAST(transform(aa, x -> array_except(x, array(1.0D))) AS STRING)", "[[2.0]]"),
    ("CAST(map_filter(map('k', array(1,2)), (k, v) -> size(array_except(v, array(1.0D))) > 0) AS STRING)",
     "{k -> [1, 2]}"),
    ("CAST(zip_with(array(1), array(2.5D), (a, b) -> array_except(array(a), array(b))) AS STRING)", "[[1.0]]"),
    # already right: union widens in DuckDB too, and a top-level call was typed before
    ("CAST(transform_values(map('k', array(1,2)), (k, v) -> array_union(v, array(CAST(3 AS FLOAT)))) AS STRING)",
     "{k -> [1.0, 2.0, 3.0]}"),
    ("CAST(array_except(array(1,2,3), array(2.0D)) AS STRING)", "[1.0, 3.0]"),
    ("CAST(transform(array(1,2), x -> arrays_overlap(array(x), array(2.0D))) AS STRING)", "[false, true]"),
    ("CAST(transform(array(1,2), x -> array_remove(array(x), 2.0D)) AS STRING)", "[[1.0], []]"),
])
def test_lambda_set_calls_widen_as_spark(session, dialect, code, want):
    assert _run(session, code, dialect) == want


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("code, kind", [
    ("transform(array('a','b'), x -> array_except(array(x), array(1.0D)))", "BINARY_ARRAY_DIFF_TYPES"),
    ("transform(s, x -> array_except(array(x), array(1.0D)))", "BINARY_ARRAY_DIFF_TYPES"),
    ("transform(array(1.5BD), x -> array_except(array(x), array(1.0D)))", "BINARY_ARRAY_DIFF_TYPES"),
    ("transform(array(1,2), x -> array_contains(array(x), 'a'))", "ARRAY_FUNCTION_DIFF_TYPES"),
])
def test_lambda_values_with_no_common_type_stop_as_spark(session, dialect, code, kind):
    got = _run(session, code, dialect)
    assert str(got).startswith("error") and kind in str(got), got


def test_array_of_lambda_variable_and_boolean_stops_in_spark_sql(session):
    # Spark SQL finds no type for an int and a boolean in array(); main answered [[1, 1], [2, 1]]
    got = _run(session, "transform(array(1,2), x -> array(x, true))", "spark")
    assert str(got).startswith("error") and "DATA_DIFF_TYPES" in str(got), got


def test_a_shadowed_variable_takes_the_inner_lambda_type(session):
    # the inner x is a double: array_except(array(x), array(1)) is an array<double> either way
    code = "CAST(transform(array(1,2), x -> transform(array(2.5D), x -> array_except(array(x), array(1)))) AS STRING)"
    assert _run(session, code, "spark") == "[[[2.5]], [[2.5]]]"
