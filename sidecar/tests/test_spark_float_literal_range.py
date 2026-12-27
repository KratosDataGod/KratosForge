"""A number literal past FLOAT's range cast to FLOAT is Infinity (or -Infinity), as Spark gives it with ANSI on or
off (WR-931): a literal such as 4.67936e38 is a DOUBLE in Spark, and Java's d2f rounds it past the largest float.
The notebook's cast of it was NULL and Databricks SQL's stopped with DuckDB's out-of-range error; a DOUBLE column
or a D literal already gave Infinity (WR-194). Expected values are Spark 3.5.3's (4.0.1 gives the same)."""
import math

import pytest

from fabric_desktop import sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig

INF = math.inf

CASES = [
    ("SELECT CAST(4.67936e38 AS FLOAT) AS v", INF),
    ("SELECT CAST(-4.67936e38 AS FLOAT) AS v", -INF),
    ("SELECT CAST(3.4028235677973366e38 AS FLOAT) AS v", INF),  # just past the largest float, once rounded
    ("SELECT CAST(3.40282356e38 AS FLOAT) AS v", 3.4028234663852886e38),  # rounds down to the largest
    ("SELECT CAST((1e39) AS FLOAT) AS v", INF),
    ("SELECT CAST(CAST(1e39 AS FLOAT) AS STRING) AS v", "Infinity"),
    ("SELECT concat('x', CAST(1e39 AS FLOAT)) AS v", "xInfinity"),
    ("SELECT CAST(1e39 AS FLOAT) + 1 AS v", INF),
    ("SELECT array(CAST(1e39 AS FLOAT), CAST(-1e39 AS FLOAT)) AS v", [INF, -INF]),
    ("SELECT try_cast(1e39 AS FLOAT) AS v", INF),
    ("SELECT CAST(1e39 AS FLOAT) > 3e38 AS v", True),
    ("SELECT CAST(1e-50 AS FLOAT) AS v", 0.0),
]


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture(scope="module")
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


@pytest.fixture(scope="module")
def session():
    s = local_sql.DuckDBSession(SessionConfig("float-range"))
    yield s
    s.close()


@pytest.mark.parametrize(("query", "want"), CASES, ids=[c[0][7:50] for c in CASES])
def test_in_a_notebook(spark, query, want):
    assert spark.sql(query).collect()[0][0] == want


@pytest.mark.parametrize(("query", "want"), CASES, ids=[c[0][7:50] for c in CASES])
def test_in_databricks_sql(session, query, want):
    assert session._con.sql(session._sql(query, "databricks")).fetchall()[0][0] == want


def test_a_dataframe_literal_cast_to_float(spark):
    from pyspark.sql import functions as F
    row = spark.range(1).select(F.lit(4.67936e38).cast("float"), F.lit(-1e39).cast("float")).collect()[0]
    assert list(row) == [INF, -INF]


def test_a_dataframe_double_column_cast_to_float(spark):
    from pyspark.sql import functions as F
    from pyspark.sql.types import FloatType
    df = spark.sql("SELECT * FROM VALUES (1e39D), (-1e39D), (1.5D), (NULL) AS t(x)")
    got = [list(r) for r in df.select(F.col("x").cast("float"), F.col("x").cast(FloatType())).collect()]
    assert got == [[INF, INF], [-INF, -INF], [1.5, 1.5], [None, None]]


def test_only_a_number_literal_is_read():
    assert sql._past_float(sql.parse("SELECT 1e39")[0].expressions[0].unalias())
    assert not sql._past_float(sql.parse("SELECT 3.4e38")[0].expressions[0].unalias())
    assert not sql._past_float(sql.parse("SELECT '1e39'")[0].expressions[0].unalias())  # text is read as Spark reads it
    assert not sql._past_float(sql.parse("SELECT x")[0].expressions[0].unalias())
