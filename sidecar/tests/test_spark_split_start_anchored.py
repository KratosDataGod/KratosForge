"""split with a pattern anchored at the text's start, as Spark 3.5.3 answers it (WR-1309).

Java matches '^a' only at the start, so Spark splits off at most one part: split('aaa', '^a') is ['', 'aa'].
DuckDB 1.5.6, which the app ships, matched it again at each part's start and split at every character."""

from __future__ import annotations

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        ("split('aaa', '^a')", ["", "aa"]),
        ("split('aaa', '^a', 0)", ["", "aa"]),
        ("split('aaa', '^a', -1)", ["", "aa"]),
        ("split('aaa', '^a', 2)", ["", "aa"]),
        ("split('a', '^a')", ["", ""]),
        ("split('', '^a')", [""]),
        ("split('baa', '^a')", ["baa"]),
        ("split('aaab', '^a+')", ["", "b"]),
        ("split(NULL, '^a')", None),
    ],
)
def test_split_at_the_start_answers_as_spark(spark, call, expected):
    assert spark.sql(f"SELECT {call}").collect()[0][0] == expected


def test_split_at_the_start_over_a_column(spark):
    got = spark.sql(
        "SELECT split(s, '^[0-9]+') AS r FROM VALUES ('12ab3'), ('ab'), (NULL) AS t(s)"
    ).collect()
    assert [r.r for r in got] == [["", "ab3"], ["ab"], None]
