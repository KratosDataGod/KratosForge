"""WR-747: math functions, GREATEST and LEAST on the local engine give T-SQL's answers.

Every expected value is an example on the function's Microsoft Learn page, or follows from what the page says; no
Fabric Warehouse was called. ABS, ACOS, ASIN, ATAN, ATN2, COS, COT, SIN, TAN, GREATEST and LEAST all list Warehouse
in Microsoft Fabric. RAND's page doesn't list it, so a query that uses RAND may not run in a warehouse.

- The trigonometric pages print their answers with ``CONVERT(VARCHAR, f(x))``, which writes a float with at most 6
  significant digits, so the checks do the same.
- ABS keeps its value's type, except that a tinyint or smallint gives an int and a bit gives a float.
- ASIN and ACOS take only -1.00 to 1.00, and report a domain error outside it.
- RAND gives a float from 0 through 1, exclusive, and an UPDATE or INSERT gives every row the same value.
- GREATEST and LEAST convert every argument to the type of highest precedence, keep the largest scale of those, and
  ignore NULL unless every argument is NULL.

Every query reads only its own values, so tests/tsql_coverage.py can run each check on its own.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata import tsql_math
from fabric_desktop.localdata.tsql import translate

# Learn's GREATEST and LEAST example E: dbo.Studies, with @VarX = 0.59 written as a decimal(4, 3)
_STUDIES = ("(VALUES ('Var1', CAST(0.2 AS DECIMAL(4, 3))), ('Var2', CAST(0.825 AS DECIMAL(4, 3))), "
            "('Var3', CAST(0.61 AS DECIMAL(4, 3)))) s(VarX, Correlation)")


def _studies(call: str, row: str) -> str:
    return f"SELECT {call} FROM {_STUDIES} WHERE VarX = '{row}'"


# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("ABS of a negative decimal", "SELECT ABS(-1.0)", "1.0"),
    ("ABS of zero", "SELECT ABS(0.0)", "0.0"),
    ("ABS of a positive decimal", "SELECT ABS(1.0)", "1.0"),
    ("ABS of a smallint is an int", "SELECT ABS(CAST(-32768 AS SMALLINT))", 32768),
    ("ABS of a bit is a float", "SELECT ABS(CAST(1 AS BIT))", 1.0),
    ("ACOS of -1", "SELECT CONVERT(VARCHAR, ACOS(-1.0E0))", "3.14159"),
    ("ASIN of -1", "SELECT CONVERT(VARCHAR, ASIN(-1.00E0))", "-1.5708"),
    ("ASIN", "SELECT CONVERT(VARCHAR, ASIN(0.1472738E0))", "0.147811"),
    ("ATAN of a negative number", "SELECT CONVERT(varchar, ATAN(-45.01))", "-1.54858"),
    ("ATAN of a large negative number", "SELECT CONVERT(varchar, ATAN(-181.01))", "-1.56527"),
    ("ATAN of 0", "SELECT CONVERT(varchar, ATAN(0))", "0"),
    ("ATAN", "SELECT CONVERT(varchar, ATAN(0.1472738))", "0.146223"),
    ("ATAN of a large number", "SELECT CONVERT(varchar, ATAN(197.1099392))", "1.56572"),
    ("ATN2 takes y first", "SELECT CONVERT(VARCHAR, ATN2(129.44E0, 35.175643E0))",
     "1.30545"),
    ("COS", "SELECT CONVERT(VARCHAR, COS(14.78E0))", "-0.599465"),
    ("COT", "SELECT CONVERT(VARCHAR, COT(124.1332E0))", "-0.040312"),
    ("SIN", "SELECT CONVERT(VARCHAR, SIN(45.175643E0))", "0.929607"),
    ("TAN", "SELECT ROUND(TAN(.45), 2)", 0.48),
    ("RAND is from 0 through 1, exclusive",
     "SELECT CASE WHEN r >= 0 AND r < 1 THEN 1 ELSE 0 END FROM (SELECT RAND() AS r) q", 1),
    ("GREATEST converts to the highest precedence", "SELECT GREATEST('6.62', 3.1415, N'7')", "7.0000"),
    ("GREATEST of text", "SELECT GREATEST('Glacier', N'Joshua Tree', 'Mount Rainier')", "Mount Rainier"),
    ("GREATEST of a column, a constant and a decimal", _studies("GREATEST(Correlation, 0, CAST(0.59 AS DECIMAL(4, 3)))",
                                                                 "Var1"), "0.590"),
    ("GREATEST ignores NULL", "SELECT GREATEST(NULL, 2, 1)", 2),
    ("GREATEST of only NULLs", "SELECT GREATEST(NULL, NULL)", None),
    ("LEAST converts to the highest precedence", "SELECT LEAST('6.62', 3.1415, N'7')", "3.1415"),
    ("LEAST of text", "SELECT LEAST('Glacier', N'Joshua Tree', 'Mount Rainier')", "Glacier"),
    ("LEAST of a column, a constant and a decimal", _studies("LEAST(Correlation, 1.0, CAST(0.59 AS DECIMAL(4, 3)))",
                                                              "Var2"), "0.590"),
    ("LEAST ignores NULL", "SELECT LEAST(NULL, 2, 1)", 1),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("math") / "app" / "local-data")
    yield local.engine(local.create("Math")["id"])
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


@pytest.mark.parametrize("value, kind", [
    ("CAST(-3 AS SMALLINT)", "INTEGER"),
    ("CAST(3 AS TINYINT)", "INTEGER"),
    ("CAST(-3 AS INT)", "INTEGER"),
    ("CAST(-3 AS BIGINT)", "BIGINT"),
    ("CAST(1 AS BIT)", "DOUBLE"),
    ("CAST(-3 AS FLOAT)", "DOUBLE"),
])
def test_abs_types_as_tsql_gives_them(engine, value, kind):
    """ABS's return types table: int for tinyint, smallint and int, bigint for bigint, float for float and bit."""
    engine.execute(f"SELECT ABS({value}) AS v INTO dbo.kinds", dialect="tsql")
    try:
        got = first(engine, "SELECT DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'kinds'")
    finally:
        engine.execute("DROP TABLE dbo.kinds", dialect="tsql")
    assert got == kind


