"""A decimal written as text as Spark 3.5 writes it (WR-159, WR-160). With ANSI off (Spark's default, and
Fabric's) CAST(d AS STRING) is Decimal.toString, Java's BigDecimal.toString: a 0 before the point ('0.5'),
and an exponent once the first digit sits more than 6 places after the point ('-6E-7', '0E-18'). With ANSI
on (Databricks SQL) and in try_cast it is toPlainString ('-0.0000006'). DuckDB wrote '.5' and '-.0000006'
for a decimal whose precision equals its scale. The same text is what upper(d), length(d), d LIKE ... and
'x' || d read. Expected values worked out from Spark 3.5.3's Decimal.scala, ToStringBase.scala and Cast.scala
(ansiEnabled) and Java's BigDecimal; not run against a live Spark."""
from __future__ import annotations

from decimal import Decimal

import duckdb
import pytest

from fabric_desktop import sql
from fabric_desktop.notebook import Kernel


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    return Kernel().namespace["spark"]


# (value, type, BigDecimal.toString, BigDecimal.toPlainString)
CASES = [("0.5", "1,1", "0.5", "0.5"), ("-0.5", "1,1", "-0.5", "-0.5"), ("-0.0000006", "7,7", "-6E-7", "-0.0000006"),
         ("0", "2,2", "0.00", "0.00"), ("0", "38,18", "0E-18", "0.000000000000000000"),
         ("0", "7,7", "0E-7", "0.0000000"), ("0", "6,6", "0.000000", "0.000000"),
         ("0.000001", "6,6", "0.000001", "0.000001"), ("0.0000001", "7,7", "1E-7", "0.0000001"),
         ("0.0000123", "9,8", "0.00001230", "0.00001230"), ("0.00000123", "9,8", "0.00000123", "0.00000123"),
         ("-0.000000125", "9,9", "-1.25E-7", "-0.000000125"), ("0.05", "2,2", "0.05", "0.05"),
         ("-0.5", "38,38", "-0.5" + "0" * 37, "-0.5" + "0" * 37), ("0.5", "3,1", "0.5", "0.5"),
         ("-12.5", "3,1", "-12.5", "-12.5"), ("7", "1,0", "7", "7"), ("0", "1,0", "0", "0"),
         ("-0.25", "4,2", "-0.25", "-0.25"), ("12345678901234567890", "38,0", "12345678901234567890",
                                                 "12345678901234567890")]


def _sql_list(template):
    return ", ".join(template.format(v=v, t=t) for v, t, _, _ in CASES)


def test_spark_sql_cast_writes_java_s_text(spark):
    row = spark.sql(f"SELECT {_sql_list('CAST(CAST({v} AS DECIMAL({t})) AS STRING)')}").collect()[0]
    assert list(row) == [text for _, _, text, _ in CASES]


def test_try_cast_writes_plain_text(spark):
    row = spark.sql(f"SELECT {_sql_list('try_cast(CAST({v} AS DECIMAL({t})) AS STRING)')}").collect()[0]
    assert list(row) == [plain for _, _, _, plain in CASES]


def test_column_cast_and_concat_write_java_s_text(spark):
    from pyspark.sql import functions as F
    for value, size, text, _ in CASES:
        frame = spark.createDataFrame([(Decimal(value),)], f"d decimal({size})")
        assert frame.select(frame.d.cast("string")).collect()[0][0] == text
        assert frame.select(F.concat(F.lit("v="), frame.d.cast("string"))).collect()[0][0] == "v=" + text
        assert frame.select(F.upper(frame.d), F.length(frame.d)).collect()[0] == (text, len(text))
    frame = spark.createDataFrame([(Decimal("-0.5"),), (None,)], "d decimal(1,1)")
    assert [r[0] for r in frame.select(frame.d.cast("string")).collect()] == ["-0.5", None]
    frame.createOrReplaceTempView("d")
    assert [r[0] for r in spark.sql("SELECT 'v=' || d FROM d").collect()] == ["v=-0.5", None]


