"""Databricks SQL on the DuckDB engine stops a CAST that can't be made with Spark's error class (WR-175).

Databricks SQL runs with ANSI mode on. Spark 3.5's Cast stops text that isn't a value of the target type with
CAST_INVALID_INPUT (UTF8StringUtils, DateTimeUtils.stringToDateAnsi) and a number past the target's range with
CAST_OVERFLOW, naming the value as a SQL literal (QueryErrorsBase.toSQLValue: 1.0E20D, 3000000000L). DuckDB stops
on the same casts with its own conversion error, which the WR-171 differential found. The wording follows this
engine's own ANSI casts (sql.spark_integer_cast); not run on Databricks: UNVERIFIED there.
"""

from __future__ import annotations

import pytest

from fabric_desktop.databricks_errors import invalid_input, overflow, spark_cast_error
from fabric_desktop.engines import local_sql as ls
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    s = ls.DuckDBAdapter().open_session(SessionConfig("nb"))
    yield s
    s.close()


def stop(session, query: str, dialect: str = "databricks"):
    result = session.execute(CellRequest(query, "sql", dialect=dialect))
    assert result.status == "error", result.outputs
    return result.outputs[-1]["evalue"]


@pytest.mark.parametrize(("query", "expected"), [
    ("SELECT CAST('x' AS DOUBLE)", invalid_input("x", "DOUBLE")),
    ("SELECT CAST('x' AS FLOAT)", invalid_input("x", "FLOAT")),
    ("SELECT CAST('2' AS BOOLEAN)", invalid_input("2", "BOOLEAN")),
    ("SELECT CAST('1' AS DATE)", invalid_input("1", "DATE")),
    ("SELECT CAST('2024-02-30' AS DATE)", invalid_input("2024-02-30", "DATE")),
    ("SELECT CAST('x' AS TIMESTAMP)", invalid_input("x", "TIMESTAMP")),
    ("SELECT CAST('it''s' AS DOUBLE)", invalid_input("its", "DOUBLE")),  # Spark joins 'it' 's' into one string
    ("SELECT CAST(s AS DOUBLE) FROM VALUES ('1'), ('x') AS t(s)", invalid_input("x", "DOUBLE")),
    ("SELECT CAST('99999999999' AS INT)", invalid_input("99999999999", "INT")),  # text past the range
    ("SELECT CAST(1e20 AS INT)", overflow("1.0E20D", "DOUBLE", "INT")),
    ("SELECT CAST(CAST('1e40' AS DOUBLE) AS BIGINT)", overflow("1.0E40D", "DOUBLE", "BIGINT")),
    ("SELECT CAST(3000000000 AS INT)", overflow("3000000000L", "BIGINT", "INT")),
    ("SELECT CAST(CAST(300 AS INT) AS TINYINT)", overflow("300", "INT", "TINYINT")),
    ("SELECT CAST(CAST(100000 AS INT) AS SMALLINT)", overflow("100000", "INT", "SMALLINT")),
])
def test_a_databricks_sql_cast_stops_with_sparks_error_class(session, query, expected):
    assert stop(session, query) == expected


def test_the_class_names_the_case():
    assert invalid_input("x", "DOUBLE").startswith("[CAST_INVALID_INPUT] The value 'x' of the type \"STRING\" cannot "
                                                    "be cast to \"DOUBLE\" because it is malformed.")
    assert overflow("1.0E20D", "DOUBLE", "INT").startswith("[CAST_OVERFLOW] The value 1.0E20D of the type "
                                                           "\"DOUBLE\" cannot be cast to \"INT\" due to an overflow.")


@pytest.mark.parametrize("query", ["SELECT CAST('x' AS DOUBLE)", "SELECT CAST(1e20 AS INT)", "SELECT CAST('1' AS DATE)"])
def test_spark_sql_still_gives_null_or_saturates_with_ansi_off(session, query):
    result = session.execute(CellRequest(query, "sql", dialect="spark"))
    assert result.status == "ok"


def test_a_duckdb_cell_keeps_duckdbs_error(session):
    assert stop(session, "SELECT CAST('x' AS DOUBLE)", dialect="duckdb").startswith("Conversion Error")


@pytest.mark.parametrize("message", [
    "Conversion Error: Failed to cast decimal value 12346 to type INT8",  # DuckDB's rounded value isn't Spark's
    ("Conversion Error: Type FLOAT with value 15000000512.0 can't be cast because the value is out of range for the "
     "destination type INT32"),
    "Conversion Error: Could not convert string 'x' to UUID",
    ("Conversion Error: Type DOUBLE with value abc can't be cast because the value is out of range for the "
     "destination type INT32"),
    "Binder Error: something else",
    # Spark's double to float cast gives Infinity, so CAST_OVERFLOW would name an error Spark never raises
    ("Conversion Error: Type DOUBLE with value 1e+300 can't be cast because the value is out of range for the "
     "destination type FLOAT"),
])
def test_errors_it_doesnt_recognize_keep_duckdbs_text(message):
    assert spark_cast_error(message) is None


def test_duckdbs_source_column_is_left_out():
    message = "Conversion Error: Could not convert string 'x' to DOUBLE when casting from source column kf_cast"
    assert spark_cast_error(message) == invalid_input("x", "DOUBLE")


def test_only_the_first_line_is_read():
    message = "Conversion Error: Could not convert string 'x' to DOUBLE\n\nLINE 1: SELECT CAST('x' AS DOUBLE)"
    assert spark_cast_error(message) == invalid_input("x", "DOUBLE")


@pytest.mark.parametrize(("value", "shown"), [
    ("nan", "CAST('NaN' AS DOUBLE)"), ("inf", "CAST('Infinity' AS DOUBLE)"), ("-inf", "CAST('-Infinity' AS DOUBLE)"),
])
def test_nan_and_infinity_are_named_as_sparks_literals(value, shown):
    message = (f"Conversion Error: Type DOUBLE with value {value} can't be cast because the value is out of range "
               "for the destination type INT32")
    assert spark_cast_error(message) == overflow(shown, "DOUBLE", "INT")


def test_nan_to_int_in_a_cell(session):
    assert stop(session, "SELECT CAST(CAST('NaN' AS DOUBLE) AS INT)") == overflow("CAST('NaN' AS DOUBLE)", "DOUBLE", "INT")
