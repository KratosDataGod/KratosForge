"""ceil and floor as Spark 3.5 types them (WR-156). Without places, F.ceil and F.floor of a double, float,
whole number or text are a BIGINT (Ceil, Floor: math.ceil(d).toLong), and of a decimal(p, s) a decimal(p - s
+ 1, 0). To places, ceil(x, n) and floor(x, n) are RoundCeil and RoundFloor, which take a decimal: Spark
casts a number to DecimalType.forType of its type and text to decimal(38, 18), NULL when it doesn't fit,
then types the result by RoundBase's rule. PySpark 3.5's F.ceil takes no places: they are written in
F.expr, selectExpr or spark.sql. Expected types and values worked out from Spark 3.5.3's
mathExpressions.scala and TypeCoercion.scala; not run against a live Spark."""
from __future__ import annotations

import math
from decimal import Decimal

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    return Kernel().namespace["spark"]


@pytest.fixture
def frame(spark):
    df = spark.sql("SELECT * FROM VALUES (-1.25D, CAST(1.25 AS FLOAT), 123L, 7, CAST(7 AS TINYINT), '2.55', 1e20D, "
                   "CAST('NaN' AS DOUBLE), CAST(1.250 AS DECIMAL(4,3))), "
                   "(NULL, NULL, NULL, NULL, NULL, 'abc', NULL, NULL, NULL) AS t(d, f, b, i, t, s, big, nan, m)")
    df.createOrReplaceTempView("t")
    return df


def F():  # noqa: N802 - PySpark's own name for the module
    from pyspark.sql import functions
    return functions


def test_f_ceil_and_floor_without_places_are_a_bigint_or_a_whole_decimal(frame):
    out = frame.select(F().ceil("d"), F().floor("d"), F().ceil("f"), F().floor("b"), F().ceil("i"), F().floor("t"),
                       F().ceil("s"), F().floor("m"), F().ceiling("m"))
    assert [t for _, t in out.dtypes] == ["bigint"] * 7 + ["decimal(2,0)"] * 2
    assert out.columns[:3] == ["CEIL(d)", "FLOOR(d)", "CEIL(f)"]
    first, second = out.collect()
    assert list(first) == [-1, -2, 2, 123, 7, 7, 3, Decimal("1"), Decimal("2")]
    assert second[0] is None and second[6] is None  # text that isn't a number is NULL (ANSI off)


def test_f_ceil_of_a_double_past_a_long_or_nan_is_what_tolong_makes(frame):
    row = frame.select(F().ceil("big"), F().floor("nan"), F().ceil(F().lit(-1e30))).collect()[0]
    assert tuple(row) == (9223372036854775807, 0, -9223372036854775808)


def test_f_ceil_of_the_frames_own_column_by_attribute_is_typed_too(frame):
    out = frame.select(frame.d, F().floor(frame.d), F().ceil(frame.m), frame.m + 1)
    assert [t for _, t in out.dtypes] == ["double", "bigint", "decimal(2,0)", "decimal(5,3)"]
    assert out.collect()[0][1:3] == (-2, Decimal("2"))


# expression, Spark's name, type and value of the first row (the second row is all NULL)
PLACES = [
    ("ceil(d, 1)", "ceil(d, 1)", "decimal(17,1)", Decimal("-1.2")),          # a double is decimal(30, 15)
    ("floor(d, 1)", "floor(d, 1)", "decimal(17,1)", Decimal("-1.3")),
    ("ceil(d, -1)", "ceil(d, -1)", "decimal(16,0)", Decimal("0")),
    ("ceil(d, 20)", "ceil(d, 20)", "decimal(31,15)", Decimal("-1.250000000000000")),
    ("ceil(d, 10)", "ceil(d, 10)", "decimal(26,10)", Decimal("-1.2500000000")),  # too wide to move: by the remainder
    ("ceil(f, 1)", "ceil(f, 1)", "decimal(9,1)", Decimal("1.3")),            # a float is decimal(14, 7)
    ("ceil(b, -2)", "ceil(b, -2)", "decimal(21,0)", Decimal("200")),         # a bigint is decimal(20, 0)
    ("floor(i, 1)", "floor(i, 1)", "decimal(11,0)", Decimal("7")),           # an int is decimal(10, 0)
    ("floor(t, -2)", "floor(t, -2)", "decimal(4,0)", Decimal("0")),          # a tinyint is decimal(3, 0)
    ("ceil(s, 1)", "ceil(s, 1)", "decimal(22,1)", Decimal("2.6")),           # text is decimal(38, 18)
    ("floor(m, 1)", "floor(m, 1)", "decimal(3,1)", Decimal("1.2")),          # a decimal is itself
    ("ceiling(m, 2)", "ceiling(m, 2)", "decimal(4,2)", Decimal("1.25")),
    ("ceil(big, 1)", "ceil(big, 1)", "decimal(17,1)", None),                 # 1e20 doesn't fit decimal(30, 15)
    ("floor(nan, 1)", "floor(nan, 1)", "decimal(17,1)", None),
    ("ceil(d, 1) + 1", "(ceil(d, 1) + 1)", "decimal(18,1)", Decimal("-0.2")),
    ("ceil(5, -1)", "ceil(5, -1)", "decimal(11,0)", Decimal("10")),          # a whole-number literal is an INT
    ("ceil(3000000000, -1)", "ceil(3000000000, -1)", "decimal(21,0)", Decimal("3000000000")),  # past an INT, a BIGINT
    ("floor(99999999999999999999, -1)", "floor(99999999999999999999, -1)", "decimal(21,0)",  # past a BIGINT, a decimal
     Decimal("99999999999999999990")),
]


