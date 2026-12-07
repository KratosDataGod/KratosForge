"""WR-335: Databricks doesn't order VARIANT values ("The VARIANT data type cannot be used for comparisons, grouping,
ordering, and set operations", docs.databricks.com/aws/en/semi-structured/variant). A VARIANT is DuckDB JSON on this
PC, which DuckDB ordered by its text (10 < 9 was true, MAX of 10, 9 and 100 was 9), so these stop by name."""

from __future__ import annotations

import re

import duckdb
import pytest

from fabric_desktop import databricks_coverage

V = "(SELECT parse_json(x) v, n FROM VALUES ('10', 1), ('9', 2), ('100', 3) AS t(x, n))"


def rows(code: str) -> list:
    return databricks_coverage.run(code, databricks_coverage.connect())


@pytest.mark.parametrize(("code", "what"), [
    ("SELECT parse_json('10') < parse_json('9')", "<"),
    ("SELECT parse_json('{\"a\":10}'):a >= 9", ">="),
    (f"SELECT n FROM {V} WHERE v > parse_json('9')", ">"),
    (f"SELECT n FROM {V} WHERE v BETWEEN parse_json('1') AND parse_json('50')", "BETWEEN"),
    (f"SELECT max(v) FROM {V}", "max()"),
    (f"SELECT min(v:a) FROM {V}", "min()"),
    (f"SELECT greatest(v, parse_json('5')) FROM {V}", "greatest()"),
    (f"SELECT least(variant_get(v, '$', 'variant'), parse_json('5')) FROM {V}", "least()"),
    (f"SELECT n FROM {V} ORDER BY v", "ORDER BY"),
    (f"SELECT n FROM {V} ORDER BY v:a DESC", "ORDER BY"),
])
def test_ordering_a_variant_stops_by_name(code, what):
    with pytest.raises(duckdb.Error, match=re.escape(what) + r" can't order a VARIANT value on this PC, as it can't in Databricks"):
        rows(code)


@pytest.mark.parametrize(("code", "want"), [
    (f"SELECT list(n ORDER BY v::int) FROM {V}", [[[2, 1, 3]]]),  # cast first, as the message says
    (f"SELECT max(variant_get(v, '$', 'int')) FROM {V}", [[100]]),
    (f"SELECT n FROM {V} WHERE v::int > 9 ORDER BY n", [[1], [3]]),
    ("SELECT x FROM VALUES (2), (1) AS t(x) WHERE x > 1 ORDER BY x", [[2]]),  # other values unchanged
    ("SELECT max(x), least(x, 5) FROM VALUES (7) AS t(x) GROUP BY x", [[7, 5]]),
    (f"SELECT count(*) FROM {V} WHERE v IS NOT NULL", [[3]]),
])
def test_a_typed_value_or_anything_else_runs_as_before(code, want):
    assert rows(code) == want


def test_nothing_stops_when_no_row_is_compared():
    assert rows(f"SELECT n FROM {V} WHERE false ORDER BY v") == []


@pytest.mark.parametrize("code", [
    f"SELECT v AS id FROM {V} ORDER BY id",
    f"SELECT v FROM {V} ORDER BY v",
    f"SELECT n, v FROM {V} t ORDER BY t.v",
])
def test_an_order_by_of_an_output_name_stops_too(code):
    with pytest.raises(duckdb.Error, match="ORDER BY can't order a VARIANT value on this PC"):
        rows(code)


def test_an_order_by_of_a_typed_output_runs():
    assert rows(f"SELECT list(id) FROM (SELECT v::int AS id FROM {V} ORDER BY id)") == [[[9, 10, 100]]]
    assert rows("SELECT x AS id FROM VALUES (2), (1) AS t(x) ORDER BY id") == [[1], [2]]
