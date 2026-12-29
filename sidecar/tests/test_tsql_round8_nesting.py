"""Round 8 stack: the rewrites of WR-1035..1039 keep each other's checks when they nest.

Fuzz round 8's re-fuzz of the five fixes together found answers main had right and the stack lost: decimal arithmetic
was rewritten before the rest, so it copied a ROUND, a % or a CAST to INT inside it before that one's overflow check,
zero check or cut toward zero was written, and the float range check turned a CASE that is a decimal into a float.
All rewrites now run in one pass, inner before outer. Expected values follow T-SQL's rules (data-types/precision-
scale-and-length-transact-sql, the ROUND, CAST and modulo pages) and are those Fuzz's model gives.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("r8nest") / "app" / "local-data")
    e = local.engine(local.create("R8Nest")["id"])
    e.execute("CREATE TABLE dbo.t (id INT, i INT, b BIGINT, m SMALLINT, d DECIMAL(10,2), e DECIMAL(5,3), "
              "w DECIMAL(28,10))", dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES (1, 7, 3000000000, 300, 12.35, 1.005, 123456.0123456789), "
              "(2, -7, -5, -2, -12.35, -1.005, -0.0000000001), (3, 2, 0, 7, 0.05, 0.125, 99.5), "
              "(5, 3, 9, -9, 99999999.99, 99.999, 1.5)", dialect="tsql")
    yield e
    local.close_all()


def run(engine, sql):
    return engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, message", [
    ("SELECT 100.0 / (i + ROUND(e, -2)) FROM dbo.t WHERE id = 5", "Msg 8115"),  # ROUND(99.999, -2) overflows
    ("SELECT FLOOR(ROUND(d, 0) / CAST(12.345 AS INT)) FROM dbo.t WHERE id = 5", "Msg 8115"),
    ("SELECT 100.0 / (COALESCE(12.345, b) + (10 % b)) FROM dbo.t WHERE id = 3", "Msg 8134"),
    ("SELECT ((m % b) / ABS(b)) * ABS(d) FROM dbo.t WHERE id = 3", "Msg 8134"),
    ("SELECT i / CAST((0.5 - w) AS INT) FROM dbo.t WHERE id = 2", "Msg 8134"),  # CAST(0.5000000001 AS INT) is 0
    ("SELECT CAST(7 * i AS DECIMAL(38,20)) - (COALESCE(e, 3.000) / (0.001 % b)) FROM dbo.t WHERE id = 3", "Msg 8134"),
])
def test_a_check_inside_arithmetic_still_stops(engine, sql, message):
    with pytest.raises(Exception) as caught:
        run(engine, sql)
    assert str(caught.value).startswith(message)


@pytest.mark.parametrize("sql, want, kind", [
    ("SELECT COALESCE(i, 100.0) + m AS v FROM dbo.t WHERE id = 1", "307.0", "decimal128(12, 1)"),
    ("SELECT CAST(d AS INT) - CASE WHEN id % 2 = 1 THEN 0.5 ELSE CAST(d AS INT) END AS v FROM dbo.t WHERE id = 1",
     "11.5", "decimal128(12, 1)"),
    ("SELECT (CEILING(2) / 100) + 3.000 AS v", "3.000", None),
    ("SELECT 7 / CAST(2.5 AS INT) AS v", "3", None),
    ("SELECT (b * 3) / CAST(2.5 AS INT) AS v FROM dbo.t WHERE id = 1", "4500000000", None),
    ("SELECT ((d + e) - (3.000 % 100.0)) - CEILING(CAST(d AS INT)) AS v FROM dbo.t WHERE id = 1", "-1.645", None),
    ("SELECT CASE WHEN id % 2 = 1 THEN ROUND(b, 0) ELSE (2.5 / ABS(2)) END AS v FROM dbo.t WHERE id = 1",
     "3000000000.000000000000", None),
])
def test_a_value_inside_arithmetic_keeps_its_type(engine, sql, want, kind):
    r = run(engine, sql)
    assert str(r["rows"][0][0]) == want
    if kind is not None:
        assert r["columns"][0]["type"] == kind
