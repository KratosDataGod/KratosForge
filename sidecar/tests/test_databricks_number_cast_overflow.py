"""A CAST of a decimal, double or float to a whole number, as Spark casts it (WR-193).

Spark cuts each toward zero (Decimal.toLong, Java's d2i and d2l), where DuckDB's cast of a decimal rounded:
CAST(2.7 AS INT) was 3 in Spark SQL and Databricks SQL here. With ANSI on (Databricks SQL) a value past the
type's range stops with CAST_OVERFLOW, naming the value as Spark's toSQLValue does (1.0E20D, NaN, 3.0E9 for a
float, 99999.5BD); DuckDB's error named the rounded value and no class, and a float as a double. With ANSI off
(Spark SQL) a decimal past the range keeps its low bits, as a whole number does. The values and messages were
checked against Apache Spark 3.5.3 and 4.0.1 (pyspark, ANSI on and off); not run on Databricks.
"""

from __future__ import annotations

import pytest

from fabric_desktop.databricks_errors import overflow
from fabric_desktop.engines import local_sql as ls
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    s = ls.DuckDBAdapter().open_session(SessionConfig("nb"))
    yield s
    s.close()


def rows(session, query: str, dialect: str = "databricks") -> list:
    result = session.execute(CellRequest(query, "sql", dialect=dialect))
    assert result.status == "ok", result.outputs
    return result.outputs[-1]["rows"]


def stop(session, query: str) -> str:
    result = session.execute(CellRequest(query, "sql", dialect="databricks"))
    assert result.status == "error", result.outputs
    return result.outputs[-1]["evalue"]


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
def test_a_decimal_is_cut_toward_zero(session, dialect):
    query = ("SELECT CAST(2.7BD AS INT), CAST(-2.7BD AS INT), try_cast(2.7BD AS SMALLINT), CAST(x AS BIGINT) "
             "FROM VALUES (CAST(9.99 AS DECIMAL(5,2))), (CAST(-9.99 AS DECIMAL(5,2))) AS t(x)")
    assert rows(session, query, dialect) == [[2, -2, 2, 9], [2, -2, 2, -9]]


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
def test_a_double_or_float_in_range_is_cut_toward_zero(session, dialect):
    query = ("SELECT CAST(127.9D AS TINYINT), CAST(-128.9D AS TINYINT), CAST(2147483647.9D AS INT), "
             "CAST(-2147483648.9D AS INT), CAST(CAST(2.5 AS FLOAT) AS SMALLINT), CAST(-0.0D AS INT)")
    assert rows(session, query, dialect) == [[127, -128, 2147483647, -2147483648, 2, 0]]


def test_a_double_up_to_two_to_the_63_is_bigints_largest_as_java_saturates_it(session):
    query = "SELECT CAST(9.223372036854775807E18D AS BIGINT), CAST(-9.223372036854775808E18D AS BIGINT)"
    assert rows(session, query) == [[9223372036854775807, -9223372036854775808]]


@pytest.mark.parametrize(("query", "shown", "source", "to"), [
    ("SELECT CAST(128.0D AS TINYINT)", "128.0D", "DOUBLE", "TINYINT"),
    ("SELECT CAST(-129.0D AS TINYINT)", "-129.0D", "DOUBLE", "TINYINT"),
    ("SELECT CAST(2147483648.5D AS INT)", "2.1474836485E9D", "DOUBLE", "INT"),  # the value, not DuckDB's cut one
    ("SELECT CAST(1e19D AS BIGINT)", "1.0E19D", "DOUBLE", "BIGINT"),
    ("SELECT CAST(CAST('NaN' AS DOUBLE) AS SMALLINT)", "NaN", "DOUBLE", "SMALLINT"),
    ("SELECT CAST(CAST('-Infinity' AS DOUBLE) AS BIGINT)", "-Infinity", "DOUBLE", "BIGINT"),
    ("SELECT CAST(CAST(3e9 AS FLOAT) AS INT)", "3.0E9", "FLOAT", "INT"),
    # a float by its shortest digits, as Java's Float.toString writes it (DuckDB's text was 15000000512.0)
    ("SELECT CAST(CAST(1.5e10 AS FLOAT) AS INT)", "1.5E10", "FLOAT", "INT"),
    ("SELECT CAST(CAST(-2.2e9 AS FLOAT) AS INT)", "-2.2E9", "FLOAT", "INT"),
    ("SELECT CAST(CAST(1.2345679e20 AS FLOAT) AS BIGINT)", "1.2345679E20", "FLOAT", "BIGINT"),
    ("SELECT CAST(CAST('NaN' AS FLOAT) AS INT)", "NaN", "FLOAT", "INT"),
    ("SELECT CAST(99999.5BD AS SMALLINT)", "99999.5BD", "DECIMAL(6,1)", "SMALLINT"),
    ("SELECT CAST(CAST(1e30 AS DECIMAL(38,0)) AS BIGINT)", "1000000000000000000000000000000BD", "DECIMAL(38,0)",
     "BIGINT"),
    ("SELECT CAST(x AS INT) FROM VALUES (1.5BD), (1e12BD) AS t(x)", "1000000000000.0BD", "DECIMAL(14,1)", "INT"),
])
def test_past_the_range_stops_with_sparks_class_and_value(session, query, shown, source, to):
    assert stop(session, query) == overflow(shown, source, to)


def test_try_cast_past_the_range_is_null(session):
    query = ("SELECT try_cast(99999.5BD AS SMALLINT), try_cast(1e19D AS BIGINT), "
             "try_cast(CAST('NaN' AS DOUBLE) AS INT), try_cast(CAST(3e9 AS FLOAT) AS INT)")
    assert rows(session, query) == [[None, None, None, None]]


def test_spark_sql_keeps_a_decimals_low_bits_and_saturates_a_double(session):
    query = ("SELECT CAST(99999.5BD AS SMALLINT), CAST(CAST(1e30 AS DECIMAL(38,0)) AS BIGINT), CAST(1e19D AS BIGINT), "
             "CAST(CAST('NaN' AS DOUBLE) AS INT)")
    assert rows(session, query, "spark") == [[-31073, 5076944270305263616, 9223372036854775807, 0]]
