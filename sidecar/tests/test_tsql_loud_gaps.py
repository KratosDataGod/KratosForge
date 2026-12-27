"""Characterization of the T-SQL "loud gaps" on the local engine (enterprise audit, T-SQL parity notes
in the audit's characterization folder): statements that stop with DuckDB's own error instead of the
answer, or of the "can't be run on the local engine" message.

Each expected value is SQL Server's documented answer, UNVERIFIED on a Fabric Warehouse (no tenant
calls). REFUSED is empty since ISNUMERIC was mapped (WR-265, WR-737). A case added to it goes in with
@pytest.mark.xfail(strict=True) and its story id on test_a_refused_function_would_give_tsqls_answer, and the
PR that maps it removes the marker. The guard test below is not xfail: a loud gap
may stop with an error, but it must never give a wrong answer.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = local.engine(local.create("TSQL gaps")["id"])
    e.execute("CREATE TABLE dbo.orders AS SELECT * FROM (VALUES (1, 2), (2, 2), (3, 5)) v(id, boxes)")
    yield e
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


SQ, DQ = "'", '"'

# (case, T-SQL, SQL Server's documented answer as the first cell). These run on the local engine now.
MAPPED = [  # decimals come back as text, as the engine sends them
    ("ROUND truncate mode", "SELECT ROUND(123.456, 1, 1)", "123.400"),
    ("ROUND truncate mode, negative", "SELECT ROUND(-123.456, 1, 1)", "-123.400"),
    ("ROUND mode 0 rounds", "SELECT ROUND(123.456, 1, 0)", "123.500"),
    ("CHOOSE", "SELECT CHOOSE(2, 'a', 'b', 'c')", "b"),
    ("CHOOSE out of range", "SELECT CHOOSE(4, 'a', 'b', 'c')", None),
    ("CAST 'true' AS bit", "SELECT CAST('true' AS bit)", True),
    ("CAST 'FALSE' AS bit", "SELECT CAST('FALSE' AS bit)", False),
    ("CAST '2' AS bit", "SELECT CAST('2' AS bit)", True),
    ("CAST 1 AS bit", "SELECT CAST(1 AS bit)", True),
    ("CAST 0 AS bit", "SELECT CAST(0 AS bit)", False),
    ("TRY_CAST 'yes' AS bit", "SELECT TRY_CAST('yes' AS bit)", None),
    ("DATALENGTH of varchar", "SELECT DATALENGTH('abc')", 3),
    ("DATALENGTH counts bytes", "SELECT DATALENGTH('é')", 2),
    ("DATALENGTH of nvarchar", "SELECT DATALENGTH(N'ab')", 4),
    ("DATEPART quarter of a string literal", "SELECT DATEPART(quarter, '2024-03-05')", 1),
    ("DATEPART weekday of a string literal", "SELECT DATEPART(weekday, '2024-03-05')", 3),  # Tuesday, DATEFIRST 7
    ("PATINDEX", "SELECT PATINDEX('%b%', 'abc')", 2),
    ("POWER of an integer is an integer", "SELECT POWER(2, -1)", 0),
    ("POWER of an integer, positive", "SELECT POWER(-2, 3)", -8),
    ("POWER of an integer, fractional exponent", "SELECT POWER(2, 0.5)", 1),
    ("POWER of a float", "SELECT POWER(2e0, -1)", 0.5),
    ("QUOTENAME doubles the closing bracket", "SELECT QUOTENAME('a]b')", "[a]]b]"),
    ("QUOTENAME with double quotes", "SELECT QUOTENAME('a" + DQ + "b', '" + DQ + "')", DQ + "a" + DQ * 2 + "b" + DQ),
    ("QUOTENAME with single quotes", "SELECT QUOTENAME('ab', " + SQ * 4 + ")", SQ + "ab" + SQ),
    ("QUOTENAME over 128 characters", "SELECT QUOTENAME(REPLICATE('x', 129))", None),
    ("STR defaults", "SELECT STR(123.45)", "       123"),
    ("STR with places", "SELECT STR(123.45, 6, 1)", " 123.5"),
    ("STR gives up places that don't fit", "SELECT STR(123.45, 5, 2)", "123.5"),
    ("STR too long for the length", "SELECT STR(-1234.5, 4)", "****"),
    ("TIMEFROMPARTS as text", "SELECT CONVERT(varchar(8), TIMEFROMPARTS(13, 45, 30, 0, 0))", "13:45:30"),
    ("TIMEFROMPARTS fractions at precision 3", "SELECT DATEPART(millisecond, TIMEFROMPARTS(13, 45, 30, 500, 3))", 500),
    ("TIMEFROMPARTS fractions at precision 1", "SELECT DATEPART(millisecond, TIMEFROMPARTS(13, 45, 30, 5, 1))", 500),
    ("TIMEFROMPARTS of NULL", "SELECT DATEPART(hour, TIMEFROMPARTS(NULL, 45, 30, 0, 0))", None),
    ("DEGREES of an integer is an integer", "SELECT DEGREES(1)", 57),
    ("RADIANS of an integer is an integer", "SELECT RADIANS(180)", 3),
    ("DEGREES of a float", "SELECT DEGREES(PI() / 2)", 90.0),
    ("SQUARE of a decimal is a float", "SELECT SQUARE(2.5)", 6.25),
    ("CEILING of a decimal", "SELECT CEILING(-123.45)", "-123"),
    ("FLOOR of a decimal", "SELECT FLOOR(123.45)", "123"),
    ("FORMAT N2", "SELECT FORMAT(1234.5, 'N2')", "1,234.50"),
    ("FORMAT long date", "SELECT FORMAT(CAST('2024-03-05' AS DATE), 'D')", "Tuesday, March 5, 2024"),
    ("FORMAT abbreviated day and AM/PM", "SELECT FORMAT(CAST('2024-03-05 14:07' AS DATETIME2), 'ddd hh:mm tt')",
     "Tue 02:07 PM"),
    # WR-219: the JSON functions, as T-SQL's reference gives them (more in test_tsql_json.py)
    ("ISJSON of an object", "SELECT ISJSON('{" + DQ + "a" + DQ + ": 1}')", 1),
    ("ISJSON of a scalar", "SELECT ISJSON('1')", 0),
    ("JSON_VALUE of a number", "SELECT JSON_VALUE('{" + DQ + "a" + DQ + ": 1}', '$.a')", "1"),
    ("JSON_VALUE of an object, lax", "SELECT JSON_VALUE('{" + DQ + "a" + DQ + ": [1]}', '$.a')", None),
    ("JSON_QUERY of an array", "SELECT JSON_QUERY('{" + DQ + "a" + DQ + ": [1]}', '$.a')", "[1]"),
    ("JSON_QUERY of a scalar, lax", "SELECT JSON_QUERY('{" + DQ + "a" + DQ + ": 1}', '$.a')", None),
    ("JSON_OBJECT keeps NULL", "SELECT JSON_OBJECT('name':'value', 'type':NULL)", '{"name":"value","type":null}'),
    ("JSON_ARRAY leaves NULL out", "SELECT JSON_ARRAY('a', 1, 'b', NULL)", '["a",1,"b"]'),
    # WR-241: datetimeoffset, as T-SQL's reference gives it (more in test_tsql_datetimeoffset.py)
    ("SWITCHOFFSET", ("SELECT CAST(SWITCHOFFSET(CAST('1998-09-20 7:45:50.71345 -5:00' AS DATETIMEOFFSET), '-08:00') "
                      "AS VARCHAR(34))"), "1998-09-20 04:45:50.7134500 -08:00"),
    ("TODATETIMEOFFSET in minutes", ("SELECT CAST(TODATETIMEOFFSET(CAST('2019-04-22 11:39:21.698681' AS DATETIME2), "
                                     "-120) AS VARCHAR(34))"), "2019-04-22 11:39:21.6986810 -02:00"),
    ("AT TIME ZONE, a time that happens twice", ("SELECT CAST(CONVERT(DATETIME2(0), "
     "'2022-10-30T02:00:00', 126) AT TIME ZONE 'Central European Standard Time' AS VARCHAR(26))"), "2022-10-30 02:00:00 +02:00"),
    ("DATENAME of the hour", "SELECT DATENAME(hour, CAST('2024-03-05 07:08:09' AS DATETIME2))", "7"),
    # WR-276: functions/nchar-transact-sql (example A: 248 is 'ø'; 0 to 1114111, NULL outside) and
    # functions/string-escape-transact-sql (example A, with its tabs and new line written as CHAR)
    ("NCHAR", "SELECT NCHAR(65)", "A"),
    ("NCHAR of a Latin letter", "SELECT NCHAR(248)", "\u00f8"),
    ("NCHAR of a supplementary character", "SELECT NCHAR(143743)", "\U0002317f"),
    ("NCHAR out of range", "SELECT NCHAR(1114112)", None),
    ("STRING_ESCAPE json", "SELECT STRING_ESCAPE('\\' + CHAR(9) + '/' + CHAR(10) + '\\\\' + CHAR(9) + '" + DQ + "' + CHAR(9), "
     "'json')", "\\\\\\t\\/\\n\\\\\\\\\\t\\" + DQ + "\\t"),
    # WR-265: ISNUMERIC with SQL Server's rules (more in test_tsql_isnumeric.py)
    ("ISNUMERIC of a number", "SELECT ISNUMERIC('12.5')", 1),
    ("ISNUMERIC of text", "SELECT ISNUMERIC('x')", 0),
    ("ISNUMERIC of a dollar sign alone", "SELECT ISNUMERIC('$')", 1),
    ("ISNUMERIC with a thousands separator", "SELECT ISNUMERIC('1,000')", 1),
    ("ISNUMERIC of d as the exponent", "SELECT ISNUMERIC('1d5')", 1),
]
# Refused with the local-engine message: mapping them faithfully needs more than a rewrite.
REFUSED: list[tuple[str, str, object]] = []
GAPS = MAPPED + REFUSED


def _same(got, want):
    if isinstance(want, float) and isinstance(got, (int, float)) or hasattr(got, "as_tuple"):
        return float(got) == float(want)
    return got == want


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in MAPPED], ids=[c for c, _, _ in MAPPED])
def test_a_mapped_function_gives_tsqls_answer(engine, sql, want):
    assert _same(first(engine, sql), want)


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in REFUSED], ids=[c for c, _, _ in REFUSED])
def test_a_refused_function_would_give_tsqls_answer(engine, sql, want):
    assert _same(first(engine, sql), want)


@pytest.mark.parametrize("sql", [s for _, s, _ in REFUSED], ids=[c for c, _, _ in REFUSED])
def test_a_refused_function_says_it_is_a_local_engine_gap(engine, sql):
    with pytest.raises(Exception, match="on the local engine"):
        engine.execute(sql, dialect="tsql")


def test_a_bit_column_holds_true_and_false(engine):
    engine.execute("CREATE TABLE dbo.flags (id INT, ok BIT)", dialect="tsql")
    engine.execute("INSERT INTO dbo.flags VALUES (1, 1), (2, 0)", dialect="tsql")
    assert engine.execute("SELECT id FROM dbo.flags WHERE ok = 1", dialect="tsql")["rows"] == [[1]]


def test_string_split_gives_one_row_per_part(engine):
    rows = engine.execute("SELECT value FROM STRING_SPLIT('a,b,c', ',')", dialect="tsql")["rows"]
    assert sorted(r[0] for r in rows) == ["a", "b", "c"]


def test_string_split_in_cross_apply(engine):
    engine.execute("CREATE TABLE dbo.tags AS SELECT * FROM (VALUES (1, 'x,y'), (2, 'z')) v(id, tags)")
    rows = engine.execute("SELECT t.id, s.value FROM dbo.tags t CROSS APPLY STRING_SPLIT(t.tags, ',') AS s "
                          "ORDER BY t.id, s.value", dialect="tsql")["rows"]
    assert rows == [[1, "x"], [1, "y"], [2, "z"]]


def test_top_with_ties_keeps_the_tied_rows(engine):
    rows = engine.execute("SELECT TOP 1 WITH TIES id FROM dbo.orders ORDER BY boxes", dialect="tsql")["rows"]
    assert sorted(r[0] for r in rows) == [1, 2]
    rows = engine.execute("SELECT TOP (2) WITH TIES id FROM dbo.orders ORDER BY boxes DESC, id", dialect="tsql")["rows"]
    assert rows == [[3], [1]]


@pytest.mark.parametrize("sql", [
    "SELECT TOP 1 WITH TIES DISTINCT boxes FROM dbo.orders ORDER BY boxes",
    "SELECT value FROM STRING_SPLIT('a,b', ',', 1)",
    "SELECT ROUND(1.5, 0, boxes) FROM dbo.orders",
    "SELECT DATALENGTH(1.5)",  # a decimal(2,1); DATALENGTH(5) is 4 (WR-280)
    "SELECT POWER(2.0, 0.5)",
    "SELECT POWER(-2.5, 2)",
    "SELECT POWER(CAST(2 AS DECIMAL(5, 2)), 2)",
    "SELECT DEGREES(1.0)",
    "SELECT RADIANS(-45.01)",
    "SELECT DEGREES(CAST(1 AS DECIMAL(5, 2)))",
    "SELECT QUOTENAME('a', '(')",
    "SELECT STR(1.5, 10, 8001)",  # WR-720: more than 16 decimals give 16 (str-transact-sql); past 8000 is refused
    "SELECT STR(1.5, boxes) FROM dbo.orders",
    "SELECT FORMAT(1e0, 'N2')",
    "SELECT TIMEFROMPARTS(13, 45, 30, 0, 8)",
    "SELECT TIMEFROMPARTS(13, 45, 30, 1234567, 7)",
    "SELECT TIMEFROMPARTS(13, 45, 30, 0, boxes) FROM dbo.orders",
    "SELECT FORMAT(boxes, '#,##0', 'fr-FR')  FROM dbo.orders",
    "SELECT FORMAT(boxes, 'P', 'de-DE')  FROM dbo.orders",
])
def test_what_isnt_mapped_faithfully_is_refused(engine, sql):
    with pytest.raises(Exception, match="on the local engine"):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_a_loud_gap_never_gives_a_wrong_answer(engine, sql, want):
    """Not xfail: either T-SQL's answer or an error, never a different value (that would be a silent gap)."""
    try:
        got = first(engine, sql)
    except Exception:  # noqa: BLE001 - stopping is what a loud gap does
        return
    assert _same(got, want), f"{sql} gave {got!r}, T-SQL gives {want!r}"