@pytest.mark.parametrize(("expression", "name", "kind", "value"), PLACES, ids=[p[0] for p in PLACES])
def test_ceil_and_floor_to_places_are_sparks_decimal_by_every_route(spark, frame, expression, name, kind, value):
    for out in (spark.sql(f"SELECT {expression} FROM t"), frame.select(F().expr(expression)), frame.selectExpr(expression)):
        assert out.dtypes == [(name, kind)]
        first, second = (r[0] for r in out.collect())
        assert first == value
        if not any(c.isdigit() for c in expression.split(",")[0]):  # a literal isn't NULL in the second row
            assert second is None


def test_text_that_isnt_a_number_is_null_to_places_too(frame):
    assert [r[0] for r in frame.selectExpr("floor(s, 1)").collect()] == [Decimal("2.5"), None]


def test_f_expr_to_places_works_in_a_filter_where_the_types_arent_applied(frame):
    # filter keeps DuckDB's own text for F.expr's ceil to places (a double), which still runs
    assert frame.filter(F().expr("ceil(d, 1) < 0")).count() == 1


def test_only_ceil_or_floor_of_a_value_times_a_power_of_ten_is_read_back_as_to_places():
    # F.expr's DuckDB text for ceil(d, 1) is ROUND(CEIL(d * POWER(10, 1)) / POWER(10, 1), 1); another shape
    # isn't a ceil to places and isn't given its decimal
    from fabric_desktop.spark_decimals import spark_decimal_columns
    columns = [("d", "DOUBLE")]

    def typed(text):
        out = spark_decimal_columns([text], columns)[0]
        return out is not None and "DECIMAL(17, 1)" in out[0]
    assert typed("ROUND(CEIL(d * POWER(10, 1)) / POWER(10, 1), 1)")
    assert typed("round((floor((d * power(10, 1))) / power(10, 1)), 1)")
    for text in ("ROUND(CEIL(d * POWER(10, 2)) / POWER(10, 1), 1)", "ROUND(CEIL(d * POWER(10, 1)) / POWER(10, 2), 1)",
                 "ROUND(CEIL(d * POWER(2, 1)) / POWER(2, 1), 1)", "ROUND(CEIL(d + POWER(10, 1)) / POWER(10, 1), 1)",
                 "ROUND(CEIL(d * POWER(10, 1)) * POWER(10, 1), 1)", "ROUND(SQRT(d * POWER(10, 1)) / POWER(10, 1), 1)",
                 "ROUND(CEIL(d * POWER('10', 1)) / POWER('10', 1), 1)", "ROUND(CEIL(d * 10) / 10, 1)",
                 "ROUND(CEIL(d * POWER(10, 1)) / POWER(10, 1))", "ROUND(CEIL(d * POWER(10, 1), 2) / POWER(10, 1), 1)"):
        assert not typed(text), text


def test_ceil_and_floor_of_a_wide_decimal_to_places_are_exact(spark):
    spark.sql("SELECT * FROM VALUES (CAST('-1234567890123456789012345678.9876543219' AS DECIMAL(38,10))), "
              "(CAST('9999999999999999999999999999.9999999999' AS DECIMAL(38,10))), "
              "(CAST('-12.5' AS DECIMAL(38,10))) AS w(x)").createOrReplaceTempView("w")
    out = spark.sql("SELECT ceil(x, 5), floor(x, 5), ceil(x, -27), floor(x, -27) FROM w")
    assert [t for _, t in out.dtypes] == ["decimal(34,5)", "decimal(34,5)", "decimal(29,0)", "decimal(29,0)"]
    low, high, exact = (tuple(r) for r in out.collect())
    assert exact[:2] == (Decimal("-12.50000"), Decimal("-12.50000"))  # no remainder: neither moves
    assert low == (Decimal("-1234567890123456789012345678.98765"), Decimal("-1234567890123456789012345678.98766"),
                   Decimal("-1000000000000000000000000000"), Decimal("-2000000000000000000000000000"))
    assert high == (Decimal("10000000000000000000000000000.00000"), Decimal("9999999999999999999999999999.99999"),
                    Decimal("10000000000000000000000000000"), Decimal("9000000000000000000000000000"))


