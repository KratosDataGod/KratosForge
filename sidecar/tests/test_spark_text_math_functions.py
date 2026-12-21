"""Text handed to a math function or a numeric aggregate is read as a number, as in Spark (WR-1152).

Spark casts a string argument of sin, sqrt, ln, exp, degrees, sign, isnan, sum, avg, stddev, variance, skewness,
kurtosis and F.product to a DOUBLE (ImplicitTypeCasts, ANSI off): ' 12.5 ' is 12.5 and 'x' is NULL. DuckDB has no
sin or sum of a VARCHAR, so the cell stopped with a binder error, and the rewrites that cast to a DOUBLE themselves
(sqrt, ln, sign, log) stopped on 'x'. A column read from a CSV file without a schema is all strings, so a notebook
meets this often. Every expected value is what PySpark 3.5.3 gives (fixtures/spark_text_math_functions.json).
"""

from __future__ import annotations

import json
import math
import pathlib

import pytest

from fabric_desktop.notebook import Kernel

SPARK = json.loads(
    (
        pathlib.Path(__file__).parent / "fixtures" / "spark_text_math_functions.json"
    ).read_text()
)
AGGREGATES = {"sum", "avg", "mean", "product", "stddev", "kurtosis", "sum_distinct"}


@pytest.fixture(scope="module")
def spark():
    session = Kernel().namespace["spark"]
    frame = session.createDataFrame(
        [("1.5",), (" 12.5 ",), ("x",), (None,), ("1e1",)], "s string"
    )
    frame.createOrReplaceTempView("kf_text_math")
    return session, frame


def _close(got, want):
    if want is None or isinstance(want, bool):
        return got is want or got == want and type(got) is type(want)
    return isinstance(got, float) and math.isclose(got, want, rel_tol=1e-12)


def _check(result, key):
    want = SPARK[key]
    assert result.dtypes[0][1] == want["type"], key
    got = [row[0] for row in result.collect()]
    assert len(got) == len(want["values"]) and all(
        _close(g, w) for g, w in zip(got, want["values"], strict=True)
    ), (key, got)


SQL_KEYS = sorted(k for k in SPARK if not k.startswith("F."))


@pytest.mark.parametrize("expression", SQL_KEYS)
def test_spark_sql_reads_text_as_a_number(spark, expression):
    session, _ = spark
    _check(session.sql(f"SELECT {expression} AS r FROM kf_text_math"), expression)


@pytest.mark.parametrize("name", sorted(k[2:] for k in SPARK if k.startswith("F.")))
def test_dataframe_function_reads_text_as_a_number(spark, name):
    from pyspark.sql import functions as F

    _, frame = spark
    call = getattr(F, name)("s").alias("r")
    _check(frame.agg(call) if name in AGGREGATES else frame.select(call), f"F.{name}")


def test_a_number_column_is_left_as_it_was(spark):
    session, _ = spark
    got = session.sql(
        "SELECT sqrt(n) AS r, sum(n) OVER () AS t FROM VALUES (4.0D), (9.0D) AS v(n)"
    ).collect()
    assert [(row.r, row.t) for row in got] == [(2.0, 13.0), (3.0, 13.0)]


def test_nested_calls_grow_linearly():
    from fabric_desktop.engines import local_sql
    from fabric_desktop.engines.contract import SessionConfig

    session = local_sql.DuckDBSession(SessionConfig("spark-text-math"))
    try:
        sizes = {}
        for depth in (4, 8):
            text = "s"
            for _ in range(depth):
                text = f"sqrt(ln({text}))"
            sizes[depth] = len(
                session._sql(f"SELECT {text} AS a FROM VALUES ('2') t(s)", "spark")
            )
    finally:
        session.close()
    assert sizes[8] < 3 * sizes[4], sizes