def test_string_split_takes_a_one_character_separator(engine):
    with pytest.raises(Exception, match="separator of one character"):
        engine.execute("SELECT value FROM STRING_SPLIT('a||b', '||')", dialect="tsql")


def test_power_follows_the_bases_column_type(engine):
    engine.execute("CREATE TABLE dbo.bases AS SELECT * FROM (VALUES (2, CAST(2 AS SMALLINT), CAST(3 AS BIGINT), "
                   "CAST(2 AS DOUBLE), CAST(2.5 AS DECIMAL(5, 1)))) v(i, s, b, f, d)")
    row = engine.execute("SELECT POWER(i, -1), POWER(s, 20), POWER(b, 30), POWER(f, -1) FROM dbo.bases",
                         dialect="tsql")["rows"][0]
    assert row == [0, 1048576, 205891132094649, 0.5]  # a smallint base gives an int, as in T-SQL
    with pytest.raises(Exception, match="on the local engine.*POWER of a decimal"):
        engine.execute("SELECT POWER(d, 2) FROM dbo.bases", dialect="tsql")
    with pytest.raises(Exception, match="Msg 232, Level 16: Arithmetic overflow error for type int"):  # WR-247
        engine.execute("SELECT POWER(i, 40) FROM dbo.bases", dialect="tsql")


