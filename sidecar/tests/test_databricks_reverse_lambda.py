"""WR-354 and WR-355, after WR-348: reverse() of an array whose type sqlglot leaves as text or unknown. WR-354:
to_json(reverse(reverse(a))) in Spark SQL was refused, as to_json read the outer reverse as text. WR-355: a reverse
of a lambda's variable (transform(aa, x -> reverse(x))) and of an element of a reversed array
(reverse(reverse(aa)[0])) stopped with DuckDB's binder error. The variable is typed by the array its lambda reads."""

from __future__ import annotations

import time

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from tests.cpu_time import gc_paused

TABLE = ("CREATE TABLE r (a ARRAY<INT>, aa ARRAY<ARRAY<INT>>, aaa ARRAY<ARRAY<ARRAY<INT>>>, s ARRAY<STRING>); "
         "INSERT INTO r VALUES (array(1, 2, 3), array(array(1, 2), array(3, 4)), array(array(array(1, 2))), "
         "array('ab', 'cd'))")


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
    run.dialect = dialect
    yield run
    session.close()


@pytest.mark.parametrize("code, want", [
    # WR-354: to_json of a reverse of a reverse
    ("SELECT to_json(reverse(reverse(a))) FROM r", [["[1,2,3]"]]),
    ("SELECT to_json(reverse(reverse(reverse(a)))) FROM r", [["[3,2,1]"]]),
    ("SELECT to_json(reverse(reverse(aa)[0])) FROM r", [["[4,3]"]]),
    # WR-355: an element of a reversed array
    ("SELECT reverse(reverse(aa)[0])[0] FROM r", [[4]]),
    ("SELECT size(reverse(reverse(aa)[1])) FROM r", [[2]]),
    ("SELECT exists(aa, x -> reverse(x)[0] = 2) FROM r", [[True]]),
    ("SELECT exists(aa, x -> reverse(x)[0] = 1) FROM r", [[False]]),
    ("SELECT size(filter(aa, x -> reverse(x)[0] > 2)) FROM r", [[1]]),
    ("SELECT transform(aa, x -> reverse(x)[0]) FROM r", [["[2, 4]"]]),
    ("SELECT transform(array(array(1, 2)), y -> reverse(y))", [["[[2, 1]]"]]),  # Mutation lane B's bug-752
    ("SELECT transform(aa, (x, i) -> reverse(x)[0] * 10 + i) FROM r", [["[20, 41]"]]),  # with its index
    ("SELECT aggregate(aa, array(0), (acc, x) -> concat(acc, reverse(x))) FROM r", [["[0, 2, 1, 4, 3]"]]),
    # aggregate is written as sql._REDUCE_FINISH writes it (WR-350): its merge reads each element as kf_b.x
    ("SELECT aggregate(aa, array(0), (acc, x) -> concat(acc, reverse(x)), a -> size(a)) FROM r", [[5]]),
    ("SELECT reduce(aa, array(0), (acc, x) -> concat(reverse(x), acc)) FROM r", [["[4, 3, 2, 1, 0]"]]),
    ("SELECT aggregate(aaa, 0, (acc, x) -> acc + aggregate(x, 0, (b, y) -> b + reverse(y)[0])) FROM r", [[2]]),
    ("SELECT transform(aa, a -> reverse(a)[0]) FROM r", [["[2, 4]"]]),  # a variable named as a column hides it
    ("SELECT transform(aaa, x -> transform(x, y -> reverse(y)[0])) FROM r", [["[[2]]"]]),  # nested lambdas
    ("SELECT transform(aa, x -> transform(array(x), y -> reverse(y)[0])) FROM r", [["[[2], [4]]"]]),
    ("SELECT transform(aaa, x -> reverse(transform(x, y -> reverse(y)))[0][0]) FROM r", [["[2]"]]),
    # text stays text
    ("SELECT transform(s, x -> reverse(x)) FROM r", [["['ba', 'dc']"]]),
    ("SELECT transform(a, x -> reverse(cast(x AS STRING))) FROM r", [["['1', '2', '3']"]]),
])
def test_a_reverse_of_an_array_sqlglot_doesnt_type_reverses_it(run, code, want):
    assert run(code) == want


@pytest.mark.parametrize("code, want", [
    ("SELECT to_json(transform(aa, x -> reverse(x))) FROM r", [["[[2,1],[4,3]]"]]),
    ("SELECT to_json(transform(aaa, x -> transform(x, y -> reverse(y)))) FROM r", [["[[[2,1]]]"]]),
    ("SELECT to_json(transform(array(1), y -> reverse(array(y, 2))))", [["[[2,1]]"]]),
])
def test_a_reverse_in_a_lambda_written_as_json(run, code, want):
    if run.dialect == "spark":
        pytest.skip("Spark SQL's to_json of a transform is refused as untyped, with or without reverse")
    assert run(code) == want


def test_a_deep_reverse_chain_in_a_lambda_stays_linear(run):
    def took(depth):
        body = "x"
        for _ in range(depth):
            body = f"reverse({body})"
        with gc_paused():  # tests/cpu_time.py: a collection isn't this work's time
            start = time.thread_time()
            assert not str(run(f"SELECT transform(aa, x -> size({body})) FROM r")).startswith("error")
            return time.thread_time() - start
    took(5)
    # the best of three each, over a 0.2 s floor: a loaded CI runner's one slow read failed the 0.05 s floor (RM)
    small, large = min(took(6) for _ in range(3)), min(took(24) for _ in range(3))
    assert large < max(small, 0.2) * 12  # 4 times as deep: well under the 16 times a quadratic read would take
