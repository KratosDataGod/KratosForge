"""Text cast to a decimal as Spark 3.5 casts it (WR-158). Spark reads the text with Java's BigDecimal
(Decimal.fromString: trimmed, an exponent allowed, NULL past 38 whole digits) and rounds it half up to the
type, NULL when it doesn't fit (ANSI off). With ANSI on, as Databricks SQL's CAST runs, a value that doesn't
fit stops with NUMERIC_VALUE_OUT_OF_RANGE and text that isn't a number with CAST_INVALID_INPUT. DuckDB's
own cast read exponent text wrongly: '6E-7' as DECIMAL(7,7) was NULL and as DECIMAL(10,2) 0.01. Expected
values worked out from Spark 3.5.3's Decimal.scala and Java's BigDecimal; not run against a live Spark."""
from __future__ import annotations

from decimal import Decimal

import duckdb
import pytest

from fabric_desktop import sql
from fabric_desktop.notebook import Kernel
from tests.cpu_time import gc_paused


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    return Kernel().namespace["spark"]


TEXTS = ["6E-7", "6e-7", "1.5E3", "1E40", " -6E-7 ", "5E-3", "4.9E-3", "abc", "1.2345", "e5", "1e99999999999", "0E5",
         "1.e1", ".5e1", "9.99999e4", "1" * 38 + "e0", "1e-99999", "-0.00006E2", "+2.5E-1", "1E38", "1E37"]
# Spark's value for each text above, by type
EXPECTED = {
    (7, 7): ["0.0000006", "0.0000006", None, None, "-0.0000006", "0.0050000", "0.0049000", None, None, None, None,
             "0.0000000", None, None, None, None, "0.0000000", "-0.0060000", "0.2500000", None, None],
    (10, 2): ["0.00", "0.00", "1500.00", None, "0.00", "0.01", "0.00", None, "1.23", None, None, "0.00", "10.00",
              "5.00", "99999.90", None, "0.00", "-0.01", "0.25", None, None],
    (38, 0): ["0", "0", "1500", None, "0", "0", "0", None, "1", None, None, "0", "10", "5", "100000", "1" * 38, "0",
              "0", "0", None, "1" + "0" * 37],
    (5, 0): ["0", "0", "1500", None, "0", "0", "0", None, "1", None, None, "0", "10", "5", None, None, "0", "0", "0",
             None, None],
}


@pytest.fixture
def texts(spark):
    rows = ", ".join(f"({i}, '{t}')" for i, t in enumerate(TEXTS))
    spark.sql(f"SELECT * FROM VALUES {rows} AS t(i, s)").createOrReplaceTempView("t")


@pytest.mark.parametrize("target", sorted(EXPECTED), ids=lambda t: f"decimal({t[0]},{t[1]})")
def test_spark_sql_reads_text_with_an_exponent_exactly(spark, texts, target):
    out = spark.sql(f"SELECT CAST(s AS DECIMAL({target[0]},{target[1]})) FROM t ORDER BY i")
    assert out.dtypes[0][1] == f"decimal({target[0]},{target[1]})"
    got = [r[0] for r in out.collect()]
    want = [None if v is None else Decimal(v) for v in EXPECTED[target]]
    assert got == want


@pytest.mark.parametrize("target", sorted(EXPECTED), ids=lambda t: f"decimal({t[0]},{t[1]})")
def test_column_cast_reads_text_with_an_exponent_exactly(spark, target):
    from pyspark.sql.types import DecimalType
    frame = spark.createDataFrame([(t,) for t in TEXTS], "s string")
    for to in (f"decimal({target[0]},{target[1]})", f" DECIMAL( {target[0]} , {target[1]} ) ", DecimalType(*target)):
        out = frame.select(frame.s.cast(to))
        assert out.dtypes == [("s", f"decimal({target[0]},{target[1]})")]
        assert [r[0] for r in out.collect()] == [None if v is None else Decimal(v) for v in EXPECTED[target]]


def test_a_cast_to_decimal_without_its_size_is_decimal_10_0(spark):
    frame = spark.createDataFrame([("1.5E3",), ("6E-7",)], "s string")
    for to in ("decimal", "dec", "numeric(10)"):
        out = frame.select(frame.s.cast(to))
        assert out.dtypes[0][1] == "decimal(10,0)" and [r[0] for r in out.collect()] == [Decimal("1500"), Decimal("0")]
    assert spark.sql("SELECT CAST('1.5E3' AS DECIMAL)").collect()[0][0] == Decimal("1500")


