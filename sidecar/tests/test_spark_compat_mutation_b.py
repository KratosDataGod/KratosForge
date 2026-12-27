"""Mutation batch 800 (docs/quality/mutation/batch-800.md): F.percentile_approx takes a percentage of exactly
0.0 or 1.0, the ends of Spark's range, given alone or in a list (WR-371 refuses only what is
outside 0.0 to 1.0)."""
from __future__ import annotations

import importlib

import pytest

from fabric_desktop import spark_local


@pytest.fixture(scope="module")
def spark():
    spark_local._alias_pyspark()
    return spark_local.session()


def test_percentile_approx_takes_the_ends_of_the_range(spark):
    F = importlib.import_module("pyspark.sql.functions")
    df = spark.createDataFrame([(1,), (2,), (4,)], "n int")
    out = df.select(F.percentile_approx("n", 0.0).alias("lo"), F.percentile_approx("n", 1.0).alias("hi"),
                    F.percentile_approx("n", [0.0, 1.0]).alias("both"), F.percentile_approx("n", 0).alias("zero"))
    assert [tuple(r) for r in out.collect()] == [(1, 4, [1, 4], 1)]


def test_percentile_approx_still_refuses_just_past_the_ends(spark):
    F = importlib.import_module("pyspark.sql.functions")
    for p in (-0.01, 1.01, [0.0, -0.01]):
        with pytest.raises(ValueError, match=r"percentile_approx\(\)"):
            F.percentile_approx("n", p)
