"""months_between counts each time of day in whole seconds, as Spark's MICROSECONDS.toSeconds cuts it (WR-937):
months_between(TIMESTAMP'2024-04-02 00:00:00.9', TIMESTAMP'2024-03-01 00:00:00') is 1.03225806 in Spark, where the
0.9 s gave 1.0322584. Expected values are Apache Spark 4.0.1's with the session time zone UTC (3.5.3 gives the same)."""

import pytest

CASES = [
    (
        "SELECT months_between(TIMESTAMP'2024-04-02 00:00:00.9', TIMESTAMP'2024-03-01 00:00:00')",
        1.03225806,
    ),
    (
        "SELECT months_between(TIMESTAMP'2024-04-02 00:00:00.9', TIMESTAMP'2024-03-01 00:00:00', false)",
        1.032258064516129,
    ),
    (
        "SELECT months_between(TIMESTAMP'2024-03-01 00:00:00', TIMESTAMP'2024-04-02 00:00:00.9')",
        -1.03225806,
    ),
    (
        "SELECT months_between(TIMESTAMP'2024-04-02 10:30:15.999999', TIMESTAMP'2024-03-05 23:59:59.5', false)",
        0.8850866188769415,
    ),
    (
        "SELECT months_between(TIMESTAMP'2024-04-02 00:00:00.5', TIMESTAMP'2024-03-01 00:00:00.7', false)",
        1.032258064516129,
    ),
    (
        "SELECT months_between(TIMESTAMP'1969-12-31 23:59:59.9', TIMESTAMP'1969-11-15 00:00:00.1', false)",
        1.5483867234169653,
    ),
    (
        "SELECT months_between(DATE'2024-04-02', TIMESTAMP'2024-03-01 12:00:00.25')",
        1.01612903,
    ),
    ("SELECT months_between('2024-04-02 06:00:00.75', '2024-03-01')", 1.04032258),
    (
        "SELECT months_between(TIMESTAMP'2024-03-31 10:00:00.5', TIMESTAMP'2024-02-29 01:00:00')",
        1.0,
    ),
]


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture(scope="module")
def ns():
    from fabric_desktop.notebook import Kernel

    namespace = Kernel().namespace
    exec("from pyspark.sql import functions as F", namespace)  # noqa: S102 - a fixed import
    namespace["spark"].conf.set("spark.sql.session.timeZone", "UTC")
    return namespace


@pytest.mark.parametrize(("query", "expected"), CASES, ids=[q[7:70] for q, _ in CASES])
def test_spark_sql_as_spark(ns, query, expected):
    assert ns["spark"].sql(query).collect()[0][0] == expected


def test_the_dataframe_function_too(ns):
    df = ns["spark"].sql(
        "SELECT TIMESTAMP'2024-04-02 00:00:00.9' a, TIMESTAMP'2024-03-01 00:00:00' b"
    )
    assert df.select(ns["F"].months_between("a", "b")).collect()[0][0] == 1.03225806
