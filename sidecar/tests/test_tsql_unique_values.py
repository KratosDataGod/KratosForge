"""WR-749: APPROX_COUNT_DISTINCT and NEWID on the local engine keep what Microsoft Learn's pages promise.

Both pages list Warehouse in Microsoft Fabric. No Fabric Warehouse was called:

- APPROX_COUNT_DISTINCT counts the distinct values that aren't NULL, as a ``bigint``, within "up to a 2% error rate
  within a 97% probability", and compares text with a binary match, so ``'a'`` and ``'A'`` are two values.
  The local engine counts exactly, which keeps the promise. T-SQL's text comparison ignores trailing spaces, so
  ``'a'`` and ``'a '`` are one value.
- NEWID gives a ``uniqueidentifier``, a new one for each row; written as text it has 36 characters and is upper
  case, as Learn's example prints ``6F9619FF-8B86-D011-B42D-00C04FC964FF``.

Every query reads only its own values, so tests/tsql_coverage.py can run each check on its own.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

_GUID = "CAST('6f9619ff-8b86-d011-b42d-00c04fc964ff' AS UNIQUEIDENTIFIER)"
_DIGITS = "(VALUES (0), (1), (2), (3), (4), (5), (6), (7), (8), (9))"
# 100,000 distinct numbers: five digits, each from its own list of ten
_MANY = (f"SELECT a.d * 10000 + b.d * 1000 + c.d * 100 + e.d * 10 + f.d AS x FROM {_DIGITS} a(d) "
         f"CROSS JOIN {_DIGITS} b(d) CROSS JOIN {_DIGITS} c(d) CROSS JOIN {_DIGITS} e(d) CROSS JOIN {_DIGITS} f(d)")

# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("APPROX_COUNT_DISTINCT leaves NULL out",
     "SELECT APPROX_COUNT_DISTINCT(x) FROM (VALUES (1), (1), (2), (NULL)) v(x)", 2),
    ("APPROX_COUNT_DISTINCT of only NULLs is 0",
     "SELECT APPROX_COUNT_DISTINCT(x) FROM (VALUES (CAST(NULL AS INT))) v(x)", 0),
    ("APPROX_COUNT_DISTINCT in each group",
     "SELECT APPROX_COUNT_DISTINCT(x) FROM (VALUES (1, 1), (1, 2), (2, 2)) v(g, x) GROUP BY g ORDER BY g", 2),
    ("APPROX_COUNT_DISTINCT compares text with a binary match",
     "SELECT APPROX_COUNT_DISTINCT(s) FROM (VALUES ('a'), ('A'), ('a ')) v(s)", 2),
    ("APPROX_COUNT_DISTINCT is within 2% of 100,000",
     f"SELECT CASE WHEN APPROX_COUNT_DISTINCT(x) BETWEEN 98000 AND 102000 THEN 1 ELSE 0 END FROM ({_MANY}) q", 1),
    ("NEWID as text is upper case", f"SELECT CONVERT(varchar(255), {_GUID})",
     "6F9619FF-8B86-D011-B42D-00C04FC964FF"),
    ("NEWID as text has 36 characters", "SELECT LEN(CAST(NEWID() AS VARCHAR(36)))", 36),
    ("NEWID is new for each row",
     "SELECT COUNT(DISTINCT g) FROM (SELECT NEWID() AS g FROM (VALUES (1), (2), (3)) v(x)) q", 3),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("uniques") / "app" / "local-data")
    yield local.engine(local.create("Uniques")["id"])
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_answer(engine, sql, want):
    assert str(first(engine, sql)) == str(want)


def test_approx_count_distinct_is_a_bigint(engine):
    engine.execute("SELECT APPROX_COUNT_DISTINCT(x) AS n INTO dbo.kinds FROM (VALUES (1)) v(x)", dialect="tsql")
    try:
        assert first(engine, "SELECT DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'kinds'") == "BIGINT"
    finally:
        engine.execute("DROP TABLE dbo.kinds", dialect="tsql")


def test_approx_count_distinct_counts_exactly(engine):
    assert first(engine, f"SELECT APPROX_COUNT_DISTINCT(x) FROM ({_MANY}) q") == 100000


@pytest.mark.parametrize("sql", [
    "SELECT CAST(NEWID() AS VARCHAR(36))",
    "SELECT CONVERT(VARCHAR(36), NEWID())",
    "SELECT TRY_CAST(NEWID() AS NVARCHAR(36))",
    "SELECT CAST((NEWID()) AS CHAR(36))",
])
def test_newid_as_text_is_upper_case(engine, sql):
    text = first(engine, sql)
    assert len(text) == 36 and text == text.upper()


def test_a_uniqueidentifier_column_as_text_is_upper_case(engine):
    engine.execute(f"CREATE TABLE dbo.ids (id UNIQUEIDENTIFIER);\nINSERT INTO dbo.ids VALUES ({_GUID});",
                   dialect="tsql")
    try:
        assert first(engine, "SELECT CAST(id AS VARCHAR(36)) FROM dbo.ids") == "6F9619FF-8B86-D011-B42D-00C04FC964FF"
    finally:
        engine.execute("DROP TABLE dbo.ids", dialect="tsql")


def test_other_text_keeps_its_case(engine):
    assert first(engine, "SELECT CAST('abc' AS VARCHAR(5))") == "abc"
    assert first(engine, "SELECT CAST(s AS VARCHAR(5)) FROM (VALUES ('aBc')) v(s)") == "aBc"


@pytest.mark.parametrize("sql, what", [
    ("SELECT APPROX_COUNT_DISTINCT(x) OVER () FROM (VALUES (1), (2)) v(x)", "with OVER"),
    ("SELECT APPROX_COUNT_DISTINCT(x) OVER (PARTITION BY x) FROM (VALUES (1), (2)) v(x)", "with OVER"),
    ("SELECT APPROX_COUNT_DISTINCT(DISTINCT x) FROM (VALUES (1), (2)) v(x)", "with DISTINCT"),
])
def test_approx_count_distinct_outside_its_syntax_is_refused_by_name(engine, sql, what):
    """Learn's syntax is APPROX_COUNT_DISTINCT ( expression ): no OVER and no DISTINCT. Refused by name, not with
    DuckDB's parser error from the rewritten count."""
    with pytest.raises(ValueError, match=rf"^This T-SQL can't be run on the local engine: APPROX_COUNT_DISTINCT {what} "
                                         r"isn't carried.*Nothing ran\."):
        engine.execute(sql, dialect="tsql")

