"""WR-338: Databricks doesn't compare VARIANT values, for equality too ("The VARIANT data type cannot be used for
comparisons, grouping, ordering, and set operations", docs.databricks.com/aws/en/semi-structured/variant). DuckDB
compared the JSON text, so parse_json('10') = parse_json('10.0') was false. =, <>, <=>, IN, a DISTINCT aggregate and
ROLLUP, CUBE and GROUPING SETS keys of a VARIANT now stop by name. UPDATE's SET = assigns and is left as it is."""

from __future__ import annotations

import re

import duckdb
import pytest

from fabric_desktop import databricks_coverage

V = "(SELECT parse_json(x) v, n FROM VALUES ('10', 1), ('10.0', 2), ('9', 3) AS t(x, n))"


def rows(code: str) -> list:
    return databricks_coverage.run(code, databricks_coverage.connect())


@pytest.mark.parametrize(("code", "what", "does"), [
    (f"SELECT n FROM {V} WHERE v = parse_json('10')", "=", "compare"),
    (f"SELECT n FROM {V} WHERE v:a = 1", "=", "compare"),
    (f"SELECT n FROM {V} WHERE v <> parse_json('10')", "<>", "compare"),
    (f"SELECT n FROM {V} WHERE v != parse_json('10')", "<>", "compare"),
    (f"SELECT v <=> v FROM {V}", "<=>", "compare"),
    (f"SELECT n FROM {V} WHERE v IN (parse_json('9'))", "IN", "compare"),
    (f"SELECT count(DISTINCT v) FROM {V}", "count(DISTINCT)", "group"),
    (f"SELECT count(*) FROM {V} GROUP BY ROLLUP(v)", "GROUP BY", "group"),
    (f"SELECT count(*) FROM {V} GROUP BY CUBE(n, v)", "GROUP BY", "group"),
    (f"SELECT count(*) FROM {V} GROUP BY GROUPING SETS ((v), (n))", "GROUP BY", "group"),
])
def test_comparing_a_variant_stops_by_name(code, what, does):
    with pytest.raises(duckdb.Error, match=re.escape(what) + f" can't {does} a VARIANT value on this PC, as it "
                                                            "can't in Databricks"):
        rows(code)


@pytest.mark.parametrize(("code", "want"), [
    (f"SELECT n FROM {V} WHERE v::int = 10", [[1], [2]]),  # cast first, as the message says
    (f"SELECT n FROM {V} WHERE variant_get(v, '$', 'double') IN (9.0)", [[3]]),
    (f"SELECT count(DISTINCT v::int) FROM {V}", [[2]]),
    (f"SELECT count(*) FROM {V} GROUP BY ROLLUP(n)", [[1], [1], [1], [3]]),
    (f"SELECT n FROM {V} WHERE n IN (1, 2) AND n <> 2", [[1]]),  # other values unchanged
    ("SELECT a.x FROM VALUES (1) a(x) JOIN VALUES (1) b(x) ON a.x = b.x", [[1]]),
])
def test_a_typed_value_or_anything_else_compares_as_before(code, want):
    assert rows(code) == want


def test_update_set_assigns_as_before():
    con = databricks_coverage.connect()
    assert databricks_coverage.run("CREATE TABLE kf_u AS SELECT 1 AS a, 2 AS b; "
                                   "UPDATE kf_u SET a = 5 WHERE b = 2; SELECT a FROM kf_u", con) == [[5]]
