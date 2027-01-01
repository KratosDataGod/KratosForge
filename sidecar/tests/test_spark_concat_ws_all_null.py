"""concat_ws over values that are all NULL gives '', as Spark 3.5.3 answers it (WR-1157).

DuckDB's ARRAY_TO_STRING of a list holding only NULLs is NULL, so concat_ws of NULL columns (or of an array of
NULLs, or a NULL array) answered NULL where Spark gives ''. A NULL separator still gives NULL."""

from __future__ import annotations

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(scope="module")
def ns():
    namespace = Kernel().namespace
    exec("from pyspark.sql import functions as F", namespace)  # noqa: S102 - a fixed import
    return namespace


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            "SELECT concat_ws('-', g, NULL, g) AS r FROM VALUES (CAST(NULL AS STRING)), ('a') AS t(g)",
            ["", "a-a"],
        ),
        (
            "SELECT concat_ws(',', s) AS r FROM VALUES (CAST(NULL AS STRING)) AS t(s)",
            [""],
        ),
        (
            (
                "SELECT concat_ws(',', a) AS r FROM VALUES (array(CAST(NULL AS STRING))), (CAST(NULL AS ARRAY<STRING>)), "
                "(array('x', NULL, 'y')) AS t(a)"
            ),
            ["", "", "x,y"],
        ),
        (
            "SELECT concat_ws(s, s) AS r FROM VALUES (CAST(NULL AS STRING)) AS t(s)",
            [None],
        ),
        (
            "SELECT concat_ws(',', 1.5D, NULL, s) AS r FROM VALUES (CAST(NULL AS STRING)) AS t(s)",
            ["1.5"],
        ),
        ("SELECT concat_ws('-', NULL, NULL) AS r", [""]),
    ],
)
def test_concat_ws_of_only_nulls_is_empty_text_as_in_spark(ns, query, expected):
    frame = ns["spark"].sql(query)
    assert [row[0] for row in frame.collect()] == expected
    assert frame.dtypes == [("r", "string")]


def test_the_dataframe_concat_ws_of_null_columns_is_empty_text(ns):
    F = ns["F"]
    frame = ns["spark"].createDataFrame(
        [(None, None), ("a", None)], "s string, t string"
    )
    assert [row[0] for row in frame.select(F.concat_ws("-", "s", "t")).collect()] == [
        "",
        "a",
    ]
