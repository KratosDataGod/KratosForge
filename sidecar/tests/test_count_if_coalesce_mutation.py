"""Mutation testing batch 801: spark_aggregates._counted (WR-930) leaves a COALESCE whose only fallback is 0.

coalesce(count_if(x), 0) already gives Spark's 0 for no rows, so it is left as written. Wrapping it once more gives
the same answer, which is why the session's answers did not change under these mutants; the statement shows it."""

from __future__ import annotations

import pytest
import sqlglot
from sqlglot import exp

from fabric_desktop.spark_aggregates import spark_aggregate_results


def _coalesces(sql: str) -> int:
    statement = spark_aggregate_results(sqlglot.parse_one(sql, read="spark"))
    return len(list(statement.find_all(exp.Coalesce)))


@pytest.mark.parametrize("call", ["count_if(x > 5)", "regr_count(x, x)"])
def test_a_coalesce_with_only_0_after_the_count_is_left(call):
    assert _coalesces(f"SELECT coalesce({call}, 0) FROM t") == 1


@pytest.mark.parametrize("sql", ["SELECT coalesce(count_if(x > 5), 7) FROM t",
                                 "SELECT coalesce(count_if(x > 5), 0, 7) FROM t",
                                 "SELECT coalesce(count_if(x > 5), '0') FROM t",
                                 "SELECT coalesce(y, count_if(x > 5)) FROM t",
                                 "SELECT count_if(x > 5) FROM t"])
def test_any_other_place_gets_its_own_0(sql):
    assert _coalesces(sql) == sql.count("coalesce") + 1
