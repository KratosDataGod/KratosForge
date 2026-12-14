"""WR-746: grouping and totals on the local engine give T-SQL's answers.

GROUP BY ROLLUP, CUBE and GROUPING SETS, GROUPING, GROUPING_ID, COUNT_BIG, STRING_AGG, MIN and MAX all list
Warehouse in Microsoft Fabric on Microsoft Learn. Each expected value follows from the function's page; no Fabric
Warehouse was called:

- ROLLUP (a, b) groups by (a, b), (a) and (); CUBE (a, b) by every subset; GROUPING SETS by each set listed.
- GROUPING(x) is 1 on a row where x was rolled up, 0 where it was grouped, so a total row tells apart from a
  group whose key is NULL. GROUPING_ID(a, b) is GROUPING(a) * 2 + GROUPING(b). GROUPING is a tinyint and
  GROUPING_ID an int (before, both were a bigint here).
- COUNT_BIG is COUNT as a bigint: COUNT_BIG(*) counts NULLs, COUNT_BIG(x) doesn't, and no rows give 0.
- STRING_AGG leaves NULLs out with their separator, follows WITHIN GROUP's order, and gives NULL for no rows.
- MIN and MAX of text compare as the warehouse's default collation, Latin1_General_100_BIN2_UTF8, does: by
  code point, so 'B' < 'a' and 'ä' > 'z'.

Every query reads its own VALUES table, so tests/tsql_coverage.py can run each check on its own.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

# id, g, t, amt: two groups, a row whose g is NULL, and a NULL t and amt
_S = ("(VALUES (1, 'A', 'x', 10), (2, 'A', NULL, 20), (3, 'A', 'z', 20), (4, 'B', 'w', 5), (5, 'B', 'v', NULL), "
      "(6, NULL, 'x', 1)) s(id, g, t, amt)")


def _row(select: str, group: str, where: str) -> str:
    """T-SQL that gives ``select``'s value on the grouped row that ``where`` picks."""
    return f"SELECT v FROM (SELECT {select} AS v, g, t, GROUPING(g) AS rg, GROUPING(t) AS rt FROM {_S} {group}) q " \
           f"WHERE {where}"


_ROLLUP = "GROUP BY ROLLUP (g, t)"
_CUBE = "GROUP BY CUBE (g, t)"

# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("ROLLUP grand total", _row("SUM(amt)", _ROLLUP, "rg = 1"), 56),
    ("ROLLUP subtotal of a group", _row("SUM(amt)", _ROLLUP, "g = 'A' AND rt = 1"), 50),
    ("ROLLUP subtotal of the NULL group", _row("COUNT(*)", _ROLLUP, "g IS NULL AND rg = 0 AND rt = 1"), 1),
    ("ROLLUP has no total by t alone",
     (f"SELECT COUNT(*) FROM (SELECT GROUPING(g) AS rg, GROUPING(t) AS rt FROM {_S} {_ROLLUP}) q "
      "WHERE rg = 1 AND rt = 0"), 0),
    ("CUBE total by t alone", _row("COUNT(*)", _CUBE, "rg = 1 AND rt = 0 AND t = 'x'"), 2),
    ("CUBE grand total", _row("COUNT(*)", _CUBE, "rg = 1 AND rt = 1"), 6),
    ("GROUPING SETS", f"SELECT COUNT(*) FROM (SELECT g, t FROM {_S} GROUP BY GROUPING SETS ((g), (t), ())) q", 9),
    ("GROUPING of a rolled-up column", _row("GROUPING(g)", _ROLLUP, "rg = 1"), 1),
    ("GROUPING of a NULL key is 0", _row("GROUPING(g)", _ROLLUP, "g IS NULL AND rt = 1 AND rg = 0"), 0),
    ("GROUPING_ID of the grand total", _row("GROUPING_ID(g, t)", _CUBE, "rg = 1 AND rt = 1"), 3),
    ("GROUPING_ID of a t total", _row("GROUPING_ID(g, t)", _CUBE, "rg = 1 AND rt = 0 AND t = 'z'"), 2),
    ("GROUPING_ID of a g total", _row("GROUPING_ID(g, t)", _CUBE, "rg = 0 AND rt = 1 AND g = 'B'"), 1),
    ("GROUPING_ID of three columns",
     f"SELECT MAX(v) FROM (SELECT GROUPING_ID(g, t, id) AS v FROM {_S} GROUP BY CUBE (g, t, id)) q", 7),
    ("COUNT_BIG(*) counts NULLs", f"SELECT COUNT_BIG(*) FROM {_S}", 6),
    ("COUNT_BIG(x) leaves NULLs out", f"SELECT COUNT_BIG(amt) FROM {_S}", 5),
    ("COUNT_BIG DISTINCT", f"SELECT COUNT_BIG(DISTINCT amt) FROM {_S}", 4),
    ("COUNT_BIG of no rows", f"SELECT COUNT_BIG(*) FROM {_S} WHERE 1 = 0", 0),
    ("COUNT_BIG over a window",
     f"SELECT n FROM (SELECT id, COUNT_BIG(*) OVER (PARTITION BY g) AS n FROM {_S}) q WHERE id = 1", 3),
    ("STRING_AGG in order", f"SELECT STRING_AGG(t, ',') WITHIN GROUP (ORDER BY id) FROM {_S}", "x,z,w,v,x"),
    ("STRING_AGG descending", f"SELECT STRING_AGG(t, '; ') WITHIN GROUP (ORDER BY t DESC) FROM {_S}",
     "z; x; x; w; v"),
    ("STRING_AGG per group",
     f"SELECT STRING_AGG(t, '-') WITHIN GROUP (ORDER BY id) FROM {_S} WHERE g = 'A' GROUP BY g", "x-z"),
    ("STRING_AGG of no rows is NULL", f"SELECT STRING_AGG(t, ',') FROM {_S} WHERE 1 = 0", None),
    ("STRING_AGG of only NULLs is NULL", f"SELECT STRING_AGG(t, ',') FROM {_S} WHERE id = 2", None),
    ("MIN of text by code point", "SELECT MIN(u) FROM (VALUES ('b'), ('B'), ('a'), ('A')) v(u)", "A"),
    ("MAX of text by code point", "SELECT MAX(u) FROM (VALUES ('b'), ('B'), ('a'), ('A')) v(u)", "b"),
    ("MAX of text: case counts", "SELECT MAX(u) FROM (VALUES ('abc'), ('ABD'), ('abd')) v(u)", "abd"),
    ("MAX of text past ASCII", "SELECT MAX(u) FROM (VALUES (N'z'), (N'ä'), (N'a')) v(u)", "ä"),
    ("MIN of text leaves NULLs out", "SELECT MIN(u) FROM (VALUES ('q'), (NULL)) v(u)", "q"),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("grouping") / "app" / "local-data")
    yield local.engine(local.create("Grouping")["id"])
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_answer(engine, sql, want):
    got = first(engine, sql)
    assert (got is None) if want is None else str(got) == str(want)


