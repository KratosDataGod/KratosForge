"""WR-181: Spark's floor and ceil of a double are a BIGINT, NaN as 0 and past the range the nearest end
(sql._java_narrowed). The double was written four times in that rewrite, so each level of nesting made the SQL
four times longer: on DuckDB 2.0, which reads back a DataFrame column's text, Academy exercise C2's window
start (floor of unix_timestamp / 300) took most of the test's 300 s. It's now bound once."""
from __future__ import annotations

import time

import pytest

from fabric_desktop.spark_decimals import spark_decimal_columns
from tests.cpu_time import gc_paused


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


def _nested(depth: int, fn: str = "FLOOR") -> str:
    text = "x"
    for _ in range(depth):
        text = f"{fn}(CAST({text} AS DOUBLE) / 3)"
    return text


@pytest.mark.parametrize("fn", ["FLOOR", "CEIL"])
def test_nested_floor_and_ceil_of_a_double_grow_linearly(fn):
    sizes = [len(spark_decimal_columns([_nested(d, fn)], [("x", "DOUBLE")])[0][0]) for d in (1, 2, 8)]
    # each level adds the same: it was four times the level below (147,654 characters at 5 levels)
    assert sizes[2] - sizes[1] == 6 * (sizes[1] - sizes[0])
    with gc_paused():
        started = time.thread_time()  # CPU time on this thread: other suites sharing the CPU do not count
        spark_decimal_columns([_nested(40, fn)], [("x", "DOUBLE")])
        assert time.thread_time() - started < 10


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


def test_floor_and_ceil_of_a_double_are_still_spark_s(spark):
    from pyspark.sql import functions as F
    df = spark.sql("SELECT * FROM VALUES (-1.5D), (2.5D), (CAST('NaN' AS DOUBLE)), (1e300D), (-1e300D), (NULL) AS t(x)")
    want = [(-2, -1), (2, 3), (0, 0), (9223372036854775807,) * 2, (-9223372036854775808,) * 2, (None, None)]
    assert [tuple(r) for r in df.select(F.floor("x"), F.ceil("x")).collect()] == want
    assert [tuple(r) for r in spark.sql("SELECT floor(x), ceil(x) FROM VALUES (-1.5D), (2.5D), (CAST('NaN' AS DOUBLE)), "
                                        "(1e300D), (-1e300D), (NULL) AS t(x)").collect()] == want
    assert df.select(F.floor(F.floor(F.col("x") / 3) / 3)).dtypes == [("FLOOR((FLOOR((x / 3)) / 3))", "bigint")]
