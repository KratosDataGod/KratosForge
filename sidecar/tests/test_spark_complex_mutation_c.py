"""spark_complex.py's array index from 0 (WR-354..WR-364) and the typing it reads (_value_type's helpers), at
their edges (docs/quality/mutation/batch-790.md and batch-792.md). Values are what Spark 3.5 gives for the same
query."""

from __future__ import annotations

import duckdb
import pytest
import sqlglot
from sqlglot import exp

from fabric_desktop import spark_complex as sc
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE mc (n INT, i INT, sa ARRAY<STRUCT<l: ARRAY<INT>>>); "
         "INSERT INTO mc VALUES (1, 1, array(named_struct('l', array(0, 5, 6))))")


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run(TABLE)).startswith("error")
    yield run
    session.close()


def test_element_at_of_a_lambda_field_named_like_a_column(run):
    # element_at's rewrite writes n.l as a column with table n: still the lambda's n, not the table's column n
    assert run("SELECT transform(sa, n -> element_at(n.l, i + 1))[0] FROM mc") == [[5]]


def _offsets(query: str, ansi: bool = False) -> str:
    con = duckdb.connect()
    try:
        con.execute("CREATE TABLE q (a INT[], n INT, j JSON, d DOUBLE, s VARCHAR)")
        statement = sc.mark_calls(sqlglot.parse_one(query, read="spark"))
        return sc._index_offsets(statement, con, ansi=ansi).sql("duckdb")
    finally:
        con.close()


def test_a_literal_index_is_left_a_literal():
    # a whole number written in the query needs no guard against a negative index; a column does
    assert _offsets("SELECT a[1], a[n] FROM q") == "SELECT a[2], a[NULLIF(GREATEST(n, -1), -1) + 1] FROM q"


def test_an_index_on_what_is_neither_array_nor_map_is_left_to_sqlglot():
    # a DuckDB JSON column: not an array, so no guard and sqlglot's own offset
    assert _offsets("SELECT j[n], j[1] FROM q") == "SELECT j[n], j[2] FROM q"


def test_an_index_that_is_no_whole_number_is_left_to_sqlglot():
    assert _offsets("SELECT a[d], a[s] FROM q") == "SELECT a[d], a[s] FROM q"


def test_element_at_of_a_quoted_lambda_name(run):
    # the lambda's name keeps its quotes when its field is read with STRUCT_EXTRACT
    assert run("SELECT transform(sa, `x y` -> element_at(`x y`.l, i + 1))[0] FROM mc") == [[5]]


def test_a_struct_in_a_lambda_wraps_only_its_bare_lambda_names():
    tree = sc._lambda_fields(sqlglot.parse_one("SELECT LIST_TRANSFORM(a, x -> {'k': x, 'j': 2}) FROM t", read="duckdb"))
    # read the tree, not the writer's text: sqlglot 30.27 writes a DuckDB lambda as LAMBDA x : ...
    fields = {f.name: f.expression for f in tree.find(exp.Struct).expressions}
    assert isinstance(fields["k"], exp.Coalesce) and fields["k"].this.sql() == "x" and not fields["k"].expressions
    assert fields["j"] == exp.Literal.number(2)
    # a field that is no name = value pair is left as it is
    tree = sqlglot.parse_one("SELECT LIST_TRANSFORM(a, x -> {'k': x}) FROM t", read="duckdb")
    tree.find(exp.Struct).replace(exp.Struct(expressions=[exp.column("x")]))
    assert sc._lambda_fields(tree).find(exp.Coalesce) is None


def test_whole_literal():
    assert sc._whole_literal(exp.Literal.number(3)) is True
    assert sc._whole_literal(exp.Literal.string("3")) is False
    assert sc._whole_literal(exp.column("n")) is False


def test_element_type_of_what_is_not_an_array():
    assert sc._element_type(None) is None
    assert sc._element_type(exp.DataType.build("MAP<INT, STRING>")) is None
    assert sc._element_type(exp.DataType.build("STRUCT<l INT>")) is None
    assert sc._element_type(exp.DataType.build("ARRAY<INT>")).sql() == "INT"


def _identifiers(query: str, read: str = "spark") -> dict[str, exp.Expr]:
    """Each lambda body's bare identifier, by name (the last one of a name wins)."""
    tree = sqlglot.parse_one(query, read=read)
    return {n.name: n for n in tree.find_all(exp.Identifier) if not isinstance(n.parent, exp.Lambda)}