def test_ceiling_floor_degrees_and_radians_keep_an_integers_type(engine):
    engine.execute("CREATE TABLE dbo.angles AS SELECT * FROM (VALUES (1, CAST(180 AS BIGINT), CAST(1 AS DOUBLE))) "
                   "v(i, b, f)")
    row = engine.execute("SELECT CEILING(i), FLOOR(b), DEGREES(i), RADIANS(b), DEGREES(f), SQUARE(i) FROM dbo.angles",
                         dialect="tsql")["rows"][0]
    assert row == [1, 180, 57, 3, 57.29577951308232, 1.0]
    assert [type(v) for v in row] == [int, int, int, int, float, float]
    with pytest.raises(Exception, match="on the local engine: DEGREES of a decimal"):
        engine.execute("SELECT DEGREES(CAST(i AS DECIMAL(5, 1))) FROM dbo.angles", dialect="tsql")


def test_the_refused_list_in_the_docs_names_every_refused_function():
    """docs/local-data.md's T-SQL section names each function the code refuses (whole, or in part), and the
    "Refused, not half-translated" list names the ones refused whole."""
    import inspect
    import pathlib
    import re

    from fabric_desktop.localdata import tsql, tsql_format
    docs = (pathlib.Path(__file__).resolve().parents[2] / "docs" / "local-data.md").read_text(encoding="utf-8")
    refused = docs.split("**Refused, not half-translated:**", 1)[1].split("\n\n", 1)[0]
    section = docs.split("## T-SQL", 1)[1].split("\n## ", 1)[0]
    source = inspect.getsource(tsql)
    named = set(re.findall(r'_NOT_YET \+ "([A-Z_]{4,})[ \']', source))
    named |= set(re.findall(r'NOT_YET \+ f?"([A-Z_]{4,})[ \']', inspect.getsource(tsql_format)))
    assert named >= {"ISNUMERIC", "POWER", "DATALENGTH", "STRING_SPLIT", "ROUND", "FORMAT"}
    for name in named:
        assert f"`{name}" in section, f"{name} is refused in tsql.py but not in docs/local-data.md's T-SQL section"
    for whole in ("POWER",):  # refused outright, or for a whole kind of argument (ISNUMERIC runs, WR-265)
        assert f"`{whole}" in refused, f"{whole} is missing from the docs' refused list"


