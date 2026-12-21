"""WR-348: reverse() of an array reverses it in Databricks SQL and Spark SQL on the DuckDB engine, as in Spark, where
it stopped with a DuckDB binder error (DuckDB's REVERSE takes text only). An array is known from the session's
tables, from the query's own types, or from a function that always gives one (split, transform, array_sort, ...);
text still reverses as text."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    assert _run(session, "CREATE TABLE r (a ARRAY<INT>, s STRING, v ARRAY<VARIANT>); "
                         "INSERT INTO r VALUES (array(1, 3, 2, 2), 'a,b', array(parse_json('1'), parse_json('2')))",
                "databricks") is not None
    yield session
    session.close()


def _run(session, code, dialect):
    result = session.execute(CellRequest(code, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output.get("rows")


CASES = [
    ("SELECT reverse(array(1, 2, 3))", [["[3, 2, 1]"]]),
    ("SELECT reverse(array())", [["[]"]]),
    ("SELECT reverse(array('x', NULL))", [["[None, 'x']"]]),
    ("SELECT reverse(a), reverse(s) FROM r", [["[2, 2, 3, 1]", "b,a"]]),
    ("SELECT to_json(reverse(a)) FROM r", [["[2,2,3,1]"]]),
    ("WITH c AS (SELECT a FROM r) SELECT reverse(a) FROM c", [["[2, 2, 3, 1]"]]),
    ("SELECT reverse(sequence(1, 3))", [["[3, 2, 1]"]]),
    ("SELECT reverse(split(s, ',')) FROM r", [["['b', 'a']"]]),
    ("SELECT reverse(transform(a, x -> x + 1)) FROM r", [["[3, 3, 4, 2]"]]),
    ("SELECT reverse(filter(a, x -> x > 1)) FROM r", [["[2, 2, 3]"]]),
    ("SELECT reverse(array_distinct(a)) FROM r", [["[2, 3, 1]"]]),
    ("SELECT reverse(array_union(a, a)) FROM r", [["[2, 3, 1]"]]),
    ("SELECT reverse(array_except(a, array(3))) FROM r", [["[2, 1]"]]),
    ("SELECT reverse(array_intersect(a, array(3, 2))) FROM r", [["[2, 3]"]]),
    ("SELECT reverse(array_sort(a)) FROM r", [["[3, 2, 2, 1]"]]),
    ("SELECT reverse(sort_array(a, false)) FROM r", [["[1, 2, 2, 3]"]]),
    ("SELECT reverse(slice(a, 1, 2)) FROM r", [["[3, 1]"]]),
    ("SELECT reverse(map_keys(map(1, 2)))", [["[1]"]]),
    ("SELECT reverse(collect_list(a[0])) FROM r", [["[1]"]]),
    # a reverse inside another, or inside a call another rewrite writes out again (WR-348 review)
    ("SELECT reverse(reverse(a)) FROM r", [["[1, 3, 2, 2]"]]),
    ("SELECT reverse(reverse(array(1, 2, 3)))", [["[1, 2, 3]"]]),
    ("SELECT reverse(array_distinct(reverse(array(1, 2, 3))))", [["[1, 2, 3]"]]),
    ("SELECT reverse(array_distinct(reverse(array_distinct(array(1, 2, 3)))))", [["[1, 2, 3]"]]),
    ("SELECT size(reverse(a)) FROM r", [[4]]),
    ("SELECT reverse(concat(a, array(9))) FROM r", [["[9, 2, 2, 3, 1]"]]),
    ("SELECT reverse(concat(array(1), array(2)))", [["[2, 1]"]]),
    ("SELECT reverse(coalesce(split(s, ','), array())) FROM r", [["['b', 'a']"]]),
    ("SELECT transform(array(1), x -> reverse(CAST(array(x, 2) AS ARRAY<INT>)))", [["[[2, 1]]"]]),
    ("SELECT reverse(CAST(NULL AS ARRAY<INT>))", [[None]]),
    # text stays text
    ("SELECT reverse(reverse(s)), reverse(concat(s, 'x')) FROM r", [["a,b", "xb,a"]]),
    ("SELECT reverse('abc'), reverse(NULL)", [["cba", None]]),
    ("SELECT reverse(upper(s)), reverse(substr(s, 1, 2)) FROM r", [["B,A", ",a"]]),
    ("SELECT reverse(CASE WHEN true THEN s END) FROM r", [["b,a"]]),
]


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize(("code", "want"), CASES)
def test_reverse_reverses_an_array_and_text(session, dialect, code, want):
    assert _run(session, code, dialect) == want


def test_reverse_of_a_variant_array_is_a_variant_array(session):
    assert _run(session, "SELECT to_json(reverse(v)) FROM r", "databricks") == [["[2,1]"]]
    assert "= can't compare a VARIANT value" in _run(session, "SELECT reverse(v) = v FROM r", "databricks")


@pytest.mark.parametrize(("code", "want"), [
    ("SELECT REVERSE(CAST(x AS INT[]))", "LIST_REVERSE(CAST(x AS INT[]))"),
    ("SELECT REVERSE(COALESCE(STR_SPLIT(s, ','), []))", "LIST_REVERSE(COALESCE(STR_SPLIT(s, ','), []))"),
    ("SELECT REVERSE(COALESCE(s, 'x'))", "REVERSE(COALESCE(s, 'x'))"),
    ("SELECT REVERSE(CAST(x AS TEXT))", "REVERSE(CAST(x AS TEXT))"),
])
def test_an_untyped_reverse_is_read_by_its_shape(code, want):
    """When the session's tables can't type the statement, a reverse is an array's only by its argument's shape."""
    from sqlglot import parse_one

    from fabric_desktop.spark_complex import _reverse_arrays

    class NoTables:
        def execute(self, *args, **kwargs):
            raise RuntimeError("no tables")

    written = _reverse_arrays(parse_one(code, read="duckdb"), NoTables()).sql("duckdb")
    assert written == f"SELECT {want}"
