"""WR-345: a column declared VARIANT (CREATE TABLE, ALTER TABLE ... ADD COLUMN) or a CAST(... AS VARIANT) is DuckDB
JSON, as every VARIANT on this PC is. DuckDB's own VARIANT type, which the type name gave before, had typeof
VARIANT: none of the VARIANT stops saw a table's column (v = v compared, ORDER BY v ordered its text), v:a and
variant_get couldn't read it, and typeof said so. A table made that way before keeps its column as it is, and is
stopped and read the same."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

ROWS = "(1, parse_json('10')), (2, parse_json('9')), (3, parse_json('10.0')), (4, parse_json('{\"a\": 5}'))"
MADE = {
    "declared": f"CREATE TABLE t (n INT, v VARIANT); INSERT INTO t VALUES {ROWS}",
    "as select": f"CREATE TABLE t AS SELECT * FROM VALUES {ROWS} AS x(n, v)",
    "added": f"CREATE TABLE t (n INT); ALTER TABLE t ADD COLUMN v VARIANT; INSERT INTO t VALUES {ROWS}",
    "insert select": f"CREATE TABLE t (n INT, v VARIANT); INSERT INTO t SELECT * FROM VALUES {ROWS} AS x(n, v)",
    "view": f"CREATE TABLE b (n INT, v VARIANT); INSERT INTO b VALUES {ROWS}; CREATE VIEW t AS SELECT * FROM b",
}


def _session():
    return local_sql.DuckDBSession(SessionConfig("nb"))


def _run(session, code):
    result = session.execute(CellRequest(code, "sql", "databricks"))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output.get("rows")


@pytest.fixture(params=list(MADE))
def table(request):
    session = _session()
    assert not str(_run(session, MADE[request.param])).startswith("error")
    yield session
    session.close()


@pytest.fixture()
def before():
    """A table made before WR-345, with DuckDB's own VARIANT column."""
    session = _session()
    session._con.execute("CREATE TABLE t (n INT, v VARIANT)")
    session._con.execute("INSERT INTO t VALUES (1, '10'::JSON), (2, '9'::JSON), (3, '10.0'::JSON), "
                         "(4, '{\"a\": 5}'::JSON)")
    yield session
    session.close()


STOPS = [
    ("SELECT v = v FROM t", "= can't compare"),
    ("SELECT n FROM t WHERE v IN (parse_json('10'))", "IN can't compare"),
    ("SELECT n FROM t WHERE v < parse_json('2')", "< can't order"),
    ("SELECT max(v) FROM t", "max() can't order"),
    ("SELECT n FROM t ORDER BY v", "ORDER BY can't order"),
    ("SELECT v, count(*) FROM t GROUP BY v", "GROUP BY can't group"),
    ("SELECT DISTINCT v FROM t", "DISTINCT can't group"),
    ("SELECT v FROM t UNION SELECT v FROM t", "UNION can't group"),
    ("SELECT collect_set(v) FROM t", "collect_set can't group"),
    ("SELECT array_contains(collect_list(v), parse_json('9')) FROM t", "array_contains can't compare"),
    ("SELECT a.n FROM t a JOIN t b ON a.v = b.v", "= can't compare"),
]


@pytest.mark.parametrize(("code", "stop"), STOPS)
def test_a_tables_variant_column_stops_by_name(table, code, stop):
    assert f"{stop} a VARIANT value on this PC" in _run(table, code)


@pytest.mark.parametrize(("code", "stop"), STOPS)
def test_a_variant_column_made_before_stops_by_name(before, code, stop):
    assert f"{stop} a VARIANT value on this PC" in _run(before, code)


@pytest.mark.parametrize(("code", "want"), [
    ("SELECT typeof(v) FROM t WHERE n = 1", [["variant"]]),
    ("SELECT v:a FROM t WHERE n = 4", [["5"]]),
    ("SELECT variant_get(v, '$.a', 'int') FROM t WHERE n = 4", [[5]]),
    ("SELECT n FROM t WHERE n < 4 AND v::double = 10 ORDER BY n", [[1], [3]]),
    ("SELECT max(v::double) FROM t WHERE n < 4", [[10.0]]),
])
def test_a_tables_variant_column_reads_as_a_variant(table, code, want):
    assert _run(table, code) == want


def test_a_variant_column_made_before_is_read_and_left_as_it_is(before):
    assert _run(before, "SELECT n, v::int FROM t WHERE n < 4 ORDER BY n") == [[1, 10], [2, 9], [3, 10]]
    assert before._con.execute("SELECT data_type FROM duckdb_columns() WHERE table_name = 't' "
                               "AND column_name = 'v'").fetchall() == [("VARIANT",)]


@pytest.mark.parametrize(("code", "want"), [
    ("SELECT to_json(CAST('a' AS VARIANT))", [['"a"']]),
    ("SELECT CAST(10 AS VARIANT):: int", [[10]]),
    ("SELECT typeof(CAST(1 AS VARIANT))", [["variant"]]),
])
def test_a_cast_to_variant_holds_the_value(code, want):
    session = _session()
    try:
        assert _run(session, code) == want
    finally:
        session.close()


def test_a_cast_to_variant_stops_by_name_too():
    session = _session()
    try:
        assert "= can't compare a VARIANT value" in _run(session, "SELECT CAST(1 AS VARIANT) = CAST(1 AS VARIANT)")
    finally:
        session.close()


def test_an_array_of_variants_column_is_one_of_json():
    session = _session()
    try:
        _run(session, "CREATE TABLE a (xs ARRAY<VARIANT>); INSERT INTO a SELECT array(parse_json('10'), parse_json('9'))")
        assert "array_distinct can't group a VARIANT value" in _run(session, "SELECT array_distinct(xs) FROM a")
        assert session._con.execute("SELECT data_type FROM duckdb_columns() WHERE table_name = 'a'").fetchall() \
            == [("JSON[]",)]
    finally:
        session.close()
