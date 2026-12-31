"""WR-1030: ASCII, LOWER, LTRIM, REVERSE, RTRIM, SPACE, TRANSLATE and UNICODE give T-SQL's answers.

Each lists Warehouse in Microsoft Fabric on Microsoft Learn (pages read 2026-12-19). The expected values are the
pages' own examples and what their remarks say; no Fabric Warehouse was called:

- ASCII reads the first byte of the text as a warehouse's UTF-8 text holds it: ``ASCII('æ')`` is 195, not 230
  (functions/ascii-transact-sql, example B). The local engine gave the code point; it gives the first byte now.
- UNICODE is the code point of the first character: 197 for ``N'Åkergatan 24'`` and 230 for ``'æ'``.
- LTRIM and RTRIM remove the space char(32), or the characters given as the second argument, and nothing else.
- TRANSLATE replaces each character once (example C: ``bcddef``, where nested REPLACE calls give ``ddddef``), is
  NULL when an argument is NULL, and stops when the second and third arguments differ in length.
- SPACE is NULL for a negative count, and LOWER, REVERSE of text are what they say.

Every query is self-contained, so tests/tsql_coverage.py can run each check on its own.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    # ASCII (example A and B)
    ("ASCII of A", "SELECT ASCII('A')", 65),
    ("ASCII of a", "SELECT ASCII('a')", 97),
    ("ASCII of the number 1 is the character 1's", "SELECT ASCII(1)", 49),
    ("ASCII of P", "SELECT ASCII('P')", 80),
    ("ASCII of æ is its first UTF-8 byte", "SELECT ASCII('æ')", 195),
    ("ASCII reads the leftmost character", "SELECT ASCII('abc')", 97),
    ("ASCII of a column of æ", "SELECT ASCII(x) FROM (VALUES ('æx')) v(x)", 195),
    ("ASCII of € is its first UTF-8 byte", "SELECT ASCII(x) FROM (VALUES (N'€')) v(x)", 226),
    ("ASCII of empty text is NULL", "SELECT ASCII('')", None),
    # UNICODE (example A and ASCII's example B)
    ("UNICODE of Å", "SELECT UNICODE(N'Åkergatan 24')", 197),
    ("UNICODE of æ", "SELECT UNICODE('æ')", 230),
    ("UNICODE of a column", "SELECT UNICODE(x) FROM (VALUES (N'k')) v(x)", 107),
    ("UNICODE of empty text is NULL", "SELECT UNICODE(N'')", None),
    # LOWER
    ("LOWER", "SELECT LOWER('ABC Def')", "abc def"),
    ("LOWER of a column", "SELECT LOWER(x) FROM (VALUES (N'ÅKER')) v(x)", "åker"),
    ("LOWER of NULL", "SELECT LOWER(NULL)", None),
    # LTRIM and RTRIM (examples A and C)
    ("LTRIM removes leading spaces",
     "SELECT '[' + LTRIM('     Five spaces are at the beginning of this string.') + ']'",
     "[Five spaces are at the beginning of this string.]"),
    ("LTRIM keeps trailing spaces", "SELECT '[' + LTRIM('  x  ') + ']'", "[x  ]"),
    ("LTRIM of the characters given", "SELECT LTRIM('123abc.' , '123.')", "abc."),
    ("RTRIM removes trailing spaces", "SELECT '[' + RTRIM('Removes trailing spaces.   ') + ']'",
     "[Removes trailing spaces.]"),
    ("RTRIM keeps leading spaces", "SELECT '[' + RTRIM('  x  ') + ']'", "[  x]"),
    ("RTRIM of the characters given", "SELECT RTRIM('.123abc.' , 'abc.')", ".123"),
    ("LTRIM of NULL", "SELECT LTRIM(NULL)", None),
    # REVERSE
    ("REVERSE", "SELECT REVERSE('Hello')", "olleH"),
    ("REVERSE of a number is its text", "SELECT REVERSE(1234)", "4321"),
    ("REVERSE of a column", "SELECT REVERSE(x) FROM (VALUES ('abc')) v(x)", "cba"),
    # SPACE
    ("SPACE between two strings", "SELECT 'a' + ',' + SPACE(2) + 'b'", "a,  b"),
    ("SPACE of a negative count is NULL", "SELECT SPACE(-1)", None),
    ("SPACE of 0 is empty", "SELECT '[' + SPACE(0) + ']'", "[]"),
    # TRANSLATE (examples A, B and C)
    ("TRANSLATE braces", "SELECT TRANSLATE('2*[3+4]/{7-2}', '[]{}', '()()')", "2*(3+4)/(7-2)"),
    ("TRANSLATE GeoJSON to WKT", "SELECT TRANSLATE('[137.4,72.3]' , '[,]', '( )')", "(137.4 72.3)"),
    ("TRANSLATE WKT to GeoJSON", "SELECT TRANSLATE('(137.4 72.3)' , '( )', '[,]')", "[137.4,72.3]"),
    ("TRANSLATE replaces each character once", "SELECT TRANSLATE('abcdef','abc','bcd')", "bcddef"),
    ("TRANSLATE of NULL", "SELECT TRANSLATE(NULL, 'a', 'b')", None),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("strings") / "app" / "local-data")
    yield local.engine(local.create("Strings")["id"])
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


def test_ascii_is_an_int(engine):
    engine.execute("SELECT ASCII(x) AS a INTO dbo.wr1030_ascii FROM (VALUES ('æ')) v(x)", dialect="tsql")
    kinds = engine.execute("SELECT DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'wr1030_ascii'",
                           dialect="tsql")["rows"]
    assert kinds == [["INTEGER"]]  # T-SQL's int


@pytest.mark.parametrize("text, first_byte", [("A", 65), ("é", 195), ("€", 226), ("😀", 240), ("߿", 223),
                                              ("ࠀ", 224), ("\U00010000", 240), ("\x80", 194),
                                              ("\U000E0001", 243), ("\U0010FFFF", 244)])
def test_ascii_is_the_first_utf8_byte_of_any_character(engine, text, first_byte):
    assert text.encode("utf-8")[0] == first_byte
    assert first(engine, f"SELECT ASCII(x) FROM (VALUES (N'{text}')) v(x)") == first_byte
    assert first(engine, f"SELECT ASCII(N'{text}')") == first_byte


def test_ascii_of_a_nested_call_grows_linearly():
    """Each ASCII reads its argument once (bound in a struct), so the SQL grows linearly with nesting."""
    from fabric_desktop.localdata.tsql import translate

    def size(depth: int) -> int:
        sql = "SELECT " + "ASCII(CHAR(" * depth + "x" + "))" * depth + " FROM (VALUES (65)) v(x)"
        return len(translate(sql)[0][0])
    assert size(8) < 2.5 * size(4)
    assert size(12) < 1.8 * size(8)


def test_translate_of_unequal_lengths_stops(engine):
    with pytest.raises(ValueError, match="must contain an equal number of characters"):
        engine.execute("SELECT TRANSLATE('abc', 'ab', 'x')", dialect="tsql")