@pytest.mark.parametrize("sql, name", [
    ("SELECT CHECKSUM('a')", "CHECKSUM"),
    ("SELECT DIFFERENCE('a', 'b')", "DIFFERENCE"),
    ("SELECT id FROM dbo.orders WHERE BINARY_CHECKSUM(id) > 0", "BINARY_CHECKSUM"),
    ("SELECT SYSDATETIMEOFFSET()", "SYSDATETIMEOFFSET"),
])
def test_a_function_duckdb_doesnt_have_is_refused_by_its_tsql_name(engine, sql, name):
    with pytest.raises(Exception, match=f"on the local engine: {name} isn't mapped yet") as err:
        engine.execute(sql, dialect="tsql")
    assert "Catalog Error" not in str(err.value)


def test_functions_duckdb_has_still_run(engine):
    row = engine.execute("SELECT UPPER('a'), CHARINDEX('b', 'abc'), LEN(CAST(NEWID() AS VARCHAR(36)))",
                         dialect="tsql")["rows"][0]
    assert row == ["A", 2, 36]


def test_a_macro_in_the_database_is_a_known_function(engine):
    engine.execute("CREATE MACRO twice(x) AS x * 2")
    assert first(engine, "SELECT twice(4)") == 8


# #1666: the docs' "Refused, not half-translated" list matches what the code refuses, both ways. Each item in the
# list has a query here that the local engine must refuse; an item added to the list without one, or a query here
# whose item left the list, fails. The other backticked text in the list is advice or a skipped option.
REFUSED_IN_THE_DOCS = {
    "DELETE": "DELETE t FROM dbo.t AS t JOIN dbo.u AS u ON t.s = u.s",  # WR-1031
    "DELETE t FROM dbo.t AS t JOIN ...": "DELETE t FROM dbo.t AS t JOIN dbo.u AS u ON t.s = u.s",  # WR-1031
    "CREATE TABLE ... AS CLONE OF": "CREATE TABLE dbo.c AS CLONE OF dbo.t",
    "ALTER DATABASE ... SET TIMESTAMP": "ALTER DATABASE s SET TIMESTAMP = CURRENT_TIMESTAMP",
    "JOIN ... USING": "SELECT * FROM dbo.t JOIN dbo.u USING (s)",
    "REGEXP_INSTR": "SELECT REGEXP_INSTR('abc', 'b(c)', 1, 1, 0, 'i', 1)",
    "POWER": "SELECT POWER(2.5, 2)",
    "%": "SELECT 5.5E0 % 2",  # WR-748: a float, which language-elements/modulo-transact-sql doesn't take
    "DELETE TOP (n)": "DELETE TOP (1) FROM dbo.t",  # WR-748
    "UPDATE TOP (n)": "UPDATE TOP (1) dbo.t SET a = 1",  # WR-748
    "INSERT TOP (n)": "INSERT TOP (1) INTO dbo.t SELECT 1",  # WR-748
    "DEGREES": "SELECT DEGREES(1.0)",
    "RADIANS": "SELECT RADIANS(-45.01)",
    "SYSDATETIMEOFFSET": "SELECT SYSDATETIMEOFFSET()",
    "MONEY": "SELECT CONVERT(VARCHAR(20), CAST(1234.5 AS MONEY), 1)",
    "SMALLMONEY": "SELECT CAST(1 AS SMALLMONEY)",
    "CHECKSUM": "SELECT CHECKSUM('a')",
    "DIFFERENCE": "SELECT DIFFERENCE('a', 'b')",
    "FORMATMESSAGE": "SELECT FORMATMESSAGE('x %s', 'y')",
    "TODATETIMEOFFSET": "SELECT TODATETIMEOFFSET(SYSUTCDATETIME(), '+01:00')",
    "CURRENT_TIMEZONE": "SELECT CURRENT_TIMEZONE()",
    "JARO_WINKLER_SIMILARITY": "SELECT JARO_WINKLER_SIMILARITY('Colour', 'Color')",
    "HASHBYTES": "SELECT HASHBYTES('SHA2_256', 'a')",
    "CURRENT_USER": "SELECT CURRENT_USER",
    "USER": "SELECT USER",
    "SESSION_USER": "SELECT SESSION_USER",
    "SYSTEM_USER": "SELECT SYSTEM_USER",
    "SUSER_NAME": "SELECT SUSER_NAME()",
    "SUSER_SNAME": "SELECT SUSER_SNAME()",
    "OBJECT_ID": "SELECT OBJECT_ID('dbo.orders')",
    "SCHEMA_NAME": "SELECT SCHEMA_NAME(1)",
    "REGEXP_SUBSTR": "SELECT REGEXP_SUBSTR('abc', 'b')",
    "BIT_COUNT": "SELECT BIT_COUNT(1.5)",
    "GET_BIT": "SELECT GET_BIT(3, 0)",
    "SET_BIT": "SELECT SET_BIT(0, 1)",
    "STRING_AGG": "SELECT STRING_AGG(CAST(id AS VARCHAR(5)), CAST(boxes AS VARCHAR(5))) FROM dbo.orders",  # WR-270
    "ROUND": "SELECT ROUND(CAST(id AS DECIMAL(5, 2)), boxes) FROM dbo.orders",
    "DECLARE": "DECLARE @n INT = 1",
    "@x": "SELECT @x",
    "@@ROWCOUNT": "SELECT @@ROWCOUNT",
    "IF": "IF 1 = 1 SELECT 1",
    "WHILE": "WHILE 1 = 0 SELECT 1",
    "BEGIN ... END": "BEGIN SELECT 1 END",
    "EXEC": "EXEC dbo.load_orders",
    "sp_executesql": "EXEC sp_executesql N'SELECT 1'",
    "EXEC ('...')": "EXEC ('SELECT 1')",
    "sp_help": "EXEC sp_help 'dbo.t'",
    "PRINT": "PRINT 'hi'",
    "RETURN": "RETURN",
    "BREAK": "BREAK",
    "CONTINUE": "CONTINUE",
    "GOTO": "GOTO done",
    "THROW": "THROW 50000, 'Stop', 1",
    "WAITFOR": "WAITFOR DELAY '00:00:01'",
    "OPEN": "OPEN c",
    "CLOSE": "CLOSE c",
    "DEALLOCATE": "DEALLOCATE c",
    "GO 2": "SELECT 1\nGO 2",
    "otherwarehouse.dbo.t": "SELECT * FROM otherwarehouse.dbo.orders",
    "sys": "SELECT * FROM sys.objects",
    "CREATE SCHEMA ... AUTHORIZATION": "CREATE SCHEMA s AUTHORIZATION dbo",
    "WITH SCHEMABINDING": "CREATE VIEW dbo.b WITH SCHEMABINDING AS SELECT 1 AS a",
    "GRANT": "GRANT SELECT ON dbo.orders TO alice",
    "DENY": "DENY SELECT ON dbo.orders TO alice",
    "REVOKE": "REVOKE SELECT ON dbo.orders FROM alice",
    "EXECUTE AS": "EXECUTE AS USER = 'alice'",
    "SET ANSI_NULLS OFF": "SET ANSI_NULLS OFF",
    "SET DATEFORMAT dmy": "SET DATEFORMAT dmy",
    "SET DATEFIRST 1": "SET DATEFIRST 1",
    "SET ROWCOUNT": "SET ROWCOUNT 10",
    "transactions": "BEGIN TRANSACTION",
    "procedures and functions": "CREATE PROCEDURE dbo.p AS SELECT 1",
    "USE": "USE sales",
    "COPY INTO": "COPY INTO dbo.orders FROM 'https://acct.blob.core.windows.net/c/a.csv'",
    "BULK INSERT": "BULK INSERT dbo.orders FROM 'https://acct.blob.core.windows.net/c/a.csv'",
    "OPENROWSET": "SELECT * FROM OPENROWSET(BULK 'https://acct.blob.core.windows.net/c/a.parquet') AS r",
    "FOR JSON": "SELECT 1 AS a FOR JSON PATH",
    "OPENJSON": "SELECT [key] FROM OPENJSON('{}')",
    "NULL ON NULL": "SELECT JSON_ARRAY(1, NULL NULL ON NULL)",
    "ABSENT ON NULL": "SELECT JSON_OBJECT('a': NULL ABSENT ON NULL)",
    "JSON_ARRAYAGG": "SELECT JSON_ARRAYAGG(id) FROM dbo.orders",
    "JSON_OBJECTAGG": "SELECT JSON_OBJECTAGG('a': id) FROM dbo.orders",
    "OPTION (...)": "SELECT 1 OPTION (MAXDOP 1)",
    "OUTPUT": "DELETE FROM dbo.orders OUTPUT deleted.id WHERE id = 1",
    "IDENTITY": "CREATE TABLE dbo.identity_test (id BIGINT IDENTITY, v INT)",
    "DBCC": "DBCC CHECKIDENT ('dbo.orders', RESEED)",
    "##global": "CREATE TABLE ##g (id INT)",
    "PERCENTILE_DISC": "SELECT PERCENTILE_DISC(0.5) WITHIN GROUP (ORDER BY 'a' DESC) OVER ()",
    "ORDER BY ... DESC": "SELECT PERCENTILE_DISC(0.5) WITHIN GROUP (ORDER BY CAST('2024-01-01' AS DATE) DESC) OVER ()",
}
ADVICE_IN_THE_DOCS = {"&", "|", "JSON_VALUE", "JSON_QUERY", "JSON_OBJECT", "JSON_ARRAY", "TRY_CAST(x AS FLOAT) IS NOT NULL", "POWER(2.5, 2)", "FLOAT", "SYSUTCDATETIME()",
                      "DECIMAL(19, 4)", "DECIMAL(10, 4)",
                      "SET NOCOUNT ON", "SET DATEFIRST 7", "SET ANSI_NULLS ON", "SELECT", "INSERT", "#temp",
                      "OPTION (FOR TIMESTAMP AS OF ...)", "DECIMAL", "WHERE"}


