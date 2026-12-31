"""Whole numbers written with Spark's L, S or Y suffix beside a decimal, as Spark 3.5.3 answers them (WR-1302).

Spark sizes a literal beside a decimal by its digits, suffix or not, so 7L is decimal(1, 0) and d / 7L is
decimal(14, 6). This PC read 7L as any bigint, decimal(20, 0), so the result came out too wide. A cast the query
writes, CAST(7 AS BIGINT), is still a bigint's decimal(20, 0) in Spark, and stays so here."""

from __future__ import annotations

from decimal import Decimal

import pytest

from fabric_desktop.notebook import Kernel

D = "CAST(100.01 AS DECIMAL(10,2))"


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


@pytest.mark.parametrize(
    ("expression", "value", "kind"),
    [
        (f"{D} / 7L", Decimal("14.287143"), "decimal(14,6)"),
        (f"3L + {D}", Decimal("103.01"), "decimal(11,2)"),
        (f"3L / {D}", Decimal("0.02999700030"), "decimal(14,11)"),
        (f"3L % {D}", Decimal("3.00"), "decimal(3,2)"),
        (f"{D} * 2L", Decimal("200.02"), "decimal(12,2)"),
        (f"{D} * 3S", Decimal("300.03"), "decimal(12,2)"),
        (f"{D} + 2Y", Decimal("102.01"), "decimal(11,2)"),
        (f"{D} - 123456789012L", Decimal("-123456788911.99"), "decimal(15,2)"),
        (f"-7L * {D}", Decimal("-700.07"), "decimal(12,2)"),
        (
            f"CAST(7 AS BIGINT) + {D}",
            Decimal("107.01"),
            "decimal(23,2)",
        ),  # a written cast keeps the bigint size
        (f"TRY_CAST(7 AS BIGINT) + {D}", Decimal("107.01"), "decimal(23,2)"),
    ],
)
def test_suffixed_literal_beside_a_decimal_is_sized_by_its_digits(
    spark, expression, value, kind
):
    row = spark.sql(f"SELECT {expression} AS r, typeof({expression}) AS t").collect()[0]
    assert (row.r, row.t) == (value, kind)


def test_suffixed_literal_over_a_decimal_column_keeps_spark_type_and_nulls(spark):
    df = spark.sql(
        "SELECT d / 7L AS r FROM VALUES (CAST(1.5 AS DECIMAL(10,2))), (NULL) AS t(d)"
    )
    assert df.dtypes == [("r", "decimal(14,6)")]
    assert [r.r for r in df.collect()] == [Decimal("0.214286"), None]


def test_negative_suffixed_literal_is_named_as_spark_names_it(spark):
    df = spark.sql(
        "SELECT -7L * d, 7L * d, -7L, -3S, -2Y FROM VALUES (CAST(1.5 AS DECIMAL(10,2))) AS t(d)"
    )
    assert df.dtypes == [
        ("(-7 * d)", "decimal(12,2)"),
        ("(7 * d)", "decimal(12,2)"),
        ("-7", "bigint"),
        ("-3", "smallint"),
        ("-2", "tinyint"),
    ]
    assert tuple(df.collect()[0]) == (Decimal("-10.50"), Decimal("10.50"), -7, -3, -2)
