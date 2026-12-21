"""A double or float cast to a decimal as Spark 3.5 casts it (WR-162). Spark's Cast reads the double through
Java's BigDecimal.valueOf, that is its Double.toString text ('1.005'), and rounds that half up to the type;
DuckDB's cast rounds the binary value (1.00499999...), so CAST(1.005D AS DECIMAL(10,2)) was 1.00 where Spark
gives 1.01. NaN and Infinity are NULL (BigDecimal throws NumberFormatException, which Spark's Cast turns into
NULL, ANSI on too); a value that doesn't fit is NULL, or NUMERIC_VALUE_OUT_OF_RANGE with ANSI on. Expected
values worked out from Spark 3.5.3's Cast.scala (castToDecimal) and Java's Double.toString; not run against a
live Spark."""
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


# (Spark SQL value, type, Spark's answer)
CASES = [("1.005D", "10,2", "1.01"), ("-1.005D", "10,2", "-1.01"), ("2.675D", "10,2", "2.68"), ("4.35D", "3,1", "4.4"),
         ("0.125D", "3,2", "0.13"), ("0.1F", "20,18", "0.100000001490116120"), ("1e-7D", "10,8", "0.00000010"),
         ("1e3", "5,0", "1000"), ("1.0E20D", "25,2", "100000000000000000000.00"), ("1e39D", "10,0", None),
         ("123.5D", "3,1", None), ("0.0D", "3,2", "0.00"), ("-0.0D", "3,2", "0.00"), ("5e-324D", "38,38", "0"),
         ("CAST('NaN' AS DOUBLE)", "3,1", None), ("CAST('Infinity' AS DOUBLE)", "3,1", None),
         ("CAST('-Infinity' AS FLOAT)", "3,1", None), ("CAST(NULL AS DOUBLE)", "3,1", None),
         ("1.7976931348623157E308D", "38,0", None), ("0.00012345D", "38,25", "0.0001234500000000000000000")]


def _want(v):
    return None if v is None else Decimal(v)


def test_spark_sql_casts_a_double_through_its_text(spark):
    query = ", ".join(f"CAST({v} AS DECIMAL({t}))" for v, t, _ in CASES)
    assert list(spark.sql(f"SELECT {query}").collect()[0]) == [_want(w) for _, _, w in CASES]
    query = ", ".join(f"try_cast({v} AS DECIMAL({t}))" for v, t, _ in CASES)
    assert list(spark.sql(f"SELECT {query}").collect()[0]) == [_want(w) for _, _, w in CASES]


def test_column_cast_of_double_and_float_columns(spark):
    from pyspark.sql.types import DecimalType
    frame = spark.createDataFrame([(1.005, 0.1), (2.675, 1.5), (float("nan"), float("inf")), (None, None)],
                                  "d double, f float")
    out = frame.select(frame.d.cast("decimal(10,2)"), frame.f.cast(DecimalType(20, 18)))
    assert out.dtypes == [("d", "decimal(10,2)"), ("f", "decimal(20,18)")]
    assert [tuple(r) for r in out.collect()] == [(Decimal("1.01"), Decimal("0.100000001490116120")),
                                                 (Decimal("2.68"), Decimal("1.500000000000000000")),
                                                 (None, None), (None, None)]
    frame.createOrReplaceTempView("t")
    assert [r[0] for r in spark.sql("SELECT CAST(d AS DECIMAL(10,2)) FROM t").collect()] == [
        Decimal("1.01"), Decimal("2.68"), None, None]


def test_spark_s_types_follow_a_double_cast_to_decimal(spark):
    out = spark.sql("SELECT CAST(1.005D AS DECIMAL(10,2)) + 1, CAST(d AS DECIMAL(7,7)) * 2 FROM VALUES (0.0000006D) "
                    "AS t(d)")
    assert [t for _, t in out.dtypes] == ["decimal(11,2)", "decimal(9,7)"]
    assert tuple(out.collect()[0]) == (Decimal("2.01"), Decimal("0.0000012"))


def test_decimal_and_integer_values_keep_duckdbs_cast(spark):
    row = spark.sql("SELECT CAST(1.005 AS DECIMAL(10,2)), CAST(7 AS DECIMAL(3,1)), CAST(-1.25 AS DECIMAL(2,1)), "
                    "CAST(true AS DECIMAL(2,1))").collect()[0]
    assert tuple(row) == (Decimal("1.01"), Decimal("7.0"), Decimal("-1.3"), Decimal("1.0"))


