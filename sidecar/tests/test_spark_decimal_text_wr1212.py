"""WR-1212: Spark SQL wrote a decimal beside text as DuckDB's text of it: '.10' for a decimal(2,2), with no 0
before the point, and '0.00000006' where Spark's BigDecimal.toString writes '6E-8'. Spark writes '0.10' and '6E-8'.
That happened in UNION columns, arrays, coalesce, nvl, if and CASE. Answers are PySpark 3.5.5's (ANSI off for
Spark SQL)."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT CAST(0.25 AS DECIMAL(2,2)) AS m, "
                                "CAST(-0.25 AS DECIMAL(2,2)) AS n", "sql", "spark"))
    yield session
    session.close()


def _rows(session, code, dialect="spark"):
    result = session.execute(CellRequest(code, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output
    return [[str(v) if v is not None else None for v in row] for row in output["rows"]]


@pytest.mark.parametrize("code, want", [
    ("SELECT CAST(0.1 AS DECIMAL(2,2)) AS a UNION ALL SELECT 'x'", [["0.10"], ["x"]]),
    ("SELECT CAST(0.0 AS DECIMAL(2,2)) AS a UNION ALL SELECT 'x'", [["0.00"], ["x"]]),
    ("SELECT n AS a FROM t UNION ALL SELECT 'x'", [["-0.25"], ["x"]]),
    ("SELECT coalesce(CAST(0.1 AS DECIMAL(2,2)), 'x') AS a", [["0.10"]]),
    ("SELECT coalesce(m, 'x'), coalesce(-m, 'x'), coalesce(n, 'x') FROM t", [["0.25", "-0.25", "-0.25"]]),
    ("SELECT if(true, CAST(0.1 AS DECIMAL(2,2)), 'x'), CASE WHEN true THEN CAST(0.1 AS DECIMAL(2,2)) ELSE 'x' END",
     [["0.10", "0.10"]]),
    ("SELECT CAST(array(CAST(0.1 AS DECIMAL(2,2)), 'x') AS STRING)", [["[0.10, x]"]]),
    ("SELECT nvl(CAST(-0.05 AS DECIMAL(2,2)), 'x'), nvl(CAST(-0.05 AS DECIMAL(3,2)), 'x')", [["-0.05", "-0.05"]]),
    ("SELECT concat_ws(',', CAST(0.1 AS DECIMAL(2,2)), 'x'), CAST(0.1 AS DECIMAL(2,2)) || 'x'", [["0.10,x", "0.10x"]]),
    ("SELECT typeof(coalesce(CAST(0.1 AS DECIMAL(2,2)), 'x'))", [["string"]]),
    ("SELECT CAST(1.5 AS DECIMAL(3,2)) AS a UNION ALL SELECT 'x'", [["1.50"], ["x"]]),
    (("SELECT coalesce(CAST(-0.0000006 AS DECIMAL(7,7)), 'x'), coalesce(CAST(0.00000006 AS DECIMAL(10,8)), 'x'), "
     "coalesce(CAST(0 AS DECIMAL(38,18)), 'x')"), [["-6E-7", "6E-8", "0E-18"]]),
    ("SELECT CAST(0.00000006 AS DECIMAL(10,8)) AS a UNION ALL SELECT 'x'", [["6E-8"], ["x"]]),
    ("SELECT CAST(array(CAST(0.00000006 AS DECIMAL(10,8)), 'x') AS STRING)", [["[6E-8, x]"]]),
    ("SELECT CAST(0.5 AS DECIMAL(38,38)) AS a UNION ALL SELECT 'x'", [["0.50000000000000000000000000000000000000"], ["x"]]),
    ("SELECT coalesce(CAST(0.5 AS DECIMAL(38,38)), 'x')", [["0.50000000000000000000000000000000000000"]]),
])
def test_decimal_below_one_beside_text_has_its_zero(session, code, want):
    assert _rows(session, code) == want


def test_databricks_decimal_beside_text_is_still_a_double(session):
    # with ANSI on the text is cast to the number instead (Spark: 0.1, typed double)
    assert _rows(session, "SELECT coalesce(CAST(0.1 AS DECIMAL(2,2)), '1'), "
                          "typeof(coalesce(CAST(0.1 AS DECIMAL(2,2)), '1'))", "databricks") == [["0.1", "double"]]


def test_decimal_text_grows_linearly(session):
    def size(depth):
        expression = "m"
        for k in range(depth):
            expression = f"coalesce({expression}, 'x{k}')"
        return len(session._sql(f"SELECT {expression} FROM t", "spark"))
    step = size(8) - size(4)
    assert size(16) - size(8) <= 2 * step + 64
