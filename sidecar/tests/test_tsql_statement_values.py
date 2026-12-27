"""WR-748: T-SQL statements and operators on the local engine give T-SQL's answers.

Every expected value is an example on the statement's Microsoft Learn page, or follows from what the page says; no
Fabric Warehouse was called. Each of these pages lists Warehouse in Microsoft Fabric:

- ``%`` returns the remainder: ``38 % 5`` is 3 and ``3 % 2`` is 1. Its operands are integers, money or numeric.
- ``TOP (n) PERCENT`` rounds a fraction of a row up to the next whole row, and ``WITH TIES`` adds the rows that tie
  with the last one in the ``ORDER BY``.
- ``CROSS APPLY`` returns only the left rows the right side has rows for, and ``OUTER APPLY`` every left row, with
  ``NULL`` where the right side has none.
- ``PIVOT`` gives ``NULL`` for a column no row has, and ``UNPIVOT`` leaves out ``NULL`` values.
- ``UNION``, ``EXCEPT`` and ``INTERSECT`` return distinct rows and take two ``NULL`` values as equal. ``INTERSECT`` is
  worked out before ``EXCEPT`` and ``UNION``, which go from left to right. ``UNION ALL`` keeps every row.
- ``INSERT`` with a column list gives ``NULL`` to a column it leaves out; ``TRUNCATE TABLE`` removes every row;
  ``DROP TABLE IF EXISTS`` drops a table only when it is there.

Every check makes its own tables, so tests/tsql_coverage.py can run each one on its own.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

_FIVE = "(VALUES (1), (2), (3), (4), (5)) v(x)"
_TIES = "(VALUES (1, 'a'), (1, 'b'), (2, 'c')) v(x, s)"
_LEFT = "(VALUES (1), (2)) t(a)"
_SALES = "(VALUES (1, 10), (1, 20), (2, 5)) s(g, v)"


def _table(name: str, *statements: str) -> str:
    """A script that drops dbo.<name> if it is there, then runs ``statements``, one per line."""
    return "\n".join([f"DROP TABLE IF EXISTS dbo.{name};", *statements])


# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("% gives the remainder", "SELECT 38 % 5", 3),
    ("% of 3 by 2", "SELECT 3 % 2", 1),
    ("% of a decimal", "SELECT 5.5 % 2", "1.5"),
    ("TOP PERCENT rounds a fraction of a row up",
     f"SELECT COUNT(*) FROM (SELECT TOP 50 PERCENT x FROM {_FIVE} ORDER BY x) q", 3),
    ("TOP 1 PERCENT of five rows is one row",
     f"SELECT COUNT(*) FROM (SELECT TOP 1 PERCENT x FROM {_FIVE} ORDER BY x) q", 1),
    ("TOP PERCENT takes the first rows in order",
     f"SELECT MAX(x) FROM (SELECT TOP 50 PERCENT x FROM {_FIVE} ORDER BY x DESC) q", 5),
    ("TOP WITH TIES adds the rows that tie",
     f"SELECT COUNT(*) FROM (SELECT TOP 1 WITH TIES x FROM {_TIES} ORDER BY x) q", 2),
    ("TOP WITH TIES with no tie",
     f"SELECT COUNT(*) FROM (SELECT TOP 1 WITH TIES x FROM {_TIES} ORDER BY x DESC) q", 1),
    ("CROSS APPLY keeps only the rows with a match",
     f"SELECT COUNT(*) FROM {_LEFT} CROSS APPLY (SELECT b FROM (VALUES (1)) s(b) WHERE s.b = t.a) o", 1),
    ("OUTER APPLY keeps every left row",
     f"SELECT COUNT(*) FROM {_LEFT} OUTER APPLY (SELECT b FROM (VALUES (1)) s(b) WHERE s.b = t.a) o", 2),
    ("OUTER APPLY gives NULL where there is no match",
     f"SELECT o.b FROM {_LEFT} OUTER APPLY (SELECT b FROM (VALUES (1)) s(b) WHERE s.b = t.a) o WHERE t.a = 2",
     None),
    ("PIVOT sums each value's rows",
     f"SELECT [1] FROM (SELECT g, v FROM {_SALES}) s PIVOT (SUM(v) FOR g IN ([1], [2], [3])) p", 30),
    ("PIVOT of a value no row has is NULL",
     f"SELECT [3] FROM (SELECT g, v FROM {_SALES}) s PIVOT (SUM(v) FOR g IN ([1], [2], [3])) p", None),
    ("UNPIVOT leaves NULL out",
     ("WITH t AS (SELECT * FROM (VALUES (1, 5, NULL)) v(id, a, b)) "
      "SELECT COUNT(*) FROM t UNPIVOT (val FOR k IN (a, b)) u"), 1),
    ("UNPIVOT names the column a value came from",
     ("WITH t AS (SELECT * FROM (VALUES (1, 5, 6)) v(id, a, b)) "
      "SELECT k FROM t UNPIVOT (val FOR k IN (a, b)) u WHERE val = 6"), "b"),
    ("UNION returns distinct rows", "SELECT COUNT(*) FROM (SELECT 1 AS a UNION SELECT 1 UNION SELECT 2) q", 2),
    ("UNION ALL keeps every row", "SELECT COUNT(*) FROM (SELECT 1 AS a UNION ALL SELECT 1) q", 2),
    ("UNION takes two NULLs as one row", "SELECT COUNT(*) FROM (SELECT NULL AS a UNION SELECT NULL) q", 1),
    ("UNION of an int and a decimal is a decimal",
     "SELECT a FROM (SELECT 1 AS a UNION SELECT 2.5) q ORDER BY a", "1.0"),
    ("EXCEPT returns distinct rows",
     "SELECT COUNT(*) FROM (SELECT x FROM (VALUES (1), (1), (2)) v(x) EXCEPT SELECT 2) q", 1),
    ("EXCEPT takes two NULLs as equal", "SELECT COUNT(*) FROM (SELECT NULL AS a EXCEPT SELECT NULL) q", 0),
    ("INTERSECT returns the rows both sides have",
     "SELECT a FROM (SELECT a FROM (VALUES (1), (2)) v(a) INTERSECT SELECT 2) q", 2),
    ("INTERSECT is worked out before EXCEPT",
     "SELECT COUNT(*) FROM (SELECT 1 AS a EXCEPT SELECT 1 INTERSECT SELECT 2) q", 1),
    ("UNION and EXCEPT go from left to right",
     "SELECT a FROM (SELECT 1 AS a UNION SELECT 2 EXCEPT SELECT 2) q", 1),
    ("SELECT INTO makes a table of the rows",
     _table("wr748_into", "SELECT x INTO dbo.wr748_into FROM (VALUES (1), (2)) v(x);",
            "SELECT COUNT(*) FROM dbo.wr748_into;"), 2),
    ("CREATE TABLE AS SELECT",
     _table("wr748_ctas", "CREATE TABLE dbo.wr748_ctas AS SELECT 7 AS a;", "SELECT a FROM dbo.wr748_ctas;"), 7),
    ("CREATE TABLE makes an empty table",
     _table("wr748_new", "CREATE TABLE dbo.wr748_new (a INT, b VARCHAR(5));", "SELECT COUNT(*) FROM dbo.wr748_new;"),
     0),
    ("INSERT gives NULL to a column it leaves out",
     _table("wr748_ins", "CREATE TABLE dbo.wr748_ins (a INT, b VARCHAR(5));",
            "INSERT INTO dbo.wr748_ins (b) VALUES ('x');",
            "SELECT COUNT(*) FROM dbo.wr748_ins WHERE a IS NULL;"), 1),
    ("INSERT of a SELECT",
     _table("wr748_sel", "CREATE TABLE dbo.wr748_sel (a INT);",
            "INSERT INTO dbo.wr748_sel SELECT x FROM (VALUES (1), (2), (3)) v(x);",
            "SELECT SUM(a) FROM dbo.wr748_sel;"), 6),
    ("UPDATE changes the rows its WHERE finds",
     _table("wr748_upd", "CREATE TABLE dbo.wr748_upd (id INT, v INT);",
            "INSERT INTO dbo.wr748_upd VALUES (1, 0), (2, 0);",
            "UPDATE dbo.wr748_upd SET v = 10 WHERE id = 1;",
            "SELECT v FROM dbo.wr748_upd WHERE id = 1;"), 10),
    ("UPDATE leaves the other rows",
     _table("wr748_upd2", "CREATE TABLE dbo.wr748_upd2 (id INT, v INT);",
            "INSERT INTO dbo.wr748_upd2 VALUES (1, 0), (2, 0);",
            "UPDATE dbo.wr748_upd2 SET v = 10 WHERE id = 1;",
            "SELECT v FROM dbo.wr748_upd2 WHERE id = 2;"), 0),
    ("DELETE removes the rows its WHERE finds",
     _table("wr748_del", "CREATE TABLE dbo.wr748_del (a INT);",
            "INSERT INTO dbo.wr748_del VALUES (1), (2), (3);",
            "DELETE FROM dbo.wr748_del WHERE a > 1;",
            "SELECT COUNT(*) FROM dbo.wr748_del;"), 1),
    ("TRUNCATE TABLE removes every row",
     _table("wr748_trunc", "CREATE TABLE dbo.wr748_trunc (a INT);",
            "INSERT INTO dbo.wr748_trunc VALUES (1), (2);",
            "TRUNCATE TABLE dbo.wr748_trunc;",
            "SELECT COUNT(*) FROM dbo.wr748_trunc;"), 0),
    ("DROP TABLE IF EXISTS of a table that isn't there",
     "DROP TABLE IF EXISTS dbo.wr748_gone;\nDROP TABLE IF EXISTS dbo.wr748_gone;\nSELECT 1;", 1),
    ("CREATE VIEW, then read it",
     "DROP VIEW IF EXISTS dbo.wr748_v;\nCREATE VIEW dbo.wr748_v AS SELECT 3 AS a;\nSELECT a FROM dbo.wr748_v;", 3),
    ("SET NOCOUNT ON runs with the statements after it", "SET NOCOUNT ON;\nSELECT 1;", 1),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("statements") / "app" / "local-data")
    yield local.engine(local.create("Statements")["id"])
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_answer(engine, sql, want):
    got = first(engine, sql)
    if want is None:
        assert got is None
    else:
        assert str(got) == str(want)


@pytest.mark.parametrize("sql", ["SELECT 5.5E0 % 2", "SELECT 5 % CAST(2 AS FLOAT)", "SELECT 5 % CONVERT(REAL, 2)",
                                 "SELECT -2E0 % 2", "SELECT (5E0) % 2",
                                 "SELECT (5.5E0 + 1) % 2", "SELECT 7 % (2E0 * 3)"])
def test_modulo_of_a_float_is_refused(engine, sql):
    """Learn's % page takes integers, money and numeric; a float stops in T-SQL too."""
    with pytest.raises(ValueError, match="% takes integers and decimals, and one side here is a float"):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, want", [
    ("SELECT (5.5 + 1) % 2", "0.5"),  # sqlglot types this decimal as a float: only a written float is refused
    ("SELECT a % 2 FROM (VALUES (5.5)) v(a)", "1.5"),
    ("SELECT 5 % CAST(2 AS DECIMAL(3, 1))", "1.0"),
    ("SELECT -38 % 5", -3),
])
def test_modulo_of_decimals_still_runs(engine, sql, want):
    assert str(first(engine, sql)) == str(want)