@pytest.mark.parametrize("select, kind", [
    ("GROUPING(g)", "UTINYINT"),  # T-SQL's tinyint, 0 to 255
    ("GROUPING_ID(g)", "INTEGER"),
    ("COUNT_BIG(*)", "BIGINT"),
])
def test_types_as_tsql_gives_them(engine, select, kind):
    """Learn's return types: GROUPING a tinyint, GROUPING_ID an int, COUNT_BIG a bigint."""
    engine.execute(f"SELECT {select} AS v INTO dbo.kinds FROM {_S} GROUP BY ROLLUP (g)", dialect="tsql")
    try:
        got = first(engine, "SELECT DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'kinds'")
    finally:
        engine.execute("DROP TABLE dbo.kinds", dialect="tsql")
    assert got == kind


def test_grouping_is_a_tinyint_in_arithmetic(engine):
    """A tinyint plus a tinyint past 255 is T-SQL's overflow; GROUPING was a bigint and gave 256."""
    with pytest.raises(Exception, match="Arithmetic overflow error converting expression to data type tinyint"):
        engine.execute(f"SELECT GROUPING(g) + CAST(255 AS tinyint) FROM {_S} GROUP BY ROLLUP (g)", dialect="tsql")
    total = f"SELECT MAX(v) FROM (SELECT GROUPING(g) + 255 AS v FROM {_S} GROUP BY ROLLUP (g)) q"
    assert first(engine, total) == 256  # int + tinyint is an int


def test_grouping_orders_totals_last(engine):
    rows = engine.execute(f"SELECT g FROM {_S} GROUP BY ROLLUP (g) ORDER BY GROUPING(g), g", dialect="tsql")["rows"]
    assert rows == [[None], ["A"], ["B"], [None]]


def test_duckdbs_error_through_pyarrow_is_in_tsqls_words():
    """DuckDB 2.0 runs a query as its result streams, and pyarrow's reader now and then passes DuckDB's error on as
    OSError: it gets SQL Server's words as DuckDB's own error does (it came out as DuckDB's text, now and then)."""
    from fabric_desktop.localdata.engine import _DUCKDB_ERROR, _as_warehouse_says

    said = _as_warehouse_says(OSError("Out of Range Error: Overflow in addition of UINT8 (1 + 255)!"),
                              {"sql": "SELECT 1", "kind": "select"})
    assert isinstance(said, OSError)
    assert "Arithmetic overflow error converting expression to data type tinyint" in str(said)
    assert not _DUCKDB_ERROR.match("[Errno 2] No such file or directory")  # an OS error of its own stays as it is


def test_duckdb_text_with_no_mapping_stays_the_same_oserror():
    """DuckDB's text that SQL Server has no certain words for comes back as the very same OSError."""
    from fabric_desktop.localdata.engine import _as_warehouse_says

    raised = OSError("IO Error: Cannot open file \"x.parquet\": No such file or directory")
    assert _as_warehouse_says(raised, {"sql": "SELECT 1", "kind": "select"}) is raised


@pytest.mark.parametrize("raised, expect, words", [
    # DuckDB's error, passed on by pyarrow as the result streams: SQL Server's words
    ("Out of Range Error: Overflow in addition of UINT8 (1 + 255)!", OSError,
     "Arithmetic overflow error converting expression to data type tinyint"),
    ("[Errno 5] Input/output error", OSError, r"\[Errno 5\] Input/output error"),  # an OS error: as it was
    ("INTERRUPT Error: Interrupted!", RuntimeError, "stopped the query part way through"),  # the interrupt branch
])
def test_an_oserror_while_the_result_streams(engine, monkeypatch, raised, expect, words):
    """The streaming path's catch: an OSError that reading the result raises is translated only when it is DuckDB's
    text, and an interrupt still goes to the interrupt branch."""
    from fabric_desktop.localdata import engine as engine_module

    def failing(*_args, **_kwargs):
        raise OSError(raised)

    monkeypatch.setattr(engine_module, "_collect", failing)
    with pytest.raises(expect, match=words):
        engine.execute("SELECT 1", dialect="tsql")
