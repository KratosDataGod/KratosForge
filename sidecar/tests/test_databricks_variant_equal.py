"""WR-338: Databricks doesn't compare VARIANT values, for equality too ("The VARIANT data type cannot be used for
comparisons, grouping, ordering, and set operations", docs.databricks.com/aws/en/semi-structured/variant). DuckDB
compared the JSON text, so parse_json('10') = parse_json('10.0') was false. =, <>, <=>, IN, a DISTINCT aggregate and
ROLLUP, CUBE and GROUPING SETS keys of a VARIANT now stop by name. UPDATE's SET = assigns and is left as it is."""

from __future__ import annotations

import re

import duckdb
import pytest

from fabric_desktop import databricks_coverage
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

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


A = "(SELECT array(parse_json('{\"a\":1}'), parse_json('{\"a\":1.0}')) arr)"


@pytest.mark.parametrize(("code", "what"), [
    (f"SELECT filter(arr, x -> x:a = 1) FROM {A}", "="),
    (f"SELECT filter(arr, x -> x = parse_json('{{\"a\":1}}')) FROM {A}", "="),
    (f"SELECT exists(arr, x -> x:a <> 1) FROM {A}", "<>"),
    (f"SELECT transform(arr, x -> x:a IN (1, 2)) FROM {A}", "IN"),
])
def test_comparing_a_variant_in_a_lambda_of_the_query_stops_by_name(code, what):
    """WR-341: x in filter(arr, x -> x:a = 1) holds the array's VARIANTs, which DuckDB compared as JSON text."""
    with pytest.raises(duckdb.Error, match=re.escape(what) + " can't compare a VARIANT value on this PC"):
        rows(code)


@pytest.mark.parametrize(("code", "want"), [
    ("SELECT filter(array(1, 2, 3), x -> x = 2)", [[[2]]]),
    (f"SELECT filter(arr, x -> x:a::int = 1) FROM {A}", [[['{"a":1}', '{"a":1}']]]),  # both, by value
    ("SELECT from_json('{\"a\":\"1,000.5\"}', 'a DECIMAL(10,1)').a", [["decimal:1000.5"]]),
])
def test_a_typed_lambda_or_this_pcs_own_runs_as_before(code, want):
    assert rows(code) == want


@pytest.mark.parametrize(("code", "what", "does"), [
    (f"SELECT collect_set(v) FROM {V}", "collect_set", "group"),
    (f"SELECT size(collect_set(v)) FROM {V}", "collect_set", "group"),
    (f"SELECT array_contains(collect_list(v), parse_json('10')) FROM {V}", "array_contains", "compare"),
    (f"SELECT array_contains(array(v), v) FROM {V}", "array_contains", "compare"),
    (f"SELECT array_position(array(v), v) FROM {V}", "array_position", "compare"),
    (f"SELECT array_remove(array(v), v) FROM {V}", "array_remove", "compare"),
    (f"SELECT array_distinct(collect_list(v)) FROM {V}", "array_distinct", "group"),
    (f"SELECT array_union(array(v), array(v)) FROM {V}", "array_union", "group"),
    (f"SELECT array_except(array(v), array(v)) FROM {V}", "array_except", "group"),
    (f"SELECT array_intersect(array(v), array(v)) FROM {V}", "array_intersect", "group"),
    (f"SELECT arrays_overlap(array(v), array(v)) FROM {V}", "arrays_overlap", "group"),
])
def test_a_set_of_variants_stops_by_name(code, what, does):
    """WR-342: these compare or group an array's elements, which DuckDB did by their JSON text."""
    with pytest.raises(duckdb.Error, match=re.escape(what) + f" can't {does} a VARIANT value on this PC"):
        rows(code)


@pytest.mark.parametrize(("code", "want"), [
    (f"SELECT sort_array(collect_set(n)) FROM {V}", [[[1, 2, 3]]]),
    ("SELECT array_contains(array(1, 2, 3), 2), array_position(array('a', 'b'), 'b')", [[True, 2]]),
    ("SELECT array_distinct(array(1, 1, 2)), array_union(array(1), array(2)), arrays_overlap(array(1), array(1))",
     [[[1, 2], [1, 2], True]]),
    ("SELECT array_except(array(1, 2), array(2)), array_intersect(array(1, 2), array(2)), array_remove(array(1, 2), 2)",
     [[[1], [2], [1]]]),
    (f"SELECT array_contains(collect_list(v::int), 10) FROM {V}", [[True]]),
])
def test_a_set_of_typed_values_runs_as_before(code, want):
    assert rows(code) == want


@pytest.mark.parametrize("shape", ["array_distinct({})", "array_union({}, a)", "array_except({}, b)",
                                   "array_intersect({}, a)", "array_remove({}, 2)",
                                   "array_union(slice({}, 1, 5), a)", "array_distinct(filter({}, x -> true))",
                                   "array_except(concat({}, a), b)", "sort_array(array_distinct({}))"])
def test_nested_set_functions_grow_no_faster_than_without_their_stops(shape, monkeypatch):
    """WR-342 review: the stops sit outside the call, once for each argument, so a set function nested in another grows at the
    rate Spark's own rewrites give it, not faster. Written out in full (typeof(part) ... ELSE part), the query
    doubled again at each level: array_distinct 5 deep was 18 MB."""
    from fabric_desktop import databricks_builtins_sql
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    try:
        session.execute(CellRequest("CREATE TABLE t AS SELECT array(1, 2, 2) AS a, array(3) AS b", "sql",
                                    "databricks"))

        def query(depth):
            inner = "a"
            for _ in range(depth):
                inner = shape.format(inner)
            return f"SELECT {inner} FROM t"

        def sizes():
            return [len(session._sql(query(depth), "databricks")) for depth in (2, 5)]

        stopped = sizes()
        assert session._con.sql(session._sql(query(5), "databricks")).fetchall()
        monkeypatch.setattr(databricks_builtins_sql, "mark_variant_sets", lambda statement: statement)
        bare = sizes()
        assert stopped[1] / bare[1] <= 1.2 * stopped[0] / bare[0] + 0.5
        assert stopped[1] < 1.1 * bare[1] + 5000
    finally:
        session.close()


