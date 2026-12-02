"""WR-332: ARRAY_UNION_AGG's union takes time linear in the elements (Security QC's note on WR-331: it counted each
distinct value across every array, so distinct values x elements, tens of seconds at about 30k arrays)."""

from __future__ import annotations

import time

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf


def _cpu_seconds(rows: int) -> float:
    """The CPU time of one ARRAY_UNION_AGG over `rows` one-element arrays, each value different (the worst case for
    the old union), on one thread so CPU time counts the work done; the best of three."""
    sql = sf.translate(f"SELECT array_size(array_union_agg(a)) FROM (SELECT [seq4()] a FROM TABLE(GENERATOR("
                       f"ROWCOUNT => {rows})))")
    assert sql.runnable, sql.first_refusal()
    con = duckdb.connect(config={"threads": 1})
    best = float("inf")
    for _ in range(3):
        start = time.process_time()
        assert con.execute(sql.duckdb_sql).fetchone()[0] == rows
        best = min(best, time.process_time() - start)
    return best


def test_eight_times_the_arrays_take_far_less_than_sixty_four_times_the_work():
    """Linear work gives about 8x here and the old union 64x; 24x leaves room for noise either way."""
    small, large = _cpu_seconds(2_000), _cpu_seconds(16_000)
    assert large < max(small, 0.01) * 24, (small, large)


@pytest.mark.parametrize("rows, want", [
    ("('[1, 1, 2]'), ('[1, 2, 3]')", ["1", "1", "2", "3"]),  # the page's example
    ("('[1, 1, 1]'), ('[1, 1]'), ('[2]')", ["1", "1", "1", "2"]),
    ("('[\"a\", \"A\", \"a\"]'), ('[\"a\"]')", ['"A"', '"a"', '"a"']),
    ("('[1, null, 1]'), ('[null]'), (NULL)", ["1", "1"]),
    ("('[{\"k\": 1}, {\"k\": 1}]'), ('[{\"k\": 1}]')", ['{"k":1}', '{"k":1}']),
    ("('[]'), (NULL)", []),
])
def test_the_union_keeps_each_value_as_often_as_the_array_that_holds_it_most(rows, want):
    sql = sf.translate(f"SELECT array_union_agg(parse_json(j)) FROM VALUES {rows} AS t(j)")
    assert sql.runnable, sql.first_refusal()
    assert sorted(duckdb.connect().execute(sql.duckdb_sql).fetchone()[0]) == sorted(want)
