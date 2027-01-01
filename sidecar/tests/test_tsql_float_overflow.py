"""WR-1038: a float past float's range stops, as in T-SQL, which has no infinity or NaN.

Fuzz round 8 (R8-T5) found that ``CAST(1e308 AS FLOAT) * 10``, ``POWER(10.0E0, 400)``, ``EXP(1000)`` and SUM of two
1e308 values gave inf, and ``TRY_CAST('inf' AS FLOAT)`` gave inf. SQL Server's float holds finite values only
(data-types/float-and-real-transact-sql gives its range), so arithmetic, POWER and SUM past it stop with error 8115,
"Arithmetic overflow error converting expression to data type float.", and EXP with 3623, "An invalid floating point
operation occurred." Text that names infinity or NaN, or is past the range, isn't a float: CAST stops with 8114 and
TRY_CAST gives NULL. Every query reads only its own values, so tests/tsql_coverage.py can run each one alone.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

_BIG = "CAST(1e308 AS FLOAT)"

# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("TRY_CAST of 'inf' to FLOAT is NULL", "SELECT TRY_CAST('inf' AS FLOAT)", None),
    ("TRY_CAST of 'NaN' to FLOAT is NULL", "SELECT TRY_CAST('NaN' AS FLOAT)", None),
    ("TRY_CAST of '1e400' to FLOAT is NULL", "SELECT TRY_CAST('1e400' AS FLOAT)", None),
    ("TRY_CONVERT of 'Infinity' to REAL is NULL", "SELECT TRY_CONVERT(REAL, 'Infinity')", None),
    ("float arithmetic in range is unchanged", "SELECT CAST(2.5 AS FLOAT) * 2 + 1", 6.0),
    ("POWER in range is unchanged", "SELECT POWER(2.0E0, 3)", 8.0),
    ("EXP in range is unchanged", "SELECT EXP(1)", 2.718281828459045),
    ("TRY_CAST of plain text to FLOAT is unchanged", "SELECT TRY_CAST('1.5' AS FLOAT)", 1.5),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("floats") / "app" / "local-data")
    yield local.engine(local.create("Floats")["id"])
    local.close_all()


def rows(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_answer(engine, sql, want):
    assert rows(engine, sql)[0][0] == want


_OVER = "Msg 8115, Level 16: Arithmetic overflow error converting expression to data type float."


@pytest.mark.parametrize("sql, message", [
    (f"SELECT {_BIG} * 10", _OVER),
    (f"SELECT {_BIG} + {_BIG}", _OVER),
    (f"SELECT {_BIG} * 10 - {_BIG} * 10", _OVER),
    ("SELECT POWER(10.0E0, 400)", _OVER),
    ("SELECT CAST(3.4e38 AS REAL) * 10",
     "Msg 8115, Level 16: Arithmetic overflow error converting expression to data type real."),
    (f"SELECT SUM(x) FROM (VALUES ({_BIG}), ({_BIG})) v(x)", _OVER),
    ("SELECT EXP(1000)", "Msg 3623, Level 16: An invalid floating point operation occurred."),
    ("SELECT CAST('inf' AS FLOAT)", "Msg 8114, Level 16: Error converting data type varchar to float."),
    ("SELECT CAST('1e39' AS REAL)", "Msg 8114, Level 16: Error converting data type varchar to real."),
])
def test_past_the_range_stops(engine, sql, message):
    with pytest.raises(Exception) as caught:
        rows(engine, sql)
    assert str(caught.value).startswith(message)


def test_columns_row_by_row(engine):
    assert rows(engine, "SELECT TRY_CONVERT(FLOAT, s) FROM (VALUES ('nan'), ('2')) v(s)") == [[None], [2.0]]
    assert rows(engine, "SELECT x * 2 FROM (VALUES (CAST(NULL AS FLOAT)), (1.5E0)) v(x)") == [[None], [3.0]]
    assert rows(engine, "SELECT SUM(x) OVER () FROM (VALUES (CAST(1 AS FLOAT))) v(x)") == [[1.0]]
    with pytest.raises(Exception, match="Msg 8134"):
        rows(engine, "SELECT x / 0 FROM (VALUES (CAST(1 AS FLOAT))) v(x)")


def test_a_chain_is_checked_once_and_grows_linearly():
    """inf and nan carry through float arithmetic, so only the outermost of a chain is checked."""
    from fabric_desktop.localdata.tsql import translate
    sizes = []
    for depth in (1, 2, 4, 8):
        sql = "x"
        for _ in range(depth):
            sql = f"({sql} * 2.0E0 + 1.0E0)"
        text = translate(f"SELECT {sql} FROM (VALUES (CAST(1 AS FLOAT))) v(x)", {})[0][0]
        assert text.count("ISINF") == 1
        sizes.append(len(text))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert steps[1] <= 2 * steps[0] + 8 and steps[2] <= 4 * steps[0] + 16



@pytest.mark.parametrize("sql", ["SELECT CAST(1e308 AS REAL)", "SELECT CAST(CAST(1e308 AS FLOAT) AS REAL)",
                                 "SELECT CONVERT(REAL, 3.5e38)"])
def test_a_float_past_reals_range_cast_to_real_overflows_as_in_a_warehouse(engine, sql):
    # WR-1332: Msg 8115, not DuckDB's conversion error
    with pytest.raises(Exception) as caught:
        rows(engine, sql)
    assert str(caught.value).startswith(
        "Msg 8115, Level 16: Arithmetic overflow error converting expression to data type real.")


def test_try_cast_of_a_float_past_reals_range_is_null(engine):
    assert rows(engine, "SELECT TRY_CAST(1e308 AS REAL)") == [[None]]