@pytest.mark.parametrize("code", [
    f"SELECT array_union(slice(array_distinct(array(v)), 1, 2), array(1)) FROM {V}",
    f"SELECT array_distinct(filter(array_union(array(v), array(v)), x -> true)) FROM {V}",
    f"SELECT array_except(concat(array_distinct(array(1)), array(v)), array(2)) FROM {V}",
    f"SELECT transform(array(array(v)), y -> array_distinct(y)) FROM {V}",
    f"SELECT array_distinct(collect_list(array_distinct(array(v)))) FROM {V}",
])
def test_a_set_function_inside_another_still_stops(code):
    """WR-342 review: a set function with another function between it and the outer one is checked with the outer
    one (the stop names the outer one, which compares the same values); one inside a lambda or an aggregate,
    which can't be read outside it, is checked on its own."""
    with pytest.raises(duckdb.Error, match=r"array_\w+ can't (group|compare) a VARIANT value on this PC"):
        rows(code)


W = "(SELECT parse_json(x) v, n FROM VALUES ('10', 1), ('9', 2), ('100', 3) AS t(x, n))"


@pytest.mark.parametrize(("code", "what", "does"), [
    (f"SELECT max_by(n, v) FROM {W}", "max_by", "order"),
    (f"SELECT min_by(n, v) FROM {W}", "min_by", "order"),
    (f"SELECT sort_array(collect_list(v)) FROM {W}", "sort_array", "order"),
    (f"SELECT sort_array(collect_list(v), false) FROM {W}", "sort_array", "order"),
    (f"SELECT array_sort(collect_list(v)) FROM {W}", "array_sort", "order"),
    (f"SELECT array_max(collect_list(v)) FROM {W}", "array_max", "order"),
    (f"SELECT array_min(collect_list(v)) FROM {W}", "array_min", "order"),
    (f"SELECT n, rank() OVER (ORDER BY v) FROM {W}", "OVER (ORDER BY)", "order"),
    (f"SELECT n, sum(n) OVER (ORDER BY v:a DESC) FROM {W}", "OVER (ORDER BY)", "order"),
    (f"SELECT n, v AS w, rank() OVER (ORDER BY w) FROM {W}", "OVER (ORDER BY)", "order"),
    (f"SELECT n, max(v) AS w, rank() OVER (ORDER BY w) FROM {W} GROUP BY n", "max()", "order"),
    # review: a window key names the FROM column before an output of the same name, as in Databricks
    (f"SELECT n AS v, rank() OVER (ORDER BY v) FROM {W}", "OVER (ORDER BY)", "order"),
    (f"SELECT n, v::int AS v, rank() OVER (ORDER BY v) FROM {W}", "OVER (ORDER BY)", "order"),
    (f"SELECT n, try_cast(v AS INT) AS v, rank() OVER (ORDER BY v) FROM {W}", "OVER (ORDER BY)", "order"),
    (f"SELECT n, row_number() OVER (PARTITION BY v ORDER BY n) FROM {W}", "OVER (PARTITION BY)", "group"),
])
def test_ordering_variants_stops_by_name(code, what, does):
    """WR-343: these order by a VARIANT (or an array of them), which DuckDB did by its JSON text: 10 < 100 < 9."""
    with pytest.raises(duckdb.Error, match=re.escape(what) + f" can't {does} a VARIANT value on this PC"):
        rows(code)


@pytest.mark.parametrize(("code", "want"), [
    (f"SELECT max_by(v, n), max_by(n, v::int) FROM {W}", [['100', 3]]),
    (f"SELECT sort_array(collect_list(v::int)), array_max(collect_list(v::int)) FROM {W}", [[[9, 10, 100], 100]]),
    (f"SELECT n, rank() OVER (ORDER BY variant_get(v, '$', 'int')) FROM {W}", [[1, 2], [2, 1], [3, 3]]),
    (f"SELECT n, row_number() OVER (PARTITION BY try_cast(v AS INT) ORDER BY n) FROM {W}", [[1, 1], [2, 1], [3, 1]]),
    ("SELECT array_sort(array(3, 1, 2), (l, r) -> r - l)", [[[3, 2, 1]]]),
    # review: a key naming an aggregate output stays in the grouped query, not in its WHERE
    (f"SELECT n, sum(n) s, rank() OVER (ORDER BY s) FROM {W} GROUP BY n ORDER BY n", [[1, 1, 1], [2, 2, 2], [3, 3, 3]]),
    (f"SELECT n, count(*) FILTER (WHERE n > 1) c, rank() OVER (ORDER BY c) FROM {W} GROUP BY n ORDER BY n",
     [[1, 0, 1], [2, 1, 2], [3, 1, 2]]),
    (f"SELECT v AS n, rank() OVER (ORDER BY n) FROM {W} QUALIFY rank() OVER (ORDER BY n) = 3", [['100', 3]]),
    (f"SELECT n AS v2, v AS n, rank() OVER (ORDER BY n) FROM {W} QUALIFY rank() OVER (ORDER BY n) = 3",
     [[3, '100', 3]]),
    (f"SELECT n, rank() OVER (PARTITION BY n ORDER BY n) FROM {W} WHERE n > 5", []),
])
def test_ordering_typed_values_runs_as_before(code, want):
    assert rows(code) == want
