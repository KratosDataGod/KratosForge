"""WR-180: a struct or array key given back by GROUP BY or DISTINCT has its floats and doubles 0.0 for -0.0, field by
field and element by element, as Spark's NormalizeFloatingNumbers gives it (WR-173 did a plain float key). A NULL
struct or array stays NULL, and a NaN or NULL inside stays as it is. Expected values worked out from Spark 3.5.3's
source; not run against a live Spark."""
from __future__ import annotations

import math

import pytest
import sqlglot

from fabric_desktop.spark_float_keys import spark_float_keys
from tests.cpu_time import gc_paused


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


NEG = "CAST('-0.0' AS DOUBLE)"


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    session = Kernel().namespace["spark"]
    session.sql(
        f"SELECT named_struct('a', {NEG}, 'b', 1, 'c', 'x', 'In Name', named_struct('d', array(CAST('-0.0' AS FLOAT))))"
        f" AS s, array({NEG}, 1.5D, CAST('NaN' AS DOUBLE), NULL) AS l,"
        f" array(named_struct('e', {NEG})) AS ls, 1 AS n "
        "UNION ALL SELECT named_struct('a', 0.0D, 'b', 1, 'c', 'x', 'In Name', named_struct('d', array(CAST('0.0' AS FLOAT)))),"
        " array(0.0D, 1.5D, CAST('NaN' AS DOUBLE), NULL), array(named_struct('e', 0.0D)), 2 "
        "UNION ALL SELECT CAST(NULL AS STRUCT<a: DOUBLE, b: INT, c: STRING, `In Name`: STRUCT<d: ARRAY<FLOAT>>>),"
        " CAST(NULL AS ARRAY<DOUBLE>), CAST(NULL AS ARRAY<STRUCT<e: DOUBLE>>), 3").createOrReplaceTempView("w")
    return session


def _zeros(value):
    """Every 0 in ``value``, a Row, list or number, nested ones too."""
    if isinstance(value, (list, tuple)):
        return [z for v in value for z in _zeros(v)]
    return [value] if isinstance(value, float) and value == 0 else []


def _all_positive(rows):
    zeros = _zeros([list(r) for r in rows])
    return bool(zeros) and all(math.copysign(1, z) == 1 for z in zeros)


@pytest.mark.parametrize("query", [
    "SELECT s, count(*) FROM w GROUP BY s",
    "SELECT l, count(*) FROM w GROUP BY l",
    "SELECT ls FROM w GROUP BY ls",
    "SELECT DISTINCT s, l, ls FROM w",
    "SELECT s AS k FROM w GROUP BY 1",
    "SELECT s FROM w GROUP BY ROLLUP(s)",
    "SELECT l FROM w UNION SELECT l FROM w",
])
def test_the_floats_in_a_struct_or_array_key_are_0_for_minus_0(spark, query):
    rows = spark.sql(query).collect()
    assert _all_positive(rows)
    assert len([r for r in rows if r[0] is not None]) == 1  # -0.0 and 0.0 were already one key


def test_the_other_fields_names_and_types_stay_as_they_were(spark):
    df = spark.sql("SELECT s, l, count(*) FROM w GROUP BY s, l")
    assert df.columns == ["s", "l", "count(1)"]
    assert df.dtypes[:2] == spark.sql("SELECT s, l FROM w").dtypes[:2]
    row = [r for r in df.collect() if r[0] is not None][0]
    assert (row.s.b, row.s.c, row.s["In Name"].d) == (1, "x", [0.0])
    assert row.l[1] == 1.5 and math.isnan(row.l[2]) and row.l[3] is None  # NaN and NULL left as they are


def test_a_null_struct_or_array_key_stays_null(spark):
    rows = spark.sql("SELECT s, l, ls, count(*) FROM w GROUP BY s, l, ls").collect()
    assert [tuple(r[:3]) for r in rows if r[0] is None] == [(None, None, None)]


def test_a_struct_field_key_is_0_for_minus_0(spark):
    # qualify reads s.a as a new node: the mark that names it a key went on an alias first
    assert _all_positive(spark.sql("SELECT s.a FROM w WHERE n < 3 GROUP BY s.a").collect())
    assert _all_positive(spark.sql("SELECT DISTINCT s.`In Name`.d FROM w WHERE n < 3").collect())


def test_a_struct_or_array_with_no_float_and_a_non_key_are_left_alone(spark):
    con = spark.conn
    spark.sql("SELECT named_struct('b', 1) AS t, array(1) AS u, 1.0D AS x").createOrReplaceTempView("nofloat")
    for query in ["SELECT t, u FROM nofloat GROUP BY t, u", "SELECT DISTINCT t FROM nofloat"]:
        statement = sqlglot.parse_one(query, read="spark")
        assert spark_float_keys(statement.copy(), con).sql("spark") == statement.sql("spark")
    # an aggregate over a struct field is not a key: -0.0 stays
    assert math.copysign(1, spark.sql("SELECT min(s.a) FROM w WHERE n = 1").collect()[0][0]) == -1