def test_lambda_host_of_aggregate_and_of_other_places():
    found = _identifiers("SELECT aggregate(a, 0, (acc, x) -> acc + x) FROM q")
    assert sc._lambda_host(found["x"]).sql() == "a"  # aggregate's element
    assert sc._lambda_host(found["acc"]) is None  # its accumulator is no element of a
    found = _identifiers("SELECT array_sort(a, (l, r) -> l - r), filter(a, (x, j) -> j > 0) FROM q")
    assert sc._lambda_host(found["l"]) is None  # a comparator's argument: not read here
    assert sc._lambda_host(found["j"]) is None  # filter's index, not an element
    found = _identifiers("SELECT transform(a, (x, j) -> x + j) FROM q")
    assert sc._lambda_host(found["x"]).sql() == "a"
    assert sc._lambda_host(found["j"]) is None


def test_map_entries_type_of_what_is_not_a_map():
    array = exp.DataType.build("ARRAY<INT>")
    assert sc._map_entries_type(None, "MAP_VALUES") is None
    assert sc._map_entries_type(array, "MAP_VALUES") is None
    assert sc._map_entries_type(array, "MAP_ENTRIES") is None
    assert sc._map_entries_type(exp.DataType.build("MAP<INT, STRING>"), "MAP_VALUES").sql() == "ARRAY<TEXT>"


def test_map_from_entries_needs_both_key_and_value():
    only_key = exp.DataType.build("ARRAY<STRUCT<key INT>>")
    only_value = exp.DataType.build("ARRAY<STRUCT<value INT>>")
    assert sc._map_entries_type(only_key, "MAP_FROM_ENTRIES") is None
    assert sc._map_entries_type(only_value, "MAP_FROM_ENTRIES") is None
    both = exp.DataType.build("ARRAY<STRUCT<key INT, value TEXT>>")
    assert sc._map_entries_type(both, "MAP_FROM_ENTRIES").sql() == "MAP<INT, TEXT>"


def test_accumulator_read_inside_an_inner_lambda_of_merge():
    tree = sqlglot.parse_one("SELECT LIST_REDUCE(l, (kf_a, kf_b) -> MY_FN(x, y -> kf_a.s)) FROM t", read="duckdb")
    accumulator = tree.find(exp.Dot)
    reduce_ = sc._reduce_of_accumulator(accumulator)
    assert reduce_ is not None and str(reduce_.this).upper() == "LIST_REDUCE"


def test_only_kf_a_s_is_the_accumulator():
    tree = sqlglot.parse_one("SELECT LIST_REDUCE(l, (kf_a, kf_b) -> kf_a.s + kf_b.s + kf_a.x) FROM t", read="duckdb")
    for dot in list(tree.find_all(exp.Dot)):  # as columns with a table, as sqlglot may read them
        dot.replace(exp.column(dot.expression.name, table=dot.this.name))
    found = {c.sql(): sc._reduce_of_accumulator(c) for c in tree.find_all(exp.Column) if c.table}
    assert found["kf_a.s"] is not None
    assert found["kf_b.s"] is None
    assert found["kf_a.x"] is None


def test_reduce_start_reads_the_first_argument():
    from sqlglot.optimizer.annotate_types import annotate_types
    tree = sqlglot.parse_one("SELECT LIST_REDUCE(LIST_CONCAT([{'s': 1, 'x': NULL}], l), (kf_a, kf_b) -> kf_a) FROM t",
                             read="duckdb")
    annotate_types(tree, dialect="duckdb")
    start = sc._reduce_start(tree.find(exp.Anonymous), {})
    assert start is not None and start.is_type(*exp.DataType.INTEGER_TYPES)
    tree = sqlglot.parse_one("SELECT LIST_REDUCE(LIST_CONCAT([{'x': 'e', 's': 1}], l), (kf_a, kf_b) -> kf_a) FROM t",
                             read="duckdb")
    annotate_types(tree, dialect="duckdb")
    start = sc._reduce_start(tree.find(exp.Anonymous), {})  # the field named s, wherever it is
    assert start is not None and start.is_type(*exp.DataType.INTEGER_TYPES)


def test_reduce_start_of_a_reduce_with_no_arguments():
    assert sc._reduce_start(exp.Anonymous(this="LIST_REDUCE", expressions=[]), {}) is None


