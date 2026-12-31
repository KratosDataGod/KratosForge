"""LATERAL VIEW [OUTER] posexplode of an array, as Spark 3.5.3 answers it (WR-1301).

OUTER of an empty or NULL array gives one row whose position is NULL too; here it was 0. The position is
Spark's int (here a bigint), and the view's name reads its columns (v.p)."""

from __future__ import annotations

import pytest

from fabric_desktop.notebook import Kernel

T = "VALUES (1, array(10, 20)), (2, array()), (3, CAST(NULL AS ARRAY<INT>)) AS t(id, xs)"


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


@pytest.mark.parametrize(
    ("query", "rows"),
    [
        (
            f"SELECT id, p, c FROM (SELECT * FROM {T}) LATERAL VIEW OUTER posexplode(xs) v AS p, c ORDER BY id, p",
            [(1, 0, 10), (1, 1, 20), (2, None, None), (3, None, None)],
        ),
        (
            f"SELECT id, p, c FROM (SELECT * FROM {T}) LATERAL VIEW posexplode(xs) v AS p, c ORDER BY id, p",
            [(1, 0, 10), (1, 1, 20)],
        ),
        (
            ("SELECT id, p, c FROM (SELECT * FROM VALUES (1, array(10, CAST(NULL AS INT))) AS t(id, xs)) "
            "LATERAL VIEW OUTER posexplode(xs) v AS p, c ORDER BY p"),
            [(1, 0, 10), (1, 1, None)],  # a NULL element keeps its position
        ),
        (
            f"SELECT id, v.p, v.c FROM (SELECT * FROM {T}) LATERAL VIEW OUTER posexplode(xs) v AS p, c ORDER BY id, p",
            [(1, 0, 10), (1, 1, 20), (2, None, None), (3, None, None)],
        ),
    ],
)
def test_lateral_view_posexplode_answers_as_spark(spark, query, rows):
    frame = spark.sql(query)
    assert [tuple(row) for row in frame.collect()] == rows
    assert frame.dtypes[1] == ("p", "int")


def test_a_map_still_gives_its_entries(spark):
    frame = spark.sql(
        "SELECT id, p, k, val FROM (SELECT 1 id, map() m UNION ALL SELECT 2, map('a', 1)) "
        "LATERAL VIEW OUTER posexplode(m) v AS p, k, val ORDER BY id"
    )
    assert [tuple(row) for row in frame.collect()] == [
        (1, None, None, None),
        (2, 0, "a", 1),
    ]