def _docs_refused_list() -> str:
    import pathlib
    docs = (pathlib.Path(__file__).resolve().parents[2] / "docs" / "local-data.md").read_text(encoding="utf-8")
    return docs.split("**Refused, not half-translated:**", 1)[1].split("\n\n", 1)[0]


def test_the_docs_refused_list_names_exactly_the_refusals_checked_here():
    import re
    listed = _docs_refused_list()
    ticked = set(re.findall(r"`([^`]+)`", listed))
    unknown = ticked - set(REFUSED_IN_THE_DOCS) - ADVICE_IN_THE_DOCS
    assert not unknown, f"docs/local-data.md refuses {sorted(unknown)}: add a query for each to REFUSED_IN_THE_DOCS"
    prose = {"transactions", "procedures and functions"}  # named in words, not backticked
    gone = [item for item in REFUSED_IN_THE_DOCS if (item not in listed if item in prose else item not in ticked)]
    assert not gone, f"{gone} left the docs' refused list: take them out of REFUSED_IN_THE_DOCS too"


@pytest.mark.parametrize("item, sql", REFUSED_IN_THE_DOCS.items())
def test_each_item_in_the_docs_refused_list_is_refused(engine, item, sql):
    with pytest.raises(Exception, match="local engine") as err:
        engine.execute(sql, dialect="tsql")
    assert "Catalog Error" not in str(err.value) and "Parser Error" not in str(err.value), item


