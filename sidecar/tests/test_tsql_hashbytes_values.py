"""WR-1032: HASHBYTES on the local engine gives the bytes Microsoft Learn's HASHBYTES page promises.

The page (read 2026-12-20) lists Warehouse in Microsoft Fabric. No Fabric Warehouse was called:

- The answer is ``varbinary``: 16 bytes for MD5, 20 for SHA and SHA1, 32 for SHA2_256.
- The bytes hashed are the input's own. The page's example hashes the ``nvarchar`` 'This is a test.' with SHA2_256 to
  0x741238C01D9DB821CF171BF61D72260B998F7C7881D90091099945E0B9E0C2E3, the hash of its UTF-16 bytes. A warehouse's
  ``varchar`` is UTF-8, so text from a table is hashed as UTF-8.
- A NULL input gives NULL; a number is refused ("Argument data type int is invalid for argument 2 of hashbytes
  function.").

Each check compares the bytes with a 0x literal, so its answer is a number. Every query reads only its own values, so
tests/tsql_coverage.py can run each check on its own.
"""

from __future__ import annotations

import hashlib

import pytest

from fabric_desktop.localdata import LocalData

_LEARN = "0x741238C01D9DB821CF171BF61D72260B998F7C7881D90091099945E0B9E0C2E3"  # SHA2_256 of N'This is a test.'
_LEARN_2 = "0x91DDCC41B761ACA928C62F7B0DA61DC763255E8247E0BD8DCE6B22205197154D"  # SHA2_256 of N'This is test 2.'
_MD5_A = "0x0CC175B9C0F1B6A831C399E269772661"
_SHA1_A = "0x86F7E437FAA5A7FCE15D1DDCB9EAEAEA377667B8"
_SHA256_E = "0x4A99557E4033C3539DE2EB65472017CAD5F9557F7A0625A09F1C3F6E2BA69C4C"  # 'é' as UTF-8
_SHA1_NE = "0x29CB44B6FBA6968E58A7088A126FEDC445F76645"  # N'é' as UTF-16


def _same(hashed: str, want: str) -> str:
    return f"CASE WHEN {hashed} = {want} THEN 1 ELSE 0 END"


_TWICE = "0x" + hashlib.md5(bytes.fromhex(_MD5_A[2:]), usedforsecurity=False).hexdigest().upper()

# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("HASHBYTES SHA2_256 of N'' text (docs example)",
     f"SELECT {_same("HASHBYTES('SHA2_256', N'This is a test.')", _LEARN)}", 1),
    ("HASHBYTES SHA2_256 of a second N'' text (docs example)",
     f"SELECT {_same("HASHBYTES('SHA2_256', N'This is test 2.')", _LEARN_2)}", 1),
    ("HASHBYTES MD5 of a varchar column",
     f"SELECT {_same("HASHBYTES('MD5', s)", _MD5_A)} FROM (VALUES ('a')) v(s)", 1),
    ("HASHBYTES SHA1 of a varchar column",
     f"SELECT {_same("HASHBYTES('SHA1', s)", _SHA1_A)} FROM (VALUES ('a')) v(s)", 1),
    ("HASHBYTES SHA is SHA1", f"SELECT {_same("HASHBYTES('SHA', 'a')", _SHA1_A)}", 1),
    ("HASHBYTES of varchar text hashes its UTF-8 bytes",
     f"SELECT {_same("HASHBYTES('SHA2_256', s)", _SHA256_E)} FROM (VALUES ('é')) v(s)", 1),
    ("HASHBYTES of N'' text hashes its UTF-16 bytes", f"SELECT {_same("HASHBYTES('SHA1', N'é')", _SHA1_NE)}", 1),
    ("HASHBYTES MD5 is 16 bytes", "SELECT DATALENGTH(HASHBYTES('MD5', s)) FROM (VALUES ('a')) v(s)", 16),
    ("HASHBYTES SHA1 is 20 bytes", "SELECT DATALENGTH(HASHBYTES('SHA1', s)) FROM (VALUES ('a')) v(s)", 20),
    ("HASHBYTES SHA2_256 is 32 bytes", "SELECT DATALENGTH(HASHBYTES('SHA2_256', s)) FROM (VALUES ('a')) v(s)", 32),
    ("HASHBYTES of NULL is NULL",
     "SELECT CASE WHEN HASHBYTES('MD5', CAST(NULL AS VARCHAR(5))) IS NULL THEN 1 ELSE 0 END", 1),
    ("HASHBYTES of a hash hashes its bytes",
     f"SELECT {_same("HASHBYTES('MD5', HASHBYTES('MD5', s))", _TWICE)} FROM (VALUES ('a')) v(s)", 1),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("hashbytes") / "app" / "local-data")
    yield local.engine(local.create("Hashbytes")["id"])
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_answer(engine, sql, want):
    assert str(first(engine, sql)) == str(want)


