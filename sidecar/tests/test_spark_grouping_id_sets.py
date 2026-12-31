"""grouping_id() with no arguments in GROUPING SETS with a one-column set, as Spark 3.5.3 answers it (WR-1300).

grouping_id() is over every grouping column. A set of one column, (g), was read as another column beside g, so
GROUPING SETS ((g, a), (g), ()) gave 2 and 7 where Spark gives 1 and 3."""

from __future__ import annotations

import pytest

from fabric_desktop.notebook import Kernel

T = "VALUES ('p', 1, 10), ('p', 2, 20), ('q', 1, 30) AS t(g, a, v)"


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


@pytest.mark.parametrize(
    ("grouping", "expected"),
    [
        (
            "GROUPING SETS ((g, a), (g), ())",
            [
                ("p", 1, 0),
                ("p", 2, 0),
                ("q", 1, 0),
                ("p", None, 1),
                ("q", None, 1),
                (None, None, 3),
            ],
        ),
        (
            "CUBE (g, a)",
            [
                ("p", 1, 0),
                ("p", 2, 0),
                ("q", 1, 0),
                ("p", None, 1),
                ("q", None, 1),
                (None, 1, 2),
                (None, 2, 2),
                (None, None, 3),
            ],
        ),
        (
            "ROLLUP (g, a)",
            [
                ("p", 1, 0),
                ("p", 2, 0),
                ("q", 1, 0),
                ("p", None, 1),
                ("q", None, 1),
                (None, None, 3),
            ],
        ),
        (
            "GROUPING SETS ((g), (g, a))",
            [("p", 1, 0), ("p", 2, 0), ("q", 1, 0), ("p", None, 1), ("q", None, 1)],
        ),
        (
            "GROUPING SETS ((a), (g, a), (g))",  # the columns in order of first use: a, then g
            [
                ("p", 1, 0),
                ("p", 2, 0),
                ("q", 1, 0),
                (None, 1, 1),
                (None, 2, 1),
                ("p", None, 2),
                ("q", None, 2),
            ],
        ),
    ],
)
def test_grouping_id_with_no_arguments_answers_as_spark(spark, grouping, expected):
    frame = spark.sql(
        f"SELECT g, a, grouping_id() AS r FROM {T} GROUP BY {grouping} ORDER BY r, g, a"
    )
    assert [tuple(row) for row in frame.collect()] == expected
    assert frame.dtypes[2] == ("r", "bigint")
