"""WR-1035: an integer division is cut toward zero wherever it stands, and text that meets an integer in ``/`` is an
integer, as T-SQL does both.

Fuzz round 8 found two silent wrong answers (repros R8-T1 and R8-T8):
- ``7 / '2'`` gave 3.5. Text ranks below every number in data-types/data-type-precedence-transact-sql, so '2'
  converts to int and the int division gives 3; '2.5' can't convert, which is Msg 245.
- ``w * (7 / 2)`` of a decimal(28,10) multiplied by 3.5. The decimal arithmetic around it copied its sides before the
  integer division was written, so ``7 / 2`` ran as DuckDB's ``/``. Integer division is now written first.

Expected values follow from T-SQL's rules: an int divided by an int is an int cut toward zero
(language-elements/divide-transact-sql), and the decimal result types come from data-types/precision-scale-and-length.
Every query reads only its own values, so tests/tsql_coverage.py can run each one alone.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from fabric_desktop.localdata import LocalData

_W = "CAST(123456.0123456789 AS DECIMAL(28, 10))"

# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts GAPS as value checks of CAST; TEXT has no function.
TEXT = [
    ("int / text literal is int division", "SELECT 7 / '2'", 3),
    ("text literal / int is int division", "SELECT '9' / 2", 4),
    ("int / text literal, negative", "SELECT -7 / '2'", -3),
]
GAPS = [
    ("decimal(28,10) * (7 / 2) multiplies by 3", f"SELECT {_W} * (7 / 2)", Decimal("370368.037037037")),
    ("decimal(28,10) * (1 / 2) is 0", f"SELECT {_W} * (1 / 2)", Decimal("0E-9")),
    ("decimal(28,10) / (7 / 2) divides by 3", f"SELECT {_W} / (7 / 2)", Decimal("41152.00411522630000000000")),
    ("decimal(28,10) + 7 / 2 adds 3", f"SELECT {_W} + 7 / 2", Decimal("123459.0123456789")),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("intdiv") / "app" / "local-data")
    e = local.engine(local.create("IntDiv")["id"])
    e.execute("CREATE TABLE dbo.t (id INT, i INT, w DECIMAL(28,10), m SMALLINT, b BIGINT)", dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES (1, 7, 123456.0123456789, 300, 9000000000), (3, 2, 99.5, 7, 5)",
              dialect="tsql")
    yield e
    local.close_all()


def rows(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"]


def _same(got, want):
    return Decimal(str(got)) == want if isinstance(want, Decimal) else got == want


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in TEXT + GAPS], ids=[c for c, _, _ in TEXT + GAPS])
def test_tsqls_answer(engine, sql, want):
    got = rows(engine, sql)[0][0]
    assert _same(got, want) and str(got) == str(want)


@pytest.mark.parametrize("sql, want", [
    ("SELECT i / '2' FROM dbo.t WHERE id = 1", [[3]]),
    ("SELECT SUM(i / '2') FROM dbo.t", [[4]]),
    ("SELECT COUNT(*) FROM dbo.t WHERE i / '2' = 3", [[1]]),
    ("SELECT b / '2' FROM dbo.t WHERE id = 1", [[4500000000]]),
    ("SELECT w * (i / 2) FROM dbo.t WHERE id = 1", [[Decimal("370368.037037037")]]),
    ("SELECT w * (m / i) FROM dbo.t WHERE id = 3", [[Decimal("298.5000000000")]]),
    ("SELECT w / (i / 2) FROM dbo.t WHERE id = 1", [[Decimal("41152.00411522630000000000")]]),
])
def test_on_columns(engine, sql, want):
    got = rows(engine, sql)
    assert [[Decimal(str(v)) for v in r] for r in got] == [[Decimal(str(v)) for v in r] for r in want]


@pytest.mark.parametrize("sql, message", [
    ("SELECT i / '2.5' FROM dbo.t WHERE id = 1",
     "Msg 245, Level 16: Conversion failed when converting the varchar value '2.5' to data type int."),
    ("SELECT w * (i / 0) FROM dbo.t", "Msg 8134, Level 16: Divide by zero error encountered."),
    ("SELECT 7 / '0'", "Msg 8134, Level 16: Divide by zero error encountered."),
])
def test_errors(engine, sql, message):
    with pytest.raises(Exception) as caught:
        rows(engine, sql)
    assert str(caught.value).startswith(message)


def test_a_decimal_side_keeps_decimal_division(engine):
    """Text meets a decimal as a decimal, so only integers are cut: 7.0 / '2' is 3.5."""
    assert Decimal(str(rows(engine, "SELECT 7.0 / '2'")[0][0])) == Decimal("3.5")
