"""The DataFrame API's F.bround gives Spark's answer and type (WR-1061).

F.bround(col, n) was written as DuckDB's round_even(col, n). For a double that rounds the binary value, which
DuckDB 2.0.1 does exactly: 2.675 is stored a little below 2.675, so bround gave 2.67 where Spark, which rounds
the double's decimal text half even, gives 2.68 (a silent different answer). round_even also gave a DOUBLE for an
int or a decimal column, where Spark keeps an int an int and a decimal a decimal. F.bround now goes the way
spark.sql's bround does. The expected rows were read from PySpark 3.5.3 (local[1]); the property test models
Spark with Python's Decimal of the shortest text of the double, as Java's Double.toString is.
"""

from __future__ import annotations

import random
from typing import Any
from decimal import ROUND_HALF_EVEN, Decimal

import pytest

from fabric_desktop.notebook import Kernel

F: Any = None  # pyspark.sql.functions, which the kernel provides


@pytest.fixture(scope="module")
def spark():
    global F  # noqa: PLW0603 - the kernel installs the pyspark module these tests call
    session = Kernel().namespace["spark"]
    from pyspark.sql import functions

    F = functions  # noqa: N806 - PySpark's own name for it
    return session


@pytest.fixture(scope="module")
def frame(spark):
    return spark.createDataFrame(
        [
            (0.285, 25, Decimal("2.675"), 1.5, 2.5),
            (2.675, 35, Decimal("-0.125"), -2.5, None),
            (None, None, None, 1e30, 0.125),
        ],
        "a double, i int, d decimal(10,3), f float, e double",
    )


def test_bround_of_each_kind_of_column_answers_as_spark(frame):
    out = frame.select(
        F.bround("a", 2),
        F.bround("i", -1),
        F.bround("d", 2),
        F.bround("f", 0),
        F.bround("e"),
        F.bround("e", 1),
        F.bround(F.col("a") + F.col("e"), 1),
        F.bround(F.col("i") / 10, 0),
    )
    # Read from PySpark 3.5.3.
    assert out.dtypes == [
        ("bround(a, 2)", "double"),
        ("bround(i, -1)", "int"),
        ("bround(d, 2)", "decimal(10,2)"),
        ("bround(f, 0)", "float"),
        ("bround(e, 0)", "double"),
        ("bround(e, 1)", "double"),
        ("bround((a + e), 1)", "double"),
        ("bround((i / 10), 0)", "double"),
    ]
    assert [tuple(r) for r in out.collect()] == [
        (0.28, 20, Decimal("2.68"), 2.0, 2.0, 2.5, 2.8, 2.0),
        (2.68, 40, Decimal("-0.12"), -2.0, None, None, None, 4.0),
        (None, None, None, 1.0000000150474662e30, 0.0, 0.1, None, None),
    ]


def test_bround_inside_arithmetic_and_an_alias_keeps_sparks_value(frame):
    rows = frame.select(
        (F.bround("a", 2) + 1).alias("p"), F.bround("a", 2).alias("br")
    ).collect()
    assert [tuple(r) for r in rows] == [
        (1.28, 0.28),
        (3.68, 2.68),
        (None, None),
    ]  # PySpark 3.5.3


def test_bround_of_a_double_matches_sparks_half_even_of_its_text(spark):
    rng = random.Random(1061)
    values = [
        rng.randint(-(10**6), 10**6) / 10 ** rng.randint(0, 5) for _ in range(300)
    ]
    values += [k + 0.5 for k in range(-6, 6)] + [
        0.005 + k / 100 for k in range(0, 300, 7)
    ]
    frame = spark.createDataFrame([(v,) for v in values], "x double")
    for places in (0, 1, 2, 3, -1):
        got = [r[0] for r in frame.select(F.bround("x", places)).collect()]
        want = [
            float(
                Decimal(repr(v)).quantize(
                    Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN
                )
            )
            for v in values
        ]
        assert got == want, places


def test_bround_of_a_bround_rounds_each_step_as_spark(frame):
    # The outer call copies its argument, so each bround is read innermost first (Security on #4084).
    out = frame.select(
        F.bround(F.bround("a", 2), 2),
        F.bround(F.bround("a", 3), 2),
        F.bround(F.bround(F.bround("i", -1), -1), -2),
        F.bround(F.bround("d", 2), 1),
        F.bround(F.bround("a", 3) * 1, 2),
    )
    assert out.dtypes == [
        ("bround(bround(a, 2), 2)", "double"),
        ("bround(bround(a, 3), 2)", "double"),
        ("bround(bround(bround(i, -1), -1), -2)", "int"),
        ("bround(bround(d, 2), 1)", "decimal(10,1)"),
        ("bround((bround(a, 3) * 1), 2)", "double"),
    ]
    assert [tuple(r) for r in out.collect()] == [
        (0.28, 0.28, 0, Decimal("2.7"), 0.28),
        (2.68, 2.68, 0, Decimal("-0.1"), 2.68),
        (None, None, None, None, None),
    ]  # PySpark 3.5.3


def test_spark_sql_bround_of_a_bround_inside_arithmetic_answers_as_spark(spark):
    row = spark.sql(
        "SELECT bround(bround(d, 2), 2) AS a, bround(bround(d, 3) * 1, 2) AS b, "
        "round(bround(d, 3) + 0, 2) AS c FROM VALUES (2.675D) AS t(d)"
    ).collect()[0]
    assert tuple(row) == (2.68, 2.68, 2.68)


def test_nested_bround_grows_linearly_and_answers_as_spark(spark):
    """Each bround reads its argument once (Parallel and Fourth on #4084): the half-even CASE names it six
    times, so F.bround nested 12 deep took minutes on DuckDB 1.5.6 and wrote x 6^depth times."""
    from fabric_desktop.spark_decimals import spark_decimal_columns

    columns = [("d", "DOUBLE"), ("i", "INTEGER"), ("e", "DECIMAL(10,3)")]
    for name in ("d", "i", "e"):
        sizes = {}
        for depth in (4, 8):
            text = name
            for _ in range(depth):
                text = f"round_even({text}, 2)"
            written = spark_decimal_columns([text], columns)[0]
            assert written is not None, name
            sizes[depth] = len(written[0])
        assert sizes[8] < 3 * sizes[4], (name, sizes)
    frame = spark.createDataFrame(
        [(2.675, 25, Decimal("2.675"))], "d double, i int, e decimal(10,3)"
    )
    deep = [F.col(c) for c in ("d", "i", "e")]
    for _ in range(8):
        deep = [F.bround(c, 2) for c in deep]
    assert tuple(frame.select(*deep).collect()[0]) == (
        2.68,
        25,
        Decimal("2.68"),
    )  # PySpark 3.5.3
