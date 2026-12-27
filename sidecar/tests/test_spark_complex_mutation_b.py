"""spark_complex.py's reverse of an array (WR-348) and text casts of arrays, maps and structs (WR-163, WR-165), at
their edges (docs/quality/mutation/batch-752.md). Values are what Spark 3.5 gives for the same query."""

from __future__ import annotations

import pytest
import sqlglot
from sqlglot import exp

from fabric_desktop import spark_complex as sc
from fabric_desktop import spark_json
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    assert _run(session, "CREATE TABLE rc (a ARRAY<INT>, b ARRAY<INT>, s STRING); "
                         "INSERT INTO rc VALUES (array(1, 2), array(3), 'xy')", "databricks") is not None
    yield session
    session.close()


def _run(session, code, dialect):
    result = session.execute(CellRequest(code, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output.get("rows")


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize("query, rows", [
    ("SELECT reverse(a || b) FROM rc", [["[3, 2, 1]"]]),
    ("SELECT reverse(concat(a, b)) FROM rc", [["[3, 2, 1]"]]),
    ("SELECT reverse((s || 'z')) FROM rc", [["zyx"]]),
])
def test_a_reverse_of_a_concat_of_array_columns_is_an_array(session, dialect, query, rows):
    assert _run(session, query, dialect) == rows


def _e(sql):
    return sqlglot.parse_one(sql, read="spark")


@pytest.mark.parametrize("sql, shaped", [
    ("array(1) || x", True),
    ("x || array(1)", True),
    ("x || y", False),
    ("CASE WHEN c THEN array(1) END", True),
    ("CASE WHEN c THEN array(1) ELSE x END", False),
    ("CASE WHEN c THEN NULL END", False),
])
def test_array_shaped_reads_a_concat_and_each_value_of_a_case(sql, shaped):
    assert sc._array_shaped(_e(sql)) is shaped


def test_in_arg_is_a_typed_node_inside_a_fixs_argument():
    tree = _e("f(g(x))")
    inner = next(n for n in tree.find_all(exp.Anonymous) if n.name == "g")
    col = tree.find(exp.Column)
    assert sc._in_arg(None) is False
    assert sc._in_arg(col) is False  # no type a rewrite gave
    col.meta[sc.TYPED] = True
    assert sc._in_arg(col) is False  # typed, but in no argument
    inner.meta[sc._ARG] = True
    assert sc._in_arg(col) is True
    col.meta[sc._ARG] = True
    assert sc._in_arg(col) is True


def test_a_text_cast_refuses_a_struct_whose_field_has_no_type():
    struct = exp.DataType(this=exp.DataType.Type.STRUCT,
                          expressions=[exp.ColumnDef(this=exp.to_identifier("a"))], nested=True)
    with pytest.raises(spark_json.Refused, match="a field's type couldn't be worked out"):
        sc._text_sql("v", struct, None)


@pytest.mark.parametrize("dtype", [exp.DataType(this=exp.DataType.Type.ARRAY, nested=True),
                                   exp.DataType(this=exp.DataType.Type.MAP, nested=True)])
def test_a_text_cast_refuses_an_array_or_map_without_its_types(dtype):
    with pytest.raises(spark_json.Refused, match="to STRING can't be written here as Spark writes it"):
        sc._text_sql("v", dtype, None)
