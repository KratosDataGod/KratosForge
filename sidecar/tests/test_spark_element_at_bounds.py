"""WR-377: try_element_at(a, 0) gave NULL where Spark stops on index 0 for it too (INVALID_INDEX_OF_ZERO), with ANSI
on or off; and Databricks SQL's element_at(a, i) (ANSI on) gave NULL for an index past either end, where Databricks
stops with INVALID_ARRAY_INDEX_IN_ELEMENT_AT. Spark SQL (ANSI off) keeps NULL, try_element_at keeps NULL in both,
and a map's key is never an index. Answers are Spark 3.5.5's with spark.sql.ansi.enabled on (Databricks) and off."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE t (a ARRAY<INT>, m MAP<INT, STRING>, k INT, n ARRAY<INT>); "
         "INSERT INTO t VALUES (array(1, 2, 3), map(1, 'a', 2, 'b'), 2, NULL)")
ZERO = "The index 0 is invalid"
OUT = "[INVALID_ARRAY_INDEX_IN_ELEMENT_AT] The index {i} is out of bounds. The array has 3 elements."


def _session(dialect):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", dialect))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run(TABLE)).startswith("error")
    return session, run


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session, run = _session(request.param)
    run.dialect = request.param
    yield run
    session.close()


@pytest.mark.parametrize("code", ["SELECT try_element_at(a, 0) FROM t", "SELECT try_element_at(array(1, 2, 3), 0)",
                                  "SELECT element_at(a, 0) FROM t", "SELECT try_element_at(a, k - 2) FROM t"])
def test_index_0_stops_in_try_element_at_too(run, code):
    assert ZERO in str(run(code))


@pytest.mark.parametrize("index", ["9", "-9", "k + 2", "-4", "-9223372036854775808"])
def test_past_either_end(run, index):
    got = run(f"SELECT element_at(a, {index}) FROM t")
    if run.dialect == "databricks":
        shown = {"k + 2": "4"}.get(index, index)
        assert OUT.format(i=shown) in str(got)
    else:
        assert got == [[None]]
    assert run(f"SELECT try_element_at(a, {index}) FROM t") == [[None]]


@pytest.mark.parametrize("code, want", [
    ("SELECT element_at(a, -1), element_at(a, 3), element_at(a, k), element_at(a, -3) FROM t", [[3, 3, 2, 1]]),
    ("SELECT element_at(m, 9), try_element_at(m, 0), element_at(m, 1) FROM t", [[None, None, "a"]]),
    ("SELECT try_element_at(map(0, 'z'), 0)", [["z"]]),
    ("SELECT element_at(n, 9) FROM t", [[None]]),  # a NULL array is NULL, ANSI or not
])
def test_in_bounds_and_maps_answer_as_before(run, code, want):
    assert run(code) == want
