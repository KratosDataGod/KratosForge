"""df.fillna / df.na.fill and df.replace / df.na.replace cast the new value to each column's type, as Spark does:
a float into a whole-number column is cut toward zero (fillna(1.7) gives 1, not 2), and replace keeps an int column
an int (replace(10, 11.5) gives 11, where it made the column a decimal before). WR-1056. Expected answers were checked
on Apache Spark 3.5.3 and 4.0.1; NaN, infinity and values past the type's range are left out because the two versions
differ there (3.5 casts them, 4.0's ANSI mode stops)."""
from decimal import Decimal

import pytest


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


def _seen(df):
    return [(f.name, f.dataType.simpleString()) for f in df.schema.fields], [tuple(r) for r in df.collect()]


_NULLS = "k int, a int, b bigint, s smallint, d decimal(10,2), f double"
_NULL_TYPES = [("k", "int"), ("a", "int"), ("b", "bigint"), ("s", "smallint"), ("d", "decimal(10,2)"), ("f", "double")]


@pytest.mark.parametrize(("value", "row"), [
    (1.7, (1, 1, 1, 1, Decimal("1.70"), 1.7)),
    (-1.7, (1, -1, -1, -1, Decimal("-1.70"), -1.7)),
    (2.5, (1, 2, 2, 2, Decimal("2.50"), 2.5)),
    (3, (1, 3, 3, 3, Decimal("3.00"), 3.0)),
])
def test_fillna_cuts_a_float_toward_zero_for_whole_number_columns(spark, value, row):
    df = spark.createDataFrame([(1, None, None, None, None, None)], _NULLS)
    assert _seen(df.fillna(value)) == (_NULL_TYPES, [row])
    assert _seen(df.na.fill(value)) == (_NULL_TYPES, [row])


def test_fillna_with_a_dict(spark):
    df = spark.createDataFrame([(1, None, None, None, None, None)], _NULLS)
    assert _seen(df.fillna({"a": 1.9, "d": 1.555})) == (_NULL_TYPES, [(1, 1, None, None, Decimal("1.56"), None)])


_TYPES = [("a", "int"), ("f", "double"), ("b", "bigint"), ("d", "decimal(10,2)"), ("s", "string")]


@pytest.fixture
def frame(spark):
    return spark.createDataFrame([(2, 2.5, 10, Decimal("2.50"), "x"), (10, 10.0, 2, Decimal("10.00"), "y")],
                                 "a int, f double, b bigint, d decimal(10,2), s string")


@pytest.mark.parametrize(("args", "rows"), [
    ((2.5, 9.0), [(2, 9.0, 10, Decimal("9.00"), "x"), (10, 10.0, 2, Decimal("10.00"), "y")]),
    ((10, 11.5, "a"), [(2, 2.5, 10, Decimal("2.50"), "x"), (11, 10.0, 2, Decimal("10.00"), "y")]),
    ((2, 9.7), [(9, 2.5, 10, Decimal("2.50"), "x"), (10, 10.0, 9, Decimal("10.00"), "y")]),
    ((2, -9.7), [(-9, 2.5, 10, Decimal("2.50"), "x"), (10, 10.0, -9, Decimal("10.00"), "y")]),
    (([2, 10], [20.9, 30.1]), [(20, 2.5, 30, Decimal("2.50"), "x"), (30, 30.1, 20, Decimal("30.10"), "y")]),
    (({2.5: 1.25, 10: None},), [(2, 1.25, None, Decimal("1.25"), "x"), (None, None, 2, None, "y")]),
    ((2, None), [(None, 2.5, 10, Decimal("2.50"), "x"), (10, 10.0, None, Decimal("10.00"), "y")]),
    (("x", "z"), [(2, 2.5, 10, Decimal("2.50"), "z"), (10, 10.0, 2, Decimal("10.00"), "y")]),
    ((2.5, 3.456, "d"), [(2, 2.5, 10, Decimal("3.46"), "x"), (10, 10.0, 2, Decimal("10.00"), "y")]),
])
def test_replace_keeps_each_column_type(frame, args, rows):
    assert _seen(frame.replace(*args)) == (_TYPES, rows)
    assert _seen(frame.na.replace(*args)) == (_TYPES, rows)
