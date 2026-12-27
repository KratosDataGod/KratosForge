"""WR-982: Databricks SQL (ANSI on) widens a FLOAT next to a whole number, a decimal or text in +, -, *, /, %, pmod,
greatest and least to a DOUBLE, so CAST(0.1 AS FLOAT) * 3 is 0.30000000447034836. DuckDB kept a FLOAT here and
answered 0.3. Spark SQL (ANSI off) keeps the FLOAT, and a FLOAT with a FLOAT or a NULL stays a FLOAT in both.
Answers are PySpark 3.5.5's, with spark.sql.ansi.enabled true for Databricks SQL and false for Spark SQL.

Also the #4012 review carry: where the nesting limit sits for arrays of dates and timestamps in nested lambdas."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

F = "CAST(0.1 AS FLOAT)"
D, T = "DATE'2024-01-01'", "TIMESTAMP'2024-01-01 01:00:00'"


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest(
        "CREATE TABLE t AS SELECT CAST(0.1 AS FLOAT) f, 3 i, CAST(2.5 AS DECIMAL(3,1)) d, '3' s, "
        "array(CAST(0.1 AS FLOAT)) af", "sql", "spark"))
    yield session
    session.close()


def _output(session, sql, dialect):
    result = session.execute(CellRequest(sql, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output.get("evalue") or output.get("text")
    return output


def _one(session, sql, dialect):
    rows = _output(session, sql, dialect).get("rows")
    assert rows is not None and len(rows) == 1, rows
    return rows[0][0]


@pytest.mark.parametrize("code, databricks, spark", [
    (f"{F} * 3", "0.30000000447034836", "0.3"),  # main: 0.3 in Databricks too
    (f"{F} + 1", "1.1000000014901161", "1.1"),
    ("CAST(1.1 AS FLOAT) - 1L", "0.10000002384185791", "0.100000024"),
    (f"{F} * CAST(3 AS TINYINT)", "0.30000000447034836", "0.3"),
    (f"{F} % 3", "0.10000000149011612", "0.1"),
    (f"pmod({F}, 3)", "0.10000000149011612", "0.1"),
    (f"greatest({F}, 0)", "0.10000000149011612", "0.1"),
    (f"least({F}, 1)", "0.10000000149011612", "0.1"),
    (f"transform(array({F}), x -> x * 3)", "[0.30000000447034836]", "[0.3]"),
    (f"{F} * CAST(3 AS FLOAT)", "0.3", "0.3"),  # FLOAT with FLOAT stays a FLOAT
])
def test_float_beside_a_whole_number_widens_in_databricks_only(session, code, databricks, spark):
    assert _one(session, f"SELECT CAST({code} AS STRING) AS a", "databricks") == databricks
    assert _one(session, f"SELECT CAST({code} AS STRING) AS a", "spark") == spark


@pytest.mark.parametrize("code, want", [
    ("pmod(CAST(-0.1 AS FLOAT), 3)", "2.899999998509884"),  # a negative FLOAT cast is rewritten before this pass
    ("CAST(-0.1 AS FLOAT) * 3", "-0.30000000447034836"),
    ("CAST(-1.7 AS FLOAT) % 1", "-0.7000000476837158"),
    ("greatest(CAST(-0.1 AS FLOAT), -1)", "-0.10000000149011612"),  # inside greatest's VARIANT guard
    ("CAST('0.1' AS FLOAT) + 1", "1.1000000014901161"),
    (f"{F} / 2", "0.05000000074505806"),
    (f"{F} + 1.5", "1.6000000014901161"),  # 1.5 is a decimal in Spark
    (f"{F} * '3'", "0.30000000447034836"),  # text is read as a DOUBLE
])
def test_float_with_decimal_or_text_is_a_double_in_databricks(session, code, want):
    assert _one(session, f"SELECT CAST({code} AS STRING) AS a", "databricks") == want


@pytest.mark.parametrize("code, want", [
    (f"{F} * 3", "double"),
    (f"{F} * CAST(3 AS FLOAT)", "float"),
    (f"{F} * NULL", "float"),
])
def test_databricks_types(session, code, want):
    assert _one(session, f"SELECT typeof({code}) AS a", "databricks") == want


def test_float_column_times_int_column_is_a_double_and_keeps_its_name(session):
    output = _output(session, "SELECT f * i FROM t", "databricks")
    assert output["columns"] == ["(f * i)"], output["columns"]
    assert str(output["rows"][0][0]) == "0.30000000447034836"


@pytest.mark.parametrize("code, want", [
    ("CAST(f * i AS STRING)", "0.30000000447034836"),
    ("typeof(f + d)", "double"),
    ("typeof(f * s)", "double"),
    ("CAST(transform(af, x -> x * 3) AS STRING)", "[0.30000000447034836]"),
    ("typeof(f * f)", "float"),
])
def test_float_columns_in_databricks(session, code, want):
    assert _one(session, f"SELECT {code} AS a FROM t", "databricks") == want


def test_float_comparison_in_where_uses_the_double(session):
    assert str(_one(session, "SELECT count(*) AS a FROM t WHERE f * 3 > 0.3", "databricks")) == "1"


def _nested(levels):
    body = f"array(x, {T})"
    for _ in range(levels - 1):
        body = f"transform(array({D}), x -> {body})"
    return f"SELECT CAST(transform(array({D}), x -> {body}) AS STRING) AS a"


@pytest.mark.parametrize("dialect", ("spark", "databricks"))
def test_date_and_timestamp_arrays_answer_three_lambdas_deep(session, dialect):
    # the depth limit for arrays of dates and timestamps in nested lambdas (#4012 review). Four levels answer too,
    # but DuckDB needs about 5.6 GB for them (each level about 4x, though the SQL grows linearly), too much for a
    # shared CI runner; three need about 1.5 GB
    want = "[2024-01-01 00:00:00, 2024-01-01 01:00:00]"
    for _ in range(3):
        want = f"[{want}]"
    assert _one(session, _nested(3), dialect) == want


@pytest.mark.parametrize("dialect", ("spark", "databricks"))
def test_date_and_timestamp_arrays_five_lambdas_deep_are_refused_by_name(session, dialect):
    result = session.execute(CellRequest(_nested(5), "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status != "ok"
    assert "nested too deeply" in str(output.get("evalue") or output.get("text")), output
