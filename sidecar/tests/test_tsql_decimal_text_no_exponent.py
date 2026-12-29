"""WR-1037: text in scientific notation doesn't convert to DECIMAL or NUMERIC, as in T-SQL.

Fuzz round 8 (R8-T2) found ``CAST('1e3' AS DECIMAL(10,2))`` gave 1000.00. T-SQL converts text to decimal only from
plain decimal notation, and text in scientific notation converts only to float or real (the CAST and CONVERT page's
"Converting character data" notes). CAST and CONVERT stop with error 8114, "Error converting data type varchar to
numeric.", and TRY_CAST and TRY_CONVERT give NULL. A float written as a number (1e3) still converts, and so does text
to FLOAT. Every query reads only its own values, so tests/tsql_coverage.py can run each one alone.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("TRY_CAST of text in scientific notation to DECIMAL is NULL", "SELECT TRY_CAST('1.5e1' AS DECIMAL(5,1))", None),
    ("TRY_CONVERT of text in scientific notation to NUMERIC is NULL", "SELECT TRY_CONVERT(NUMERIC(5,1), '1E1')", None),
    ("text in plain notation still converts to DECIMAL", "SELECT CAST(' 12.5 ' AS DECIMAL(5,1))", "12.5"),
    ("text in scientific notation still converts to FLOAT", "SELECT CAST('1e3' AS FLOAT)", 1000.0),
    ("a float written as a number converts to DECIMAL", "SELECT CAST(1e3 AS DECIMAL(10,2))", "1000.00"),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("noexp") / "app" / "local-data")
    yield local.engine(local.create("NoExp")["id"])
    local.close_all()


def rows(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_answer(engine, sql, want):
    got = rows(engine, sql)[0][0]
    assert (got if got is None or isinstance(got, float) else str(got)) == want


@pytest.mark.parametrize("sql, message", [
    ("SELECT CAST('1e3' AS DECIMAL(10,2))", "Msg 8114, Level 16: Error converting data type varchar to numeric."),
    ("SELECT CONVERT(NUMERIC(10,2), '2.5E1')", "Msg 8114, Level 16: Error converting data type varchar to numeric."),
    ("SELECT CAST(N'1e1' AS DECIMAL(5,1))", "Msg 8114, Level 16: Error converting data type nvarchar to numeric."),
    ("SELECT CAST(s AS DECIMAL(5,1)) FROM (VALUES ('2.5'), ('3E0')) v(s)",
     "Msg 8114, Level 16: Error converting data type varchar to numeric."),
])
def test_cast_and_convert_stop(engine, sql, message):
    with pytest.raises(Exception) as caught:
        rows(engine, sql)
    assert str(caught.value).startswith(message)


def test_a_column_converts_row_by_row(engine):
    got = rows(engine, "SELECT TRY_CAST(s AS DECIMAL(5,1)) FROM (VALUES ('1e1'), ('2.5'), (NULL)) v(s)")
    assert [None if r[0] is None else str(r[0]) for r in got] == [None, "2.5", None]
    assert [str(r[0]) for r in rows(engine, "SELECT CAST(s AS DECIMAL(5,1)) FROM (VALUES ('2.5'), ('3')) v(s)")] \
        == ["2.5", "3.0"]


def test_nested_casts_grow_linearly():
    from fabric_desktop.localdata.tsql import translate
    sizes = []
    for depth in (1, 2, 4, 8):
        sql = "s"
        for _ in range(depth):
            sql = f"CAST(CAST({sql} AS DECIMAL(10, 2)) AS VARCHAR(20))"
        sizes.append(len(translate(f"SELECT {sql} FROM (VALUES ('1')) v(s)", {})[0][0]))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert steps[1] <= 2 * steps[0] + 16 and steps[2] <= 4 * steps[0] + 32