def test_the_hash_is_bytes(engine):
    """varbinary, as the page says: the bytes themselves (which the engine's rows show as Python writes bytes), not
    DuckDB's hex text."""
    assert first(engine, "SELECT HASHBYTES('MD5', 'a')") == str(bytes.fromhex(_MD5_A[2:]))
    assert first(engine, "SELECT HASHBYTES('SHA2_256', N'This is a test.')") == str(bytes.fromhex(_LEARN[2:]))


def test_a_table_column_is_hashed_as_utf8(engine):
    engine.execute("CREATE TABLE dbo.words (s VARCHAR(20), b VARBINARY(20))", dialect="tsql")
    try:
        engine.execute("INSERT INTO dbo.words VALUES ('a', 0x61), (NULL, NULL)", dialect="tsql")
        rows = engine.execute("SELECT HASHBYTES('MD5', s), HASHBYTES('MD5', b) FROM dbo.words ORDER BY s",
                              dialect="tsql")["rows"]
        assert rows == [[None, None], [str(bytes.fromhex(_MD5_A[2:]))] * 2]
    finally:
        engine.execute("DROP TABLE dbo.words", dialect="tsql")


def test_a_hash_compared_in_a_where_finds_the_row(engine):
    sql = f"SELECT s FROM (VALUES ('a'), ('b')) v(s) WHERE HASHBYTES('MD5', s) = {_MD5_A}"
    assert engine.execute(sql, dialect="tsql")["rows"] == [["a"]]


