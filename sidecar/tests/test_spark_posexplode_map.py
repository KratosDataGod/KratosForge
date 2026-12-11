"""WR-369: posexplode and posexplode_outer of a MAP, in a select list and in LATERAL VIEW [OUTER], give Spark's
pos, key and value columns (answers checked against Apache Spark 3.5.5), and explode_outer gives key and value.
They stopped with a binder error, as DuckDB's array forms of them can't read a map."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return [c["name"] if isinstance(c, dict) else c for c in output.get("columns") or []], output.get("rows")
    assert not str(run("CREATE TABLE q (i INT, m MAP<STRING, INT>, a ARRAY<INT>); INSERT INTO q VALUES "
                       "(1, map('a', 1, 'b', 2), array(5, 6)), (2, map(), array()), (3, NULL, NULL)")).startswith("error")
    yield run
    session.close()


ROWS = [[1, 0, "a", 1], [1, 1, "b", 2]]
NULLS = [[2, None, None, None], [3, None, None, None]]


@pytest.mark.parametrize("code, names, want", [
    ("SELECT i, posexplode(m) FROM q", ["i", "pos", "key", "value"], ROWS),
    ("SELECT i, posexplode_outer(m) FROM q", ["i", "pos", "key", "value"], ROWS + NULLS),
    ("SELECT i, p, k, v FROM q LATERAL VIEW posexplode(m) t AS p, k, v", ["i", "p", "k", "v"], ROWS),
    ("SELECT i, t.* FROM q LATERAL VIEW OUTER posexplode(m) t", ["i", "pos", "key", "value"], ROWS + NULLS),
    ("SELECT 0 AS i, posexplode(m) AS (p, k, v) FROM q", ["i", "p", "k", "v"], [[0] + r[1:] for r in ROWS]),
    ("SELECT i, explode_outer(m) FROM q", ["i", "key", "value"], [r[:1] + r[2:] for r in ROWS + NULLS]),
    ("SELECT i, posexplode(map('x', i)) FROM q", ["i", "pos", "key", "value"],
     [[1, 0, "x", 1], [2, 0, "x", 2], [3, 0, "x", 3]]),
])
def test_a_maps_posexplode_gives_pos_key_and_value(run, code, names, want):
    got = run(code)
    assert got[0] == names, got
    assert sorted(got[1], key=lambda r: (r[0], r[1] is None, r[1])) == want, got


@pytest.mark.parametrize("code, names, want", [
    ("SELECT i, posexplode(a) FROM q", ["i", "pos", "col"], [[1, 0, 5], [1, 1, 6]]),
    ("SELECT i, posexplode_outer(a) FROM q", ["i", "pos", "col"], [[1, 0, 5], [1, 1, 6], [2, None, None], [3, None, None]]),
    ("SELECT i, explode_outer(a) FROM q", ["i", "col"], [[1, 5], [1, 6], [2, None], [3, None]]),
    ("SELECT i, explode(m) FROM q", ["i", "key", "value"], [[1, "a", 1], [1, "b", 2]]),
])
def test_arrays_and_a_maps_explode_are_as_before(run, code, names, want):
    got = run(code)
    assert got[0] == names, got
    assert sorted(got[1], key=lambda r: (r[0], r[1] is None, r[1])) == want, got


def test_a_volatile_map_runs_once_per_row(run):
    """map(uuid(), ...) is read once (spark_complex._once): one entry, whose key is the uuid it was given."""
    got = run("SELECT p, length(k), v FROM (SELECT 1) LATERAL VIEW OUTER posexplode(map(uuid(), 7)) t AS p, k, v")
    assert got[1] == [[0, 36, 7]], got


@pytest.mark.parametrize("code, names", [
    ("SELECT posexplode(m) AS (`{a}`, k, v) FROM q WHERE i = 1", ["{a}", "k", "v"]),
    ("SELECT posexplode(map('\"x', i)) AS (`{a}`, k, v) FROM q WHERE i = 1", ["{a}", "k", "v"]),
    ("SELECT posexplode_outer(m) AS (`a}`, `{0}`, `x\"y`) FROM q WHERE i = 1", ["a}", "{0}", 'x"y']),
    ("SELECT `{a}`, `}{`, v FROM q LATERAL VIEW posexplode(m) t AS `{a}`, `}{`, v WHERE i = 1", ["{a}", "}{", "v"]),
    ("SELECT `{a}`, `}{`, `{{` FROM q LATERAL VIEW OUTER posexplode(m) t AS `{a}`, `}{`, `{{` WHERE i = 1",
     ["{a}", "}{", "{{"]),
])
def test_the_querys_own_names_stay_names(run, code, names):
    """Security on #3877: the names went into the rewrite's template, so braces in one were read as a placeholder
    ({a} named the column after the map's SQL) and a quote in the map's SQL ended the name early."""
    got = run(code)
    assert got[0] == names, got
    assert len(got[1]) in (1, 2) and all(len(r) == 3 for r in got[1]), got