def test_abs_of_a_smallint_column(engine):
    assert first(engine, "SELECT ABS(s) FROM (VALUES (CAST(-32768 AS SMALLINT))) v(s)") == 32768


@pytest.mark.parametrize("sql, words", [
    ("SELECT ASIN(-1.01)", "Msg 3622, Level 16: A domain error occurred."),
    ("SELECT ASIN(1.1472738)", "Msg 3622, Level 16: A domain error occurred."),
    ("SELECT ACOS(x) FROM (VALUES (CAST(-1.5 AS FLOAT))) v(x)", "Msg 3622, Level 16: A domain error occurred."),
    ("SELECT SQRT(-1.0)", "Msg 3623, Level 16: An invalid floating point operation occurred."),
    ("SELECT LOG(0)", "Msg 3623, Level 16: An invalid floating point operation occurred."),
    ("SELECT LOG(-2, 10)", "Msg 3623, Level 16: An invalid floating point operation occurred."),
    ("SELECT LOG10(-1)", "Msg 3623, Level 16: An invalid floating point operation occurred."),
    ("SELECT LOG(8, 1)", "Msg 3623, Level 16: An invalid floating point operation occurred."),
    ("SELECT LOG(8, 0)", "Msg 3623, Level 16: An invalid floating point operation occurred."),
    ("SELECT LOG(8, -2)", "Msg 3623, Level 16: An invalid floating point operation occurred."),
    ("SELECT LOG(x, b) FROM (VALUES (8, 1)) v(x, b)", "Msg 3623, Level 16: An invalid floating point operation occurred."),
    ("SELECT COT(x) FROM (VALUES (0)) v(x)", "Msg 3623, Level 16: An invalid floating point operation occurred."),
    ("SELECT ABS(CAST(-2147483648 AS INT))", "Msg 8115, Level 16: Arithmetic overflow error converting expression"),
])
def test_where_tsql_stops(engine, sql, words):
    """DuckDB 2.0 gives NaN or infinity for these and carries on; a T-SQL float holds neither."""
    with pytest.raises(Exception) as caught:
        engine.execute(sql, dialect="tsql")
    assert words in str(caught.value)
    assert "Invalid Input Error" not in str(caught.value)