def test_a_field_named_in_another_case_is_still_a_key(spark):
    # Spark reads field names case-insensitively; the struct given back keeps the names it was made with
    spark.sql(f"SELECT named_struct('A', {NEG}) AS s UNION ALL SELECT named_struct('A', 0.0D)").createOrReplaceTempView("c")
    assert _all_positive(spark.sql("SELECT s.a FROM c GROUP BY s.a").collect())
    df = spark.sql("SELECT DISTINCT S FROM C")
    assert _all_positive(df.collect()) and df.dtypes == [("S", "struct<A:double>")]


def test_the_dataframe_api_gives_its_struct_and_array_keys_back_the_same_way(spark):
    df = spark.table("w").where("n < 3")
    for out in [df.select("s", "l").distinct(), df.groupBy("s").count(), df.dropDuplicates(["l"]).select("l"),
                df.groupBy("ls").agg({"n": "max"})]:
        rows = out.collect()
        assert _all_positive(rows) and len(rows) == 1
    assert df.select("s").distinct().dtypes == df.select("s").dtypes  # names (In Name too) and types kept


def test_a_20_deep_struct_key_is_quick_and_a_computed_key_is_worked_out_once(spark):
    # A lambda per struct level made DuckDB 2's binding double with each level: 17 deep took 9 s. Only a
    # computed key is bound, once, at the top; inner levels are plain lookups. (Fifth's and Security's reviews of #3768)
    import time

    inner = f"named_struct('x', {NEG}, 'y', 1)"
    for _ in range(19):
        inner = f"named_struct('s', {inner}, 'y', 1)"
    with gc_paused():
        started = time.thread_time()  # DuckDB binds the query on this thread
        rows = spark.sql(f"SELECT k, count(*) FROM (SELECT {inner} AS k UNION ALL "
                         f"SELECT {inner.replace(NEG, '0.0D')}) GROUP BY k").collect()
        assert time.thread_time() - started < 10  # about 0.1 s; doubling per level would take minutes
    assert len(rows) == 1 and rows[0][1] == 2 and _all_positive(rows)
    spark.sql(f"SELECT {NEG} AS x").createOrReplaceTempView("t")
    statement = sqlglot.parse_one("SELECT DISTINCT named_struct('a', -x, 'b', x, 'c', 1) AS k FROM t", read="spark")
    rewritten = spark_float_keys(statement, spark.conn, None).sql("duckdb")
    assert rewritten.count("-x") == 1 and "kf_key_0" in rewritten  # bound once, not once per field


def test_a_deep_struct_of_structs_key_is_0_for_minus_0(spark):
    inner = f"named_struct('x', {NEG}, 'y', 1)"
    for _ in range(5):
        inner = f"named_struct('s', {inner}, 'y', 1)"
    rows = spark.sql(f"SELECT k, count(*) FROM (SELECT {inner} AS k UNION ALL "
                     f"SELECT {inner.replace(NEG, '0.0D')}) GROUP BY k").collect()
    assert len(rows) == 1 and rows[0][1] == 2 and _all_positive(rows)


@pytest.mark.parametrize("wrap", [
    "array(k)",                          # DOUBLE[]^n
    "named_struct('a', array(k), 'b', 1)",  # a struct of arrays
])
def test_a_deep_array_key_is_quick_and_left_as_it_is_past_six_lambdas(spark, wrap):
    # Each array level is a lambda, and DuckDB's binding time doubles with each nested one: DOUBLE[]^17 took 2 s
    # and a 20-deep struct of arrays ran out of memory (Fifth's and Security's reviews of #3768). Past 6 nested
    # lambdas the key isn't rewritten, so its -0.0 may stay, as before WR-180. Built through views, past the parser's depth limit.
    import time

    spark.sql(f"SELECT {NEG} AS k UNION ALL SELECT 0.0D").createOrReplaceTempView("deep0")
    for depth in range(1, 21):
        spark.sql(f"SELECT {wrap} AS k FROM deep{depth - 1}").createOrReplaceTempView(f"deep{depth}")
    with gc_paused():
        started = time.thread_time()  # DuckDB binds the query on this thread
        deep = spark.sql("SELECT k, count(*) FROM deep20 GROUP BY k").collect()
        assert time.thread_time() - started < 10  # milliseconds; doubling per level would run out of memory
    assert len(deep) == 1 and deep[0][1] == 2  # one key either way: DuckDB compares -0.0 and 0.0 as equal
    shallow = spark.sql("SELECT k, count(*) FROM deep6 GROUP BY k").collect()
    assert len(shallow) == 1 and _all_positive(shallow)
