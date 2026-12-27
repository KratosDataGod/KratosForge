"""Mutation batch 836 (docs/quality/mutation/batch-836.md): the FLOAT widening of WR-982 and WR-983 in
databricks_builtins_sql.ansi_float_widening, called on its own with a DuckDB connection.

- pmod with two values is widened like %: in a cell the pmod rewrite has made it a % before this pass, so only a
  call here reaches the pass's own pmod branch. pmod with three values, and any other unknown call with two
  values, is left alone.
- A widened value that had no name keeps the name DuckDB gave it before, as a quoted alias; a value that is not
  widened gets no alias.
- _guarded_type takes a CASE's own type when sqlglot knows it, and reads only past ERROR(...) calls, not past
  any other unknown call."""

from __future__ import annotations

import duckdb
import pytest
from sqlglot import exp, parse_one

from fabric_desktop import sql
from fabric_desktop.databricks_builtins_sql import _guarded_type, ansi_float_widening

F = "CAST(0.1 AS FLOAT)"


@pytest.fixture()
def con():
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT CAST(0.1 AS FLOAT) f, 3 i")
    yield con
    con.close()


def _widened(con, code, ansi=True):
    return ansi_float_widening(parse_one(code, read="spark"), con, ansi=ansi)


def _doubles(statement):
    return [c for c in statement.find_all(exp.Cast) if c.to.is_type(exp.DataType.Type.DOUBLE)]


@pytest.mark.parametrize("ansi", (True, False))
def test_pmod_of_a_float_and_a_decimal_widens(con, ansi):
    statement = _widened(con, f"SELECT pmod({F}, 1.5) AS a", ansi)
    assert [c.this.sql("spark") for c in _doubles(statement)] == [F]


def test_pmod_of_a_float_and_a_whole_number_widens_only_in_databricks(con):
    assert len(_doubles(_widened(con, f"SELECT pmod({F}, 3) AS a"))) == 1
    assert _doubles(_widened(con, f"SELECT pmod({F}, 3) AS a", ansi=False)) == []


@pytest.mark.parametrize("code", (
    f"SELECT pmod({F}, 3, 4) AS a",  # not pmod's two values
    f"SELECT kf_udf({F}, 3) AS a",  # an unknown call with two values
    f"SELECT kf_udf({F}, 1.5) AS a",
))
def test_other_calls_are_left_alone(con, code):
    assert _doubles(_widened(con, code)) == []


def test_a_widened_value_keeps_its_name(con):
    statement = _widened(con, "SELECT f * 3, i, f * 3 AS x FROM t")
    assert len(_doubles(statement)) == 2
    names = list(con.sql(sql.duckdb_sql(statement)).columns)
    assert names == ["(f * 3)", "i", "x"]
    first, second, third = statement.expressions
    assert isinstance(first, exp.Alias) and first.args["alias"].quoted
    assert not isinstance(second, exp.Alias)  # not widened: no alias
    assert third.alias == "x"


def _case(values, kind):
    node = parse_one("CASE WHEN a THEN 1 WHEN b THEN 2 ELSE 3 END")
    for slot, (name, value_kind) in zip([*node.args["ifs"], None], values, strict=True):
        branch = exp.Anonymous(this=name, expressions=[]) if value_kind is None else exp.column(name)
        branch.type = exp.DataType.build(value_kind or "UNKNOWN")
        if slot is None:
            node.set("default", branch)
        else:
            slot.set("true", branch)
    node.type = exp.DataType.build(kind)
    return node


def test_a_case_of_a_known_type_keeps_it():
    node = _case([("x", "FLOAT"), ("ERROR", None), ("x", "FLOAT")], "DOUBLE")
    assert _guarded_type(node).sql() == "DOUBLE"


def test_a_case_reads_past_error_only():
    stops = _case([("x", "FLOAT"), ("ERROR", None), ("x", "FLOAT")], "UNKNOWN")
    assert _guarded_type(stops).sql() == "FLOAT"
    other = _case([("x", "FLOAT"), ("kf_udf", None), ("x", "FLOAT")], "UNKNOWN")
    assert _guarded_type(other).is_type(exp.DataType.Type.UNKNOWN)