@pytest.mark.parametrize("sql, kind", [
    ("SELECT HASHBYTES('SHA2_256', 1)", "int"),
    ("SELECT HASHBYTES('SHA2_256', 1.5)", "numeric"),
    ("SELECT HASHBYTES('SHA2_256', -1)", "int"),
    ("SELECT HASHBYTES('SHA2_256', 3000000000)", "numeric"),
    ("SELECT HASHBYTES('SHA2_256', 2147483648)", "numeric"),
    ("SELECT HASHBYTES('SHA2_256', 2147483647)", "int"),
    ("SELECT HASHBYTES('SHA2_256', 1.5E0)", "float"),
    ("SELECT HASHBYTES('MD5', CAST(s AS INT)) FROM (VALUES ('1')) v(s)", "int"),
    ("SELECT HASHBYTES('MD5', CAST(1.5 AS DECIMAL(3, 1)))", "decimal"),
    ("SELECT HASHBYTES('MD5', CAST(s AS FLOAT)) FROM (VALUES ('1')) v(s)", "float"),
    ("SELECT HASHBYTES('MD5', CONVERT(BIGINT, s)) FROM (VALUES ('1')) v(s)", "bigint"),
])
def test_a_number_is_refused_in_tsqls_words(engine, sql, kind):
    with pytest.raises(Exception, match=f"Argument data type {kind} is invalid for argument 2 of hashbytes function"):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql", [
    "SELECT HASHBYTES('SHA2_256', CAST(s AS NVARCHAR(10))) FROM (VALUES ('a')) v(s)",
    "SELECT HASHBYTES('SHA1', CONVERT(NCHAR(5), s)) FROM (VALUES ('a')) v(s)",
    "SELECT HASHBYTES('MD5', (CAST(s AS NVARCHAR(MAX)))) FROM (VALUES ('a')) v(s)",
    # nvarchar worked out from N'' text: T-SQL hashes UTF-16 even for ASCII, so each would be another hash (Second)
    "SELECT HASHBYTES('MD5', N'a' + N'b')",
    "SELECT HASHBYTES('MD5', 'a' + N'b')",
    "SELECT HASHBYTES('MD5', CONCAT(N'a', N'b'))",
    "SELECT HASHBYTES('MD5', UPPER(N'a'))",
    "SELECT HASHBYTES('MD5', COALESCE(N'x', s)) FROM (VALUES ('a')) v(s)",
    "SELECT HASHBYTES('MD5', CASE WHEN 1 = 1 THEN N'x' END)",
    "SELECT HASHBYTES('MD5', ISNULL(NULL, N'x'))",
    "SELECT HASHBYTES('MD5', REPLICATE(N'x', 2))",
    "SELECT HASHBYTES('MD5', (SELECT N'x'))",
    "SELECT HASHBYTES('MD5', NCHAR(65))",
    "SELECT HASHBYTES('MD5', UPPER(CONVERT(NVARCHAR(5), s))) FROM (VALUES ('a')) v(s)",
    # functions Learn types nvarchar, with no N'' in sight (Second)
    "SELECT HASHBYTES('MD5', FORMAT(1, 'N'))",
    "SELECT HASHBYTES('MD5', DATENAME(month, '2020-01-01'))",
    "SELECT HASHBYTES('MD5', DATENAME(day, '2020-01-01'))",
    "SELECT HASHBYTES('MD5', QUOTENAME('a'))",
    """SELECT HASHBYTES('MD5', JSON_VALUE('{"a":"x"}', '$.a'))""",
    """SELECT HASHBYTES('MD5', JSON_QUERY('{"a":[1]}', '$.a'))""",
    "SELECT HASHBYTES('MD5', STRING_ESCAPE('a', 'json'))",
    "SELECT HASHBYTES('MD5', JSON_OBJECT('a':1))",
    "SELECT HASHBYTES('MD5', JSON_ARRAY('a'))",
    "SELECT HASHBYTES('MD5', STRING_AGG(s, N',')) FROM (VALUES ('a')) v(s)",
])
def test_national_text_worked_out_as_the_query_runs_is_refused(engine, sql):
    """T-SQL hashes its UTF-16 bytes; the local engine's text is UTF-8, so it would be another hash."""
    with pytest.raises(Exception, match="HASHBYTES of nvarchar text worked out as the query runs isn't mapped yet"):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql", [
    "SELECT HASHBYTES('MD5', s) FROM (VALUES (N'x')) v(s)",
    "WITH c AS (SELECT N'x' AS s) SELECT HASHBYTES('MD5', s) FROM c",
    "SELECT HASHBYTES('MD5', q.s) FROM (SELECT N'x' AS s) q",
    "SELECT HASHBYTES('MD5', s) FROM (SELECT CAST('x' AS NVARCHAR(5)) AS s) q",
])
def test_a_column_in_a_query_with_national_text_is_refused(engine, sql):
    """The column may come from the N'' text through VALUES, a CTE or a subquery, which isn't followed here."""
    with pytest.raises(Exception, match="HASHBYTES of a column isn't mapped yet in a query that also has nvarchar text"):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql", [
    "SELECT HASHBYTES('MD5', CAST(s AS VARCHAR(5))) FROM (VALUES (N'a')) v(s)",
    "SELECT HASHBYTES('MD5', CAST(N'a' + N'' AS VARCHAR(5)))",
    "SELECT HASHBYTES('MD5', N'a') + 0x00, HASHBYTES('MD5', s) FROM (VALUES ('a')) v(s)",
])
def test_national_text_cast_to_varchar_or_written_alone_is_hashed(engine, sql):
    """A CAST to VARCHAR is a warehouse's UTF-8 text; N'' text written alone in another HASHBYTES is hashed here."""
    assert str(bytes.fromhex(_MD5_A[2:])) in [str(v) for v in engine.execute(sql, dialect="tsql")["rows"][0]]


