"""Spark's comparisons and ordering of arrays, structs and maps on this PC, value-checked against Spark 3.5.3
(see spark_values.py) (WR-271).

``=``, ``<=>``, ``<``, ``BETWEEN``, ``IN``, ``ORDER BY``, ``GROUP BY``, ``DISTINCT``, ``min``/``max``,
``greatest``/``least``, ``array_sort``, ``sort_array``, ``array_max``/``array_min`` and ``array_position``
over arrays, structs and maps: element types that differ, NULL elements and fields, nested arrays, NaN and
-0.0. The queries are in tools/spark_value_cases/complex_order.txt, each answered by Spark 3.5.3 in
tests/fixtures/spark_3_5_3_complex_order.json. Every case answers as Spark does here, or stops where Spark
stops; what still differs is listed in docs/sql-compatibility.md."""

from __future__ import annotations

import duckdb
import pytest
from spark_values import check, load
from sqlglot.schema import MappingSchema

from fabric_desktop import spark_ordering, sql
from fabric_desktop.notebook import Kernel
from tests.cpu_time import gc_paused


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


def test_spark_comparisons_and_order_of_complex_values_answer_as_spark_3_5(spark):
    check(spark, load("complex_order"), [])


def _one(spark, query: str) -> object:
    return spark.sql(query).collect()[0][0]


def test_the_known_case_stops_by_name(spark):
    # array(1, 1.5) is an array<decimal(11,1)>, array(1.0, 1.5) an array<decimal(2,1)>: Spark has no one type
    with pytest.raises(ValueError, match=r"Spark stops on = between a array<decimal\(11,1\)> and a "
                                         r"array<decimal\(2,1\)>.*nothing ran. Cast one side"):
        _one(spark, "SELECT array(1, 1.5) = array(1.0, 1.5)")


@pytest.mark.parametrize("query, says", [
    ("SELECT map(1, 2) = map(1, 2)", r"Spark stops on `=` with a map<int, int>: it can't compare a map"),
    ("SELECT m FROM VALUES (map(1, 2)) AS t(m) ORDER BY m", r"Spark stops on ORDER BY .*can't order a map"),
    ("SELECT m FROM VALUES (map(1, 2)) AS t(m) GROUP BY m", r"Spark stops on GROUP BY .*can't group by a map"),
    ("SELECT DISTINCT m FROM VALUES (map(1, 2)) AS t(m)", r"Spark can't deduplicate a map.*the column m"),
    ("SELECT array_max(array(map(1, 2)))", r"Spark stops on array_max with a array<map<int, int>>"),
])
def test_a_map_is_refused_in_plain_english(spark, query: str, says: str):
    with pytest.raises(ValueError, match=says + r".*nothing ran.*map_entries"):
        _one(spark, query)


def test_a_table_column_is_typed_from_the_table():
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT [1, NULL] AS a, {'x': -0.0::DOUBLE} AS s, MAP([1], [2]) AS m")
    statement = sql.parse("SELECT a FROM t WHERE a < array(1, 0) ORDER BY s")[0]  # NULL is before 0
    out = sql.duckdb_sql(spark_ordering.spark_orderings(statement, con))
    assert con.execute(out).fetchall() == [([1, None],)]
    with pytest.raises(ValueError, match="no one type to compare in"):
        spark_ordering.spark_orderings(sql.parse("SELECT a = array(1.5) FROM t")[0], con)
    with pytest.raises(ValueError, match="can't group by a map"):
        spark_ordering.spark_orderings(sql.parse("SELECT m FROM t GROUP BY m")[0], con)


def test_a_comparison_whose_types_are_not_known_runs_as_it_did():
    # A function's result isn't typed here: nothing is refused for it (docs/sql-compatibility.md lists it).
    statement = sql.parse("SELECT array_distinct(a) = array(1.5) FROM t")[0]
    out = spark_ordering.spark_orderings(statement, None, MappingSchema({"t": {"a": "INTEGER[]"}}, dialect="duckdb"))
    assert "kf_o" not in sql.duckdb_sql(out)


def test_a_kf_name_in_a_rewritten_comparison_is_refused():
    with pytest.raises(ValueError, match="Names that start with kf_ are reserved"):
        statement = sql.parse("SELECT kf_x < array(1) FROM VALUES (array(1)) AS t(kf_x)")[0]
        spark_ordering.spark_orderings(statement, duckdb.connect())


