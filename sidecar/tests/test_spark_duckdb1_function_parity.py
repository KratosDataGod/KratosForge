"""F functions answer as Spark on DuckDB 1.x as well as 2.0 (WR-1151).

DuckDB 1.x's own Spark functions differed from Spark: F.negative of a negative number gave a negative number (it was
abs(x) * -1) and widened a decimal; F.sqrt of a negative stopped (Spark: NaN); F.array_agg kept NULLs; F.char of a
negative or a fraction stopped; F.skewness of two rows was NULL (Spark 0.0); F.sign was a tinyint and the date parts
bigints (Spark: double and int); F.try_to_timestamp of a DATE didn't bind. DuckDB 1.5.6 is the engine the app ships,
so a notebook saw these. Every expected value and type below is what PySpark 3.5.3 gives (UTC session).
"""

from __future__ import annotations

import datetime
import decimal
import math

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(scope="module")
def frame():
    spark = Kernel().namespace["spark"]
    rows = [
        (
            1,
            2.675,
            decimal.Decimal("-1.250"),
            datetime.date(2024, 2, 29),
            datetime.datetime(2024, 3, 10, 1, 30, 15),
        ),
        (
            -7,
            -0.5,
            decimal.Decimal("3.005"),
            datetime.date(1999, 12, 31),
            datetime.datetime(1970, 1, 1),
        ),
        (None, None, None, None, None),
    ]
    return spark.createDataFrame(
        rows, "i int, d double, m decimal(10,3), dt date, ts timestamp"
    )


def _same(got, want):
    if isinstance(want, float) and math.isnan(want):
        return isinstance(got, float) and math.isnan(got)
    return got == want and type(got) is type(want)


NAN = float("nan")
CASES = [
    ("negative", "i", "int", [-1, 7, None]),
    ("negative", "d", "double", [-2.675, 0.5, None]),
    (
        "negative",
        "m",
        "decimal(10,3)",
        [decimal.Decimal("1.250"), decimal.Decimal("-3.005"), None],
    ),
    ("sqrt", "i", "double", [1.0, NAN, None]),
    ("sqrt", "d", "double", [1.6355427233796125, NAN, None]),
    ("sign", "i", "double", [1.0, -1.0, None]),
    ("signum", "m", "double", [-1.0, 1.0, None]),
    ("char", "i", "string", ["\x01", "", None]),
    ("char", "d", "string", ["\x02", "\x00", None]),
    ("char", "m", "string", ["", "\x03", None]),
    ("year", "dt", "int", [2024, 1999, None]),
    ("quarter", "dt", "int", [1, 4, None]),
    ("month", "dt", "int", [2, 12, None]),
    ("dayofmonth", "dt", "int", [29, 31, None]),
    ("dayofweek", "ts", "int", [1, 5, None]),
    ("dayofyear", "dt", "int", [60, 365, None]),
    ("weekday", "dt", "int", [3, 4, None]),
    ("weekofyear", "dt", "int", [9, 52, None]),
    ("hour", "ts", "int", [1, 0, None]),
    ("minute", "ts", "int", [30, 0, None]),
    ("second", "ts", "int", [15, 0, None]),
    ("unix_date", "dt", "int", [19782, 10956, None]),
]


@pytest.mark.parametrize(
    ("name", "column", "kind", "want"), CASES, ids=[f"{n}({c})" for n, c, _, _ in CASES]
)
def test_a_one_column_function_gives_sparks_value_and_type(
    frame, name, column, kind, want
):
    from pyspark.sql import functions as F

    result = frame.select(getattr(F, name)(column).alias("r"))
    assert result.dtypes[0][1] == kind
    got = [row[0] for row in result.collect()]
    assert all(_same(g, w) for g, w in zip(got, want, strict=True)), got


def test_negative_and_sqrt_of_an_expression(frame):
    from pyspark.sql import functions as F

    got = frame.select(
        F.negative(F.col("i") + 1).alias("n"), F.sqrt(F.col("d") * 2).alias("s")
    ).collect()
    assert [row.n for row in got] == [-2, 6, None]
    assert (
        math.isnan(got[1].s)
        and got[0].s == pytest.approx(2.3130067012440754)
        and got[2].s is None
    )


def test_char_of_a_literal_takes_the_whole_number_mod_256(frame):
    from pyspark.sql import functions as F

    row = (
        frame.limit(1)
        .select(F.char(F.lit(65)), F.char(F.lit(321.9)), F.char(F.lit(-1)))
        .collect()[0]
    )
    assert tuple(row) == ("A", "A", "")


def test_array_agg_skips_nulls_and_skewness_of_two_rows_is_zero(frame):
    from pyspark.sql import functions as F

    row = (
        frame.groupBy()
        .agg(F.array_agg("i").alias("a"), F.skewness("i").alias("k"))
        .collect()[0]
    )
    assert row.a == [1, -7]
    assert row.k == 0.0


def test_try_to_timestamp_of_a_date(frame):
    from pyspark.sql import functions as F

    got = [_naive(row[0]) for row in frame.select(F.try_to_timestamp("dt")).collect()]
    assert got == [
        datetime.datetime(2024, 2, 29),
        datetime.datetime(1999, 12, 31),
        None,
    ]


def _naive(value):
    return None if value is None else value.replace(tzinfo=None)
