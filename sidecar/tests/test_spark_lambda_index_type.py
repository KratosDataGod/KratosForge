"""transform's and filter's index argument is an int, as in Spark 3.5.3 (WR-1360).

DuckDB's lambda index is a BIGINT, so typeof(transform(array(1, 2), (x, i) -> i)) was array<bigint> here and
array<int> in Spark; arithmetic on the index wraps as an int does in Spark."""

from __future__ import annotations

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


def test_index_is_an_int(spark):
    row = spark.sql(
        "SELECT typeof(transform(array(1,2), (x, i) -> i)) a, transform(array(5,6), (x, i) -> x + i) b, "
        "typeof(transform(array(5,6), (x, i) -> x + i)) c, filter(array(1,2,3), (x, i) -> i > 0) d, "
        "typeof(transform(array(1L), (x, i) -> x * i)) e, transform(array(1,2), (x, i) -> i + 2147483647) f"
    ).collect()[0]
    assert tuple(row) == (
        "array<int>",
        [5, 7],
        "array<int>",
        [2, 3],
        "array<bigint>",
        [2147483647, -2147483648],
    )


def test_index_column_type(spark):
    assert spark.sql("SELECT transform(array('a', 'b'), (x, i) -> i) AS r").dtypes == [
        ("r", "array<int>")
    ]
