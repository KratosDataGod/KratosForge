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


@pytest.mark.parametrize("shape, outer", [("map_concat({}, map('x', size(m2)))", "{}"),
                                          ("map_concat(map('k', size({})), m2)", "{}"),
                                          ("map_concat({}, map('x', size(m2)))", "CAST({} AS STRING)")])
def test_nested_map_concat_grows_the_sql_linearly(shape, outer):
    # each level adds the same length: map_concat reads its maps once when one holds a call written later
    # (a size), so a copy per level would multiply the SQL (#3961 review)
    from fabric_desktop import sql

    def size(depth: int) -> int:
        query = "m"
        for _ in range(depth):
            query = shape.format(query)
        return len(sql.duckdb_sql(sql.parse(f"SELECT {outer.format(query)} FROM t", "spark")[-1]))
    sizes = [size(depth) for depth in range(1, 7)]
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) <= 2 * min(steps) and sizes[-1] < 8 * sizes[0], sizes
