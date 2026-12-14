"""WR-383: a subscript on a map built by calls sqlglot can't type (map_filter(map_from_arrays(array_distinct(...),
transform(...)), ...)[k]) was read as an array index, from 0, so key 1 gave key 2's value. Such a base is a map
whatever its parts, so its subscript is a key. Answers are Spark 3.5.5's for the same queries (found by the
spark_complex differential fuzz)."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE t AS SELECT * FROM VALUES (1, map(1, 'a', 2, 'b')), (2, map(3, CAST(NULL AS STRING))), "
         "(3, CAST(map() AS MAP<INT, STRING>)), (4, CAST(NULL AS MAP<INT, STRING>)) AS t(id, m)")
BUILT = ("map_filter(map_from_arrays(array_distinct(filter(array(1, NULL, 2), x -> x IS NOT NULL)), "
         "transform(array_distinct(filter(array(1, NULL, 2), x -> x IS NOT NULL)), x -> CAST(x AS STRING))), "
         "(k1, v1) -> v1 IS NOT NULL)")


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run(TABLE)).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("key, want", [
    ("size(map_concat(m, map(7, 'w')))", [[1, None], [2, "2"], [3, "1"], [4, None]]),
    ("1", [[1, "1"], [2, "1"], [3, "1"], [4, "1"]]),
    ("2", [[1, "2"], [2, "2"], [3, "2"], [4, "2"]]),
    ("0", [[1, None], [2, None], [3, None], [4, None]]),
])
def test_a_subscript_of_a_built_map_is_a_key(run, key, want):
    assert run(f"SELECT id, {BUILT}[{key}] FROM t ORDER BY id") == want


def test_subscripts_of_other_map_calls_are_keys(run):
    assert run("SELECT id, map_concat(m, map(7, 'w'))[7], map_filter(m, (k, v) -> true)[1], "
               "transform_values(m, (k, v) -> v)[2] FROM t ORDER BY id") == [
        [1, "w", "a", "b"], [2, "w", None, None], [3, "w", None, None], [4, None, None, None]]
