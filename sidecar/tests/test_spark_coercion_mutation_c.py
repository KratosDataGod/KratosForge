"""Kill tests for spark_coercion.py (docs/quality/mutation/batch-850.md).

Databricks SQL (ANSI on) refuses a call only where ANSI finds no one type for its values (WR-979). Its wider type
goes into arrays and maps: an array of decimals beside an array of doubles is an array of doubles, as Spark 3.5
answers with spark.sql.ansi.enabled true. Text takes the other value's type on either side, except beside an
array, a map or an interval. A call with a value of a type not known here (a struct) is left to DuckDB, which
widens STRUCT<a INT> and STRUCT<a BIGINT> as Spark does. Outside a lambda, a value sqlglot can't type
(map_from_arrays) is left as written too, so a map beside it keeps the decimal values DuckDB widens to.
"""

from __future__ import annotations

import pytest

from fabric_desktop import spark_coercion
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

DAY = ("interval", "dt", "DAY", "DAY")
INT = ("int", 3)


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, code: str):  # Databricks SQL
    result = session.execute(CellRequest(f"SELECT {code} AS a", "sql", "databricks"))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output.get("evalue")
    return output["rows"]


def test_text_takes_the_other_values_type_on_either_side():
    assert spark_coercion._ansi_wider(INT, ("string",)) == INT
    assert spark_coercion._ansi_wider(("string",), INT) == INT


def test_text_and_an_interval_have_no_type_on_either_side():
    assert spark_coercion._ansi_wider(DAY, ("string",)) is None
    assert spark_coercion._ansi_wider(("string",), DAY) is None


def test_maps_with_text_on_opposite_sides_have_one_type():
    maps = [("map", ("string",), INT), ("map", INT, ("string",))]
    assert spark_coercion._common(maps, spark_coercion._ansi_wider) == ("map", INT, INT)


def test_arrays_of_decimals_and_doubles_widen_inside():
    assert spark_coercion._ansi_wider(("array", ("dec", 2, 1)), ("array", ("double",))) == ("array", ("double",))


@pytest.mark.parametrize("code, want", [
    ("CAST(array(array(1.5), array(2.0D)) AS STRING)", "[[1.5], [2.0]]"),
    ("CAST(coalesce(array(1.5), array(2.0D)) AS STRING)", "[1.5]"),
])
def test_databricks_widens_arrays_of_decimals_and_doubles(session, code, want):
    assert _run(session, code) == [[want]]


def test_a_value_of_a_type_not_known_here_is_left_to_duckdb():
    structs = [("other", "STRUCT<a: INT>"), ("other", "STRUCT<a: BIGINT>")]
    spark_coercion._ansi_check("wider", "coalesce()", "DATA_DIFF_TYPES", structs)  # no Refused


@pytest.mark.parametrize("code", [
    "coalesce(CAST(NULL AS STRUCT<a: INT>), CAST(named_struct('a', 2) AS STRUCT<a: BIGINT>)).a",
    "array(CAST(named_struct('a', 1) AS STRUCT<a: INT>), CAST(named_struct('a', 2) AS STRUCT<a: BIGINT>))[1].a",
])
def test_databricks_widens_structs_of_two_int_types(session, code):
    assert _run(session, code) == [[2]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code, want", [
    ("CAST(array(map('a', 1), map_from_arrays(array('b'), array(2.5))) AS STRING)", "[{a -> 1.0}, {b -> 2.5}]"),
    ("CAST(array(map('a', 1), map_from_arrays(array('b'), array(0.1)))[1]['b'] * 3 AS STRING)", "0.3"),
])
def test_a_map_beside_a_call_typed_by_duckdb_keeps_its_decimal_values(session, dialect, code, want):
    # map<string,int> and map<string,decimal(2,1)> are map<string,decimal(11,1)> in Spark; outside a lambda a
    # value sqlglot can't type (map_from_arrays) is left as written, and DuckDB widens the two maps the same way
    result = session.execute(CellRequest(f"SELECT {code} AS a", "sql", dialect))
    assert result.status == "ok", result.outputs
    assert result.outputs[-1]["rows"] == [[want]]
