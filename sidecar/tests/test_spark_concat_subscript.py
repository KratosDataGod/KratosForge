"""WR-378: get(concat(a, b), i) and element_at(concat(a, b), i) stopped with DuckDB's binder error (cannot
concatenate INTEGER[] and INTEGER): sqlglot wrote them as a || b[...], which DuckDB reads as a || (b[...]).
concat(a, b)[i] was already fixed (WR-363). Every subscript of a concat, or of another operator, is now written in
parentheses. Answers are Spark 3.5.5's for the same queries."""

from __future__ import annotations

import pytest

from fabric_desktop import sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE t (a ARRAY<INT>, b ARRAY<INT>, k INT); "
         "INSERT INTO t VALUES (array(1, 2, 3), array(3, 4), 2)")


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


@pytest.mark.parametrize("code, want", [
    ("SELECT get(concat(a, b), 1) FROM t", [[2]]),
    ("SELECT element_at(concat(a, b), 2) FROM t", [[2]]),
    ("SELECT try_element_at(concat(a, b), 5) FROM t", [[4]]),
    ("SELECT get(concat(a, b), 9) FROM t", [[None]]),
    ("SELECT get(a || b, 0) FROM t", [[1]]),
    ("SELECT concat(a, b)[1], concat(a, b)[k] FROM t", [[2, 3]]),
    ("SELECT element_at(concat(array(1, 2, 3), array(3, 4)), -1)", [[4]]),
])
def test_a_subscript_of_concat_answers(run, code, want):
    assert run(code) == want


def test_the_parentheses_are_written():
    written = sql.duckdb_sql(sql.parse("SELECT get(concat(a, b), 1) FROM t", "spark")[0])
    assert "|| b[" not in written.replace('"', "")
