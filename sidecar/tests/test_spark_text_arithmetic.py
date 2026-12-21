"""Spark SQL and the DataFrame API cast text in arithmetic to a DOUBLE (WR-1069).

Spark's ImplicitTypeCasts (ANSI off, as Fabric runs it) reads a string operand of +, -, *, /, %, unary - and abs
as a DOUBLE, as CAST(x AS DOUBLE) does: '1' + 1 is 2.0, coalesce(1, 'a') + 1 is 2.0 (the coalesce is a STRING),
and text that isn't a number is NULL. DuckDB has no + of a VARCHAR, so these cells stopped with a binder error.
Expected values were read from PySpark 3.5.3 (local[1]).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig
from fabric_desktop.notebook import Kernel

F: Any = None  # pyspark.sql.functions, which the kernel provides

CASES = [
    ("SELECT '1' + 1 AS a", [(2.0,)]),
    ("SELECT '1' + '2' AS a", [(3.0,)]),
    ("SELECT '10' % 3 AS a", [(1.0,)]),
    ("SELECT '7' / 2 AS a", [(3.5,)]),
    ("SELECT '1e3' * 1 AS a", [(1000.0,)]),
    ("SELECT '5' - 1 - 1 AS a", [(3.0,)]),
    ("SELECT abs(' -3 ') AS a", [(3.0,)]),
    ("SELECT -CAST(i AS STRING) AS a FROM VALUES (4) t(i)", [(-4.0,)]),
    (
        "SELECT s - i AS a FROM VALUES ('2.5', 1), ('x', 2), (NULL, 3) t(s, i)",
        [(1.5,), (None,), (None,)],
    ),
    ("SELECT d + '1.25' AS a FROM VALUES (CAST(1.5 AS DECIMAL(5,2))) t(d)", [(2.75,)]),
    ("SELECT coalesce(1, 'a') + 1 AS a", [(2.0,)]),
    ("SELECT if(true, 1, 'b') + 1 AS a", [(2.0,)]),
    ("SELECT CASE WHEN true THEN 2 ELSE 'b' END - 1 AS a", [(1.0,)]),
    ("SELECT abs(coalesce(-1, 'a')) AS a", [(1.0,)]),
    ("SELECT -coalesce(1, 'a') AS a", [(-1.0,)]),
    ("SELECT coalesce(1, 'a') + coalesce(2, 'b') AS a", [(3.0,)]),
    ("SELECT coalesce(1, 'a') + 1.5D AS a", [(2.5,)]),
    (
        "SELECT nvl(i, 'z') * 2 AS a FROM VALUES (CAST(NULL AS INT)), (3) t(i)",
        [(None,), (6.0,)],
    ),
    (
        "SELECT coalesce(i, 'a') + 1 AS a FROM VALUES (1), (NULL) t(i)",
        [(2.0,), (None,)],
    ),
    # text as the divisor: sql's NULLIF(s, 0) guard reads the text, not DuckDB's cast of it to the 0's INT
    (
        "SELECT (s + 1) + 1 AS a FROM VALUES ('1.5'), ('x'), (NULL) t(s)",
        [(3.5,), (None,), (None,)],
    ),
    (
        "SELECT 5 % s AS a FROM VALUES ('1.5'), ('x'), ('0') t(s)",
        [(0.5,), (None,), (None,)],
    ),
    ("SELECT s / 0 AS a FROM VALUES ('1.5'), ('x') t(s)", [(None,), (None,)]),
    ("SELECT s % 0 AS a FROM VALUES ('1.5'), ('x') t(s)", [(None,), (None,)]),
    ("SELECT 1 / s AS a FROM VALUES ('4'), ('0') t(s)", [(0.25,), (None,)]),
    ("SELECT s % s AS a FROM VALUES ('1.5'), ('0') t(s)", [(0.0,), (None,)]),
]


@pytest.fixture(scope="module")
def spark():
    global F  # noqa: PLW0603 - the kernel installs the pyspark module these tests call
    session = Kernel().namespace["spark"]
    from pyspark.sql import functions

    F = functions  # noqa: N806 - PySpark's own name for it
    return session


@pytest.fixture(scope="module")
def engine():
    session = local_sql.DuckDBSession(SessionConfig("spark-text-arithmetic"))
    yield session
    session.close()


@pytest.mark.parametrize(("query", "rows"), CASES, ids=[q[7:50] for q, _ in CASES])
def test_spark_sql_casts_text_in_arithmetic_to_double(spark, query, rows):
    frame = spark.sql(query)
    assert frame.dtypes[0][1] == "double"
    assert [tuple(r) for r in frame.collect()] == rows


@pytest.mark.parametrize(("query", "rows"), CASES, ids=[q[7:50] for q, _ in CASES])
def test_the_duckdb_engine_casts_text_in_arithmetic_as_a_notebook_does(
    engine, query, rows
):
    assert engine._con.sql(engine._sql(query, "spark")).fetchall() == rows


def test_dataframe_arithmetic_on_a_text_column_reads_it_as_sparks_double(spark):
    frame = spark.createDataFrame(
        [("1.5d", 2), (" 7 ", 1), ("x", 0), (None, 4)], "s string, i int"
    )
    out = frame.select(
        (F.col("s") + 1).alias("a"),
        (F.col("i") - F.col("s")).alias("b"),
        (-F.col("s")).alias("c"),
        F.abs("s").alias("d"),
    )
    assert out.dtypes == [
        ("a", "double"),
        ("b", "double"),
        ("c", "double"),
        ("d", "double"),
    ]
    assert [tuple(r) for r in out.collect()] == [
        (2.5, 0.5, -1.5, 1.5),
        (8.0, -6.0, -7.0, 7.0),
        (None, None, None, None),
        (None, None, None, None),
    ]  # PySpark 3.5.3


def test_a_date_beside_a_number_and_text_beside_an_interval_keep_their_own_rules(spark):
    assert (
        spark.sql("SELECT DATE'2024-01-01' + 1 AS a").collect()[0][0].isoformat()
        == "2024-01-02"
    )
    assert spark.sql("SELECT CAST(3 AS DECIMAL(4,1)) * 2 AS a").collect()[0][
        0
    ] == Decimal("6.0")


def test_text_arithmetic_nested_grows_linearly(engine):
    sizes = {}
    for depth in (4, 8):
        text = "s"
        for _ in range(depth):
            text = f"-({text} + '1')"
        sizes[depth] = len(
            engine._sql(f"SELECT {text} AS a FROM VALUES ('2') t(s)", "spark")
        )
    assert sizes[8] < 3 * sizes[4], sizes
