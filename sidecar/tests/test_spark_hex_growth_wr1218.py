"""hex() reads its value once (WR-1218).

Its template named the value seven times (one TYPEOF per branch), so in Databricks SQL, where the whole-number
branch is written out with ANSI casts, hex(hex(hex(x))) grew about nine times per level, against the rule that a
rewrite grows linearly with nesting. Answers are PySpark 3.5.5's."""

from __future__ import annotations

import pytest

from fabric_desktop import sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT 7 AS i, CAST(2.50 AS DECIMAL(10,2)) AS m, 'é1' AS s",
                                "sql", "spark"))
    yield session
    session.close()


def _run(session, code, dialect):
    result = session.execute(CellRequest(f"SELECT {code}", "sql", dialect))
    return result, (result.outputs[-1] if result.outputs else {})


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize("code, want", [
    ("hex('ff'), hex(255), hex(-1), hex(X'0aff'), hex(1.9), hex(-2.7D), hex(NULL), hex(CAST(7 AS TINYINT))",
     ["6666", "FF", "FFFFFFFFFFFFFFFF", "0AFF", "1", "FFFFFFFFFFFFFFFE", None, "7"]),
    ("hex(hex('a')), hex(hex(hex(17))), hex(unbase64('YWJj')), hex(i), hex(m), hex(s) FROM t",
     ["3631", "33313331", "616263", "7", "2", "C3A931"]),
])
def test_hex_as_spark(session, code, want, dialect):
    result, output = _run(session, code, dialect)
    assert result.status == "ok", output
    assert [None if v is None else str(v) for v in output["rows"][0]] == want


@pytest.mark.parametrize("code, want", [
    ("hex(CAST(1e30 AS DECIMAL(38,0)))", "4674EDEA40000000"),
    ("hex(1e30D)", "7FFFFFFFFFFFFFFF"),
])
def test_hex_past_a_long(session, code, want):
    result, output = _run(session, code, "spark")
    assert output["rows"][0][0] == want
    result, output = _run(session, code, "databricks")
    assert result.status == "error" and "[CAST_OVERFLOW]" in output["evalue"]


@pytest.mark.parametrize("databricks", [True, False])
@pytest.mark.parametrize("function", ["hex({})", "hex(unbase64({}))", "hex(CAST({} AS BINARY))"])
def test_hex_nesting_grows_linearly(function, databricks):
    def size(depth):
        expression = "'ff'"
        for _ in range(depth):
            expression = function.format(expression)
        query = f"SELECT {expression}"
        return len((local_sql._databricks(query) if databricks else sql.parse(query))[0].sql("duckdb"))
    step = size(4) - size(2)
    assert size(8) - size(4) <= 2 * step + 64
