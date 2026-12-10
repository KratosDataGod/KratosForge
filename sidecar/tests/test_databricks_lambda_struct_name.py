"""WR-364: a lambda argument named like one of the table's columns, then read as a struct (n.l in
transform(sa, n -> n.l) over a table with a column n), stopped with a binder error: DuckDB binds n.l to the
column n before the lambda's n, where Spark and Databricks read the lambda's. It is now written
STRUCT_EXTRACT(n, 'l'), which DuckDB reads from the lambda's argument."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE q (n INT, st STRUCT<s: STRUCT<l: ARRAY<INT>>>, sa ARRAY<STRUCT<l: ARRAY<INT>>>, "
         "ma MAP<INT, STRUCT<l: ARRAY<INT>>>); INSERT INTO q VALUES (1, named_struct('s', named_struct('l', array(0, 7))), "
         "array(named_struct('l', array(0, 5, 6))), map(1, named_struct('l', array(0, 8)))); "
         "CREATE TABLE t (l INT, v INT, n INT, sa ARRAY<STRUCT<l: ARRAY<INT>>>, mm MAP<INT, ARRAY<INT>>, a ARRAY<INT>); "
         "INSERT INTO t VALUES (7, 7, 1, array(named_struct('l', array(4, 5))), map(1, array(3, 4)), array(5, 6, 8))")


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    run.dialect = request.param  # type: ignore[attr-defined]
    assert not str(run(TABLE)).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("code, want", [
    ("transform(sa, n -> n.l[1])[0]", 5),  # the bug as found: q has a column n
    ("transform(sa, n -> n.L[1])[0]", 5),  # a field named in another case
    ("transform_values(ma, (k, n) -> n.l[1])[1]", 8),
    ("map_filter(ma, (k, n) -> n.l[1] = 8)[1].l[1]", 8),
    ("transform(array(st), n -> n.s.l[1])[0]", 7),  # two fields deep
    ("aggregate(sa, 0, (n, x) -> n + x.l[1])", 5),
    ("exists(sa, n -> n.l[1] = 5)", True),
    ("transform(sa, x -> x.l[n])[0]", 5),  # no clash: still the field, with the column n as the index
])
def test_lambda_argument_wins_over_column(run, code, want):
    assert run(f"SELECT {code} FROM q") == [[want]]


def test_whole_field(run):
    assert run("SELECT transform(sa, n -> n.l)[0] FROM q") == [[[0, 5, 6]]] or \
        run("SELECT transform(sa, n -> n.l)[0] FROM q") == [["[0, 5, 6]"]]


def test_out_of_range_still_by_dialect(run):
    got = run("SELECT transform(sa, n -> n.l[5])[0] FROM q")
    if run.dialect == "databricks":  # type: ignore[attr-defined]
        assert "INVALID_ARRAY_INDEX" in str(got)
    else:
        assert got == [[None]]


@pytest.mark.parametrize("code, want", [
    # Fifth's review of WR-363: each lambda argument shares its name with a column of t
    ("transform(sa, l -> l.l[0])", "[4]"),
    ("transform_values(mm, (k, v) -> v[n])", "[(1, 4)]"),  # Databricks' index check wrote {'a': v}: DuckDB read column v
    ("transform(a, (x, n) -> a[n])", "[5, 6, 8]"),
    ("transform(a, n -> named_struct('i', n).i)", "[5, 6, 8]"),  # a struct of the lambda's n, not the column's 1
    ("zip_with(a, a, (n, v) -> named_struct('i', n, 'j', v).j)", "[5, 6, 8]"),
])
def test_a_lambda_argument_named_like_a_column(run, code, want):
    got = run(f"SELECT {code} FROM t")
    assert str(got[0][0]) == want, got


def test_an_index_of_a_lambda_argument_named_like_a_column(run):
    """transform(a, n -> a[n]): n is each element (5, 6, 8), past the end of a: Databricks stops, Spark is NULL.
    Before, Databricks' index check read the column n (1) and gave [6, 6, 6]."""
    got = run("SELECT transform(a, n -> a[n]) FROM t")
    if run.dialect == "databricks":  # type: ignore[attr-defined]
        assert "INVALID_ARRAY_INDEX" in str(got) and "index 5" in str(got)
    else:
        assert got in ([[[None, None, None]]], [["[None, None, None]"]])
