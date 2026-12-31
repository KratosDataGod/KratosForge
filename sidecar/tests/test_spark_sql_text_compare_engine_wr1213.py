"""WR-1213: the DuckDB engine's Spark SQL cells compared text with a number as DuckDB does, where a notebook's
spark.sql already compared them as Spark does (sql._decimal_types runs spark_text_comparisons). Spark's IN finds the
values' wider type, which for a number and text is STRING, so 1 IN ('1.0', 'x') is false and
CAST(0.1 AS DECIMAL(2,2)) IN ('0.1') is false ('0.10' is its text); here they were true. A comparison with text
that isn't a number ('x') stopped with DuckDB's Conversion Error, where Spark gives NULL. Answers are PySpark
3.5.5's (ANSI off)."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT 1 AS id, 7 AS i, CAST(2.50 AS DECIMAL(10,2)) AS m, "
                                "0.1D AS d, 'é1' AS s, DATE'2024-01-02' AS dt", "sql", "spark"))
    yield session
    session.close()


def _row(session, code, dialect="spark"):
    result = session.execute(CellRequest(f"SELECT {code}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output
    return [str(v) if v is not None else None for v in output["rows"][0]]


@pytest.mark.parametrize("code, want", [
    (("CAST(0.1 AS DECIMAL(2,2)) IN ('0.1'), CAST(0.1 AS DECIMAL(2,2)) IN ('0.10'), CAST(0.1 AS DECIMAL(2,2)) = '0.1', "
     "CAST(0.1 AS DECIMAL(2,2)) IN ('0.1', 'x')"), ["False", "True", "True", "False"]),
    (("CAST(0.1 AS DECIMAL(3,2)) IN ('0.1', 'x'), CAST(0.1 AS DECIMAL(3,2)) IN ('0.10', 'x'), 1 IN ('1.0', 'x'), "
     "1.5D IN ('1.50', 'x')"), ["False", "True", "False", "False"]),
    ("CAST(0.00000006 AS DECIMAL(10,8)) IN ('6E-8', 'x'), CAST(0.1 AS DECIMAL(2,2)) IN ('.10', 'x')", ["True", "False"]),
    ("1 = '1.0', 1.5D = '1.50', 2 > '10', '10' < 9, 1 = ' 1 ', 1 = 'x'",
     ["True", "True", "False", "False", "True", None]),
    ("i IN ('7', 'x'), i IN ('7.0'), d IN ('0.1', 'x'), m IN ('2.5', 'x'), m IN ('2.50') FROM t",
     ["True", "False", "True", "False", "True"]),
    ("i BETWEEN '1' AND '10', CASE i WHEN '7' THEN 'a' ELSE 'b' END, CASE i WHEN '7.0' THEN 'a' ELSE 'b' END FROM t",
     ["True", "a", "a"]),
    ("s IN (1, 2), s = 1 FROM t", ["False", None]),
    ("dt = '2024-01-02', dt IN ('2024-01-02') FROM t", ["True", "True"]),
    ("id IN ('1', 'x') AND i IN (7, '8') FROM t", ["True"]),
    ("count(*) FROM t WHERE i IN ('7', 'x')", ["1"]),
    ("1L IN ('1', 'x'), CAST(1 AS TINYINT) IN ('1', 'x'), 1.0 IN ('1.0', 'x'), 1.0 IN ('1', 'x'), 0.1F IN ('0.1', 'x')",
     ["True", "True", "True", "False", "True"]),
])
def test_spark_sql_compares_text_with_a_number_as_spark_does(session, code, want):
    assert _row(session, code) == want


def test_databricks_sql_still_casts_the_text(session):
    # with ANSI on, Spark casts the text to the number: '0.1' is 0.1, so this is true there
    assert _row(session, "CAST(0.1 AS DECIMAL(2,2)) IN ('0.1')", "databricks") == ["True"]
