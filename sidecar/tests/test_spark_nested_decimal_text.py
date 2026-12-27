"""Arrays, maps and structs holding decimals cast to STRING, written as Spark 3.5 writes them (WR-163).

Spark's ToStringBase (spark.sql.legacy.castComplexTypesToString.enabled off, its default) writes an array
as [a, b], a map as {k -> v}, a struct as {a, b} (its values only, no field names), a NULL inside one as
null, an empty array as [] and an empty map as {}, and each value inside as it casts on its own: a decimal
as Java's BigDecimal.toString with ANSI off ('0.5', '-6E-7') and toPlainString with ANSI on and in try_cast
('-0.0000006'). DuckDB wrote '[.5, NULL]', "{'a': .5}" and '{k=.5}'. A cast this PC can't type (a
DataFrame's Column.cast) is refused by name, not written as DuckDB writes it. Expected values worked out
from Spark 3.5.3's ToStringBase.scala, Cast.scala and Decimal.scala and Java's BigDecimal; not run against
a live Spark."""
from __future__ import annotations

from decimal import Decimal

import pytest

from fabric_desktop.engines.contract import CellRequest, SessionConfig
from fabric_desktop.engines.local_sql import DuckDBSession
from fabric_desktop.notebook import Kernel


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    session = Kernel().namespace["spark"]
    session.sql("SELECT CAST(0.5 AS DECIMAL(1,1)) h, CAST(-0.0000006 AS DECIMAL(7,7)) d, "
                "CAST(NULL AS DECIMAL(3,1)) n, CAST(0 AS DECIMAL(38,18)) z").createOrReplaceTempView("t")
    return session


# (Spark SQL, CAST(... AS STRING) with ANSI off, try_cast(... AS STRING))
CASES = [
    ("array(h, NULL)", "[0.5, null]", "[0.5, null]"),
    ("array(d)", "[-6E-7]", "[-0.0000006]"),
    ("array(z)", "[0E-18]", "[0.000000000000000000]"),
    ("array(h, d, n)", "[0.5000000, -6E-7, null]", "[0.5000000, -0.0000006, null]"),
    ("CAST(array() AS ARRAY<DECIMAL(2,1)>)", "[]", "[]"),
    ("array(array(h), NULL, array(d))", "[[0.5000000], null, [-6E-7]]", "[[0.5000000], null, [-0.0000006]]"),
    ("named_struct('a', h, 'b', 'x', 'c', n)", "{0.5, x, null}", "{0.5, x, null}"),
    ("named_struct('a', CAST(NULL AS STRUCT<x: DECIMAL(2,1)>))", "{null}", "{null}"),
    ("array(named_struct('a', d, 'b', array(h)), NULL)", "[{-6E-7, [0.5]}, null]", "[{-0.0000006, [0.5]}, null]"),
    ("map('k', h, 'm', n)", "{k -> 0.5, m -> null}", "{k -> 0.5, m -> null}"),
    ("map(h, d)", "{0.5 -> -6E-7}", "{0.5 -> -0.0000006}"),
    ("map(h, array(d))", "{0.5 -> [-6E-7]}", "{0.5 -> [-0.0000006]}"),
    ("CAST(map() AS MAP<STRING, DECIMAL(2,1)>)", "{}", "{}"),
    ("map_from_arrays(array('k'), array(h))", "{k -> 0.5}", "{k -> 0.5}"),
    ("named_struct('a', h, 'b', CAST(1e20 AS DOUBLE), 'c', true, 'd', DATE'2026-01-02')",
     "{0.5, 1.0E20, true, 2026-01-02}", "{0.5, 1.0E20, true, 2026-01-02}"),
]


def test_spark_sql_writes_nested_decimals_as_spark_does(spark):
    casts = ", ".join(f"CAST({value} AS STRING)" for value, _, _ in CASES)
    assert list(spark.sql(f"SELECT {casts} FROM t").collect()[0]) == [text for _, text, _ in CASES]
    tries = ", ".join(f"try_cast({value} AS STRING)" for value, _, _ in CASES)
    assert list(spark.sql(f"SELECT {tries} FROM t").collect()[0]) == [plain for _, _, plain in CASES]


def test_null_values_and_text_built_on_them(spark):
    row = spark.sql("SELECT CAST(CAST(NULL AS ARRAY<DECIMAL(3,1)>) AS STRING), "
                    "'v=' || CAST(array(h) AS STRING), length(CAST(array(d) AS STRING)), "
                    "typeof(CAST(array(h) AS STRING)), CAST(array(h) AS STRING) = '[0.5]' FROM t").collect()[0]
    assert tuple(row) == (None, "v=[0.5]", 7, "string", True)


def test_a_temp_view_column_is_typed(spark):
    frame = spark.createDataFrame([([Decimal("-0.0000006"), None], {"k": Decimal("0.5")})],
                                  "a array<decimal(7,7)>, m map<string, decimal(1,1)>")
    frame.createOrReplaceTempView("v")
    assert tuple(spark.sql("SELECT CAST(a AS STRING), CAST(m AS STRING) FROM v").collect()[0]) == \
        ("[-6E-7, null]", "{k -> 0.5}")


def test_a_higher_order_result_is_typed_and_a_frame_cast_too(spark):
    from pyspark.sql import functions as F
    # a higher-order function's result is typed from what it runs over (WR-392); answers are PySpark 3.5.5's
    for value, want in (("map_filter(map('k', h), (k, v) -> true)", "{k -> 0.5}"),
                        ("filter(array(h), x -> true)", "[0.5]"),
                        ("transform_values(map('k', d), (k, v) -> v)", "{k -> -6E-7}")):
        assert spark.sql(f"SELECT CAST({value} AS STRING) FROM t").collect()[0][0] == want
    # a DataFrame's Column.cast is typed from the frame (WR-165)
    frame = spark.createDataFrame([([Decimal("0.5")],)], "a array<decimal(1,1)>")
    assert frame.select(frame.a.cast("string")).collect()[0][0] == "[0.5]"
    assert frame.select(F.array(F.lit(1)).cast("string")).collect()[0][0] == "[1]"


def test_duckdb_engine_lanes():
    session = DuckDBSession(SessionConfig("nb"))
    try:
        query = ("SELECT CAST(array(CAST(-0.0000006 AS DECIMAL(7,7)), NULL) AS STRING) a, "
                 "CAST(map('k', CAST(0.5 AS DECIMAL(1,1))) AS STRING) m")
        rows = {}
        for dialect in ("spark", "databricks"):
            result = session.execute(CellRequest(query, language="sql", dialect=dialect))
            assert result.status == "ok", result.outputs[-1]
            rows[dialect] = result.outputs[-1]["rows"]
        # Databricks SQL runs with ANSI on: toPlainString
        assert rows == {"spark": [["[-6E-7, null]", "{k -> 0.5}"]], "databricks": [["[-0.0000006, null]", "{k -> 0.5}"]]}
    finally:
        session.close()
