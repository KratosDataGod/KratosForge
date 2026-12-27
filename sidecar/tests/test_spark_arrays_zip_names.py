"""WR-359: arrays_zip names each field of its struct after its array when that is a column, as Spark does, so
arrays_zip(a, a) (or q.a with r.a) has two fields named a. Spark keeps both; DuckDB's struct can't, and the query
stopped with a binder error about a duplicate struct entry. It now stops by name with what to do instead."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    dialect = request.param

    def run(code):
        result = session.execute(CellRequest(code, "sql", dialect))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run("CREATE TABLE q (a ARRAY<INT>, a2 ARRAY<INT>); CREATE TABLE r (a ARRAY<INT>); "
                       "INSERT INTO q VALUES (array(1, 2), array(9)); INSERT INTO r VALUES (array(3))")).startswith("error")
    run.dialect = dialect
    yield run
    session.close()


@pytest.mark.parametrize("code", [
    "SELECT arrays_zip(a, a) FROM q",
    "SELECT arrays_zip(q.a, r.a) FROM q, r",
    "SELECT arrays_zip(a, a2, a) FROM q",
    "SELECT size(arrays_zip(a, a)) FROM q",
])
def test_two_arrays_of_one_column_name_stop_by_name(run, code):
    got = run(code)
    assert "two of its arrays are named a. Spark names each field" in got
    assert "Give one of them another name in a subquery" in got
    where = "Databricks" if run.dialect == "databricks" else "Fabric"
    assert f"the way it runs in {where}" in got


@pytest.mark.parametrize("code, want", [
    ("SELECT arrays_zip(a, b) FROM (SELECT a, a AS b FROM q)", [["[{'a': 1, 'b': 1}, {'a': 2, 'b': 2}]"]]),
    ("SELECT arrays_zip(a, a2) FROM q", [["[{'a': 1, 'a2': 9}, {'a': 2, 'a2': None}]"]]),
    ("SELECT arrays_zip(a, transform(a, x -> x)) FROM q", [["[{'a': 1, '1': 1}, {'a': 2, '1': 2}]"]]),  # by place
    ("SELECT arrays_zip(array(1), array(2))", [["[{'0': 1, '1': 2}]"]]),
])
def test_arrays_of_other_names_zip_as_before(run, code, want):
    assert run(code) == want