def test_round_of_a_double_stays_a_double(frame):
    # round and bround take any number (RoundBase): only ceil and floor to places take a decimal
    out = frame.selectExpr("round(d, 1)", "bround(d, 1)")
    assert [t for _, t in out.dtypes] == ["double", "double"]
    assert all(isinstance(v, float) and not math.isnan(v) for v in out.collect()[0])


def test_an_operator_after_a_call_spark_names_by_its_operands_is_named_whole(spark, frame):
    # sqlglot keeps no place for ceil(d, 1) or mod(i, 3): the word before the first argument is theirs, not the +'s
    out = spark.sql("SELECT ceil(d, 1) + 1, mod(i, 3) + 1, 1 + floor(m, 1), ceil(d) * 2 FROM t")
    assert out.columns == ["(ceil(d, 1) + 1)", "(mod(i, 3) + 1)", "(1 + floor(m, 1))", "(CEIL(d) * 2)"]


@pytest.fixture
def widest(spark):
    nines = "9" * 38
    spark.sql(f"SELECT * FROM VALUES (CAST('{nines[:-1]}1' AS DECIMAL(38,0)), 1), (CAST('-{nines[:-1]}1' AS DECIMAL(38,0)), 2), "
              f"(CAST('{nines[:-1]}0' AS DECIMAL(38,0)), 3), (CAST('5' AS DECIMAL(38,0)), 4), "
              f"(CAST('-5' AS DECIMAL(38,0)), 5) AS w(x, k)").createOrReplaceTempView("w")
    return nines


def _rounded(spark, expression, rows):
    out = spark.sql(f"SELECT {expression} FROM w WHERE k IN ({', '.join(map(str, rows))}) ORDER BY k")
    assert out.dtypes[0][1] == "decimal(38,0)"
    return [r[0] for r in out.collect()]


@pytest.mark.parametrize(("expression", "fine", "past"), [
    ("ceil(x, -1)", [2, 3, 4, 5], 1), ("floor(x, -1)", [1, 3, 4, 5], 2), ("ceil(x, -37)", [2, 5], 1),
    ("floor(x, -37)", [1, 4], 2), ("ceil(x, -38)", [2, 5], 4), ("floor(x, -38)", [1, 3, 4], 5),
])
def test_ceil_and_floor_past_38_digits_stop_with_sparks_error(spark, widest, expression, fine, past):
    # Spark's type is capped at decimal(38, 0) and RoundBase's Decimal(value, 38, 0) throws, ANSI on or off
    _rounded(spark, expression, fine)
    with pytest.raises(Exception, match=r"\[DECIMAL_PRECISION_EXCEEDS_MAX_PRECISION\] Decimal precision 39 exceeds max "
                                        r"precision 38\."):
        _rounded(spark, expression, [past])


def test_ceil_and_floor_short_of_38_digits_are_the_nearest_multiple(spark, widest):
    nines = widest
    assert _rounded(spark, "ceil(x, -1)", [2, 3, 4, 5]) == [Decimal(f"-{nines[:-1]}0"), Decimal(f"{nines[:-1]}0"),
                                                             Decimal("10"), Decimal("0")]
    assert _rounded(spark, "floor(x, -1)", [1, 4, 5]) == [Decimal(f"{nines[:-1]}0"), Decimal("0"), Decimal("-10")]
    assert _rounded(spark, "floor(x, -37)", [1, 4]) == [Decimal("9" + "0" * 37), Decimal("0")]
    assert _rounded(spark, "ceil(x, -38)", [2, 5]) == [Decimal("0"), Decimal("0")]
    assert _rounded(spark, "floor(x, -40)", [1, 3]) == [Decimal("0"), Decimal("0")]


def test_ceil_past_38_digits_names_the_precision_it_needs(spark, widest):
    with pytest.raises(Exception, match=r"Decimal precision 41 exceeds max precision 38\."):
        _rounded(spark, "ceil(x, -40)", [4])
    with pytest.raises(Exception, match=r"Decimal precision 41 exceeds max precision 38\."):
        spark.sql("SELECT floor(CAST(-1.5 AS DECIMAL(10,2)), -40)").collect()
    assert spark.sql("SELECT ceil(CAST(-1.5 AS DECIMAL(10,2)), -40)").collect()[0][0] == Decimal("0")