@pytest.mark.parametrize("sql, kind", [
    ("SELECT HASHBYTES('MD5', CAST('2024-01-01' AS DATE))", "date"),
    ("SELECT HASHBYTES('MD5', CONVERT(DATETIME2, '2024-01-01'))", "datetime2"),
    ("SELECT HASHBYTES('MD5', CAST('12:00' AS TIME))", "time"),
    ("SELECT HASHBYTES('MD5', CAST(NEWID() AS UNIQUEIDENTIFIER))", "uniqueidentifier"),
])
def test_a_date_or_guid_is_refused_in_tsqls_words(engine, sql, kind):
    with pytest.raises(Exception, match=f"Argument data type {kind} is invalid for argument 2 of hashbytes function"):
        engine.execute(sql, dialect="tsql")


def test_a_null_hash_joined_with_bytes_is_null(engine):
    assert first(engine, "SELECT HASHBYTES('MD5', CAST(NULL AS VARCHAR(5))) + 0x00") is None


def test_nvarchar_text_cast_to_varchar_hashes_as_utf8(engine):
    assert first(engine, "SELECT HASHBYTES('MD5', CAST(DATENAME(month, '2020-01-01') AS VARCHAR(20)))") == str(
        hashlib.md5(b"January", usedforsecurity=False).digest())


def test_plus_joins_a_hash_with_bytes(engine):
    """T-SQL's + joins two varbinary values."""
    sql = "SELECT HASHBYTES('MD5', 'a') + 0x00 + HASHBYTES('MD5', 'a'), DATALENGTH(HASHBYTES('MD5', 'a') + 0x00)"
    row = engine.execute(sql, dialect="tsql")["rows"][0]
    md5 = bytes.fromhex(_MD5_A[2:])
    assert row == [str(md5 + b"\x00" + md5), 17]


@pytest.mark.parametrize("sql", [
    "SELECT HASHBYTES('SHA2_512', 'a')",
    "SELECT HASHBYTES('MD2', 'a')",
    "SELECT HASHBYTES('MD4', 'a')",
    "SELECT HASHBYTES('NOPE', 'a')",
    "SELECT HASHBYTES(a, 'x') FROM (VALUES ('MD5')) v(a)",
    "SELECT HASHBYTES('MD5', 'a'), HASHBYTES('SHA2_512', 'a')",
])
def test_an_algorithm_the_local_engine_has_no_function_for_is_refused_by_name(engine, sql):
    with pytest.raises(Exception, match="HASHBYTES runs here with 'MD5', 'SHA', 'SHA1' or 'SHA2_256' written"):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, name", [
    ("SELECT MD5('a')", "MD5"), ("SELECT SHA1('a')", "SHA1"), ("SELECT SHA('a')", "SHA1"),
    ("SELECT SHA2('a', 256)", "SHA2"),
])
def test_duckdbs_hash_functions_arent_tsql(engine, sql, name):
    """sqlglot reads them as HASHBYTES does; a warehouse has no such function."""
    with pytest.raises(Exception, match=f"{name} isn't a T-SQL function"):
        engine.execute(sql, dialect="tsql")


def test_nested_hashes_grow_linearly():
    """Each HASHBYTES reads its input once, so the SQL grows by a fixed amount for each level."""
    from fabric_desktop.localdata.tsql import translate
    sizes = []
    for depth in (1, 2, 4, 8):
        sql = "s"
        for _ in range(depth):
            sql = f"HASHBYTES('SHA2_256', {sql})"
        sizes.append(len(translate(f"SELECT {sql} FROM (VALUES ('a')) v(s)", {})[0][0]))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert steps[1] == 2 * steps[0] and steps[2] == 4 * steps[0]