def test_zero_with_a_power_of_38_has_39_whole_digits(spark):
    # Decimal.fromString counts a zero's whole digits as precision minus scale: '0e38' is 1 - (-38) = 39
    row = spark.sql("SELECT CAST('0e38' AS DECIMAL(3,0)), CAST('0e37' AS DECIMAL(3,0))").collect()[0]
    assert tuple(row) == (None, Decimal("0"))


def _databricks_rows(query):
    from fabric_desktop.engines.local_sql import _databricks
    return duckdb.connect().sql(sql.duckdb_sql(_databricks(query)[-1])).fetchall()


def test_databricks_sql_casts_a_double_through_its_text():
    assert _databricks_rows("SELECT CAST(1.005D AS DECIMAL(10,2)), CAST(CAST('NaN' AS DOUBLE) AS DECIMAL(3,1)), "
                            "try_cast(123.5D AS DECIMAL(3,1)), CAST(0.1F AS DECIMAL(20,18))") == [
        (Decimal("1.01"), None, None, Decimal("0.100000001490116120"))]
    # the value before rounding, as toPlainString writes it (changePrecision leaves it as it was)
    for value, shown in (("123.5D", "123.5"), ("-99.96D", "-99.96"), ("1e39D", "1" + "0" * 39),
                         ("-1.5E40D", "-15" + "0" * 39)):
        with pytest.raises(duckdb.Error, match=r"\[NUMERIC_VALUE_OUT_OF_RANGE\] " + shown.replace(".", r"\.") +
                           r" cannot be represented as Decimal\(3, 1\)"):
            _databricks_rows(f"SELECT CAST({value} AS DECIMAL(3,1))")


def test_ceil_and_floor_to_places_read_a_double_or_text_as_spark_casts_it(spark):
    # RoundCeil and RoundFloor take a decimal: Spark casts a double to decimal(30, 15) and text to
    # decimal(38, 18) with its Cast, so through Double.toString and Java's BigDecimal
    out = spark.sql("SELECT ceil(1.0049999999999999D, 2), floor(-1.005D, 2), ceil('6E-7', 7), floor('6e-7', 2), "
                    "ceil(x, 1), floor(0.1F, 9), ceil(' 1.5E3 ', 0), floor('abc', 1) FROM VALUES (2.675D) AS t(x)")
    assert [t for _, t in out.dtypes] == ["decimal(18,2)", "decimal(18,2)", "decimal(28,7)", "decimal(23,2)",
                                          "decimal(17,1)", "decimal(15,7)", "decimal(21,0)", "decimal(22,1)"]
    assert tuple(out.collect()[0]) == (Decimal("1.01"), Decimal("-1.01"), Decimal("0.0000006"), Decimal("0.00"),
                                       Decimal("2.7"), Decimal("0.1000000"), Decimal("1500"), None)


def test_an_exponent_literal_is_a_double(spark):
    # 1.005E0 is a DOUBLE in Spark: read through its text, 1.01, where DuckDB's cast of the binary value gave 1.00
    row = spark.sql("SELECT CAST(1.005E0 AS DECIMAL(10,2)), CAST(-1.005E0 AS DECIMAL(10,2))").collect()[0]
    assert tuple(row) == (Decimal("1.01"), Decimal("-1.01"))


def test_ceil_and_floor_round_a_double_s_text_at_the_15th_place(spark):
    # ceil and floor to places cast a double to DECIMAL(30,15) first, through its text: 7.5060835597637805 half up
    # is 7.506083559763781 and 8.57164048519689 is 8.571640485196890, where DuckDB's cast of the binary values
    # gave 7.506083559763780 and 8.571640485196889
    spark.createDataFrame([(7.5060835597637805, 8.57164048519689)], "x double, y double").createOrReplaceTempView("e")
    row = spark.sql("SELECT ceil(x, 15), floor(-x, 15), ceil(y, 15), floor(-y, 15), ceil(8.57164048519689D, 15) "
                    "FROM e").collect()[0]
    assert tuple(row) == (Decimal("7.506083559763781"), Decimal("-7.506083559763781"), Decimal("8.571640485196890"),
                          Decimal("-8.571640485196890"), Decimal("8.571640485196890"))


def test_a_long_literal_is_bound_once(spark):
    # the cast names its value many times: a long text literal is read through one lambda argument, not copied
    from fabric_desktop import sql
    text = "1" * 50_000
    rewritten = sql.duckdb_sql(sql.parse(f"SELECT CAST('{text}' AS DECIMAL(10,2)) AS v", "spark")[0])
    assert rewritten.count(text) == 1