def test_numbers_and_typed_values_keep_duckdbs_own_cast(spark):
    row = spark.sql("SELECT CAST(1.25D AS DECIMAL(3,1)), CAST(5 AS DECIMAL(3,1)), CAST(-2.5 AS DECIMAL(2,0)), "
                    "CAST(CAST('6E-7' AS DECIMAL(7,7)) AS DECIMAL(8,7)), try_cast('6E-7' AS DECIMAL(7,7))").collect()[0]
    assert tuple(row) == (Decimal("1.3"), Decimal("5.0"), Decimal("-3"), Decimal("0.0000006"), Decimal("0.0000006"))
    frame = spark.createDataFrame([(1.25, 5)], "d double, n int")
    assert tuple(frame.select(frame.d.cast("decimal(3,1)"), frame.n.cast("decimal(3,1)")).collect()[0]) == (
        Decimal("1.3"), Decimal("5.0"))


def test_spark_s_types_follow_a_text_cast_to_decimal(spark, texts):
    out = spark.sql("SELECT CAST(s AS DECIMAL(10,2)) + 1, CAST(s AS DECIMAL(7,7)) * 2 FROM t WHERE i = 0")
    assert [t for _, t in out.dtypes] == ["decimal(11,2)", "decimal(9,7)"]
    assert tuple(out.collect()[0]) == (Decimal("1.00"), Decimal("0.0000012"))


def test_decimal_targets_only_as_spark_reads_them():
    from sqlglot import exp

    def target(query):
        return sql._decimal_target(sql.parse(query)[0].find(exp.Cast, exp.TryCast).to)
    assert target("SELECT CAST(x AS DECIMAL(7, 7))") == (7, 7)
    assert target("SELECT CAST(x AS DECIMAL(9))") == (9, 0)
    assert target("SELECT CAST(x AS DECIMAL)") == (10, 0)
    assert sql._decimal_target(exp.DataType.build("DECIMAL(39, 0)")) is None
    assert sql._decimal_target(exp.DataType.build("DECIMAL(3, 4)")) is None
    assert sql._decimal_target(exp.DataType.build("DECIMAL(38, 38)")) == (38, 38)
    assert sql._may_be_text(exp.Literal.string("1")) and not sql._may_be_text(exp.Literal.number(1))
    assert not sql._may_be_text(exp.Neg(this=exp.Literal.number(1)))
    assert sql._may_be_text(exp.column("s"))
    assert not sql._may_be_text(exp.cast(exp.column("s"), "INT"))
    assert sql._may_be_text(exp.paren(exp.cast(exp.column("s"), "VARCHAR")))


def _databricks_rows(query):
    from fabric_desktop.engines.local_sql import _databricks
    return duckdb.connect().sql(sql.duckdb_sql(_databricks(query)[-1])).fetchall()


def test_databricks_sql_cast_stops_where_spark_s_ansi_cast_does():
    assert _databricks_rows("SELECT CAST('6E-7' AS DECIMAL(7,7)), CAST(' 1.5E3 ' AS DECIMAL(10,2)), CAST('5.' AS "
                            "DECIMAL(3,1))") == [(Decimal("0.0000006"), Decimal("1500.00"), Decimal("5.0"))]
    # the value as Spark read it (Decimal.toPlainString): no '+', no leading zeros, a 0 before the point
    for text, shown in ((" 1.5E3", "1500"), ("+0012.50", "12.50"), ("-.5e3", "-500"), ("123.456", "123.456"),
                        (".5e10", "5000000000"), ("1.5E1", "15"), ("-0012.50", "-12.50"), ("-.999", "-0.999")):
        with pytest.raises(duckdb.Error, match=r"\[NUMERIC_VALUE_OUT_OF_RANGE\] " + shown.replace(".", r"\.") +
                           r" cannot be represented as Decimal\(2, 2\)\. If necessary set \"spark\.sql\.ansi\.enabled\" "
                           r"to \"false\" to bypass this error, and return NULL instead\."):
            _databricks_rows(f"SELECT CAST('{text}' AS DECIMAL(2,2))")
    for text in ("1E40", "1E38", "1" * 39):
        with pytest.raises(duckdb.Error, match=r"\[NUMERIC_OUT_OF_SUPPORTED_RANGE\] The value " + text +
                           r" cannot be interpreted as a numeric since it has more than 38 digits\."):
            _databricks_rows(f"SELECT CAST('{text}' AS DECIMAL(3,1))")
    for text in ("abc", "e5", "1.2.3", "1e", "1e99999999999"):
        with pytest.raises(duckdb.Error, match=rf"\[CAST_INVALID_INPUT\] The value '{text}' of the type \"STRING\" "
                                               r"cannot be cast to \"DECIMAL\(3,1\)\" because it is malformed\."):
            _databricks_rows(f"SELECT CAST('{text}' AS DECIMAL(3,1))")
    assert _databricks_rows("SELECT CAST(NULL AS DECIMAL(3,1)), try_cast('abc' AS DECIMAL(3,1)), "
                            "try_cast('1E40' AS DECIMAL(3,1))") == [(None, None, None)]


