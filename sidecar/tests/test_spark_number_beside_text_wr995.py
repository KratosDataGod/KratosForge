"""WR-995: CASE, if, coalesce, nvl and array() with a number beside text that isn't a literal (a STRING column)
stopped with DuckDB's "Cannot mix values of type INTEGER and VARCHAR". Spark SQL (ANSI off) types them as text,
as a notebook's spark.sql does here; Databricks SQL (ANSI on) gives the text the number's type (a whole number
bigint, else double), so text that isn't one stops (CAST_INVALID_INPUT) where it is read. Spark SQL's
coalesce(i, 'x') was an int; it is text now too. Answers are PySpark 3.5.5's."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT CAST(0.1 AS FLOAT) AS f, 3 AS i, "
                                "CAST(0.1 AS DECIMAL(2,1)) AS d, '0.1' AS s", "sql", "spark"))
    yield session
    session.close()


def _run(session, code, dialect):
    result = session.execute(CellRequest(f"SELECT {code} AS a FROM t", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output["rows"][0][0]


@pytest.mark.parametrize("code, want", [
    ("coalesce(i, s)", "3"), ("typeof(coalesce(i, s))", "string"), ("coalesce(f, s)", "0.1"),
    ("typeof(coalesce(f, s))", "string"), ("coalesce(d, s)", "0.1"), ("typeof(coalesce(d, s))", "string"),
    ("CASE WHEN true THEN i ELSE s END", "3"), ("CASE WHEN true THEN f ELSE s END", "0.1"),
    ("if(true, i, s)", "3"), ("nvl(i, s)", "3"), ("coalesce(CAST(NULL AS INT), s)", "0.1"),
    ("coalesce(NULL, 'a', i)", "a"), ("CASE WHEN false THEN i ELSE 'x' END", "x"),
    ("CAST(array(i, s) AS STRING)", "[3, 0.1]"), ("typeof(array(i, s))", "array<string>"),
])
def test_spark_sql_number_beside_text_is_text(session, code, want):
    assert _run(session, code, "spark") == want


@pytest.mark.parametrize("code, want", [
    ("coalesce(i, s)", 3), ("typeof(coalesce(i, s))", "bigint"), ("coalesce(f, s)", 0.10000000149011612),
    ("typeof(coalesce(f, s))", "double"), ("typeof(coalesce(d, s))", "double"),
    ("CASE WHEN true THEN i ELSE s END", 3), ("if(true, i, s)", 3), ("nvl(i, s)", 3),
    ("coalesce(i, 'a')", 3), ("coalesce(i, '0.1')", 3), ("typeof(array(i, s))", "array<bigint>"),
    ("CAST(array(1, '2') AS STRING)", "[1, 2]"),
])
def test_databricks_number_beside_text_takes_the_number_type(session, code, want):
    assert _run(session, code, "databricks") == want


@pytest.mark.parametrize("code, value, to", [
    ("coalesce(CAST(NULL AS INT), s)", "0.1", "BIGINT"), ("coalesce(NULL, 'a', i)", "a", "BIGINT"),
    ("CASE WHEN false THEN i ELSE 'x' END", "x", "BIGINT"), ("CAST(array(i, s) AS STRING)", "0.1", "BIGINT"),
    ("CAST(array(1, '1.5') AS STRING)", "1.5", "BIGINT"),
])
def test_databricks_text_that_isnt_the_number_stops(session, code, value, to):
    got = _run(session, code, "databricks")
    assert isinstance(got, str) and f"[CAST_INVALID_INPUT] The value '{value}'" in got and f'"{to}"' in got, got


def _query(session, sql, dialect):
    result = session.execute(CellRequest(sql, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return [row[0] for row in output["rows"]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql, code", [
    ("SELECT 1 AS x UNION ALL SELECT array(1)", "INCOMPATIBLE_COLUMN_TYPE"),
    ("SELECT array(1) AS x UNION ALL SELECT 'a'", "INCOMPATIBLE_COLUMN_TYPE"),
    ("SELECT map(1, 2) AS x UNION ALL SELECT 1", "INCOMPATIBLE_COLUMN_TYPE"),
    ("SELECT named_struct('a', 1) AS x UNION ALL SELECT 1", "INCOMPATIBLE_COLUMN_TYPE"),
    ("SELECT 1 AS x INTERSECT SELECT array(1)", "INCOMPATIBLE_COLUMN_TYPE"),
    ("SELECT i AS x FROM t UNION ALL SELECT array(i) FROM t", "INCOMPATIBLE_COLUMN_TYPE"),
    ("SELECT coalesce(1, array(1))", "DATATYPE_MISMATCH"),
    ("SELECT CASE WHEN rand() > 2 THEN 1 ELSE array(1) END", "DATATYPE_MISMATCH"),
    ("SELECT coalesce(named_struct('a', 1), 'x')", "DATATYPE_MISMATCH"),
    ("SELECT CASE WHEN rand() > 2 THEN named_struct('a', 1) ELSE 'x' END", "DATATYPE_MISMATCH"),
    # nvl and a CASE with a map aren't reached by spark_coercion first: refused here in its words (Security)
    ("SELECT nvl(map(1, 2), 'x')", "[DATATYPE_MISMATCH.DATA_DIFF_TYPES]"),
    ("SELECT CASE WHEN true THEN map('a', 1) ELSE 2 END", "[DATATYPE_MISMATCH.DATA_DIFF_TYPES]"),
    ("SELECT nvl2(1, array(1), 2)", "[DATATYPE_MISMATCH.DATA_DIFF_TYPES]"),
])
def test_an_array_map_or_struct_beside_another_value_stops_as_spark(session, sql, code, dialect):
    # Spark has no common type for them; DuckDB stopped with its own "Conversion Error" on the UNION (Coverage)
    got = _query(session, sql, dialect)
    assert isinstance(got, str) and got.startswith("error") and code in got and "Conversion Error" not in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql, want", [
    ("SELECT array(1) AS x UNION ALL SELECT array(2)", ["[1]", "[2]"]),
    ("SELECT array(1) AS x UNION ALL SELECT NULL", ["[1]", None]),
    ("SELECT coalesce(array(1), NULL)", ["[1]"]),
])
def test_arrays_with_arrays_or_null_still_answer(session, sql, want, dialect):
    assert _query(session, sql, dialect) == want


def test_databricks_array_text_is_cast_once_to_the_type_of_them_all(session):
    # findWiderCommonType folds the text first ('2.5' with 3 is a bigint) but casts each value once, to the
    # type of them all (decimal with d): Spark answers [3.0, 2.5, 0.1], it doesn't stop on '2.5' (review)
    assert _run(session, "CAST(array(i, '2.5', d) AS STRING)", "databricks") == "[3.0, 2.5, 0.1]"