@pytest.mark.parametrize("option", ["SET NOCOUNT ON", "SET DATEFIRST 7"])
def test_the_options_the_docs_say_are_skipped_run(engine, option):
    assert engine.execute(f"{option}; SELECT 1 AS one", dialect="tsql")["rows"] == [[1]]


def test_every_function_refused_whole_is_in_the_docs_refused_list():
    """A function the code refuses outright (isn't mapped yet) is in the list, not only elsewhere in the section."""
    import inspect
    import re

    from fabric_desktop.localdata import tsql
    whole = set(re.findall(r'_NOT_YET \+ "([A-Z_]{3,}) isn\'t mapped yet', inspect.getsource(tsql)))
    assert whole >= {"SYSDATETIMEOFFSET"}
    listed = _docs_refused_list()
    assert not [n for n in whole if f"`{n}" not in listed], "a function refused whole is missing from the docs' list"


def test_timefromparts_refuses_fractions_that_dont_fit_the_precision(engine):
    """T-SQL stops on TIMEFROMPARTS(13, 45, 30, 50, 1); so does the local engine, before DuckDB adds 5 seconds."""
    with pytest.raises(Exception, match=r"fractions \(50\) don't fit a precision of 1"):
        engine.execute("SELECT TIMEFROMPARTS(13, 45, 30, 50, 1)", dialect="tsql")


