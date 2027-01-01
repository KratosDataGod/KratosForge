"""Databricks SQL's conv and unbase64 with ANSI on (answers are PySpark 3.5.5's with spark.sql.ansi.enabled).

WR-1217: conv of a number past an unsigned 64-bit long gave all ones (18446744073709551615), as Spark does with
ANSI off; with ANSI on Spark stops with ARITHMETIC_OVERFLOW. unbase64 of text with no base64 in it ('***') stopped
with DuckDB's raw Conversion Error; Spark reads it as Spark SQL here already did (an empty binary), with ANSI on too."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, code, dialect):
    result = session.execute(CellRequest(f"SELECT {code}", "sql", dialect))
    return result, (result.outputs[-1] if result.outputs else {})


def _row(session, code, dialect):
    result, output = _run(session, code, dialect)
    assert result.status == "ok", output
    return [None if v is None else v.hex() if isinstance(v, (bytes, bytearray)) else str(v) for v in output["rows"][0]]


@pytest.mark.parametrize("code", [
    "conv('ffffffffffffffffff', 16, 10)",
    "conv('-ffffffffffffffffff', 16, 10)",
    "conv('18446744073709551616', 10, 16)",
    "conv('99999999999999999999', 10, -16)",
])
def test_conv_overflow_stops_in_databricks(session, code):
    result, output = _run(session, code, "databricks")
    assert result.status == "error"
    assert "[ARITHMETIC_OVERFLOW] Overflow in function conv()" in output["evalue"]
    assert "Conversion Error" not in output["evalue"]


@pytest.mark.parametrize("code, want", [
    ("conv('ffffffffffffffffff', 16, 10)", ["18446744073709551615"]),
    ("conv('-ffffffffffffffffff', 16, 10)", ["18446744073709551615"]),
    ("conv('18446744073709551616', 10, 16)", ["FFFFFFFFFFFFFFFF"]),
    ("conv('99999999999999999999', 10, -16)", ["-1"]),
])
def test_conv_overflow_saturates_in_spark_sql(session, code, want):
    assert _row(session, code, "spark") == want


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize("code, want", [
    (("conv('ffffffffffffffff', 16, 10), conv('-ffffffffffffffff', 16, 10), conv('ff', 16, 10), "
      "conv('-1', 10, -10), conv('18446744073709551615', 10, 16)"),
     ["18446744073709551615", "18446744073709551615", "255", "-1", "FFFFFFFFFFFFFFFF"]),
    ("conv('zz', 36, 2), conv(NULL, 10, 2), conv('12', 1, 10), conv(255, 10, 16), conv('1x', 10, 2)",
     ["10100001111", None, None, "FF", "1"]),
    ("hex(unbase64('***')), hex(unbase64('YQ==')), hex(unbase64('YQ')), hex(unbase64('')), unbase64(NULL)",
     ["", "61", "61", "", None]),
    ("hex(unbase64('YWJj!@#')), hex(unbase64('YW Jj')), hex(unbase64('YWI')), CAST(unbase64('YWJj') AS STRING)",
     ["616263", "616263", "6162", "abc"]),
    ("unbase64('***') = X'', hex(coalesce(unbase64('**'), X'00'))", ["True", ""]),
])
def test_conv_and_unbase64_as_spark(session, code, want, dialect):
    assert _row(session, code, dialect) == want


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize("code", ["unbase64('YQ=')", "unbase64('=')", "unbase64('YQ==YQ==')", "unbase64('a')"])
def test_unbase64_stops_where_spark_stops(session, code, dialect):
    result, output = _run(session, code, dialect)
    assert result.status == "error"
    assert "unbase64() stops on this text" in output["evalue"]


@pytest.mark.parametrize("function", ["conv({}, 16, 10)", "unbase64({})", "CAST(unbase64({}) AS STRING)"])
def test_nesting_grows_linearly(function):
    def size(depth):
        expression = "'ff'"
        for _ in range(depth):
            expression = function.format(expression)
        return len(local_sql._databricks(f"SELECT {expression}")[0].sql("duckdb"))
    step = size(8) - size(4)
    assert size(16) - size(8) <= 2 * step + 64
