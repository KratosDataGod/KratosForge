"""Mutation tests for spark_functions_more.py, the PySpark functions DuckDB's Spark API lacks (WR-1051, #4077).
They kill the survivors that docs/quality/mutation/batch-878.md describes: a required argument stays required, a
Python value in a literal slot goes in as that value, a column read once is never stopped by the size cap, and the
cap stops a call whose SQL is one character past it."""
import inspect

import pytest


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    session = Kernel().namespace["spark"]
    session.conf.set("spark.sql.session.timeZone", "UTC")
    return session


@pytest.fixture
def F(spark):
    from pyspark.sql import functions
    return functions


def test_a_required_argument_has_no_default_and_must_be_given(F):
    """PySpark's make_date(year, month, day) has no defaults: leaving one out is a TypeError before anything runs,
    and a None where a column goes is refused, not left out of the call."""
    parameters = inspect.signature(F.make_date).parameters
    assert [p.default for p in parameters.values()] == [inspect.Parameter.empty] * 3
    assert inspect.signature(F.str_to_map).parameters["pairDelim"].default is None  # an optional one is None
    with pytest.raises(TypeError, match="day"):
        F.make_date("y", "m")
    with pytest.raises(TypeError, match="NOT_COLUMN_OR_STR"):
        F.map_keys(None)


def test_a_python_value_in_a_literal_slot_is_that_value(F, spark):
    """map_contains_key's value is a literal: a Python text or number goes in as itself (Spark 4.0.1's answers)."""
    df = spark.sql("SELECT map('x', 1, 'y', 2) AS m, map(1, 'a') AS mi")
    frame = df.select(F.map_contains_key("m", "x"), F.map_contains_key("m", "z"), F.map_contains_key("mi", 1),
                      F.map_contains_key("mi", 2))
    assert frame.columns == ["map_contains_key(m, x)", "map_contains_key(m, z)", "map_contains_key(mi, 1)",
                             "map_contains_key(mi, 2)"]
    assert [tuple(r) for r in frame.collect()] == [(True, False, True, False)]


def test_a_long_column_read_once_is_not_stopped_by_the_cap(F, spark):
    """The size cap is for a column pasted in at several places. replace reads its search text once, so a column
    there whose SQL alone is past the cap still runs."""
    from fabric_desktop import spark_functions_more
    long_text = "x" * (spark_functions_more._PASTED_CAP + 10)
    df = spark.sql("SELECT 'a,b' AS s")
    column = F.replace("s", F.concat(F.lit("a"), F.lit(long_text).substr(1, 0)), F.lit("q"))
    assert [tuple(r) for r in df.select(column.alias("r")).collect()] == [("q,b",)]


def test_the_cap_stops_a_call_one_character_past_it(F, monkeypatch):
    """try_divide reads its divisor twice. A window column there can't be read once, so it is pasted in at both
    places, and the call stops by name once its SQL is longer than 100,000 characters: at 100,000 it runs, at
    100,001 it stops. The dividend, read once, sets the length a character at a time by its name."""
    from pyspark.sql import Window

    from fabric_desktop import spark_compat, spark_functions_more
    cap = 100_000
    window = F.sum("n").over(Window.partitionBy("s"))
    seen = []
    with monkeypatch.context() as m:  # measure the SQL's length, with no cap
        m.setattr(spark_functions_more, "_PASTED_CAP", 10 ** 9)
        real_sql = spark_compat._sql
        m.setattr(spark_compat, "_sql", lambda text: (seen.append(len(text)), real_sql(text))[1])
        F.try_divide("a" * 1000, window)
        F.try_divide("a" * 1001, window)
    assert seen[1] - seen[0] == 1, seen
    width = 1000 + (cap + 1 - seen[0])  # this name makes the SQL cap + 1 characters long
    with pytest.raises(NotImplementedError, match=r"^F\.try_divide: a window or aggregate argument"):
        F.try_divide("a" * width, window)
    F.try_divide("a" * (width - 1), window)  # exactly the cap: runs


def test_a_python_boolean_in_a_literal_slot_is_that_boolean(F, spark):
    df = spark.sql("SELECT map(true, 'a') AS mb")
    frame = df.select(F.map_contains_key("mb", True), F.map_contains_key("mb", False))
    assert frame.columns == ["map_contains_key(mb, true)", "map_contains_key(mb, false)"]
    assert [tuple(r) for r in frame.collect()] == [(True, False)]


class _Printed:
    """A stand-in for a DuckDB expression that prints as the given text."""

    def __init__(self, text):
        self.text = text

    def __str__(self):
        return self.text


@pytest.mark.parametrize("text", ["CAST('2.5' AS DOUBLE)", "2.5::DOUBLE", "(2.5::DOUBLE)", 'CAST(2.5 AS "DOUBLE")'])
def test_each_way_duckdb_writes_a_double_constant_is_read_as_a_double(F, spark, text):
    """A literal-only column goes into the call as a Spark DOUBLE in each form DuckDB writes one (DuckDB 2.0
    writes a constant as 2.5::DOUBLE, DuckDB 1.5 as CAST(2.5 AS "DOUBLE")), named by its digits as Spark names it."""
    from duckdb.experimental.spark.sql.column import Column
    frame = spark.sql("SELECT 5 AS n").select(F.pmod("n", Column(_Printed(text))))
    assert frame.dtypes == [("pmod(n, 2.5)", "double")]
    assert [tuple(r) for r in frame.collect()] == [(0.0,)]
