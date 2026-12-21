"""WR-740: DATETIME2FROMPARTS and SMALLDATETIMEFROMPARTS on the local engine give T-SQL's documented answers.

Each expected value is from the function's Microsoft Learn page (both list Warehouse in Microsoft Fabric) or
follows from the type's documented range; no Fabric Warehouse was called. A part that isn't valid stops with
T-SQL's words where DuckDB would carry it (hour 24 into the next day), and a NULL part gives NULL.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata.tsql import translate

_INVALID = "some of the arguments have values which are not valid"


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("parts") / "app" / "local-data")
    e = local.engine(local.create("Parts")["id"])
    e.execute("CREATE TABLE dbo.p AS SELECT * FROM (VALUES (1, 2024, 2, 29, 13, 5), (2, 2023, 2, 29, 13, 5), "
              "(3, 2024, 3, 1, 24, 0), (4, NULL, 13, 40, 99, 99)) v(id, y, m, d, h, f)")
    yield e
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("DATETIME2FROMPARTS no fractions (Learn example A)",
     "SELECT CAST(DATETIME2FROMPARTS(2010, 12, 31, 23, 59, 59, 0, 0) AS varchar(30))", "2010-12-31 23:59:59"),
    ("DATETIME2FROMPARTS tenths (Learn example B)",
     "SELECT CAST(DATETIME2FROMPARTS(2011, 8, 15, 14, 23, 44, 5, 1) AS varchar(30))", "2011-08-15 14:23:44.5"),
    ("DATETIME2FROMPARTS hundredths (Learn example B)",
     "SELECT CAST(DATETIME2FROMPARTS(2011, 8, 15, 14, 23, 44, 50, 2) AS varchar(30))", "2011-08-15 14:23:44.50"),
    ("DATETIME2FROMPARTS thousandths (Learn example B)",
     "SELECT CAST(DATETIME2FROMPARTS(2011, 8, 15, 14, 23, 44, 500, 3) AS varchar(30))", "2011-08-15 14:23:44.500"),
    ("DATETIME2FROMPARTS precision 6",
     "SELECT CAST(DATETIME2FROMPARTS(2024, 2, 29, 0, 0, 0, 123456, 6) AS varchar(30))", "2024-02-29 00:00:00.123456"),
    ("DATETIME2FROMPARTS precision 7, fractions ending in 0",
     "SELECT CAST(DATETIME2FROMPARTS(2024, 2, 29, 0, 0, 0, 1234560, 7) AS varchar(30))", "2024-02-29 00:00:00.1234560"),
    ("DATETIME2FROMPARTS last instant",
     "SELECT CAST(DATETIME2FROMPARTS(9999, 12, 31, 23, 59, 59, 999999, 6) AS varchar(30))", "9999-12-31 23:59:59.999999"),
    ("DATETIME2FROMPARTS first day", "SELECT CAST(DATETIME2FROMPARTS(1, 1, 1, 0, 0, 0, 0, 0) AS varchar(30))",
     "0001-01-01 00:00:00"),
    ("DATETIME2FROMPARTS NULL part", "SELECT DATETIME2FROMPARTS(2024, NULL, 1, 0, 0, 0, 0, 0)", None),
    ("SMALLDATETIMEFROMPARTS (Learn example)",
     "SELECT CONVERT(varchar(30), SMALLDATETIMEFROMPARTS(2010, 12, 31, 23, 59), 120)", "2010-12-31 23:59:00"),
    ("SMALLDATETIMEFROMPARTS default text",
     "SELECT CAST(SMALLDATETIMEFROMPARTS(2010, 12, 31, 23, 59) AS varchar(30))", "Dec 31 2010 11:59PM"),
    ("SMALLDATETIMEFROMPARTS first minute",
     "SELECT CONVERT(varchar(30), SMALLDATETIMEFROMPARTS(1900, 1, 1, 0, 0), 120)", "1900-01-01 00:00:00"),
    ("SMALLDATETIMEFROMPARTS last minute",
     "SELECT CONVERT(varchar(30), SMALLDATETIMEFROMPARTS(2079, 6, 6, 23, 59), 120)", "2079-06-06 23:59:00"),
    ("SMALLDATETIMEFROMPARTS NULL part", "SELECT SMALLDATETIMEFROMPARTS(2024, 1, 1, NULL, 0)", None),
]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_documented_answer(engine, sql, want):
    assert first(engine, sql) == want


@pytest.mark.parametrize("sql, kind", [
    ("SELECT DATETIME2FROMPARTS(2023, 2, 29, 0, 0, 0, 0, 0)", "datetime2"),  # not a leap year
    ("SELECT DATETIME2FROMPARTS(2024, 13, 1, 0, 0, 0, 0, 0)", "datetime2"),
    ("SELECT DATETIME2FROMPARTS(2024, 0, 1, 0, 0, 0, 0, 0)", "datetime2"),
    ("SELECT DATETIME2FROMPARTS(2024, 4, 31, 0, 0, 0, 0, 0)", "datetime2"),
    ("SELECT DATETIME2FROMPARTS(2024, 1, 0, 0, 0, 0, 0, 0)", "datetime2"),
    ("SELECT DATETIME2FROMPARTS(0, 1, 1, 0, 0, 0, 0, 0)", "datetime2"),
    ("SELECT DATETIME2FROMPARTS(10000, 1, 1, 0, 0, 0, 0, 0)", "datetime2"),
    ("SELECT DATETIME2FROMPARTS(2024, 1, 1, 24, 0, 0, 0, 0)", "datetime2"),  # DuckDB would give 2 January
    ("SELECT DATETIME2FROMPARTS(2024, 1, 1, -1, 0, 0, 0, 0)", "datetime2"),
    ("SELECT DATETIME2FROMPARTS(2024, 1, 1, 0, 60, 0, 0, 0)", "datetime2"),
    ("SELECT DATETIME2FROMPARTS(2024, 1, 1, 0, 0, 60, 0, 0)", "datetime2"),
    ("SELECT DATETIME2FROMPARTS(2024, 1, 1, 0, 0, 0, 1, 0)", "datetime2"),  # precision 0 needs fractions 0 (Learn)
    ("SELECT DATETIME2FROMPARTS(2024, 1, 1, 0, 0, 0, 10, 1)", "datetime2"),
    ("SELECT DATETIME2FROMPARTS(2024, 1, 1, 0, 0, 0, -1, 3)", "datetime2"),
    ("SELECT SMALLDATETIMEFROMPARTS(1899, 12, 31, 23, 59)", "smalldatetime"),
    ("SELECT SMALLDATETIMEFROMPARTS(2079, 6, 7, 0, 0)", "smalldatetime"),
    ("SELECT SMALLDATETIMEFROMPARTS(2079, 7, 1, 0, 0)", "smalldatetime"),
    ("SELECT SMALLDATETIMEFROMPARTS(2080, 1, 1, 0, 0)", "smalldatetime"),
    ("SELECT SMALLDATETIMEFROMPARTS(2023, 2, 29, 0, 0)", "smalldatetime"),
    ("SELECT SMALLDATETIMEFROMPARTS(2024, 1, 1, 24, 0)", "smalldatetime"),
    ("SELECT SMALLDATETIMEFROMPARTS(2024, 1, 1, 0, 60)", "smalldatetime"),
])
def test_a_part_that_isnt_valid_is_tsqls_error(engine, sql, kind):
    with pytest.raises(Exception, match=f"Cannot construct data type {kind}, {_INVALID}"):
        engine.execute(sql, dialect="tsql")


def test_a_null_part_gives_null_before_any_check(engine):
    # NULL wins over parts that aren't valid: Learn says a NULL required argument gives NULL
    assert first(engine, "SELECT DATETIME2FROMPARTS(NULL, 13, 40, 99, 99, 99, 99, 0)") is None
    assert first(engine, "SELECT SMALLDATETIMEFROMPARTS(1800, NULL, 40, 99, 99)") is None


def test_columns_are_checked_row_by_row(engine):
    rows = engine.execute("SELECT id, CAST(DATETIME2FROMPARTS(y, m, d, h, 0, 0, f, 1) AS varchar(30)) FROM dbo.p "
                          "WHERE id IN (1, 4) ORDER BY id", dialect="tsql")["rows"]
    assert rows == [[1, "2024-02-29 13:00:00.5"], [4, None]]
    for bad in (2, 3):  # 29 February 2023; hour 24
        with pytest.raises(Exception, match=_INVALID):
            engine.execute(f"SELECT DATETIME2FROMPARTS(y, m, d, h, 0, 0, 0, 0) FROM dbo.p WHERE id = {bad}",
                           dialect="tsql")


def test_the_result_keeps_its_types_precision(engine):
    assert first(engine, "SELECT CONVERT(varchar(30), DATETIME2FROMPARTS(2024, 1, 2, 3, 4, 5, 0, 3), 121)") \
        == "2024-01-02 03:04:05.000"
    assert first(engine, "SELECT CAST(DATEADD(day, 1, DATETIME2FROMPARTS(2024, 2, 28, 3, 4, 5, 25, 2)) "
                         "AS varchar(30))") == "2024-02-29 03:04:05.25"
    assert first(engine, "SELECT DATEDIFF(minute, SMALLDATETIMEFROMPARTS(2024, 1, 1, 0, 0), "
                         "DATETIME2FROMPARTS(2024, 1, 1, 1, 30, 0, 0, 0))") == 90


@pytest.mark.parametrize("sql", [
    "SELECT DATETIME2FROMPARTS(2024, 1, 1, 0, 0, 0, 0, 8)",
    "SELECT DATETIME2FROMPARTS(2024, 1, 1, 0, 0, 0, 0, NULL)",  # Learn: a NULL precision is an error
    "SELECT DATETIME2FROMPARTS(y, 1, 1, 0, 0, 0, 0, m) FROM dbo.p",
    "SELECT DATETIME2FROMPARTS(2024, 1, 1, 0, 0, 0, 0, '3')",
])
def test_the_precision_has_to_be_written_in_the_query(engine, sql):
    with pytest.raises(ValueError, match="precision has to be a whole number from 0 to 7 written in the query"):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql", [
    "SELECT DATETIME2FROMPARTS(2024, 1, 1, 0, 0, 0, 1234567, 7)",
    "SELECT DATETIME2FROMPARTS(y, 1, 1, 0, 0, 0, f, 7) FROM dbo.p",
])
def test_precision_7_with_a_7th_digit_is_refused_by_name(engine, sql):
    with pytest.raises(ValueError, match="on the local engine: DATETIME2FROMPARTS with precision 7"):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, name, count", [
    ("SELECT DATETIME2FROMPARTS(2024, 1, 1, 0, 0, 0, 0)", "datetime2fromparts", 8),
    ("SELECT SMALLDATETIMEFROMPARTS(2024, 1, 1, 0)", "smalldatetimefromparts", 5),
    ("SELECT SMALLDATETIMEFROMPARTS(2024, 1, 1, 0, 0, 0)", "smalldatetimefromparts", 5),
])
def test_the_wrong_number_of_arguments_is_tsqls_error(engine, sql, name, count):
    with pytest.raises(ValueError, match=rf"The {name} function requires {count} argument\(s\)"):
        engine.execute(sql, dialect="tsql")


def test_a_schemas_own_function_of_that_name_is_not_built():
    # dbo.DATETIME2FROMPARTS(1) is the project's own function, refused as one, not taken for the built-in
    with pytest.raises(ValueError, match="dbo.DATETIME2FROMPARTS is a user-defined function"):
        translate("SELECT dbo.DATETIME2FROMPARTS(1)", {})


def test_nested_calls_are_built_inner_first(engine):
    assert first(engine, "SELECT DATEPART(year, DATETIME2FROMPARTS(YEAR(SMALLDATETIMEFROMPARTS(2024, 1, 1, 0, 0)), "
                         "1, 1, 0, 0, 0, 0, 0))") == 2024


def test_nested_calls_grow_the_sql_linearly():
    # Each part is read once (bound in a struct), so a call nested in a part adds its own size, not a multiple of it
    sizes, inner = [], "2024"
    for _ in range(6):
        inner = f"YEAR(DATETIME2FROMPARTS({inner}, 1, 1, 0, 0, 0, 0, 0))"
        sizes.append(len(translate(f"SELECT SMALLDATETIMEFROMPARTS({inner}, 1, 1, 0, 0)", {})[0][0]))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) - min(steps) <= 10, sizes


def test_a_part_past_an_int_is_an_error_not_a_date(engine):
    with pytest.raises(Exception, match="INT32|int"):
        engine.execute("SELECT DATETIME2FROMPARTS(3000000000, 1, 1, 0, 0, 0, 0, 0)", dialect="tsql")