def test_text_functions_read_a_decimal_as_spark_writes_it(spark):
    spark.sql("SELECT CAST(-0.0000006 AS DECIMAL(7,7)) d, CAST(0.5 AS DECIMAL(1,1)) h, CAST(NULL AS DECIMAL(3,1)) n"
              ).createOrReplaceTempView("t")
    row = spark.sql("SELECT length(d), upper(h), substring(d, 1, 3), lpad(h, 5, '*'), instr(h, '0'), 'v' || d, "
                    "d LIKE '-6E%', h LIKE '0.%', h ILIKE '0.%', h RLIKE '^0[.]5$', d LIKE '-0%', "
                    "format_string('%s', d), trim(h), replace(h, '0', 'z'), n LIKE '%' FROM t").collect()[0]
    assert tuple(row) == (5, "0.5", "-6E", "**0.5", 1, "v-6E-7", True, True, True, True, False, "-6E-7", "0.5",
                          "z.5", None)


def test_other_types_keep_their_text_and_like(spark):
    row = spark.sql("SELECT CAST(0.5D AS STRING), CAST('.5' AS STRING), CAST(5 AS STRING), "
                    "CAST(CAST('2026-01-02' AS DATE) AS STRING), 'abc' LIKE 'a%', 12 LIKE '1%', 'a%' LIKE 'a!%' "
                    "ESCAPE '!', 'abc' NOT LIKE 'b%', 'abc' LIKE ANY ('z%', 'a%')").collect()[0]
    assert tuple(row) == ("0.5", ".5", "5", "2026-01-02", True, True, True, True, True)


def _databricks_rows(query):
    from fabric_desktop.engines.local_sql import _databricks
    return duckdb.connect().sql(sql.duckdb_sql(_databricks(query)[-1])).fetchall()


def test_databricks_sql_writes_plain_text():
    d = "CAST(-0.0000006 AS DECIMAL(7,7))"
    assert _databricks_rows(f"SELECT CAST({d} AS STRING), concat('a', {d}), upper({d}), length({d}), "
                            f"{d} LIKE '-0.%', try_cast({d} AS STRING), CAST(CAST(0 AS DECIMAL(38,18)) AS STRING)") == [
        ("-0.0000006", "a-0.0000006", "-0.0000006", 10, True, "-0.0000006", "0.000000000000000000")]
    # the lane's setting doesn't stay behind: Spark SQL after it writes Java's text again
    spark = Kernel().namespace["spark"]
    assert spark.sql(f"SELECT CAST({d} AS STRING)").collect()[0][0] == "-6E-7"


def test_an_array_of_decimals_isnt_read_as_one_decimal(spark):
    # TYPEOF of an array of decimals is 'DECIMAL(7,7)[]': only a scalar decimal is written as Java's text, so an
    # array keeps its own handling (a refusal by name in format_string and upper). Its cast to STRING is written
    # from its type (WR-163), Spark's [-6E-7]; it is never read as one decimal ('6E-8')
    text = spark.sql("SELECT CAST(array(CAST(-0.0000006 AS DECIMAL(7,7))) AS STRING)").collect()[0][0]
    assert text == "[-6E-7]"
    with pytest.raises(Exception, match="array, map or struct"):
        spark.sql("SELECT format_string('%s', array(CAST(12.5 AS DECIMAL(3,1))))").collect()
    # upper() refuses any binary, array, map, struct or interval argument by name (Spark text of values)
    with pytest.raises(Exception, match="upper\\(\\) reads text here.*array, map, struct"):
        spark.sql("SELECT upper(array(CAST(0.5 AS DECIMAL(1,1))))").collect()


def test_like_reads_spark_s_text_or_refuses_by_name(spark):
    spark.sql("SELECT 12 i, DATE'2026-01-02' dt, true b, CAST(NULL AS INT) n, 1.5D x, array(1, 2) a, "
              "named_struct('a', 1) st, TIMESTAMP'2026-01-02 03:04:05' ts").createOrReplaceTempView("k")
    row = spark.sql("SELECT i LIKE '1%', dt LIKE '2026-01%', b ILIKE 'T%', n LIKE '%', NULL LIKE '%', i RLIKE '^12$' "
                    "FROM k").collect()[0]
    assert tuple(row) == (True, True, True, None, None, True)
    # a double's text here isn't Java's (1e+20 against 1.0E20), and Spark doesn't take an array or struct: by name
    for subject, name in (("x", "like"), ("a", "like"), ("st", "ilike"), ("ts", "rlike"), ("CAST(1e20 AS DOUBLE)", "like")):
        operator = {"like": "LIKE", "ilike": "ILIKE", "rlike": "RLIKE"}[name]
        with pytest.raises(Exception, match=rf"{name} can't read this value here as Spark reads it as text"):
            spark.sql(f"SELECT {subject} {operator} '%' FROM k").collect()