def test_sort_array_of_a_lambda_variable_is_an_array():
    from sqlglot.optimizer.annotate_types import annotate_types
    from sqlglot.optimizer.qualify import qualify
    schema = {"q": {"aa": "ARRAY<ARRAY<INT>>"}}
    tree = qualify(sqlglot.parse_one("SELECT transform(aa, x -> sort_array(x)) FROM q", read="spark"),
                   schema=schema, dialect="spark")
    annotate_types(tree, schema=schema, dialect="spark")
    # sqlglot 30.24 folded SortArray into ArraySort; find whichever node this version parses sort_array to
    sort = tree.find(exp.Transform).expression.find(*sc._SAME_ARRAY)
    assert sort is not None
    assert sc._value_type(sort, {}).sql("spark") == "ARRAY<INT>"


def test_a_lambda_field_keeps_its_name_as_written():
    tree = sqlglot.parse_one("SELECT transform(sa, n -> n.l), transform(sa, `N` -> `N`.l) FROM t", read="spark")
    # read the tree, not the writer's text: sqlglot 30.27 writes a DuckDB lambda as LAMBDA x : ...
    reads = [(f.expressions[0].this.this, f.expressions[0].this.quoted, f.expressions[1].name)
             for f in sc._lambda_fields(tree).find_all(exp.Anonymous) if f.name.upper() == "STRUCT_EXTRACT"]
    assert reads == [("n", False, "l"), ("N", True, "l")]


def test_array_of_an_untyped_value_is_not_typed():
    assert sc._value_type(sqlglot.parse_one("array(x)", read="spark"), {}) is None


def test_map_entries_type():
    entries = sc._map_entries_type(exp.DataType.build("MAP<INT, STRING>"), "MAP_ENTRIES")
    assert entries.sql() == "ARRAY<STRUCT<key INT, value TEXT>>"


def test_transform_giving_an_untyped_value_is_not_typed():
    assert sc._value_type(sqlglot.parse_one("transform(x, y -> z)", read="spark"), {}) is None


def test_a_field_is_read_only_from_a_dot():
    held = exp.Anonymous(this="F", expressions=[])  # f() giving a struct
    held.type = exp.DataType.build("STRUCT<l ARRAY<INT>>")
    assert sc._value_type(exp.Add(this=held, expression=exp.to_identifier("l")), {}) is None  # f() + l, not f().l
    assert sc._value_type(exp.Dot(this=held.copy(), expression=exp.to_identifier("l")), {}).sql() == "ARRAY<INT>"


def test_case_is_typed_from_any_branch():
    case = sqlglot.parse_one("CASE WHEN p THEN a ELSE b END", read="spark")
    case.args["ifs"][0].args["true"].type = exp.DataType.build("ARRAY<INT>")
    assert sc._value_type(case, {}).sql() == "ARRAY<INT>"


def _typed(name: str, dtype: str) -> exp.Expr:
    column = exp.column(name)
    column.type = exp.DataType.build(dtype)
    return column


def test_only_map_concat_is_typed_from_its_maps():
    other = exp.Anonymous(this="F", expressions=[_typed("m", "MAP<INT, STRING>")])
    assert sc._value_type(other, {}) is None
    joined = exp.Anonymous(this="MAP_CONCAT", expressions=[_typed("x", "INT"), _typed("m", "MAP<INT, STRING>")])
    assert sc._value_type(joined, {}).sql() == "MAP<INT, TEXT>"


def test_map_keys_of_a_map():
    assert sc._value_type(exp.MapKeys(this=_typed("m", "MAP<INT, STRING>")), {}).sql() == "ARRAY<INT>"
    assert sc._value_type(exp.MapKeys(this=_typed("a", "ARRAY<INT>")), {}) is None  # not a map
    assert sc._value_type(exp.MapKeys(this=exp.column("u")), {}) is None  # untyped
    bare = exp.column("m")
    bare.type = exp.DataType(this=exp.DataType.Type.MAP, expressions=[], nested=True)  # a MAP without its types
    assert sc._value_type(exp.MapKeys(this=bare), {}) is None


def test_struct_of_name_value_pairs():
    struct = exp.Struct(expressions=[exp.PropertyEQ(this=exp.to_identifier("k"), expression=_typed("a", "INT"))])
    assert sc._value_type(struct, {}).sql() == "STRUCT<k INT>"
