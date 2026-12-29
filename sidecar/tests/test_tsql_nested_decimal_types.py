"""WR-1036: ABS, % and COALESCE of decimals keep T-SQL's type inside larger arithmetic.

Fuzz round 8 found silent wrong answers where one of these sat inside decimal arithmetic: the arithmetic around it read
DuckDB's type for it, not T-SQL's, so the result's scale was too small and the value was rounded to it (R8-T7, T9,
T11):
- ``0 - ABS(d - w)`` gave -123443.66. ABS returns its argument's type (functions/abs-transact-sql), decimal(29,10),
  so T-SQL gives -123443.6623456789.
- ``12.345 + ((w / m) % (i + m))`` gave 116.865. language-elements/modulo-transact-sql gives ``%`` of decimals
  decimal(min(p1 - s1, p2 - s2) + max(s1, s2), max(s1, s2)).
- ``100.0 / COALESCE(m, d2 * d)`` gave 0.3333333. COALESCE has the type of highest precedence among its values,
  decimal(16,5) here, so the quotient is decimal(26,18).

The precision and scale rules are data-types/precision-scale-and-length-transact-sql. Every query reads only its own
values, so tests/tsql_coverage.py can run each one alone.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from fabric_desktop.localdata import LocalData

_D = "CAST(12.35 AS DECIMAL(10, 2))"
_D2 = "CAST(1.005 AS DECIMAL(5, 3))"
_W = "CAST(123456.0123456789 AS DECIMAL(28, 10))"
_M = "CAST(300 AS SMALLINT)"

# (case, T-SQL, T-SQL's first cell as text). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("int - ABS(decimal(29,10)) keeps scale 10", f"SELECT 0 - ABS({_D} - {_W})", "-123443.6623456789"),
    ("int + ABS(decimal(29,10)) keeps scale 10", f"SELECT 1 + ABS({_D} - {_W})", "123444.6623456789"),
    ("ABS(decimal(29,10)) + int keeps scale 10", f"SELECT ABS({_D} - {_W}) + 0", "123443.6623456789"),
    ("decimal + (decimal % int) keeps the % scale",
     f"SELECT 12.345 + (({_W} / {_M}) % (CAST(7 AS INT) + {_M}))", "116.8650411522630000"),
    ("(decimal % decimal - decimal) * int keeps scale 3", f"SELECT ((12.345 % 1.25) - {_D}) * 12345", "-138942.975"),
    ("decimal / COALESCE(smallint, decimal(16,5)) has scale 18", f"SELECT 100.0 / COALESCE({_M}, {_D2} * {_D})",
     "0.333333333333333333"),
    ("decimal + COALESCE(int, int) stays exact", "SELECT 1.5 + COALESCE(CAST(7 AS INT), 2)", "8.5"),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("nested") / "app" / "local-data")
    e = local.engine(local.create("Nested")["id"])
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
    ("SELECT 0 - ABS(d - w) FROM dbo.t WHERE id = 1", "-123443.6623456789"),
    ("SELECT 12.345 + ((w / m) % (i + m)) FROM dbo.t WHERE id = 1", "116.8650411522630000"),
    ("SELECT ((12.345 % 1.25) - d) * 12345 FROM dbo.t WHERE id = 1", "-138942.975"),
    ("SELECT 100.0 / COALESCE(m, d2 * d) FROM dbo.t WHERE id = 1", "0.333333333333333333"),
    ("SELECT 1 + ABS(i) FROM dbo.t WHERE id = 1", "8"),
    ("SELECT ABS(-d) * 2 FROM dbo.t WHERE id = 1", "24.70"),
])
def test_on_columns(engine, sql, want):
    assert str(first(engine, sql)) == want


def test_isnull_keeps_its_first_values_type(engine):
    """ISNULL has its first value's type, unlike COALESCE: decimal(10,2) here, so 100.0 / it has scale 12."""
    got = first(engine, "SELECT 100.0 / ISNULL(d, w) FROM dbo.t WHERE id = 1")
    assert Decimal(str(got)).as_tuple().exponent == -12
