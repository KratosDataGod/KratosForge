"""WR-387 and WR-388, found by mutation lanes A and B (batch 824): a size inside a text cast, or a size of a MAP column
inside another call's argument, answers as Spark 3.5.5 does.

WR-388: CAST(size(m) AS STRING) gave the map's text, and CAST(size(a) AS STRING) the array's: the text cast took the
size's own argument for its value. WR-387: sequence(1, size(m)), map_concat(map('q', size(m)), ...), flatten,
LATERAL VIEW OUTER and explode of a map holding size(m) stopped with DuckDB's array_length(MAP) binder error, as each
read a copy of the size that the map fix never reached."""
import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture()
def session():
    s = local_sql.DuckDBSession(SessionConfig("nb"))
    for c in ("CREATE TABLE t (id INT, m MAP<STRING, INT>)",
              "INSERT INTO t VALUES (1, map('a', 1, 'b', 2)), (2, map()), (3, NULL)"):
        s.execute(CellRequest(c, "sql", "spark"))
    return s


def _rows(s, q, dialect):
    return [tuple(r) for r in s.execute(CellRequest(q, "sql", dialect)).outputs[-1]["rows"]]


@pytest.mark.parametrize(("q", "dialect", "want"), [
    ("SELECT CAST(size(m) AS STRING) FROM t ORDER BY id", "spark", [("2",), ("0",), ("-1",)]),
    ("SELECT CAST(size(m) AS STRING) FROM t ORDER BY id", "databricks", [("2",), ("0",), (None,)]),
    ("SELECT CAST(size(m) * 2 AS STRING) FROM t ORDER BY id", "spark", [("4",), ("0",), ("-2",)]),
    ("SELECT CAST(size(m) + 1 AS STRING) FROM t ORDER BY id", "spark", [("3",), ("1",), ("0",)]),
])
def test_a_text_cast_of_a_map_size_gives_the_count(session, q, dialect, want):  # WR-388
    assert _rows(session, q, dialect) == want


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_a_map_size_inside_another_function_answers(session, dialect):  # WR-387
    assert _rows(session, "SELECT sequence(1, size(m)) FROM t WHERE id = 1", dialect) == [("[1, 2]",)]  # a list shows as text
    assert _rows(session, "SELECT size(map_concat(map('q', size(m)), map('z', 9))) FROM t WHERE id = 1",
                 dialect) == [(2,)]
    assert _rows(session, "SELECT explode(map('x', size(m))) FROM t WHERE id = 1", dialect) == [("x", 2)]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize(("q", "want"), [
    # Spark 3.5.5's answers, both with ANSI off and on
    ("SELECT CAST(size(a) AS STRING) FROM u", [("2",)]),
    ("SELECT CAST(size(m) - 1 AS STRING) FROM u", [("1",)]),
    ("SELECT CAST(map('a', size(m)) AS STRING) FROM u", [("{a -> 2}",)]),
    ("SELECT flatten(array(array(size(m)))) FROM u", [("[2]",)]),
    ("SELECT sequence(size(m), 1) FROM u", [("[2, 1]",)]),
    ("SELECT x, y FROM u LATERAL VIEW OUTER explode(map('x', size(m))) v AS x, y", [("x", 2)]),
    ("SELECT x, y FROM u LATERAL VIEW explode(map('x', size(m))) v AS x, y", [("x", 2)]),
    ("SELECT x FROM u LATERAL VIEW OUTER explode(array(size(m))) v AS x", [(2,)]),
    ("SELECT posexplode(map('x', size(m))) FROM u", [(0, "x", 2)]),
])
def test_a_size_inside_another_call_answers_as_spark(session, dialect, q, want):
    session.execute(CellRequest("CREATE OR REPLACE TABLE u AS SELECT map('a', 1, 'b', 2) AS m, array(1, 2) AS a",
                                "sql", dialect))
    assert _rows(session, q, dialect) == want
