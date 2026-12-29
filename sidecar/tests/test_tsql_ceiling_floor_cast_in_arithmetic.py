"""WR-1039: CEILING, FLOOR and ROUND of a decimal stay decimals in arithmetic, and a decimal cast to INT is cut toward
zero inside arithmetic too, as T-SQL does both.

Fuzz round 8 found silent wrong answers (R8-T6 and R8-T10):
- CEILING, FLOOR and ROUND return their argument's type (functions/ceiling-transact-sql, floor-transact-sql,
  round-transact-sql); CEILING and FLOOR of a decimal(p, s) have no places left. sqlglot couldn't type them, so
  ``d / CEILING(i)`` and ``CEILING(d2) / 3`` were divided in floating point, a zero divisor from FLOOR gave inf or NULL
  where T-SQL stops with error 8134, and a CAST of the result to INT rounded.
- ``CAST(w AS INT) * w`` of a decimal(28,10) 99.5 gave 100 * 99.5: the decimal arithmetic around the CAST copied it
  before the cut toward zero (CAST and CONVERT's "Truncating and rounding results") was written.

The result types follow data-types/precision-scale-and-length-transact-sql. Every query reads only its own values,
so tests/tsql_coverage.py can run each one alone.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

_D = "CAST(12.35 AS DECIMAL(10, 2))"
_D2 = "CAST(1.005 AS DECIMAL(5, 3))"
_I = "CAST(7 AS INT)"

# (case, T-SQL, T-SQL's first cell as text). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("CAST(CEILING(decimal) / 3 AS INT) cuts 0.666666 to 0", f"SELECT CAST(CEILING({_D2}) / 3 AS INT)", "0"),
    ("decimal / CEILING(int) is a decimal", f"SELECT {_D} / CEILING({_I})", "1.7642857142857"),
    ("CEILING(int) / 2.0 is a decimal", f"SELECT CEILING({_I}) / 2.0", "3.500000"),
    ("FLOOR(decimal) / 0.5 is a decimal", f"SELECT FLOOR({_D}) / 0.5", "24.000000"),
    ("CAST(decimal / CEILING(int) AS DECIMAL(20,15)) keeps 13 places",
     f"SELECT CAST({_D} / CEILING({_I}) AS DECIMAL(20, 15))", "1.764285714285700"),
    ("ROUND(decimal, 1) * 2 keeps the decimal's scale", f"SELECT ROUND({_D}, 1) * 2", "24.80"),
    ("CAST(decimal(28,10) AS INT) * it cuts 99.5 to 99",
     "SELECT CAST(x AS INT) * x FROM (SELECT CAST(99.5 AS DECIMAL(28, 10)) AS x) s", "9850.500000000"),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("ceil") / "app" / "local-data")
    e = local.engine(local.create("Ceil")["id"])
    e.execute("CREATE TABLE dbo.t (id INT, i INT, d DECIMAL(10,2), d2 DECIMAL(5,3), w DECIMAL(28,10), m SMALLINT)",
              dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES (1, 7, 12.35, 1.005, 123456.0123456789, 300), "
              "(3, 2, 0.05, 0.125, 99.5, 7)", dialect="tsql")
    yield e
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_answer(engine, sql, want):
    assert str(first(engine, sql)) == want


@pytest.mark.parametrize("sql, want", [
    ("SELECT CAST(CEILING(d2) / 3 AS INT) FROM dbo.t WHERE id = 1", "0"),
    ("SELECT CAST(m * d2 + FLOOR(w) AS INT) FROM dbo.t WHERE id = 1", "123757"),
    ("SELECT d / CEILING(i) FROM dbo.t WHERE id = 1", "1.7642857142857"),
    ("SELECT CAST(w AS INT) * (d - (m + w)) FROM dbo.t WHERE id = 3", "-10538.5500000"),
    ("SELECT TRY_CAST(w AS INT) * w FROM dbo.t WHERE id = 3", "9850.500000000"),
    ("SELECT CEILING(i / 2) / 2 FROM dbo.t WHERE id = 1", "1"),
])
def test_on_columns(engine, sql, want):
    assert str(first(engine, sql)) == want


@pytest.mark.parametrize("sql", [
    "SELECT d / FLOOR(d2 / 10) FROM dbo.t WHERE id = 1",
    "SELECT i % FLOOR(d2 / 10) FROM dbo.t WHERE id = 1",
])
def test_a_zero_divisor_from_floor_stops(engine, sql):
    with pytest.raises(Exception) as caught:
        first(engine, sql)
    assert str(caught.value).startswith("Msg 8134, Level 16: Divide by zero error encountered.")


def test_a_cast_alone_is_unchanged(engine):
    rows = engine.execute("SELECT CAST(w AS INT), CAST(-2.7 AS INT) FROM dbo.t ORDER BY id", dialect="tsql")["rows"]
    assert rows == [[123456, -2], [99, -2]]
