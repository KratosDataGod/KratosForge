"""WR-983: Spark SQL (ANSI off) types a FLOAT as Spark does. Spark's / is a double division, so
CAST(0.1 AS FLOAT) / 2 is 0.05000000074505806; a FLOAT next to a decimal or text in arithmetic is a DOUBLE; a FLOAT
compared with a decimal (=, <=>, !=, IN, BETWEEN) is compared as a DOUBLE, so CAST(0.1 AS FLOAT) = 0.1 is false;
and coalesce, nvl, if, CASE and array() of a FLOAT and a decimal are DOUBLEs. DuckDB kept a FLOAT in each (0.05,
true). A FLOAT with a whole number stays a FLOAT in Spark SQL. Databricks SQL (ANSI on) does all of this too, and also
widens a FLOAT next to a whole number (WR-982), in a comparison with text and in coalesce, if and array() as well.
Answers are PySpark 3.5.5's, with spark.sql.ansi.enabled false for Spark SQL and true for Databricks SQL."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

F = "CAST(0.1 AS FLOAT)"
DOUBLE_TENTH = "0.10000000149011612"


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest(
        "CREATE TABLE t AS SELECT CAST(0.1 AS FLOAT) f, 3 i, CAST(0.1 AS DECIMAL(2,1)) d, '0.1' s, "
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
    return str(rows[0][0])


@pytest.mark.parametrize("dialect", ("spark", "databricks"))
@pytest.mark.parametrize("code, want", [
    (f"{F} / 2", "0.05000000074505806"),  # main: 0.05 in Spark SQL
    (f"{F} / CAST(2 AS FLOAT)", "0.05000000074505806"),
    (f"{F} + 1.5", "1.6000000014901161"),
    (f"{F} - 0.05", "0.05000000149011612"),
    (f"{F} * '3'", "0.30000000447034836"),
    (f"{F} % 1.5", DOUBLE_TENTH),
    ("pmod(CAST(-0.1 AS FLOAT), 1.5)", "1.3999999985098839"),
    (f"greatest({F}, 0.05)", DOUBLE_TENTH),
    (f"least({F}, 0.5)", DOUBLE_TENTH),
    (f"{F} = 0.1", "false"),  # main: true
    (f"0.1 = {F}", "false"),
    (f"{F} = 0.1D", "false"),
    (f"{F} <=> 0.1", "false"),
    (f"{F} != 0.1", "true"),
    (f"{F} IN (0.1, 1)", "false"),
    (f"{F} BETWEEN 0 AND 0.1", "false"),
    (f"{F} BETWEEN 0.1 AND 1", "true"),
    (f"{F} = 1", "false"),
    (f"coalesce({F}, 1.5)", DOUBLE_TENTH),
    (f"nvl({F}, 1.5)", DOUBLE_TENTH),
    (f"CASE WHEN true THEN {F} ELSE 1.5 END", DOUBLE_TENTH),
    (f"array({F}, 1.5)", f"[{DOUBLE_TENTH}, 1.5]"),
])
def test_float_widens_as_spark_in_both_dialects(session, dialect, code, want):
    assert _one(session, f"SELECT CAST({code} AS STRING) AS a", dialect) == want


@pytest.mark.parametrize("code, spark, databricks", [
    (f"{F} * 3", "0.3", "0.30000000447034836"),  # a whole number keeps a FLOAT in Spark SQL only
    (f"{F} % 3", "0.1", DOUBLE_TENTH),
    ("pmod(CAST(-0.1 AS FLOAT), 3)", "2.9", "2.899999998509884"),
    (f"greatest({F}, 0)", "0.1", DOUBLE_TENTH),
    (f"coalesce({F}, 1)", "0.1", DOUBLE_TENTH),
    (f"if(true, {F}, 1)", "0.1", DOUBLE_TENTH),
    (f"array({F}, 1)", "[0.1, 1.0]", f"[{DOUBLE_TENTH}, 1.0]"),
    (f"{F} = '0.1'", "true", "false"),  # Spark SQL compares text as a FLOAT; ANSI as a DOUBLE
    (f"{F} IN ('0.1')", "true", "false"),
    (f"{F} * CAST(3 AS FLOAT)", "0.3", "0.3"),  # FLOAT with FLOAT stays a FLOAT
])
def test_whole_numbers_and_text_differ_by_dialect(session, code, spark, databricks):
    assert _one(session, f"SELECT CAST({code} AS STRING) AS a", "spark") == spark
    assert _one(session, f"SELECT CAST({code} AS STRING) AS a", "databricks") == databricks


@pytest.mark.parametrize("dialect", ("spark", "databricks"))
@pytest.mark.parametrize("where, want", [
    ("f = 0.1", "0"), ("f = d", "0"), ("f IN (0.1, 0.2)", "0"), ("f BETWEEN 0.1 AND 1", "1"),
])
def test_float_column_compared_with_a_decimal(session, dialect, where, want):
    assert _one(session, f"SELECT count(*) AS a FROM t WHERE {where}", dialect) == want


@pytest.mark.parametrize("dialect", ("spark", "databricks"))
@pytest.mark.parametrize("code, want", [
    ("f / i", "0.033333333830038704"),
    ("f + d", "0.20000000149011612"),
    ("coalesce(f, d)", DOUBLE_TENTH),
    ("array(f, d)", f"[{DOUBLE_TENTH}, 0.1]"),
    ("f * s", "0.010000000149011612"),
    ("transform(af, x -> x / 2)", "[0.05000000074505806]"),
    ("filter(af, x -> x = 0.1)", "[]"),
    ("transform(af, x -> coalesce(x, 1.5))", f"[{DOUBLE_TENTH}]"),
])
def test_float_columns_and_lambdas(session, dialect, code, want):
    assert _one(session, f"SELECT CAST({code} AS STRING) AS a FROM t", dialect) == want


@pytest.mark.parametrize("dialect", ("spark", "databricks"))
def test_a_widened_division_keeps_its_name(session, dialect):
    output = _output(session, "SELECT f / i FROM t", dialect)
    assert output["columns"] == ["(f / i)"], output["columns"]


def test_a_guarded_case_is_typed_only_by_one_value_type():
    # #4016 review: a CASE whose other branches only stop (ERROR) takes its value's type; two value types, none
    from sqlglot import exp, parse_one

    from fabric_desktop.databricks_builtins_sql import _guarded_type

    def case(*values):
        node = parse_one("CASE WHEN a THEN 1 WHEN b THEN 2 ELSE 3 END")
        for slot, (value, kind) in zip([*node.args["ifs"], None], values, strict=True):
            branch = exp.Anonymous(this="ERROR", expressions=[]) if kind is None else exp.column(value)
            if kind is not None:
                branch.type = kind
            if slot is None:
                node.set("default", branch)
            else:
                slot.set("true", branch)
        node.type = exp.DataType.build("UNKNOWN")
        return node

    assert _guarded_type(case(("x", "FLOAT"), ("e", None), ("x", "FLOAT"))).sql() == "FLOAT"
    assert _guarded_type(case(("x", "FLOAT"), ("e", None), ("y", "DOUBLE"))).is_type(exp.DataType.Type.UNKNOWN)


@pytest.mark.parametrize("dialect", ("spark", "databricks"))
@pytest.mark.parametrize("call", ("greatest", "least"))
def test_greatest_of_a_float_a_decimal_and_text_does_not_answer(session, dialect, call):
    # #4017 review: Spark stops on greatest(f, 0.5, s) (DATA_DIFF_TYPES); Spark SQL's text partner is left out of
    # the widening, so the FLOAT isn't cast with the text into an answer (1.0)
    result = session.execute(CellRequest(f"SELECT {call}(f, 0.5, s) AS a FROM t", "sql", dialect))
    assert result.status != "ok", result.outputs