def test_delete_top_is_refused_by_name(engine):
    engine.execute(_table("wr748_top", "CREATE TABLE dbo.wr748_top (a INT);",
                          "INSERT INTO dbo.wr748_top VALUES (1), (2);"), dialect="tsql")
    with pytest.raises(ValueError, match=r"DELETE TOP \(n\) isn't mapped"):
        engine.execute("DELETE TOP (1) FROM dbo.wr748_top", dialect="tsql")
    assert first(engine, "SELECT COUNT(*) FROM dbo.wr748_top") == 2  # nothing ran


def test_delete_with_a_where_still_runs(engine):
    engine.execute(_table("wr748_keep", "CREATE TABLE dbo.wr748_keep (a INT);",
                          "INSERT INTO dbo.wr748_keep VALUES (1), (2);",
                          "DELETE FROM dbo.wr748_keep WHERE a IN (SELECT TOP (1) a FROM dbo.wr748_keep ORDER BY a);"),
                   dialect="tsql")
    assert first(engine, "SELECT a FROM dbo.wr748_keep") == 2


@pytest.mark.parametrize("sql", ["SELECT f % 2 FROM dbo.wr748_floats", "SELECT r % 2 FROM dbo.wr748_floats",
                                 "SELECT (f * 1) % 2 FROM dbo.wr748_floats", "SELECT 7 % (r + 1) FROM dbo.wr748_floats",
                                 "SELECT d FROM dbo.wr748_floats WHERE f % 2 = 1.5"])
