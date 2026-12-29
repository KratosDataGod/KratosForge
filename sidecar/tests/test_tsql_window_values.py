"""WR-745: window functions on the local engine give T-SQL's answers.

LEAD, LAG, FIRST_VALUE, LAST_VALUE, DENSE_RANK, CUME_DIST and PERCENT_RANK all list Warehouse in Microsoft Fabric
on Microsoft Learn. Each expected value follows from the function's page; no Fabric Warehouse was called:

- NULL sorts first in an ascending ORDER BY and last in a descending one (Learn's ORDER BY page).
- With ORDER BY and no frame, the frame is RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW (Learn's OVER
  page), so LAST_VALUE is the last of the current row's ties, not the partition's last row.
- CUME_DIST is the share of rows at or before the row's value, PERCENT_RANK is (rank - 1) / (rows - 1), and a
  partition of one row gives 0 (Learn's pages give both formulas).
- DENSE_RANK and RANK are bigint, CUME_DIST and PERCENT_RANK float.
- LEAD and LAG give the default (NULL when it's left out) past the partition's edge, as the value's own type.

Every query reads one VALUES table, so tests/tsql_coverage.py can run each check on its own.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

# id, g, amt (a decimal(3,1)), t: two partitions, a tie at 20.0 and a NULL in each column
_S = ("(VALUES (1, 'A', 10.0, 'x'), (2, 'A', 20.0, NULL), (3, 'A', 20.0, 'z'), "
      "(4, 'B', 5.0, 'w'), (5, 'B', NULL, 'v')) s(id, g, amt, t)")


def _at(window: str, row: int) -> str:
    """T-SQL that gives ``window`` on row ``row`` of the table above."""
    return f"SELECT w FROM (SELECT id, {window} AS w FROM {_S}) q WHERE id = {row}"


# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    # Row 4 (5.0, B) has no tie: its frame is NULL (row 5, B) and itself, where the last row overall is in A
    ("LAST_VALUE's default frame ends at the current row", _at("LAST_VALUE(g) OVER (ORDER BY amt)", 4), "B"),
    ("LAST_VALUE's default frame is not the whole partition",
     _at("LAST_VALUE(id) OVER (PARTITION BY g ORDER BY amt)", 1), 1),
    ("The default frame is RANGE: it takes the row's ties", _at("SUM(id) OVER (ORDER BY amt)", 2), 15),
    ("LAST_VALUE over the whole partition",
     _at("LAST_VALUE(id) OVER (PARTITION BY g ORDER BY id ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)",
         1), 3),
    ("LAST_VALUE IGNORE NULLS", _at("LAST_VALUE(t) IGNORE NULLS OVER (ORDER BY id)", 2), "x"),
    ("FIRST_VALUE: NULL sorts first", _at("FIRST_VALUE(id) OVER (ORDER BY amt)", 3), 5),
    ("FIRST_VALUE: NULL sorts last descending", _at("FIRST_VALUE(amt) OVER (ORDER BY amt DESC)", 5), "20.0"),
    ("FIRST_VALUE of a NULL", _at("FIRST_VALUE(t) OVER (ORDER BY id DESC)", 2), "v"),
    ("FIRST_VALUE over a ROWS frame", _at("FIRST_VALUE(id) OVER (ORDER BY id ROWS 1 PRECEDING)", 4), 3),
    ("LEAD next row", _at("LEAD(id) OVER (ORDER BY id)", 1), 2),
    ("LEAD past the end is NULL", _at("LEAD(id) OVER (ORDER BY id)", 5), None),
    ("LEAD with a default", _at("LEAD(amt, 2, 0) OVER (ORDER BY id)", 4), "0.0"),
    ("LEAD in a partition", _at("LEAD(id) OVER (PARTITION BY g ORDER BY id)", 3), None),
    ("LEAD offset 0 is the row", _at("LEAD(id, 0) OVER (ORDER BY id)", 3), 3),
    ("LEAD offset from a column", _at("LEAD(id, id) OVER (ORDER BY id)", 2), 4),
    ("LEAD default converted to the value's type", _at("LEAD(id, 1, 1.9) OVER (ORDER BY id)", 5), 1),
    ("LAG with a text default", _at("LAG(t, 1, 'none') OVER (PARTITION BY g ORDER BY id)", 4), "none"),
    ("LAG keeps a NULL value", _at("LAG(t, 1, 'none') OVER (PARTITION BY g ORDER BY id)", 3), None),
    ("DENSE_RANK: NULL first, ties share a rank", _at("DENSE_RANK() OVER (ORDER BY amt)", 3), 4),
    ("DENSE_RANK of NULL", _at("DENSE_RANK() OVER (ORDER BY amt)", 5), 1),
    ("DENSE_RANK in a partition", _at("DENSE_RANK() OVER (PARTITION BY g ORDER BY amt)", 4), 2),
    ("DENSE_RANK on two keys", _at("DENSE_RANK() OVER (ORDER BY g, amt DESC)", 1), 2),
    ("RANK leaves gaps", _at("RANK() OVER (ORDER BY amt DESC)", 1), 3),
    ("CUME_DIST of a tie", _at("CUME_DIST() OVER (ORDER BY amt)", 2), 1.0),
    ("CUME_DIST of NULL", _at("CUME_DIST() OVER (ORDER BY amt)", 5), 0.2),
    ("CUME_DIST descending", _at("CUME_DIST() OVER (ORDER BY amt DESC)", 4), 0.8),
    ("CUME_DIST in a partition", _at("CUME_DIST() OVER (PARTITION BY g ORDER BY amt)", 1), 1 / 3),
    ("PERCENT_RANK", _at("PERCENT_RANK() OVER (ORDER BY amt)", 1), 0.5),
    ("PERCENT_RANK of a tie", _at("PERCENT_RANK() OVER (ORDER BY amt)", 3), 0.75),
    ("PERCENT_RANK first row is 0", _at("PERCENT_RANK() OVER (ORDER BY amt)", 5), 0.0),
    ("PERCENT_RANK in a partition", _at("PERCENT_RANK() OVER (PARTITION BY g ORDER BY amt)", 4), 1.0),
    ("PERCENT_RANK of one row is 0",
     "SELECT PERCENT_RANK() OVER (ORDER BY id) FROM (VALUES (1)) s(id)", 0.0),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("windows") / "app" / "local-data")
    yield local.engine(local.create("Windows")["id"])
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_answer(engine, sql, want):
    got = first(engine, sql)
    if isinstance(want, float):
        assert got == pytest.approx(want)
    elif want is None:
        assert got is None
    else:
        assert str(got) == str(want)


@pytest.mark.parametrize("window, kind", [
    ("DENSE_RANK() OVER (ORDER BY id)", "BIGINT"),
    ("RANK() OVER (ORDER BY id)", "BIGINT"),
    ("CUME_DIST() OVER (ORDER BY id)", "DOUBLE"),
    ("PERCENT_RANK() OVER (ORDER BY id)", "DOUBLE"),
    ("LEAD(amt, 1, 0) OVER (ORDER BY id)", "DECIMAL(3,1)"),
])
def test_types_as_tsql_gives_them(engine, window, kind):
    """Learn's return types: bigint for the ranks, float for the distributions, the value's own for LEAD."""
    engine.execute(f"SELECT {window} AS w INTO dbo.kinds FROM {_S}", dialect="tsql")
    try:
        got = first(engine, "SELECT DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'kinds'")
    finally:
        engine.execute("DROP TABLE dbo.kinds", dialect="tsql")
    assert got.replace(" ", "") == kind


@pytest.mark.parametrize("sql, words", [
    ("SELECT LEAD(id, -1) OVER (ORDER BY id) FROM " + _S, "can't be a negative value"),
    ("SELECT DENSE_RANK() OVER (PARTITION BY g) FROM " + _S, "must have an OVER clause with ORDER BY"),
    ("SELECT LEAD(id) OVER (PARTITION BY g) FROM " + _S, "must have an OVER clause with ORDER BY"),
])
def test_tsqls_errors(engine, sql, words):
    with pytest.raises(Exception, match=words):
        engine.execute(sql, dialect="tsql")