def test_a_group_key_used_another_way_keeps_duckdbs_value():
    # x is grouped and also read inside a subquery: the normalized key couldn't be matched there, so it is left.
    statement = sql.parse("SELECT x, (SELECT x) FROM VALUES (-0.0D) AS t(x) GROUP BY x")[0]
    out = sql.duckdb_sql(spark_ordering.spark_orderings(statement, duckdb.connect()))
    assert "CAST(0 AS DOUBLE)" not in out


_SCHEMA = MappingSchema({"t": {"s": "STRUCT(x INTEGER[], y STRUCT(z DOUBLE))"}}, dialect="duckdb")


@pytest.mark.parametrize("call", ["greatest({0}, s)", "least(s, {0})", "sort_array(array({0}))[0]",
                                  "array_sort(array({0}, s))[0]", "array_max(array({0}, s))",
                                  "CASE WHEN {0} < s THEN s END", "named_struct('y', {0}) >= named_struct('y', s)"])
def test_nested_rewrites_grow_the_sql_linearly(call: str):
    sizes = []
    for depth in range(1, 6):
        expression = "s"
        for _ in range(depth):
            expression = call.format(expression)
        statement = sql.parse(f"SELECT {expression} AS v FROM t")[0]
        sizes.append(len(sql.duckdb_sql(spark_ordering.spark_orderings(statement, None, _SCHEMA))))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) <= 1.2 * min(steps), sizes
    assert sizes[0] > 400, sizes  # the key was written


def test_a_deep_struct_type_grows_the_key_linearly():
    sizes = []
    for depth in range(1, 6):
        kind = "INTEGER"
        for _ in range(depth):
            kind = f"STRUCT(f {kind}, g INTEGER[])"
        schema = MappingSchema({"t": {"s": kind}}, dialect="duckdb")
        statement = sql.parse("SELECT max(s) FROM t")[0]
        sizes.append(len(sql.duckdb_sql(spark_ordering.spark_orderings(statement, None, schema))))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) <= 1.2 * min(steps), sizes



def _stacked(spark, depth: int) -> None:
    """Views ord0..ord{depth}, each wrapping the last's i and d in an array, so a short query reads a type ``depth``
    levels deep; and wide0..wide{min(depth, 12)}, each doubling s into a struct of two, 2^k values wide.
    (Security's review of #3834: 22 s for max(i) at 18 deep, and Python's recursion limit for a wide s)"""
    if getattr(spark, "_kf_stacked", 0) >= depth:  # built once per module's session
        return
    spark.sql("SELECT * FROM VALUES (1, 1.5D) AS t(i, d)").createOrReplaceTempView("ord0")
    for k in range(1, depth + 1):
        spark.sql(f"SELECT array(i) AS i, array(d) AS d FROM ord{k - 1}").createOrReplaceTempView(f"ord{k}")
    spark.sql("SELECT named_struct('a', 1) AS s").createOrReplaceTempView("wide0")
    for k in range(1, min(depth, 12) + 1):
        spark.sql(f"SELECT named_struct('x', s, 'y', s) AS s FROM wide{k - 1}").createOrReplaceTempView(f"wide{k}")
    spark._kf_stacked = depth


@pytest.mark.parametrize("query", ["SELECT i FROM ord{k} ORDER BY i", "SELECT max(i) FROM ord{k}",
                                   "SELECT i < i FROM ord{k}", "SELECT d FROM ord{k} ORDER BY d DESC",
                                   "SELECT greatest(i, i) FROM ord{k}", "SELECT s FROM wide{w} ORDER BY s",
                                   "SELECT max(s) FROM wide{w}"])
def test_a_key_past_the_limits_is_refused_by_name_and_quickly(spark, query):
    import time

    _stacked(spark, 18)
    for k, w in ((9, 6), (14, 9), (18, 12)):
        with gc_paused():
            started = time.thread_time()  # translating happens on this thread
            with pytest.raises(ValueError, match="can't order as Spark does in a reasonable time, so nothing ran"):
                spark.sql(query.format(k=k, w=w)).collect()
            assert time.thread_time() - started < 5  # 22 s at 18 deep before; each level about doubled it