def test_modulo_of_a_float_column_is_refused(engine, sql):
    """A FLOAT or REAL column stops as a written float does: DuckDB's type of the column decides as the query runs."""
    engine.execute(_table("wr748_floats", "CREATE TABLE dbo.wr748_floats (f FLOAT, r REAL, d DECIMAL(5, 1), i INT);",
                          "INSERT INTO dbo.wr748_floats VALUES (5.5, 5.5, 5.5, 5);"), dialect="tsql")
    with pytest.raises(Exception, match="% takes integers and decimals, and one side here is a float"):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, want", [("SELECT d % 2 FROM dbo.wr748_cols", "1.5"), ("SELECT i % 2 FROM dbo.wr748_cols", 1),
                                       ("SELECT (d + i) % 3 FROM dbo.wr748_cols", "1.5")])
def test_modulo_of_decimal_and_int_columns_still_runs(engine, sql, want):
    engine.execute(_table("wr748_cols", "CREATE TABLE dbo.wr748_cols (d DECIMAL(5, 1), i INT);",
                          "INSERT INTO dbo.wr748_cols VALUES (5.5, 5);"), dialect="tsql")
    assert str(first(engine, sql)) == str(want)


@pytest.mark.parametrize("sql, verb", [
    ("DELETE TOP (1) wr748_tops WHERE a = 1", "DELETE"),
    ("DELETE TOP (1) PERCENT FROM dbo.wr748_tops", "DELETE"),
    ("UPDATE TOP (1) dbo.wr748_tops SET a = 9", "UPDATE"),
    ("INSERT TOP (1) INTO dbo.wr748_tops SELECT a FROM dbo.wr748_tops", "INSERT"),
])
def test_top_in_a_change_is_refused_by_name(engine, sql, verb):
    engine.execute(_table("wr748_tops", "CREATE TABLE dbo.wr748_tops (a INT);",
                          "INSERT INTO dbo.wr748_tops VALUES (1), (2);"), dialect="tsql")
    with pytest.raises(ValueError, match=rf"{verb} TOP \(n\) isn't mapped"):
        engine.execute(sql, dialect="tsql")
    assert engine.execute("SELECT a FROM dbo.wr748_tops ORDER BY a", dialect="tsql")["rows"] == [[1], [2]]


def test_a_table_named_top_isnt_given_the_top_message(engine):
    # DELETE [TOP] runs as DELETE FROM [TOP] (WR-1031: the first FROM is optional), so it is looked for as a table
    with pytest.raises(Exception, match=r"Invalid object name 'TOP'") as caught:
        engine.execute("DELETE [TOP] WHERE id = 2", dialect="tsql")
    assert "TOP (n)" not in str(caught.value)


def test_a_float_columns_refusal_reads_as_the_translators_own_words(engine):
    """The refusal raised as the query runs keeps the translator's words, without DuckDB's "Invalid Input Error: "
    prefix (tsql_errors.warehouse passes it on; Fifth's review of #4038)."""
    engine.execute(_table("wr748_words", "CREATE TABLE dbo.wr748_words (f FLOAT);",
                          "INSERT INTO dbo.wr748_words VALUES (5.5);"), dialect="tsql")
    with pytest.raises(Exception) as caught:
        engine.execute("SELECT f % 2 FROM dbo.wr748_words", dialect="tsql")
    assert str(caught.value).startswith("This T-SQL can't be run on the local engine: % takes integers and decimals")
    assert "Invalid Input Error" not in str(caught.value)
