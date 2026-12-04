"""WR-741: ISDATE on the local engine gives T-SQL's answer as a Fabric Warehouse runs it (us_english, DATEFORMAT mdy).

The expected values are Microsoft Learn's ISDATE examples (under mdy) and its table of inputs that give 0, and the
string formats its datetime page lists; no Fabric Warehouse was called. Text whose answer those pages don't settle
stops with a message naming ISDATE, never a 0 or 1 that a warehouse might not give.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata.tsql import translate


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("isdate") / "app" / "local-data")
    e = local.engine(local.create("Isdate")["id"])
    e.execute("CREATE TABLE dbo.raw AS SELECT * FROM (VALUES (1, '04/15/2008'), (2, '15/04/2008'), (3, NULL), "
              "(4, '2024-02-30'), (5, 'Apr 1 2024 4 PM')) v(id, s)")
    e.execute("CREATE TABLE dbo.d AS SELECT DATE '2024-01-01' AS day")
    yield e
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("ISDATE Learn example A", "SELECT ISDATE('2009-05-12 10:19:41.177')", 1),
    ("ISDATE mdy with slashes (Learn B)", "SELECT ISDATE('04/15/2008')", 1),
    ("ISDATE mdy with hyphens (Learn B)", "SELECT ISDATE('04-15-2008')", 1),
    ("ISDATE mdy with periods (Learn B)", "SELECT ISDATE('04.15.2008')", 1),
    ("ISDATE myd (Learn B)", "SELECT ISDATE('04/2008/15')", 1),
    ("ISDATE dmy under mdy (Learn B)", "SELECT ISDATE('15/04/2008')", 0),
    ("ISDATE dym under mdy (Learn B)", "SELECT ISDATE('15/2008/04')", 0),
    ("ISDATE ydm under mdy (Learn B)", "SELECT ISDATE('2008/15/04')", 0),
    ("ISDATE ymd (Learn B)", "SELECT ISDATE('2008/04/15')", 1),
    ("ISDATE NULL (Learn's table)", "SELECT ISDATE(NULL)", 0),
    ("ISDATE four digits of a second (Learn's table)", "SELECT ISDATE('2009-05-12 10:19:41.1770')", 0),
    ("ISDATE a date mixed with a letter (Learn's table)", "SELECT ISDATE('1995-10-1a')", 0),
    ("ISDATE before 1753, only datetime2 holds it", "SELECT ISDATE('1752-12-31')", 0),
    ("ISDATE first datetime day", "SELECT ISDATE('1753-01-01')", 1),
    ("ISDATE 29 February in a leap year", "SELECT ISDATE('02/29/2024')", 1),
    ("ISDATE 29 February in another year", "SELECT ISDATE('02/29/2023')", 0),
    ("ISDATE ISO 8601", "SELECT ISDATE('2004-05-23T14:25:10.487')", 1),
    ("ISDATE unseparated", "SELECT ISDATE('20040523 14:25:10')", 1),
    ("ISDATE month name first", "SELECT ISDATE('Apr 15, 1996')", 1),
    ("ISDATE day first, two-digit year", "SELECT ISDATE('15 April 96')", 1),
    ("ISDATE year and month, no day", "SELECT ISDATE('1996 APR')", 1),
    ("ISDATE 31 April by name", "SELECT ISDATE('April 31 2024')", 0),
    ("ISDATE time alone", "SELECT ISDATE('14:30:20.997')", 1),
    ("ISDATE 12-hour time", "SELECT ISDATE('4/15/96 4 PM')", 1),
    ("ISDATE hour 24", "SELECT ISDATE('4/15/96 24:00')", 0),
    ("ISDATE rounds past the last day", "SELECT ISDATE('9999-12-31 23:59:59.999')", 0),
    ("ISDATE .998 rounds down", "SELECT ISDATE('9999-12-31 23:59:59.998')", 1),
    ("ISDATE empty text", "SELECT ISDATE('')", 0),
    ("ISDATE words", "SELECT ISDATE('not a date')", 0),
]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_documented_answer(engine, sql, want):
    assert first(engine, sql) == want


def test_a_text_column_is_checked_row_by_row(engine):
    rows = engine.execute("SELECT id, ISDATE(s) FROM dbo.raw ORDER BY id", dialect="tsql")["rows"]
    assert rows == [[1, 1], [2, 0], [3, 0], [4, 0], [5, 1]]


def test_isdate_filters_rows_and_is_an_int(engine):
    assert first(engine, "SELECT COUNT(*) FROM dbo.raw WHERE ISDATE(s) = 1") == 2
    assert first(engine, "SELECT ISDATE('2008/04/15') + 1") == 2


def test_a_datetime_is_a_date_and_unicode_text_is_text(engine):
    assert first(engine, "SELECT ISDATE(CAST('2024-01-01' AS DATETIME))") == 1
    assert first(engine, "SELECT ISDATE(CAST(NULL AS SMALLDATETIME))") == 0
    assert first(engine, "SELECT ISDATE(N'04/15/2008')") == 1


@pytest.mark.parametrize("sql", ["SELECT ISDATE(CAST('2024-01-01' AS DATE))",
                                 "SELECT ISDATE(CAST('2024-01-01' AS DATETIME2(6)))"])
def test_a_date_or_datetime2_written_as_one_is_tsqls_error(engine, sql):
    with pytest.raises(ValueError, match="is invalid for argument 1 of isdate function"):
        engine.execute(sql, dialect="tsql")


def test_a_date_column_is_refused_by_name(engine):
    with pytest.raises(Exception, match="on the local engine: ISDATE of a date, time or datetime2 value"):
        engine.execute("SELECT ISDATE(day) FROM dbo.d", dialect="tsql")


@pytest.mark.parametrize("sql", ["SELECT ISDATE(20080415)", "SELECT ISDATE(CAST(1 AS BIT))", "SELECT ISDATE(2.5)"])
def test_a_number_is_refused_by_name(engine, sql):
    # Learn's table says 0, its argument says it's read as text (20080415 would be a date): neither is certain
    with pytest.raises(Exception, match="on the local engine: ISDATE of a number"):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("text", ["2008", "4/15", "4/15-2008", "13 PM"])
def test_a_shape_the_pages_dont_settle_is_refused_by_name(engine, text):
    with pytest.raises(Exception, match="on the local engine: ISDATE can't tell here"):
        engine.execute(f"SELECT ISDATE('{text}')", dialect="tsql")


def test_the_wrong_number_of_arguments_is_tsqls_error(engine):
    with pytest.raises(ValueError, match=r"The isdate function requires 1 argument\(s\)"):
        engine.execute("SELECT ISDATE('a', 'b')", dialect="tsql")


def test_the_text_is_read_once_so_nesting_stays_linear():
    # A nested call sits in the one-item list outside the lambda, so each level adds a fixed size
    sizes, inner = [], "'x'"
    for _ in range(4):
        inner = f"CAST(ISDATE({inner}) AS VARCHAR(1))"
        sizes.append(len(translate(f"SELECT {inner}", {})[0][0]))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) - min(steps) <= 10, sizes
