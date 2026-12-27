"""WR-350: aggregate (and reduce) without a finish lambda, whose start value is another type than the array's
elements: a number summed over VARIANTs, text built over numbers. DuckDB's LIST_REDUCE keeps its accumulator in
the elements' type, so these stopped with a binder error, where Databricks answers. They are now written as the
call with a finish lambda is, with the accumulator itself as the answer."""

from __future__ import annotations

import duckdb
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
    run.dialect = dialect  # type: ignore[attr-defined]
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
    (("SELECT aggregate(aggregate(array(array(1), array(2, 3)), array(0), (a, x) -> concat(a, x)), 0, "
      "(a, x) -> a + x)"), [[6]]),
    ("SELECT array_join(transform(array(array(1, 2), array(3)), y -> aggregate(y, '', (a, x) -> a || x)), ',')",
     [["12,3"]]),  # inside another lambda
])
def test_aggregate_with_a_start_of_another_type_answers(run, code, want):
    assert run(code) == want


def test_a_merge_of_another_type_than_the_start_stops_by_name(run):
    assert "merge lambda returns another type than its start value" in run(
        "SELECT aggregate(array(1, 2), 0, (a, x) -> a + x + 0.5)")


@pytest.mark.parametrize("finish", ["", ", a -> a"])
def test_nested_aggregates_grow_linearly(finish):
    """The array is read once (Security review of WR-350): before, each level wrote the one inside it twice, so
    the text doubled per level and 5 levels were refused as too deep."""
    from fabric_desktop import sql
    from fabric_desktop.engines.local_sql import _databricks

    lengths = []
    value = "array(1)"
    for depth in range(1, 7):
        value = f"array(aggregate({value}, 0, (acc, x) -> acc + x{finish}), 2)"
        code = f"SELECT aggregate({value}, 0, (acc, x) -> acc + x{finish})"
        statement = _databricks(code)[-1]
        text = sql.duckdb_sql(statement)
        assert duckdb.connect().execute(text).fetchone()[0] == 2 * depth + 1
        lengths.append(len(text))
    steps = [b - a for a, b in zip(lengths, lengths[1:], strict=False)]
    assert max(steps) <= min(steps) * 1.2, lengths  # a constant step per level, not a doubling


def _nested_in_merge(depth):
    body = "0"
    for i in range(depth, 0, -1):
        body = f"aggregate(array(1, 2), 0, (a{i}, x{i}) -> a{i} + x{i} + {body})"
    return "SELECT " + body


def _nested_in_start(depth):
    value = "0"
    for i in range(depth):
        value = f"aggregate(array(1, 2), {value}, (s{i}, x{i}) -> s{i} + x{i})"
    return "SELECT " + value


def _alternating(depth):
    value = "0"
    for i in range(depth):
        value = (f"aggregate(array(1, 2), 0, (s{i}, x{i}) -> s{i} + {value})" if i % 2
                 else f"aggregate(array(1, 2), {value}, (s{i}, x{i}) -> s{i} + x{i})")
    return "SELECT " + value


def test_aggregates_nested_in_start_merge_or_finish_answer_to_three_levels_then_stop_plainly(run):
    """Each aggregate inside another's start, merge or finish is written inside that one's lambdas, and DuckDB's bind
    of them grows in time and memory (4 levels can take gigabytes), so a 4th level is refused with the plain message,
    never a long wait (Security review). Aggregates in the array argument sit outside the lambdas and go deeper."""
    assert run(_nested_in_merge(1)) == [[3]]
    assert run(_nested_in_merge(3)) == [[21]]
    assert run(_nested_in_start(3)) == [[9]]
    assert run(_alternating(3)) == [[9]]  # 3, then 3 + 3, then 6 + 1 + 2
    for deep in (_nested_in_merge(4), _nested_in_merge(4).replace("x4 + 0)", "x4 + 0, r -> r)"), _nested_in_start(4),
                 _alternating(4)):
        assert "nested too deeply" in str(run(deep)), deep


@pytest.mark.parametrize("code, spark, databricks", [
    # the person's nodes go into the template, so a[n] in merge and finish keeps its index mark (Fifth quality
    # review of #3854): read from 0, and past the end as each engine does
    ("SELECT aggregate(array(1, 2), 0, (acc, x) -> acc + a[n]) FROM j", [[12]], [[12]]),
    ("SELECT aggregate(array(1, 2), 0, (acc, x) -> acc + a[n], r -> r + a[n]) FROM j", [[18]], [[18]]),
    ("SELECT aggregate(aa, 0, (acc, x) -> acc + reverse(x)[n]) FROM j", [[7]], [[7]]),
    ("SELECT aggregate(array(1, 2), 0, (acc, x) -> acc + a[n + 5]) FROM j", [[None]],
     "[INVALID_ARRAY_INDEX] The index 6 is out of bounds. The array has 3 elements."),
])
def test_an_index_in_merge_or_finish_reads_from_zero(run, code, spark, databricks):
    run("CREATE OR REPLACE TEMP VIEW j AS SELECT array(5, 6, 7) AS a, 1 AS n, "
        "array(array(1, 2, 3), array(4, 5, 6)) AS aa")
    got = run(code)
    want = databricks if run.dialect == "databricks" else spark
    assert got == want if isinstance(want, list) else want in str(got), got
