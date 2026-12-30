"""A PIVOT value with no rows gives NULL, count too, as Spark 3.5.3 answers it (WR-1158).

Spark pivots the grouped results (PivotFirst) when every aggregate gives an atomic value, so a value with no rows
in a group is NULL; DuckDB's PIVOT and the DataFrame pivot counted it as 0. Beside an aggregate that gives an
array (collect_list), Spark counts each value's rows with IF(...), and 0 stays. A cell with rows whose values
are all NULL still counts 0. Column names: a PIVOT with several aggregates without AS named x_count(a)_sum(a)
here (Spark: x_count(a), x_sum(a)), and one aggregate with AS named x_c (Spark: x)."""

from __future__ import annotations

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(scope="module")
def ns():
    namespace = Kernel().namespace
    exec("from pyspark.sql import functions as F", namespace)  # noqa: S102 - a fixed import
    return namespace


THREE = "VALUES (1, 'x', 1), (2, 'y', 3), (2, 'x', CAST(NULL AS INT)) AS t(k, g, a)"
TWO = "VALUES (1, 'x', 1), (2, 'y', 2) AS t(k, g, a)"


@pytest.mark.parametrize(
    ("query", "rows", "names"),
    [
        (
            (
                "SELECT * FROM (SELECT g, a FROM VALUES ('x', 1), ('x', 2), ('y', 3) AS t(g, a)) "
                "PIVOT (count(a) FOR g IN ('x', 'w'))"
            ),
            [(2, None)],
            ["x", "w"],
        ),
        (
            (
                f"SELECT * FROM (SELECT k, g, a FROM {THREE}) PIVOT (count(*) AS c, count(a) AS n, sum(a) AS s "
                "FOR g IN ('x', 'y')) ORDER BY k"
            ),
            [(1, 1, 1, 1, None, None, None), (2, 1, 0, None, 1, 1, 3)],
            ["k", "x_c", "x_n", "x_s", "y_c", "y_n", "y_s"],
        ),
        (
            (
                "SELECT * FROM (SELECT k, g FROM VALUES (1, 'x'), (2, 'y') AS t(k, g)) PIVOT (count(1) FOR g IN ('x', 'y')) "
                "ORDER BY k"
            ),
            [(1, 1, None), (2, None, 1)],
            ["k", "x", "y"],
        ),
        (
            (
                "SELECT * FROM (SELECT k, g, a FROM VALUES (1, 'x', 1), (2, 'y', 2), (2, 'y', 2), (2, 'x', NULL) "
                "AS t(k, g, a)) PIVOT (count(DISTINCT a) FOR g IN ('x', 'y')) ORDER BY k"
            ),
            [(1, 1, None), (2, 0, 1)],
            ["k", "x", "y"],
        ),
        (
            f"SELECT * FROM (SELECT k, g, a FROM {TWO}) PIVOT (count(a), sum(a) FOR g IN ('x', 'y')) ORDER BY k",
            [(1, 1, 1, None, None), (2, None, None, 1, 2)],
            ["k", "x_count(a)", "x_sum(a)", "y_count(a)", "y_sum(a)"],
        ),
        (
            (
                f"SELECT * FROM (SELECT k, g, a FROM {TWO}) PIVOT (count(a), collect_list(a) FOR g IN ('x', 'y')) "
                "ORDER BY k"
            ),
            [(1, 1, [1], 0, []), (2, 0, [], 1, [2])],
            ["k", "x_count(a)", "x_collect_list(a)", "y_count(a)", "y_collect_list(a)"],
        ),
        (
            (
                "SELECT * FROM (SELECT g, a FROM VALUES ('x', 1), ('y', 3) AS t(g, a)) "
                "PIVOT (count(a) AS c FOR g IN ('x' AS ex, 'w'))"
            ),
            [(1, None)],
            ["ex", "w"],
        ),
    ],
)
def test_a_pivot_value_with_no_rows_is_null_as_in_spark(ns, query, rows, names):
    frame = ns["spark"].sql(query)
    assert [tuple(row) for row in frame.collect()] == rows
    assert frame.columns == names
    assert all(
        kind == "bigint"
        for name, kind in frame.dtypes
        if "count" in name or name in ("x", "w", "ex")
    )


@pytest.mark.parametrize(
    ("aggregate", "rows", "names"),
    [
        ("count", [(1, 1, None, None), (2, 1, 1, None)], ["k", "x", "y", "w"]),
        ("count_a", [(1, 1, None, None), (2, 0, 1, None)], ["k", "x", "y", "w"]),
        (
            "two",
            [(1, 1, 1, None, None, None, None), (2, 0, None, 1, 2, None, None)],
            ["k", "x_n", "x_s", "y_n", "y_s", "w_n", "w_s"],
        ),
        ("distinct", [(1, 1, None, None), (2, 0, 1, None)], ["k", "x", "y", "w"]),
    ],
)
def test_the_dataframe_pivot_of_a_value_with_no_rows_is_null(
    ns, aggregate, rows, names
):
    F = ns["F"]
    df = ns["spark"].createDataFrame(
        [(1, "x", 1), (2, "y", 2), (2, "x", None)], "k int, g string, a int"
    )
    pivoted = df.groupBy("k").pivot("g", ["x", "y", "w"])
    frame = {
        "count": lambda: pivoted.count(),
        "count_a": lambda: pivoted.agg(F.count("a")),
        "two": lambda: pivoted.agg(F.count("a").alias("n"), F.sum("a").alias("s")),
        "distinct": lambda: pivoted.agg(F.countDistinct("a")),
    }[aggregate]().orderBy("k")
    assert [tuple(row) for row in frame.collect()] == rows
    assert frame.columns == names