@pytest.mark.parametrize("sql, want", [
    ("SELECT ASIN(1)", 1.5707963267948966),
    ("SELECT ACOS(1)", 0.0),
    ("SELECT SQRT(0)", 0.0),
    ("SELECT LOG(1)", 0.0),
    ("SELECT LOG10(100)", 2.0),
    ("SELECT LOG(8, 2)", 3.0),
    ("SELECT LOG(x, b) FROM (VALUES (0.25, 0.5)) v(x, b)", 2.0),  # a base between 0 and 1 has an answer
    ("SELECT ASIN('0.5')", 0.5235987755982989),
])
def test_edges_still_answer(engine, sql, want):
    assert first(engine, sql) == pytest.approx(want)


@pytest.mark.parametrize("sql", ["SELECT ASIN(NULL)", "SELECT SQRT(x) FROM (VALUES (CAST(NULL AS FLOAT))) v(x)",
                                 "SELECT LOG(NULL, 2)", "SELECT LOG(8, NULL)"])
def test_null_is_null(engine, sql):
    assert first(engine, sql) is None


def test_text_that_isnt_a_number(engine):
    with pytest.raises(Exception, match="Error converting data type varchar to float"):
        engine.execute("SELECT SQRT('x')", dialect="tsql")


def test_rand_is_one_value_per_query(engine):
    """RAND() is worked out once for the query, as T-SQL does; DuckDB's RANDOM() gave each row its own."""
    sql = "SELECT COUNT(DISTINCT r) FROM (SELECT RAND() AS r FROM (VALUES (1), (2), (3), (4)) v(x)) q"
    assert first(engine, sql) == 1


def test_two_rand_calls_are_two_values(engine):
    assert first(engine, "SELECT CASE WHEN RAND() = RAND() THEN 1 ELSE 0 END") == 0


def test_rand_in_an_update_gives_every_row_the_same_value(engine):
    engine.execute("CREATE TABLE dbo.r (id INT, v FLOAT)", dialect="tsql")
    try:
        engine.execute("INSERT INTO dbo.r SELECT x, RAND() FROM (VALUES (1), (2), (3)) v(x)", dialect="tsql")
        assert first(engine, "SELECT COUNT(DISTINCT v) FROM dbo.r") == 1
        engine.execute("UPDATE dbo.r SET v = RAND()", dialect="tsql")
        assert first(engine, "SELECT COUNT(DISTINCT v) FROM dbo.r") == 1
    finally:
        engine.execute("DROP TABLE dbo.r", dialect="tsql")


def test_rand_with_a_seed_is_refused(engine):
    with pytest.raises(Exception, match="can't be run on the local engine"):
        engine.execute("SELECT RAND(100)", dialect="tsql")


@pytest.mark.parametrize("call", ["ASIN", "SQRT", "LOG", "COT", "LOG2"])
def test_nesting_grows_linearly(call):
    """Each argument is read once, so nested calls grow the SQL by their own size."""
    def nested(n: int) -> str:
        inner = "x"
        for _ in range(n):
            inner = f"LOG({inner}, 2)" if call == "LOG2" else f"{call}({inner})"
        return f"SELECT {inner} FROM (VALUES (0.5)) v(x)"
    small, large = (len(translate(nested(n))[0][0]) for n in (4, 8))
    assert large < 2.5 * small


def test_messages_are_learns():
    assert tsql_math.DOMAIN == "A domain error occurred."
    assert tsql_math.INVALID == "An invalid floating point operation occurred."


def test_a_column_named_like_the_bound_argument_is_refused(engine):
    with pytest.raises(ValueError, match="a column named __kf_math next to a T-SQL date, math or SOUNDEX function"):
        engine.execute("SELECT SQRT(__kf_math) FROM (VALUES (4.0)) v(__kf_math)", dialect="tsql")
