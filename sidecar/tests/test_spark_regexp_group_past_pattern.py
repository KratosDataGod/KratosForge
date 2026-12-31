"""regexp_extract and regexp_extract_all asking for a group the pattern doesn't have, as Spark 3.5.3 answers
(WR-1361).

Spark stops only on a row that matches; a row that doesn't match is '' (regexp_extract_all: []), and NULL text
is NULL. This PC refused the whole query, even when no row matched."""

from __future__ import annotations

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


def test_no_match_answers_as_spark(spark):
    row = spark.sql(
        "SELECT regexp_extract_all('abc', '\\\\.') a, regexp_extract('abc', '\\\\.', 1) b, "
        "regexp_extract(NULL, '\\\\.', 1) c, regexp_extract_all(s, '[0-9]') d FROM VALUES ('xy') AS t(s)"
    ).collect()[0]
    assert tuple(row) == ([], "", None, [])


@pytest.mark.parametrize(
    "query",
    [
        "SELECT regexp_extract('a.c', '\\\\.', 1)",
        "SELECT regexp_extract_all('a.c', '\\\\.')",
        "SELECT regexp_extract(s, '[0-9]', 1) FROM VALUES ('ab'), ('a1') AS t(s)",
    ],
)
def test_a_matching_row_stops_as_in_spark(spark, query):
    with pytest.raises(
        Exception,
        match="asks for group 1, and the pattern has 0 groups, so it stopped where a row",
    ):
        spark.sql(query).collect()
