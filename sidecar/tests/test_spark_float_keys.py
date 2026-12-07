"""WR-173: a float or double key given back by GROUP BY, DISTINCT or dropDuplicates is 0.0 for -0.0, as Spark's
NormalizeFloatingNumbers gives it; DuckDB gave back -0.0 (2.0) or whichever row it met first (1.5.6), so its text was
'-0.0'. Found by the WR-171 differential. Expected values worked out from Spark 3.5.3's source; not run against a live
Spark."""
from __future__ import annotations

import math

import pytest

from fabric_desktop import sql


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    session = Kernel().namespace["spark"]
    session.sql("SELECT * FROM VALUES (-0.0D, 1, 'a', CAST('-0.0' AS FLOAT)), (0.0D, 2, 'b', CAST('0.0' AS FLOAT)), "
                "(CAST('NaN' AS DOUBLE), 3, 'c', NULL), (NULL, 4, 'd', NULL) AS t(f, i, s, r)").createOrReplaceTempView("v")
    return session


@pytest.mark.parametrize("query", [
    "SELECT f, count(*) FROM v GROUP BY f ORDER BY f",
    "SELECT f AS x, sum(i) FROM v GROUP BY 1 ORDER BY 1",
    "SELECT f AS x, sum(i) FROM v GROUP BY x ORDER BY 1",
    "SELECT DISTINCT f FROM v ORDER BY f",
    "SELECT f FROM v GROUP BY ROLLUP(f) ORDER BY f",
    "SELECT f, count(*) FROM v GROUP BY GROUPING SETS ((f), ()) ORDER BY f",
    "SELECT f, max(s) FROM v GROUP BY CUBE(f) ORDER BY f",
])
def test_a_double_key_given_back_is_0_for_minus_0(spark, query):
    keys = [row[0] for row in spark.sql(query).collect()]
    assert -0.0 in keys or 0.0 in keys
    assert all(math.copysign(1, k) == 1 for k in keys if k == 0)
    assert any(k is not None and math.isnan(k) for k in keys)  # NaN is left as it is


def test_a_float_key_keeps_its_type_and_names(spark):
    df = spark.sql("SELECT r, F, count(*) FROM (SELECT r, f AS F FROM v) GROUP BY r, F")
    assert df.columns == ["r", "F", "count(1)"] and df.dtypes[0][1] == "float"
    assert all(math.copysign(1, v) == 1 for row in df.collect() for v in row[:2] if v == 0)


def test_the_text_of_a_key_is_0_0(spark):
    assert [r[0] for r in spark.sql("SELECT CAST(f AS STRING) FROM (SELECT DISTINCT f FROM v) WHERE f = 0").collect()] \
        == ["0.0"]


def test_only_a_given_back_key_is_changed(spark):
    # a value that isn't a key, a join and a window partition keep -0.0, as in Spark
    assert math.copysign(1, spark.sql("SELECT min(f) FROM v WHERE i = 1").collect()[0][0]) == -1
    rows = spark.sql("SELECT a.f, b.i FROM v a JOIN v b ON a.f = b.f WHERE a.i = 1 ORDER BY b.i").collect()
    assert [(math.copysign(1, f), i) for f, i in rows] == [(-1, 1), (-1, 2)]
    assert math.copysign(1, spark.sql("SELECT f, count(*) OVER (PARTITION BY f) FROM v WHERE i = 1").collect()[0][0]) == -1


def test_a_text_key_is_left_as_it_is(spark):
    assert spark.sql("SELECT s FROM v GROUP BY s ORDER BY s").collect()[0][0] == "a"


def test_the_sql_editor_s_spark_sql():
    table = sql.run("SELECT f, count(*) AS n FROM VALUES (-0.0D), (0.0D) AS t(f) GROUP BY f")
    assert table.to_pylist() == [{"f": 0.0, "n": 2}] and math.copysign(1, table.column("f")[0].as_py()) == 1


def test_a_frame_s_keys(spark):
    from pyspark.sql import functions as F
    df = spark.table("v")
    zero = [
        df.groupBy("f").count(),
        df.groupBy("f", "s").agg(F.sum("i")),
        df.groupBy("r").sum("i"),
        df.groupBy("f").avg("i"),
        df.select("f").distinct(),
        df.dropDuplicates(["f"]),
        df.rollup("f").count(),
        df.groupBy(F.col("f")).count(),
    ]
    for frame in zero:
        keys = [row[0] for row in frame.collect()]
        assert 0.0 in keys and all(math.copysign(1, k) == 1 for k in keys if k == 0), frame.columns
    assert df.groupBy("f").count().columns == ["f", "count"]
    assert df.groupBy("r").sum("i").dtypes == [("r", "float"), ("sum(i)", "bigint")]


def test_a_table_made_just_before_the_query():
    # Security's read of #3668: a table created on the session's connection right before the query
    import math
    from fabric_desktop import spark_local
    session = spark_local.LocalSparkSession()
    session.conn.execute("CREATE TABLE fresh AS SELECT * FROM (VALUES (-0.0::DOUBLE, 1), (-0.0::DOUBLE, 2)) v(k, x)")
    rows = session.sql("select k, sum(x) s from fresh group by k").collect()
    assert [(math.copysign(1, r[0]), r[1]) for r in rows] == [(1, 3)]
    session.sql("CREATE TEMPORARY VIEW fresh_view AS SELECT -0.0D AS k")
    assert math.copysign(1, session.sql("SELECT DISTINCT k FROM fresh_view").collect()[0][0]) == 1


def test_union_all_keeps_its_rows_as_they_are(spark):
    # UNION ALL drops nothing, so Spark gives each row as it is: -0.0 stays
    rows = spark.sql("SELECT f FROM v WHERE i = 1 UNION ALL SELECT f FROM v WHERE i = 1").collect()
    assert [math.copysign(1, r[0]) for r in rows] == [-1, -1]
    joined = spark.sql("SELECT a.f FROM v a JOIN v b ON a.i = b.i WHERE a.i = 1 GROUP BY b.f, a.f").collect()
    assert [math.copysign(1, r[0]) for r in joined] == [1]


@pytest.mark.parametrize("query", [
    "SELECT f FROM neg GROUP BY neg.f",  # the key written qualified, the column bare (Second's review)
    "SELECT neg.f FROM neg GROUP BY f",
    "SELECT t.f FROM neg t GROUP BY t.f",
    "SELECT f AS x FROM neg GROUP BY neg.f",
    "SELECT f FROM neg UNION SELECT f FROM neg",  # a set operation that drops duplicates
    "SELECT f FROM neg INTERSECT SELECT f FROM neg",
    "SELECT f FROM neg EXCEPT SELECT 1D",
    "SELECT f FROM ((SELECT f FROM neg UNION ALL SELECT f FROM neg) EXCEPT SELECT 1D)",
])
def test_a_key_of_only_minus_0_is_0(spark, query):
    spark.sql("SELECT -0.0D AS f").createOrReplaceTempView("neg")
    assert [math.copysign(1, r[0]) for r in spark.sql(query).collect()] == [1]
