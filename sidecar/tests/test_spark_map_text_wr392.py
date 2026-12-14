"""WR-392: a map one of the map calls builds (map_concat, map_filter, transform_values, transform_keys,
map_zip_with), cast to STRING in a Spark or Databricks SQL cell, came out as DuckDB writes a map ({a=1, b=2})
where Spark writes {a -> 1, b -> 2}: the rewrite of the call took the place of the cast's argument and its
mark, so the cast no longer knew it held a map. A map cast straight from a column was already right. Answers
are PySpark 3.5.5's."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = "CREATE TABLE t AS SELECT map('a', 1, 'b', 2) m, map('z', 9) m2, map('a', array(1, 2)) ma"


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


@pytest.mark.parametrize("code, want", [
    ("CAST(map_concat(m, m2) AS STRING)", "{a -> 1, b -> 2, z -> 9}"),
    ("string(map_concat(m, m2))", "{a -> 1, b -> 2, z -> 9}"),
    ("CAST(map_filter(m, (k, v) -> v > 1) AS STRING)", "{b -> 2}"),
    ("CAST(transform_values(m, (k, v) -> v + 1) AS STRING)", "{a -> 2, b -> 3}"),
    ("CAST(transform_keys(m, (k, v) -> upper(k)) AS STRING)", "{A -> 1, B -> 2}"),
    ("CAST(map_zip_with(m, m, (k, a, b) -> a + b) AS STRING)", "{a -> 2, b -> 4}"),
    ("CAST(map_zip_with(m, m2, (k, a, b) -> coalesce(a, b)) AS STRING)", "{a -> 1, b -> 2, z -> 9}"),
    ("CAST(map_concat(map_filter(m, (k, v) -> v > 1), m2) AS STRING)", "{b -> 2, z -> 9}"),
    ("CAST(map_filter(map_concat(m, m2), (k, v) -> v > 1) AS STRING)", "{b -> 2, z -> 9}"),
    ("CAST(map_concat(ma, map('b', array(3))) AS STRING)", "{a -> [1, 2], b -> [3]}"),
    ("CAST(array(map_concat(m, m2)) AS STRING)", "[{a -> 1, b -> 2, z -> 9}]"),
    ("CAST(array(map_filter(m, (k, v) -> v > 1), m2) AS STRING)", "[{b -> 2}, {z -> 9}]"),
    ("CAST(named_struct('x', map_concat(m, m2)) AS STRING)", "{{a -> 1, b -> 2, z -> 9}}"),
    ("concat('x', CAST(transform_values(m, (k, v) -> v * 2) AS STRING))", "x{a -> 2, b -> 4}"),
    ("CAST(map_concat(m, CAST(NULL AS MAP<STRING, INT>)) AS STRING)", None),
    ("CAST(map_concat(m, m2)['a'] AS STRING)", "1"),
    ("CAST(m AS STRING)", "{a -> 1, b -> 2}"),
])
def test_a_built_map_cast_to_text_reads_as_in_spark(run, code, want):
    rows = run(f"SELECT {code} FROM t")
    assert rows is not None and len(rows) == 1 and rows[0][0] == want, rows
