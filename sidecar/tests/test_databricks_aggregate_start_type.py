"""WR-350: aggregate (and reduce) without a finish lambda, whose start value is another type than the array's
elements: a number summed over VARIANTs, text built over numbers. DuckDB's LIST_REDUCE keeps its accumulator in
the elements' type, so these stopped with a binder error, where Databricks answers. They are now written as the
call with a finish lambda is, with the accumulator itself as the answer."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE t (n INT, l ARRAY<VARIANT>, i ARRAY<INT>, s ARRAY<STRING>); INSERT INTO t VALUES "
         "(1, array(parse_json('10'), parse_json('5')), array(1, 2), array('a', 'bc')), "
         "(2, NULL, NULL, NULL), "
         "(3, array(), array(), array())")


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
    assert not str(run(TABLE)).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("code, want", [
    ("SELECT aggregate(l, 0, (a, x) -> a + x::int) FROM t ORDER BY n", [[15], [None], [0]]),  # over VARIANTs
    ("SELECT reduce(l, 0, (a, x) -> a + x::int) FROM t ORDER BY n", [[15], [None], [0]]),
    ("SELECT aggregate(l, '', (a, x) -> a || x::string) FROM t ORDER BY n", [["105"], [None], [""]]),
    ("SELECT aggregate(i, '', (a, x) -> a || cast(x AS STRING)) FROM t ORDER BY n", [["12"], [None], [""]]),
    ("SELECT aggregate(s, 0, (a, x) -> a + length(x)) FROM t ORDER BY n", [[3], [None], [0]]),
    ("SELECT aggregate(i, 0, (a, x) -> a + x) FROM t ORDER BY n", [[3], [None], [0]]),  # the same type, as before
    ("SELECT aggregate(i, 0, (a, x) -> a + x, a -> a * 10) FROM t ORDER BY n", [[30], [None], [0]]),
    ("SELECT aggregate(array(1, 2), named_struct('c', 0), (a, x) -> named_struct('c', a.c + x)).c", [[3]]),
    ("SELECT aggregate(aggregate(array(array(1), array(2, 3)), array(0), (a, x) -> concat(a, x)), 0, "
     "(a, x) -> a + x)", [[6]]),
    ("SELECT array_join(transform(array(array(1, 2), array(3)), y -> aggregate(y, '', (a, x) -> a || x)), ',')",
     [["12,3"]]),  # inside another lambda
])
def test_aggregate_with_a_start_of_another_type_answers(run, code, want):
    assert run(code) == want


def test_a_merge_of_another_type_than_the_start_stops_by_name(run):
    assert "merge lambda returns another type than its start value" in run(
        "SELECT aggregate(array(1, 2), 0, (a, x) -> a + x + 0.5)")
