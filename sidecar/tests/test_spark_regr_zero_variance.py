"""regr_slope and regr_r2 when a side has no spread, as Spark 3.5.3 answers them (WR-1159).

Spark's regr_slope(y, x) is NULL when x has no spread; DuckDB's is NaN. Spark's regr_r2(y, x) is NULL when y has
no spread and 1.0 when only x has none; DuckDB's were the other way round. A single row has no spread on either
side, so both are NULL."""

from __future__ import annotations

import math

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


CALLS = "regr_slope(y, x), regr_r2(y, x), regr_intercept(y, x), regr_sxx(y, x), regr_syy(y, x)"


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ("(1, 1), (2, 1)", (None, 1.0, None, 0.0, 0.5)),  # x has no spread
        ("(1, 1), (1, 2)", (0.0, None, 1.0, 0.5, 0.0)),  # y has no spread
        ("(1, 1)", (None, None, None, 0.0, 0.0)),  # one row
        (
            "(1, 1), (2, 3), (4, 2)",
            (0.5, 0.10714285714285716, 1.3333333333333335, 2.0, 4.666666666666666),
        ),
        ("(1, CAST(NULL AS INT))", (None, None, None, None, None)),  # no pair
    ],
)
def test_regr_slope_and_r2_with_no_spread_answer_as_spark(spark, rows, expected):
    got = tuple(spark.sql(f"SELECT {CALLS} FROM VALUES {rows} AS v(y, x)").collect()[0])
    assert all(isinstance(v, float) and not math.isnan(v) or v is None for v in got)
    assert (
        got == pytest.approx(expected, rel=1e-12)
        if None not in expected
        else got == expected
    )


def test_regr_slope_and_r2_over_a_window_and_with_a_filter(spark):
    frame = spark.sql(
        "SELECT k, regr_slope(y, x) OVER (PARTITION BY k) AS s, regr_r2(y, x) OVER (PARTITION BY k) AS r "
        "FROM VALUES (1, 1, 1), (1, 2, 1), (2, 1, 1), (2, 1, 2), (3, 1, 1), (3, 2, 3) AS v(k, y, x) ORDER BY k"
    )
    assert [tuple(row) for row in frame.collect()] == [
        (1, None, 1.0),
        (1, None, 1.0),
        (2, 0.0, None),
        (2, 0.0, None),
        (3, 0.5, 1.0),
        (3, 0.5, 1.0),
    ]
    filtered = spark.sql(
        "SELECT regr_slope(y, x) FILTER (WHERE y > 0) AS s FROM VALUES (1, 1), (2, 3), (4, 2) AS v(y, x)"
    )
    assert filtered.collect()[0][0] == pytest.approx(0.5)
    assert filtered.dtypes == [("s", "double")]
