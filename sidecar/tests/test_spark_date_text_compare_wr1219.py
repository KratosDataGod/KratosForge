"""Spark SQL compares a date with text as Spark does (WR-1219; answers are PySpark 3.5.5's, ANSI off).

A comparison (=, <, <=>, BETWEEN, CASE x WHEN) reads the text as a date by Spark's rules: '2024' and '2024-1-2'
are dates, '2024-01-02 10:00' is its day, and 'x' is NULL. IN finds the values' wider type, STRING, so the date
is compared as its text: dt IN ('2024-01-02', 'x') is true and dt IN ('2024-1-2') false. DuckDB cast every text
to a date its own way, so '2024' or 'x' stopped the query with a Conversion Error."""

from __future__ import annotations

import pytest

from fabric_desktop import sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT DATE '2024-01-02' AS dt, 'é1' AS s, '2024-01-02' AS d2",
                                "sql", "spark"))
    yield session
    session.close()


def _row(session, code):
    result = session.execute(CellRequest(f"SELECT {code} FROM t", "sql", "spark"))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output
    return [None if v is None else str(v) for v in output["rows"][0]]


@pytest.mark.parametrize("code, want", [
    ("dt IN ('2024-01-02', 'x'), dt = 'x', dt IN ('2024-01-02')", ["True", None, "True"]),
    (("dt = '2024-1-2', dt > '2024', dt IN ('2024-01-02 10:00'), '2024-01-02' = dt, dt <=> 'x', "
     "dt <> '2024-01-02 junk'"), ["True", "True", "False", "True", "False", "False"]),
    ("dt IN ('2024-1-2', 'x'), dt IN (DATE'2024-01-02', '2024-01-02'), dt BETWEEN '2024' AND '2025', dt = s",
     ["False", "True", "True", None]),
    ("CASE dt WHEN '2024-01-02' THEN 1 ELSE 0 END, dt < ' 2024-01-03 ', dt = '+2024-01-02', dt = '2024-01-02T00:00'",
     ["1", "True", "True", "True"]),
    ("dt BETWEEN '2024' AND '2025', dt BETWEEN DATE'2024-01-01' AND '2024-01-01', dt NOT BETWEEN 'x' AND '2025'",
     ["True", "False", None]),
    ("dt = d2, dt IN (d2, 'x'), d2 > dt", ["True", "True", "False"]),
])
def test_date_beside_text_as_spark(session, code, want):
    assert _row(session, code) == want


def test_text_read_once_and_grows_linearly():
    import duckdb

    from fabric_desktop.spark_text_compare import spark_text_comparisons
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT DATE '2024-01-02' AS dt, 'x' AS s")

    def size(depth):
        expression = "dt = concat('2024', '-01-02')"
        for _ in range(depth):
            expression = f"(dt = CASE WHEN {expression} THEN '2024-01-02' ELSE 'x' END)"
        statement = sql.parse(f"SELECT {expression} FROM t")[0]
        written = spark_text_comparisons(statement, con).sql("duckdb")
        assert "MAKE_DATE" in written  # the text is read as Spark reads a date
        return len(written)
    step = size(4) - size(2)
    assert size(8) - size(4) <= 2 * step + 64
