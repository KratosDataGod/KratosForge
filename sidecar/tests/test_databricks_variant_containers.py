"""WR-346: a VARIANT inside an array, struct or map stops by name when the whole value is compared, ordered or
grouped, as a VARIANT on its own does (WR-335, WR-336, WR-338). DuckDB compared, ordered and grouped the JSON text
inside (array(parse_json('10')) sorted before array(parse_json('9')), and [10] = [10.0] was false), where Databricks
refuses each of them. A value with no VARIANT in it, even one with a field named json or variant, runs as before."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = (
    "CREATE TABLE t (n INT, v VARIANT, l ARRAY<VARIANT>, s STRUCT<a: VARIANT, b: INT>, m MAP<STRING, VARIANT>, "
    "ls ARRAY<STRUCT<a: VARIANT>>, js STRUCT<json: INT, variant: STRING>, il ARRAY<INT>); "
    "INSERT INTO t VALUES "
    "(1, parse_json('10'), array(parse_json('10')), named_struct('a', parse_json('10'), 'b', 1), "
    "map('k', parse_json('10')), array(named_struct('a', parse_json('10'))), named_struct('json', 1, 'variant', 'x'), "
    "array(1)), "
    "(2, parse_json('9'), array(parse_json('9')), named_struct('a', parse_json('9'), 'b', 2), "
    "map('k', parse_json('9')), array(named_struct('a', parse_json('9'))), named_struct('json', 2, 'variant', 'y'), "
    "array(2))"
)


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    assert _run(session, TABLE) is not None
    yield session
    session.close()


def _run(session, code):
    result = session.execute(CellRequest(code, "sql", "databricks"))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output.get("rows")


STOPS = [
    # a column that holds VARIANTs, compared whole
    ("SELECT n FROM t ORDER BY l", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY s", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY ls", "ORDER BY can't order"),
    ("SELECT n FROM t WHERE l = l", "= can't compare"),
    ("SELECT n FROM t WHERE s = s", "= can't compare"),
    ("SELECT n FROM t WHERE m = m", "= can't compare"),
    ("SELECT n FROM t WHERE l IN (array(parse_json('9')))", "IN can't compare"),
    ("SELECT n FROM t WHERE s < s", "< can't order"),
    ("SELECT max(l) FROM t", "max() can't order"),
    ("SELECT l, count(*) FROM t GROUP BY l", "GROUP BY can't group"),
    ("SELECT DISTINCT s FROM t", "SELECT DISTINCT can't group"),
    ("SELECT m FROM t UNION SELECT m FROM t", "UNION can't group"),
    ("SELECT count(DISTINCT l) FROM t", "count(DISTINCT) can't group"),
    ("SELECT array_contains(array(l), l) FROM t", "array_contains can't compare"),
    ("SELECT array_distinct(array(l, l)) FROM t", "array_distinct can't group"),
    # a VARIANT taken out of one
    ("SELECT n FROM t ORDER BY s.a", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY l[0]", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY element_at(l, 1)", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY m['k']", "ORDER BY can't order"),
    # a value made of one
    ("SELECT n FROM t ORDER BY array(v)", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY named_struct('a', v)", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY struct(v AS a)", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY map('k', v)", "ORDER BY can't order"),
    ("SELECT n FROM t WHERE array(v) = array(parse_json('10.0'))", "= can't compare"),
    ("SELECT DISTINCT array(v) FROM t", "SELECT DISTINCT can't group"),
    ("SELECT named_struct('a', v) AS x, count(*) FROM t GROUP BY 1", "GROUP BY can't group"),
    ("SELECT n FROM t ORDER BY cast(l AS ARRAY<VARIANT>)", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY slice(l, 1, 1)", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY concat(l, l)", "ORDER BY can't order"),
    # one of several picked
    ("SELECT n FROM t ORDER BY coalesce(v, v)", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY CASE WHEN n = 1 THEN v ELSE v END", "ORDER BY can't order"),
    ("SELECT n FROM t ORDER BY if(n = 1, v, v)", "ORDER BY can't order"),
    ("SELECT n FROM t WHERE nvl(v, v) = parse_json('10')", "= can't compare"),
]


@pytest.mark.parametrize(("code", "stop"), STOPS)
def test_a_variant_inside_a_value_stops_by_name(session, code, stop):
    assert f"{stop} a VARIANT value on this PC" in _run(session, code)


RUNS = [
    # no VARIANT inside: a field named json or variant is only a name
    ("SELECT n FROM t ORDER BY js DESC", [[2], [1]]),
    ("SELECT DISTINCT js.json FROM t ORDER BY 1", [[1], [2]]),
    ("SELECT n FROM t WHERE js = js ORDER BY n", [[1], [2]]),
    ("SELECT n FROM t ORDER BY il DESC", [[2], [1]]),
    ("SELECT n FROM t ORDER BY named_struct('json', n) DESC", [[2], [1]]),
    ("SELECT n FROM t ORDER BY array(n) DESC", [[2], [1]]),
    ("SELECT n FROM t ORDER BY s.b DESC", [[2], [1]]),
    ("SELECT n FROM t ORDER BY CASE WHEN n = 1 THEN 'b' ELSE 'a' END", [[2], [1]]),
    ("SELECT n FROM t ORDER BY coalesce(n, 0) DESC", [[2], [1]]),
    # a VARIANT taken out of one and cast to a type
    ("SELECT n FROM t ORDER BY s.a::int", [[2], [1]]),
    ("SELECT n FROM t ORDER BY l[0]::int", [[2], [1]]),
    ("SELECT n FROM t WHERE m['k']::int = 9", [[2]]),
    ("SELECT n FROM t ORDER BY ls[0].a::int", [[2], [1]]),
    # read, not compared
    ("SELECT l[0]::int, s.a::int, s.b FROM t ORDER BY n", [[10, 10, 1], [9, 9, 2]]),
    ("SELECT size(l) FROM t WHERE n = 1", [[1]]),
]


@pytest.mark.parametrize(("code", "want"), RUNS)
def test_a_value_with_no_variant_inside_runs(session, code, want):
    assert _run(session, code) == want


def test_a_typed_struct_with_a_variant_keeps_its_stop(session):
    # WR-344 takes a stop out of a column typed by its table, but not one whose type holds a VARIANT
    assert "error(" in session._sql("SELECT n FROM t WHERE s = s", "databricks").lower()
    assert "error(" not in session._sql("SELECT n FROM t WHERE js = js", "databricks").lower()
    assert "error(" not in session._sql("SELECT n FROM t WHERE il = il", "databricks").lower()


@pytest.mark.parametrize("kind", ["JSON", "VARIANT", "JSON[]", "VARIANT[][]", "STRUCT(a JSON, b INTEGER)",
                                  "MAP(VARCHAR, JSON)", "STRUCT(a STRUCT(b JSON[]))", "JSON[3]", "UNION(a JSON)"])
def test_the_type_test_sees_a_variant_anywhere(kind):
    import duckdb

    from fabric_desktop.databricks_builtins_sql import _HOLDS_VARIANT, _QUOTED_NAME
    con = duckdb.connect()
    assert con.execute("SELECT regexp_matches(regexp_replace(?, ?, '', 'g'), ?)",
                       [kind, _QUOTED_NAME, _HOLDS_VARIANT]).fetchone() == (True,)


@pytest.mark.parametrize("kind", ["INTEGER", "VARCHAR", "INTEGER[]", 'STRUCT("JSON" INTEGER)',
                                  'STRUCT("a (JSON)" INTEGER, "b JSON" VARCHAR)', 'STRUCT("x""(JSON)" INTEGER)',
                                  "STRUCT(jsonish INTEGER)", "STRUCT(variant_id INTEGER)", "ENUM('JSON', 'VARIANT')",
                                  'MAP(VARCHAR, STRUCT("VARIANT" INTEGER))'])
def test_the_type_test_takes_no_name_for_a_variant(kind):
    import duckdb

    from fabric_desktop.databricks_builtins_sql import _HOLDS_VARIANT, _QUOTED_NAME
    con = duckdb.connect()
    assert con.execute("SELECT regexp_matches(regexp_replace(?, ?, '', 'g'), ?)",
                       [kind, _QUOTED_NAME, _HOLDS_VARIANT]).fetchone() == (False,)
