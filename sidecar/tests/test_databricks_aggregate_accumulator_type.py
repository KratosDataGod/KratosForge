"""WR-362: aggregate's accumulator typed from its start value. sql._REDUCE_FINISH hands merge the accumulator as kf_a.s
and finish as LIST_REDUCE(...).s, which sqlglot can't type, so a reverse of it (in finish, or of acc in merge)
stopped with DuckDB's binder error, an index on it (a -> a[n + 1]) read the element before (0 for 1), and a reverse
of the aggregate's own array result stopped too. Databricks and Spark keep the accumulator in the start value's type
(a merge returning another type is refused), so that type is the accumulator's."""

from __future__ import annotations

import time

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from tests.cpu_time import gc_paused

TABLE = ("CREATE TABLE r (aa ARRAY<ARRAY<INT>>, n INT); INSERT INTO r VALUES "
         "(array(array(1, 2), array(3, 4)), 0)")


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
    ("SELECT aggregate(aa, array(0), (acc, x) -> concat(acc, x), a -> reverse(a)) FROM r", [["[4, 3, 2, 1, 0]"]]),
    ("SELECT aggregate(aa, array(0), (acc, x) -> concat(reverse(acc), x)) FROM r", [["[2, 1, 0, 3, 4]"]]),
    ("SELECT aggregate(aa, array(0), (acc, x) -> reverse(x), a -> reverse(a)) FROM r", [["[3, 4]"]]),
    ("SELECT reduce(aa, array(0), (acc, x) -> concat(acc, x), a -> reverse(a)[n]) FROM r", [[4]]),
    ("SELECT aggregate(aa, array(0), (acc, x) -> concat(acc, x), a -> a[n + 1]) FROM r", [[1]]),  # 0 before
    ("SELECT aggregate(aa, array(0), (acc, x) -> concat(acc, x))[n + 1] FROM r", [[1]]),
    ("SELECT reverse(array(aggregate(aa, array(0), (acc, x) -> concat(acc, x)))[0]) FROM r", [["[4, 3, 2, 1, 0]"]]),
    ("SELECT transform(array(aggregate(aa, array(0), (acc, x) -> concat(acc, x))), y -> reverse(y)) FROM r",
     [["[[4, 3, 2, 1, 0]]"]]),
    ("SELECT aggregate(aa, 'z', (acc, x) -> acc || x[0], a -> reverse(a)) FROM r", [["31z"]]),  # text stays text
    ("SELECT aggregate(aa, 0, (acc, x) -> acc + x[0], a -> a * 10) FROM r", [[40]]),  # as before
])
def test_a_reverse_or_index_of_the_accumulator_answers(run, code, want):
    assert run(code) == want


def test_a_deep_chain_of_reversed_aggregates_stays_linear(run):
    def took(depth):
        value = "aa"
        for _ in range(depth):
            value = f"array(reverse(aggregate({value}, array(0), (acc, x) -> concat(acc, x))))"
        with gc_paused():  # tests/cpu_time.py: a collection isn't this work's time
            start = time.thread_time()
            got = run(f"SELECT size({value}) FROM r")
            assert got == [[1]], got
            return time.thread_time() - start
    took(1)
    # the best of three each, over a 0.2 s floor: a loaded CI runner's one slow read failed the 0.05 s floor (RM)
    small, large = min(took(2) for _ in range(3)), min(took(4) for _ in range(3))
    assert large < max(small, 0.2) * 4  # twice as deep: under the 4 times a quadratic read would take