@pytest.mark.parametrize("fractions", [1000001, -1])
def test_timefromparts_refuses_fractions_from_a_column_that_dont_fit(engine, fractions):
    """Not carried into the seconds: T-SQL stops with "Cannot construct data type time"."""
    engine.execute(f"CREATE OR REPLACE TABLE dbo.parts AS SELECT 3 AS s, {fractions} AS f")
    with pytest.raises(Exception, match="fractions don't fit a precision of 6"):
        engine.execute("SELECT TIMEFROMPARTS(1, 2, s, f, 6) FROM dbo.parts", dialect="tsql")


def test_timefromparts_takes_fractions_from_a_column(engine):
    engine.execute("CREATE OR REPLACE TABLE dbo.parts AS SELECT 3 AS s, 250 AS f")
    assert first(engine, "SELECT DATEPART(millisecond, TIMEFROMPARTS(1, 2, s, f, 3)) FROM dbo.parts") == 250


@pytest.mark.parametrize("sql", ["SELECT HASHBYTES('MD5', 'a')", "SELECT HASHBYTES('SHA1', 'a')",
                                 "SELECT CASE WHEN HASHBYTES('MD5', 'a') = 0x0CC175B9C0F1B6A831C399E269772661 THEN 1 END",
                                 "SELECT id FROM dbo.orders WHERE SUSER_SNAME() = 'x'"])
def test_a_function_duckdb_has_with_another_meaning_is_refused_by_name(engine, sql):
    """WR-203: each of these gave another answer here (hex text for HASHBYTES' bytes, the engine's user name)."""
    with pytest.raises(Exception, match="local engine: (HASHBYTES|CURRENT_USER) isn't mapped yet"):
        engine.execute(sql, dialect="tsql")


def test_a_column_named_user_in_brackets_or_with_its_table_still_runs(engine):
    engine.execute("CREATE OR REPLACE TABLE dbo.people AS SELECT 'ann' AS \"user\"")
    assert first(engine, "SELECT [user] FROM dbo.people") == "ann"
    assert first(engine, "SELECT p.[user] FROM dbo.people AS p") == "ann"
    assert first(engine, "SELECT p.user FROM dbo.people AS p") == "ann"  # with its table it's a column, not USER
    assert first(engine, "SELECT SCHEMA_NAME()") == "dbo"
