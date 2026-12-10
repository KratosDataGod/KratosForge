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
         "array(named_struct('l', array(0, 5, 6))), map(1, named_struct('l', array(0, 8))))")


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