def test_a_cte_named_like_the_table_it_reads_still_orders_as_spark(spark):
    # a CTE's name hid the same-named table's array column, so the Spark key was skipped (Fourth's re-check of #3834)
    spark.sql("SELECT * FROM VALUES (array(1)), (array(CAST(NULL AS INT))), (array(0)) AS v(a)").createOrReplaceTempView(
        "cte_shadow")
    for query in ("SELECT a FROM cte_shadow ORDER BY a",
                  "WITH cte_shadow AS (SELECT * FROM cte_shadow) SELECT a FROM cte_shadow ORDER BY a"):
        assert [r[0] for r in spark.sql(query).collect()] == [[None], [0], [1]]  # Spark 3.5.3: NULL element first


@pytest.mark.parametrize("query", ["SELECT d FROM dwide16 GROUP BY d", "SELECT d FROM dwide16 ORDER BY d",
                                   "SELECT max(d) FROM dwide16"])
def test_a_wide_column_the_query_does_not_read_costs_one_catalog_read(spark, query):
    # a LIMIT 0 read of the view built the 2^16-field struct's type in Python: 4.3 s at 16 levels, doubling with
    # each (Security's review of #3834); one read of DuckDB's catalog is DuckDB binding the view once
    import time

    if not getattr(spark, "_kf_dwide", False):
        spark.sql("SELECT named_struct('a', 1) AS s, 1.5D AS d").createOrReplaceTempView("dwide0")
        for k in range(1, 17):
            spark.sql(f"SELECT named_struct('x', s, 'y', s) AS s, d FROM dwide{k - 1}").createOrReplaceTempView(
                f"dwide{k}")
        spark._kf_dwide = True
    with gc_paused():
        started = time.thread_time()  # translating happens on this thread
        assert [tuple(r) for r in spark.sql(query).collect()] == [(1.5,)]
        assert time.thread_time() - started < 2.5  # about 0.2 s here (0.4 s with GROUP BY's own -0.0 key)


@pytest.mark.parametrize("query", ["SELECT i FROM ord8 ORDER BY i", "SELECT max(i) FROM ord8",
                                   "SELECT s FROM wide5 ORDER BY s", "SELECT s, count(*) FROM wide9 GROUP BY s"])
def test_a_key_within_the_limits_still_runs(spark, query):
    # wide12 (4096 values) and dwide16 are in this session's catalog too: spark_float_keys read every struct type
    # there for any GROUP BY of a struct (about 10 s, and 276 s with dwide16), which crashed a Windows worker
    import time

    _stacked(spark, 18)
    with gc_paused():
        started = time.thread_time()  # translating happens on this thread
        assert len(spark.sql(query).collect()) == 1
        assert time.thread_time() - started < 5


def test_a_query_with_no_complex_or_floating_value_skips_the_typed_copy(spark, monkeypatch):
    # qualify and annotate_types took about a quarter of a plain query's translate time (Fourth's review of #3834)
    spark.sql("SELECT * FROM VALUES (1, 'a', 2), (2, 'b', 3) AS t(i, k, v)").createOrReplaceTempView("plain")
    spark.sql("SELECT * FROM VALUES (-0.0D, array(2)) AS t(d, a)").createOrReplaceTempView("floats")
    copies = []
    real = spark_ordering.qualify

    def counted(*args, **kwargs):
        copies.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(spark_ordering, "qualify", counted)

    def copied(query: str) -> bool:
        copies.clear()
        spark.sql(query).collect()
        return bool(copies)

    assert not copied("SELECT k, sum(v) FROM plain WHERE i > 0 GROUP BY k ORDER BY k")
    assert not copied("WITH c AS (SELECT k FROM plain) SELECT DISTINCT k FROM c ORDER BY k")
    for query in ("SELECT d, count(*) FROM floats GROUP BY d", "SELECT a FROM floats ORDER BY a",
                  "SELECT k FROM plain ORDER BY array(i)", "SELECT k FROM plain GROUP BY k, i / 2",
                  "SELECT max(CAST(i AS DOUBLE)) FROM plain"):
        assert copied(query), query
    rows = spark.sql("SELECT d, count(*) FROM floats GROUP BY d").collect()
    assert str(rows[0][0]) == "0.0"  # -0.0 is still grouped as 0.0, as Spark gives it