def test_a_long_run_of_blanks_in_a_cast_type_is_read_in_linear_time():
    import time

    from fabric_desktop.spark_compat import _decimal_cast_target
    with gc_paused():
        start = time.thread_time()  # CPU time on this thread: other suites sharing the CPU do not count
        for text in ("decimal" + " " * 100_000 + "x", "decimal(" + " " * 100_000 + "x", " " * 100_000 + "decimal x",
                     "decimal(10," + " " * 100_000 + ")x"):
            assert _decimal_cast_target(text) is None
        assert time.thread_time() - start < 0.5
    assert _decimal_cast_target("  DECIMAL ( 7 , 2 )  ") == (7, 2) and _decimal_cast_target("numeric") == (10, 0)


def test_zero_and_scale_edges_as_java_reads_them(spark):
    # 0e39: precision 1 minus scale -39 is 40 whole digits, past fromString's 38; 1e-2147483648: Java's
    # BigDecimal stops with "Scale out of range" (its scale is an int), so Spark gives NULL
    texts = ["0e39", "0.0e38", "0e0", "-0E-5", "1e-2147483648", "1.5e-2147483647", "1e-2147483647", "1e2147483647",
             "0e" + str(2**31)]  # 0e then 2^31, built so the secret scan sees no hex token
    rows = ", ".join(f"({i}, '{t}')" for i, t in enumerate(texts))
    out = spark.sql(f"SELECT CAST(s AS DECIMAL(5,0)) FROM VALUES {rows} AS t(i, s) ORDER BY i").collect()
    assert [r[0] for r in out] == [None, Decimal("0"), Decimal("0"), Decimal("0"), None, None, Decimal("0"), None, None]
    row = spark.sql("SELECT CAST('1e-20' AS DECIMAL(38,30)), CAST('-1.5e-29' AS DECIMAL(38,30)), "
                    "CAST('5e-31' AS DECIMAL(38,30)), CAST('4.9e-31' AS DECIMAL(38,30))").collect()[0]
    assert tuple(row) == (Decimal("1E-20").quantize(Decimal("1E-30")), Decimal("-15E-30"), Decimal("1E-30"),
                          Decimal("0E-30"))


def test_a_column_that_isnt_text_keeps_duckdbs_cast(spark):
    row = spark.sql("SELECT CAST(b AS DECIMAL(3,1)), CAST(n AS DECIMAL(3,1)) FROM VALUES (true, 7) AS t(b, n)").collect()[0]
    assert tuple(row) == (Decimal("1.0"), Decimal("7.0"))


def test_databricks_sql_stops_on_zero_and_scale_edges():
    with pytest.raises(duckdb.Error, match=r"\[NUMERIC_OUT_OF_SUPPORTED_RANGE\] The value 0e39 cannot"):
        _databricks_rows("SELECT CAST('0e39' AS DECIMAL(3,1))")
    for text in ("1e-2147483648", "1.5e-2147483647"):
        with pytest.raises(duckdb.Error, match=rf"\[CAST_INVALID_INPUT\] The value '{text}' of the type"):
            _databricks_rows(f"SELECT CAST('{text}' AS DECIMAL(3,1))")
    assert _databricks_rows("SELECT CAST('0e0' AS DECIMAL(3,1)), CAST('1e-2147483647' AS DECIMAL(3,1)), "
                            "CAST('0.0e38' AS DECIMAL(3,1))") == [(Decimal("0.0"), Decimal("0.0"), Decimal("0.0"))]
