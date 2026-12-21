"""WR-347: a VARIANT passed on by a lambda (transform(l, x -> x), aggregate's merge, transform_values, zip_with), by
an aggregate that gives back one of its rows' values (collect_list, first, any_value, max_by) or by a window
(lag, first_value) stops by name when it is compared, ordered or grouped, as Databricks refuses each of them; and a
lambda's own variable compared bare (exists(l, x -> x = x)) stops too. DuckDB ordered and compared their JSON
text. A lambda whose result is cast to a type, or that holds no VARIANT, runs as before."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = (
    "CREATE TABLE t (n INT, g INT, v VARIANT, l ARRAY<VARIANT>, m MAP<STRING, VARIANT>); INSERT INTO t VALUES "
    "(1, 1, parse_json('10'), array(parse_json('10')), map('k', parse_json('10'))), "
    "(2, 1, parse_json('9'), array(parse_json('9')), map('k', parse_json('9'))), "
    "(3, 2, parse_json('8'), array(parse_json('8')), map('k', parse_json('8')))"
)


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    assert not str(_run(session, TABLE)).startswith("error")
    yield session
    session.close()


def _run(session, code):
    result = session.execute(CellRequest(code, "sql", "databricks"))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output.get("rows")


STOPS = [
    ("SELECT n FROM t ORDER BY transform(l, x -> x)", "ORDER BY can't order"),
    ("SELECT DISTINCT transform(l, x -> x) FROM t", "SELECT DISTINCT can't group"),
    ("SELECT n FROM t WHERE transform(l, x -> x) = l", "= can't compare"),
    ("SELECT n FROM t ORDER BY aggregate(l, parse_json('0'), (a, x) -> x)", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY transform_values(m, (k, x) -> x)", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY zip_with(l, l, (a, b) -> a)", "ORDER BY can't order"),
    ("SELECT g FROM t GROUP BY g ORDER BY collect_list(v)", "ORDER BY can't order"),
    ("SELECT g, collect_list(v) c FROM t GROUP BY g ORDER BY c", "ORDER BY can't order"),
    ("SELECT g FROM t GROUP BY g ORDER BY max_by(v, n)", "ORDER BY can't order"),
    ("SELECT g FROM t GROUP BY g ORDER BY first(v)", "ORDER BY can't order"),
    ("SELECT g FROM t GROUP BY g ORDER BY any_value(v)", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY lag(v) OVER (ORDER BY n)", "ORDER BY can't order"),
    ("SELECT n FROM t QUALIFY lag(v) OVER (ORDER BY n) = parse_json('10')", "= can't compare"),
    # a lambda's own variable, compared bare
    ("SELECT n FROM t WHERE exists(l, x -> x = x)", "= can't compare"),
    ("SELECT n FROM t WHERE exists(l, x -> x <=> x)", "<=> can't compare"),
    ("SELECT filter(l, x -> x IN (x)) FROM t", "IN can't compare"),
    # WR-349: array_sort's comparator compared its two VARIANTs as text (10 before 9)
    (("SELECT array_sort(array(parse_json('10'), parse_json('9')), (a, b) -> CASE WHEN a < b THEN -1 WHEN a > b "
      "THEN 1 ELSE 0 END)"), "< can't order"),
    ("SELECT array_sort(array(parse_json('10'), parse_json('9')), (a, b) -> CASE WHEN a = b THEN 0 ELSE 1 END)",
     "= can't compare"),
]


@pytest.mark.parametrize(("code", "stop"), STOPS)
def test_a_variant_passed_on_stops_by_name(session, code, stop):
    assert f"{stop} a VARIANT value on this PC" in _run(session, code)


RUNS = [
    ("SELECT n FROM t ORDER BY transform(l, x -> x::int) DESC", [[1], [2], [3]]),
    ("SELECT n FROM t ORDER BY transform(array(n), x -> x) DESC", [[3], [2], [1]]),
    ("SELECT n FROM t WHERE exists(l, x -> x::int = 9)", [[2]]),
    ("SELECT n FROM t WHERE exists(array(n), x -> x = x) ORDER BY n", [[1], [2], [3]]),
    ("SELECT g FROM t GROUP BY g ORDER BY first(v)::int", [[2], [1]]),
    ("SELECT n FROM t ORDER BY lag(n) OVER (ORDER BY n) DESC NULLS LAST", [[3], [2], [1]]),
    ("SELECT g, count(*) FROM t GROUP BY g ORDER BY count(*) DESC, g", [[1, 2], [2, 1]]),
    ("SELECT size(transform(l, x -> x)) FROM t ORDER BY n", [[1], [1], [1]]),
    ("SELECT to_json(array_sort(array(parse_json('10'), parse_json('9')), (a, b) -> a::int - b::int))", [["[9,10]"]]),
    ("SELECT array_sort(array(3, 1, 2), (a, b) -> CASE WHEN a < b THEN 1 WHEN a > b THEN -1 ELSE 0 END)",
     [["[3, 2, 1]"]]),
]


@pytest.mark.parametrize(("code", "want"), RUNS)
def test_a_typed_result_runs(session, code, want):
    assert _run(session, code) == want
