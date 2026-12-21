"""The DataFrame decimal rules are cached on the expressions' text and the frame's types (WR-181). Whether the
frame's connection has __kf_decimal_op (WR-190) is in the key too: a frame on a connection without it, such as an
Academy lab's PySpark session, must not get a rewrite that calls it.
"""

from __future__ import annotations

from decimal import Decimal


def session(with_op: bool):
    from duckdb.experimental.spark.context import SparkContext
    from duckdb.experimental.spark.sql.session import SparkSession  # DuckDB's own: spark_local replaces the export

    from fabric_desktop import spark_decimals
    s = SparkSession(SparkContext("local"))  # its own new connection, which has no __kf_decimal_op
    if with_op:
        spark_decimals.register(s.conn)
    return s


def quotient(s):
    from duckdb.experimental.spark.sql import functions as F
    df = s.sql("SELECT CAST('10' AS DECIMAL(38,18)) AS x, CAST('3' AS DECIMAL(38,18)) AS y")
    q = df.select((F.col("x") / F.col("y")).alias("q"))
    return q.dtypes, q.collect()[0][0]


def test_a_frame_without_the_function_after_one_with_it_gets_its_own_rules():
    from fabric_desktop import spark_compat
    spark_compat.install()
    spark_compat._decimal_rules.cache_clear()
    expected = ([("q", "decimal(38,6)")], Decimal("3.333333"))
    assert quotient(session(with_op=True)) == expected
    assert quotient(session(with_op=False)) == expected  # a cached rewrite calling __kf_decimal_op would fail here
    assert quotient(session(with_op=True)) == expected


def test_the_key_holds_the_flag_not_the_connection():
    from fabric_desktop import spark_compat
    spark_compat._decimal_rules.cache_clear()
    texts, types = ("(x / y)",), (("x", "DECIMAL(38,18)"), ("y", "DECIMAL(38,18)"))
    with_op = spark_compat._decimal_rules(texts, types, True)
    without = spark_compat._decimal_rules(texts, types, False)
    assert "__kf_decimal_op" in with_op[0][0].lower()
    assert without[0] is None or "__kf_decimal_op" not in without[0][0].lower()
    assert spark_compat._decimal_rules.cache_info().currsize == 2
