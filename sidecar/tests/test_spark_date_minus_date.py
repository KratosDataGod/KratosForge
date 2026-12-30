"""A date minus a date in Spark SQL, as Spark 3.5.3 answers it (WR-1303).

Spark's date - date is an interval of days (INTERVAL '30' DAY, a timedelta in Python); DuckDB's is a count of
days, so this PC answered 30. A cast of the difference to a whole number is still that count in Spark, and its
text is INTERVAL '30' DAY, so both keep their answers."""

from __future__ import annotations

import datetime as dt

import pytest

from fabric_desktop.notebook import Kernel

DAYS = dt.timedelta
ROWS = "VALUES (DATE'2024-01-31', DATE'2024-01-01'), (DATE'2024-03-01', DATE'2024-01-01'), (NULL, DATE'2024-01-01') AS t(d, e)"


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("SELECT DATE'2024-01-31' - DATE'2024-01-01'", DAYS(days=30)),
        ("SELECT DATE'2024-01-01' - DATE'2024-01-31'", DAYS(days=-30)),
        ("SELECT (DATE'2024-01-31' - DATE'2024-01-01') * 2", DAYS(days=60)),
        (
            "SELECT DATE'2024-01-01' + (DATE'2024-01-31' - DATE'2024-01-01')",
            dt.date(2024, 1, 31),
        ),
        (
            "SELECT CAST(DATE'2024-01-31' - DATE'2024-01-01' AS STRING)",
            "INTERVAL '30' DAY",
        ),
        ("SELECT CAST(DATE'2024-01-31' - DATE'2024-01-01' AS INT)", 30),
    ],
)
def test_date_minus_date_is_an_interval_of_days(spark, query, expected):
    assert spark.sql(query).collect()[0][0] == expected


def test_date_columns_minus_each_other_keep_nulls_and_name(spark):
    df = spark.sql(
        f"SELECT d - e, d - DATE'2024-01-01' AS r, CAST(d - e AS BIGINT) AS n FROM {ROWS}"
    )
    assert df.columns == ["(d - e)", "r", "n"]
    assert [tuple(r) for r in df.collect()] == [
        (DAYS(days=30), DAYS(days=30), 30),
        (DAYS(days=60), DAYS(days=60), 60),
        (None, None, None),
    ]


def test_date_difference_aggregates_and_compares_as_an_interval(spark):
    row = spark.sql(
        f"SELECT max(d - e) AS m, max(d - e) < INTERVAL 61 DAY AS c FROM {ROWS}"
    ).collect()[0]
    assert (row.m, row.c) == (DAYS(days=60), True)


def test_timestamp_minus_date_is_unchanged(spark):
    got = spark.sql(
        "SELECT TIMESTAMP'2024-01-02 06:00:00' - DATE'2024-01-01'"
    ).collect()[0][0]
    assert got == DAYS(days=1, hours=6)
