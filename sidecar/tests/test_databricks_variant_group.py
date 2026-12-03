"""WR-336: Databricks doesn't group VARIANT values or use them in set operations ("The VARIANT data type cannot be
used for comparisons, grouping, ordering, and set operations", docs.databricks.com/aws/en/semi-structured/variant).
DuckDB grouped the JSON by its text, so 10 and 10.0 were two groups; GROUP BY, SELECT DISTINCT, UNION, INTERSECT and
EXCEPT of a VARIANT now stop by name. UNION ALL compares nothing and runs, as in Databricks."""

from __future__ import annotations

import re

import duckdb
import pytest

from fabric_desktop import databricks_coverage

V = "(SELECT parse_json(x) v, n FROM VALUES ('10', 1), ('10.0', 2), ('9', 3) AS t(x, n))"


def rows(code: str) -> list:
    return databricks_coverage.run(code, databricks_coverage.connect())


@pytest.mark.parametrize(("code", "what"), [
    (f"SELECT v, count(*) FROM {V} GROUP BY v", "GROUP BY"),
    (f"SELECT v AS k, count(*) FROM {V} GROUP BY k", "GROUP BY"),
    (f"SELECT v:a, count(*) FROM {V} GROUP BY v:a", "GROUP BY"),
    (f"SELECT v, count(*) FROM {V} GROUP BY 1", "GROUP BY"),
    (f"SELECT n FROM {V} GROUP BY n, v HAVING n > 0", "GROUP BY"),
    (f"SELECT DISTINCT v FROM {V}", "SELECT DISTINCT"),
    (f"SELECT DISTINCT n, v AS w FROM {V}", "SELECT DISTINCT"),
    (f"SELECT v FROM {V} UNION SELECT v FROM {V}", "UNION"),
    (f"SELECT v FROM {V} INTERSECT SELECT v FROM {V}", "INTERSECT"),
    (f"SELECT v FROM {V} EXCEPT SELECT v FROM {V}", "EXCEPT"),
])
def test_grouping_a_variant_stops_by_name(code, what):
    with pytest.raises(duckdb.Error, match=re.escape(what) + " can't group a VARIANT value on this PC, as it can't "
                                                            "in Databricks"):
        rows(code)


@pytest.mark.parametrize(("code", "want"), [
    (f"SELECT v::int k, count(*) FROM {V} GROUP BY k", [[10, 2], [9, 1]]),  # cast first, as the message says
    (f"SELECT v::int, count(*) FROM {V} GROUP BY v::int", [[10, 2], [9, 1]]),
    (f"SELECT n FROM {V} GROUP BY n HAVING n > 1", [[2], [3]]),
    (f"SELECT n, count(*) FROM {V} GROUP BY 1", [[1, 1], [2, 1], [3, 1]]),  # a HAVING of its own is kept
    (f"SELECT DISTINCT v::int FROM {V}", [[10], [9]]),
    (f"SELECT count(*) FROM (SELECT v FROM {V} UNION ALL SELECT v FROM {V})", [[6]]),  # UNION ALL compares nothing
    ("SELECT x, count(*) FROM VALUES (1), (1) AS t(x) GROUP BY x", [[1, 2]]),  # other values unchanged
    ("SELECT x FROM VALUES (1) AS t(x) UNION SELECT 2", [[1], [2]]),
])
def test_a_typed_value_or_anything_else_groups_as_before(code, want):
    assert rows(code) == want


S = "(SELECT x AS s, n FROM VALUES ('{\"a\":\"p\"}', 1), ('{\"a\":\"p\"}', 2), ('{\"a\":\"q\"}', 3) AS t(x, n))"


@pytest.mark.parametrize(("code", "count"), [
    (f"SELECT DISTINCT s:a FROM {S}", 2),
    (f"SELECT s:a FROM {S} UNION SELECT s:a FROM {S}", 2),
    (f"SELECT s:a, count(*) FROM {S} GROUP BY s:a", 2),
    (f"SELECT n FROM {S} ORDER BY s:a DESC", 3),
    (f"SELECT max(s:a) FROM {S}", 1),
])
def test_a_path_on_a_string_column_isnt_a_variant_and_runs(code, count):
    """In Databricks, s:a on a STRING column is a STRING, which groups and orders as text: only a path on a VARIANT
    stops."""
    assert len(rows(code)) == count


def test_an_unnamed_distinct_path_keeps_its_name():
    from fabric_desktop import sql
    from fabric_desktop.engines.local_sql import _databricks
    con = databricks_coverage.connect()
    before = con.sql(sql.duckdb_sql(_databricks(f"SELECT s:a FROM {S}")[-1])).columns
    assert con.sql(sql.duckdb_sql(_databricks(f"SELECT DISTINCT s:a FROM {S}")[-1])).columns == before


def test_many_unnamed_paths_on_one_variant_are_one_check():
    """SELECT DISTINCT of 300 paths on v tests v once, where one test per path nested too deep to read."""
    outputs = ", ".join(f"v:k{i}" for i in range(300))
    with pytest.raises(duckdb.Error, match="SELECT DISTINCT can't group a VARIANT value"):
        rows(f"SELECT DISTINCT {outputs} FROM {V}")
    strings = ", ".join(f"s:k{i}" for i in range(300))
    assert len(rows(f"SELECT DISTINCT {strings} FROM {S}")) == 1


def test_many_unnamed_paths_on_different_roots_stay_flat():
    """300 unnamed paths on 300 different columns are one flat CASE in WHERE, not 300 nested ANDs."""
    columns = ", ".join(f"x AS c{i}" for i in range(300))
    table = f"(SELECT {columns} FROM VALUES ('{{\"a\":\"p\"}}'), ('{{\"a\":\"p\"}}') AS t(x))"
    outputs = ", ".join(f"c{i}:a" for i in range(300))
    assert len(rows(f"SELECT DISTINCT {outputs} FROM {table}")) == 1


@pytest.mark.parametrize("root", ["max(s)", "max(s) OVER ()"])
def test_a_path_on_an_aggregate_or_window_runs(root):
    """max(s):a has no row-level value for WHERE: DISTINCT of it runs as it does without the VARIANT stops."""
    assert rows(f"SELECT DISTINCT {root}:a FROM {S}") == rows(f"SELECT {root}:a FROM {S} LIMIT 1")


@pytest.mark.parametrize("code, what", [
    (f"SELECT DISTINCT any_value(v):a FROM {V}", "SELECT DISTINCT"),
    (f"SELECT DISTINCT first_value(v) OVER (ORDER BY n):a FROM {V}", "SELECT DISTINCT"),
    (f"SELECT any_value(v):a FROM {V} UNION SELECT any_value(v):a FROM {V}", "UNION"),
])
def test_a_path_on_an_aggregate_or_window_of_a_variant_stops(code, what):
    """any_value(v):a is a VARIANT with no row-level value: HAVING or QUALIFY tests it, where WHERE can't."""
    with pytest.raises(duckdb.Error, match=f"{what} can't group a VARIANT value"):
        rows(code)
