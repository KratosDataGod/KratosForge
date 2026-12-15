"""WR-394: a map or array nested in arrays and cast to STRING in a Spark or Databricks SQL cell wrote, at every
value inside, spark_text_cast's check of each type the value might be. The value was named some 70 times inside
the innermost lambda, so the SQL was 11,000 characters for one map, and DuckDB 2.0 took seconds per level from
two levels (out of memory at four). A value inside whose type is known is now written for that type only: a plain
cast where DuckDB's text is Spark's, and Java's text for a double, float or decimal. Answers are PySpark 3.5.5's
(session zone UTC)."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

VIEW = ("CREATE OR REPLACE TEMP VIEW t AS SELECT map('a', 1) m, array(1.5D, -0.0D, 1e20D, CAST('NaN' AS DOUBLE)) ad, "
        "array(CAST(0.5 AS DECIMAL(3,2)), CAST(-0.0000006 AS DECIMAL(9,7))) ae, array(CAST(1.5 AS FLOAT)) af, "
        "array(true, NULL) ab, array(DATE'2024-01-02') adt, array('x', NULL, '') ast, map(1L, 'b') mb, "
        "array(TIMESTAMP'2024-01-02 03:04:05') ats, array(CAST(1 AS TINYINT)) ati")


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run(VIEW)).startswith("error")
    run.dialect = request.param
    yield run
    session.close()


@pytest.mark.parametrize("code, want", [
    ("CAST(array(ad) AS STRING)", "[[1.5, -0.0, 1.0E20, NaN]]"),
    ("try_cast(ae AS STRING)", "[0.5000000, -0.0000006]"),
    ("CAST(af AS STRING)", "[1.5]"),
    ("CAST(ab AS STRING)", "[true, null]"),
    ("CAST(adt AS STRING)", "[2024-01-02]"),
    ("CAST(ast AS STRING)", "[x, null, ]"),
    ("CAST(array(mb) AS STRING)", "[{1 -> b}]"),
    ("CAST(ats AS STRING)", "[2024-01-02 03:04:05]"),
    ("CAST(ati AS STRING)", "[1]"),
    ("CAST(map('k', ad) AS STRING)", "{k -> [1.5, -0.0, 1.0E20, NaN]}"),
    ("CAST(array(array(m)) AS STRING)", "[[{a -> 1}]]"),
    # a FLOAT leaf is written as a float, not widened to a double (Second on #3986)
    ("CAST(array(map(1, CAST(0.1 AS FLOAT))) AS STRING)", "[{1 -> 0.1}]"),
    ("CAST(array(map(1, CAST(1.37125392E8 AS FLOAT))) AS STRING)", "[{1 -> 1.3712539E8}]"),
    ("CAST(array(array(map(1, CAST(0.1 AS FLOAT)))) AS STRING)", "[[{1 -> 0.1}]]"),
    ("CAST(array(array(array(array(array(array(m)))))) AS STRING)", "[[[[[[{a -> 1}]]]]]]"),
])
def test_values_inside_cast_to_text_as_in_spark(run, code, want):
    rows = run(f"SELECT {code} FROM t")
    assert rows is not None and len(rows) == 1 and rows[0][0] == want, rows


def test_a_decimal_inside_is_written_as_the_dialect_writes_it(run):
    # Spark SQL (ANSI off) writes -6E-7; Databricks SQL (ANSI on) writes -0.0000006, as spark_text_cast does
    want = "[0.5000000, -6E-7]" if run.dialect == "spark" else "[0.5000000, -0.0000006]"
    assert run("SELECT CAST(ae AS STRING) FROM t") == [[want]]


@pytest.mark.parametrize("leaf", ["map('a', 1)", "array(1.5D)", "named_struct('x', 1, 'y', 'b')"])
def test_nested_text_grows_the_sql_linearly(leaf):
    # counted, not timed: each level adds the same length, and the innermost value is written once, for its type
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    try:
        def size(depth: int) -> int:
            query = leaf
            for _ in range(depth):
                query = f"array({query})"
            return len(session._sql(f"SELECT CAST({query} AS STRING)", "spark"))
        sizes = [size(depth) for depth in range(1, 5)]
    finally:
        session.close()
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    # one value's check of every type it might be was some 11,000 characters at each depth
    assert sizes[0] < 3000 and max(steps) <= 2 * min(steps) and sizes[-1] < 3 * sizes[0], sizes
