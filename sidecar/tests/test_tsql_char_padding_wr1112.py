"""WR-1112: CHAR(n) padding and byte lengths in local T-SQL. This is WR-723 and WR-724, written 11-28 and never merged,
brought onto main again after Warehouse B's HASHBYTES review found a CHAR(n) column's DATALENGTH and hash differ
from a warehouse's. The live check's TBL-02 (DATALENGTH of 'ab' in a CHAR(5) column is 5 in Fabric) now matches.

- WR-723: a CHAR(n) value is padded with spaces to n bytes, as a warehouse stores it (statements/
  set-ansi-padding-transact-sql: char columns are padded "to the length of the column" under ON and OFF alike).
  DATALENGTH gives n, + and CONCAT and CAST(... AS VARCHAR) keep the spaces, LEN drops them. A database table's
  char column, and CAST and CONVERT to CHAR(n) and NCHAR(n), are padded; a Delta table's text isn't (a lakehouse's
  SQL analytics endpoint reads a Delta CHAR(n) as varchar(n), fabric/data-warehouse/data-types).
- WR-724: varchar(n) and char(n) hold n bytes of UTF-8 (data-types/char-and-varchar: "n defines the string length
  in bytes"). A cut to n bytes runs on ASCII text, and text past ASCII that doesn't fit is refused by name, since
  the reference doesn't say how a split character is cut. DATALENGTH of nvarchar and nchar counts two bytes a UTF-16
  code unit. (WR-724's ASCII and CHAR rules are left to Warehouse B's WR-1030.)
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = local.engine(local.create("Silent sweep 3")["id"])
    e.execute("CREATE TABLE dbo.c (id INT, c CHAR(4), v VARCHAR(4), u VARCHAR(10))", dialect="tsql")
    e.execute("INSERT INTO dbo.c VALUES (1, 'x', 'x', 'æ'), (2, 'é', 'é', '߿'), (3, NULL, NULL, NULL), "
              "(4, 'ab  ', 'ab  ', 'ࠀ'), (5, 'abcd', 'abcd', '😀')", dialect="tsql")
    e.execute("CREATE TABLE dbo.dc USING DELTA AS SELECT id, c FROM dbo.c", dialect="spark")
    yield e
    local.close_all()


def rows(engine, sql):
    return [list(r) for r in engine.execute(sql, dialect="tsql")["rows"]]


def one(engine, sql):
    return rows(engine, sql)[0][0]


# ---------- WR-723: CHAR(n) is padded to n

def test_a_char_column_reads_padded_to_its_length(engine):
    got = rows(engine, "SELECT c, DATALENGTH(c), LEN(c), c + '|', CONCAT(c, '|'), CAST(c AS VARCHAR(10)) + '|' "
                       "FROM dbo.c ORDER BY id")
    assert got == [["x   ", 4, 1, "x   |", "x   |", "x   |"],
                   ["é  ", 4, 1, "é  |", "é  |", "é  |"],  # 'é' is two bytes, and two spaces make four
                   [None, None, None, None, "|", None],
                   ["ab  ", 4, 2, "ab  |", "ab  |", "ab  |"],
                   ["abcd", 4, 4, "abcd|", "abcd|", "abcd|"]]


def test_a_varchar_column_is_not_padded(engine):
    assert rows(engine, "SELECT DATALENGTH(v) FROM dbo.c ORDER BY id") == [[1], [2], [None], [4], [4]]


def test_comparisons_group_by_and_join_keep_their_rows(engine):
    assert one(engine, "SELECT COUNT(*) FROM dbo.c WHERE c = 'x'") == 1
    assert rows(engine, "SELECT c, COUNT(*) FROM dbo.c WHERE id IN (1, 4) GROUP BY c ORDER BY c") == [
        ["ab  ", 1], ["x   ", 1]]
    assert rows(engine, "SELECT a.id FROM dbo.c AS a JOIN dbo.c AS b ON a.c = b.v ORDER BY a.id") == [
        [1], [2], [4], [5]]


def test_select_star_cte_subquery_and_view_read_it_padded(engine):
    assert rows(engine, "SELECT * FROM dbo.c WHERE id = 1") == [[1, "x   ", "x", "æ"]]
    assert one(engine, "WITH q AS (SELECT c FROM dbo.c WHERE id = 1) SELECT DATALENGTH(c) FROM q") == 4
    assert one(engine, "SELECT DATALENGTH(x.c) FROM (SELECT c FROM dbo.c WHERE id = 1) AS x") == 4
    engine.execute("CREATE VIEW dbo.cv AS SELECT id, c FROM dbo.c", dialect="tsql")
    assert one(engine, "SELECT DATALENGTH(c) FROM dbo.cv WHERE id = 1") == 4


def test_a_char_value_copied_to_a_varchar_keeps_its_spaces(engine):
    engine.execute("CREATE TABLE dbo.copy (v VARCHAR(10))", dialect="tsql")
    engine.execute("INSERT INTO dbo.copy SELECT c FROM dbo.c WHERE id = 1", dialect="tsql")
    assert one(engine, "SELECT DATALENGTH(v) FROM dbo.copy") == 4


def test_isnull_of_a_char_column_pads_its_replacement(engine):
    assert one(engine, "SELECT ISNULL(c, 'zz') + '|' FROM dbo.c WHERE id = 3") == "zz  |"


def test_a_delta_tables_text_is_read_as_stored(engine):
    # A lakehouse's SQL analytics endpoint reads a Delta CHAR(n) as varchar(n): no padding.
    assert rows(engine, "SELECT DATALENGTH(c), c + '|' FROM dbo.dc ORDER BY id") == [
        [1, "x|"], [2, "é|"], [None, None], [4, "ab  |"], [4, "abcd|"]]


@pytest.mark.parametrize("expression, want", [
    ("CAST('ab' AS CHAR(4)) + '|'", "ab  |"),
    ("CONVERT(CHAR(4), 'ab') + '|'", "ab  |"),
    ("CAST('é' AS CHAR(3)) + '|'", "é |"),
    ("DATALENGTH(CAST('é' AS CHAR(3)))", 3),
    ("DATALENGTH(CAST('ab   ' AS CHAR(3)))", 3),
    ("CAST('abcdef' AS CHAR(3))", "abc"),
    ("CAST(NULL AS CHAR(3))", None),
    ("CAST('abcdef' AS VARCHAR(3))", "abc"),
    ("CAST('ééé' AS VARCHAR(6))", "ééé"),
])
def test_cast_to_char_and_varchar_cuts_and_pads_by_bytes(engine, expression, want):
    assert one(engine, f"SELECT {expression}") == want


def test_cast_of_a_column_to_char_pads_by_bytes(engine):
    assert rows(engine, "SELECT CAST(v AS CHAR(3)) + '|' FROM dbo.c ORDER BY id") == [
        ["x  |"], ["é |"], [None], ["ab |"], ["abc|"]]


# ---------- WR-724: n is bytes of UTF-8

@pytest.mark.parametrize("expression, n", [
    ("CAST('ééé' AS VARCHAR(5))", 5),
    ("CAST('ééé' AS CHAR(4))", 4),
    ("CONVERT(VARCHAR(1), 'é')", 1),
])
def test_cutting_written_text_past_ascii_is_refused_before_it_runs(engine, expression, n):
    with pytest.raises(ValueError, match=f"cutting text with characters past ASCII to {n} bytes isn't mapped yet"):
        engine.execute(f"SELECT {expression}", dialect="tsql")


def test_cutting_a_column_past_ascii_stops_at_that_value(engine):
    assert rows(engine, "SELECT CAST(u AS VARCHAR(2)) FROM dbo.c WHERE id IN (1, 2, 3) ORDER BY id") == [
        ["æ"], ["߿"], [None]]  # two bytes each: they fit
    with pytest.raises(Exception, match="cutting text with characters past ASCII to 1 bytes isn't mapped yet"):
        engine.execute("SELECT CAST(u AS VARCHAR(1)) FROM dbo.c WHERE id = 1", dialect="tsql")


def test_isnull_replacement_past_ascii_too_long_for_the_column_is_refused(engine):
    with pytest.raises(ValueError, match="past ASCII to 4 bytes"):
        engine.execute("SELECT ISNULL(v, 'ééé') FROM dbo.c WHERE id = 3", dialect="tsql")


def test_the_column_check_counts_bytes(engine):
    with pytest.raises(Exception, match="String or binary data would be truncated"):
        engine.execute("INSERT INTO dbo.c (id, v) VALUES (9, 'ééé')", dialect="tsql")
    assert one(engine, "SELECT COUNT(*) FROM dbo.c WHERE id = 9") == 0


@pytest.mark.parametrize("expression, want", [
    ("DATALENGTH(N'ab')", 4),
    ("DATALENGTH(N'é😀')", 6),  # 😀 is two UTF-16 code units
    ("DATALENGTH('é😀')", 6),   # and four UTF-8 bytes
    ("DATALENGTH(CAST('ab' AS NVARCHAR(4)))", 4),
    ("DATALENGTH(CAST('ab' AS NCHAR(4)))", 8),
    ("DATALENGTH(CAST('abcdef' AS NVARCHAR(4)))", 8),
    ("DATALENGTH(CONVERT(NVARCHAR(10), 'é😀'))", 6),
    ("DATALENGTH(CAST(NULL AS NVARCHAR(4)))", None),
    ("DATALENGTH(CAST('a' AS NCHAR))", 60),  # no length in CAST is 30
])
def test_datalength_of_nvarchar_counts_utf16_bytes(engine, expression, want):
    assert one(engine, f"SELECT {expression}") == want


def test_datalength_of_a_column_cast_to_nvarchar(engine):
    assert rows(engine, "SELECT DATALENGTH(CAST(u AS NVARCHAR(10))) FROM dbo.c ORDER BY id") == [
        [2], [2], [None], [2], [4]]


def test_datalength_of_other_nvarchar_text_is_refused(engine):
    with pytest.raises(ValueError, match="DATALENGTH of an expression with nvarchar in it isn't mapped yet"):
        engine.execute("SELECT DATALENGTH(N'a' + N'b')", dialect="tsql")


def test_cutting_a_character_past_uffff_to_nvarchar_is_refused(engine):
    with pytest.raises(Exception, match="past U\\+FFFF to 1 UTF-16 code units isn't mapped yet"):
        engine.execute("SELECT DATALENGTH(CAST('😀' AS NVARCHAR(1)))", dialect="tsql")


def test_datalength_of_an_nvarchar_cast_reads_its_value_once(engine):
    # Security's read of WR-1112: the NULL check, the count and the split check read one value, so a NEWID() inside
    # can't give a NULL check and a count that disagree
    sql = "SELECT DATALENGTH(CAST(CAST(NEWID() AS VARCHAR(36)) AS NVARCHAR(40)))"
    assert one(engine, sql) == 72
    from fabric_desktop.localdata import tsql
    assert tsql.translate(sql)[0][0].count("UUID()") == 1


# Second's review of #4120: padding CHAR(n) at the table read must not split rows that T-SQL counts as one, since
# trailing spaces don't count in its comparisons. dbo.p is CHAR(5), dbo.q CHAR(8), dbo.r VARCHAR(8), each 'ab'.
@pytest.fixture
def padded(tmp_path):
    data = LocalData(tmp_path / "padded")
    e = data.engine(data.create("Padded")["id"])
    for sql in ("CREATE TABLE dbo.p (id INT, c CHAR(5))", "CREATE TABLE dbo.q (id INT, c CHAR(8))",
                "CREATE TABLE dbo.r (id INT, v VARCHAR(8))", "INSERT INTO dbo.p VALUES (1, 'ab'), (2, 'cd'), (3, NULL)",
                "INSERT INTO dbo.q VALUES (1, 'ab'), (4, 'zz'), (3, NULL)", "INSERT INTO dbo.r VALUES (1, 'ab'), (1, 'ab ')"):
        e.execute(sql, dialect="tsql")
    yield e
    data.close_all()


@pytest.mark.parametrize("sql, want", [
    ("SELECT c FROM dbo.p WHERE id = 1 UNION SELECT c FROM dbo.q WHERE id = 1", [["ab      "]]),  # the longest pad
    ("SELECT c FROM dbo.p WHERE id = 1 UNION SELECT v FROM dbo.r", [["ab   "]]),
    ("SELECT c FROM dbo.p WHERE id = 1 INTERSECT SELECT c FROM dbo.q", [["ab   "]]),
    ("SELECT c FROM dbo.p WHERE id = 1 EXCEPT SELECT v FROM dbo.r", []),
    ("SELECT COUNT(*) FROM (SELECT c FROM dbo.p UNION SELECT c FROM dbo.q) z", [[4]]),  # ab, cd, NULL, zz
    ("SELECT id, c FROM dbo.p INTERSECT SELECT id, c FROM dbo.q ORDER BY id", [[1, "ab   "], [3, None]]),  # NULL = NULL
    ("SELECT id, c FROM dbo.p EXCEPT SELECT id, c FROM dbo.q ORDER BY id", [[2, "cd   "]]),
    ("SELECT c AS name FROM dbo.p UNION SELECT c FROM dbo.q UNION SELECT v FROM dbo.r ORDER BY name",
     [[None], ["ab      "], ["cd   "], ["zz      "]]),
    ("WITH s AS (SELECT c FROM dbo.p UNION SELECT v FROM dbo.r) SELECT COUNT(*) FROM s", [[3]]),
    ("SELECT c, COUNT(*) FROM (SELECT c FROM dbo.p WHERE id = 1 UNION ALL SELECT c FROM dbo.q WHERE id = 1) z GROUP BY c",
     [["ab   ", 2]]),
    ("SELECT DISTINCT c FROM (SELECT c FROM dbo.p WHERE id = 1 UNION ALL SELECT v FROM dbo.r) z", [["ab"]]),
    ("SELECT 1 UNION SELECT '1'", [[1]]),  # the text is an int there (_set_operation_types), so no RTRIM
    ("SELECT id FROM dbo.p UNION SELECT id FROM dbo.q ORDER BY id", [[1], [2], [3], [4]]),
])
def test_trailing_spaces_dont_split_rows_of_a_set_operation_or_a_group(padded, sql, want):
    assert padded.execute(sql, dialect="tsql")["rows"] == want


def test_a_union_keeps_its_column_names(padded):
    got = padded.execute("SELECT id AS n, c AS name FROM dbo.p UNION SELECT id, c FROM dbo.q", dialect="tsql")
    assert [c["name"] for c in got["columns"]] == ["n", "name"]


def test_insert_select_of_a_union_counts_one_row_per_value(padded):
    padded.execute("CREATE TABLE dbo.s (c VARCHAR(10))", dialect="tsql")
    padded.execute("INSERT INTO dbo.s SELECT c FROM dbo.p UNION SELECT c FROM dbo.q", dialect="tsql")
    assert padded.execute("SELECT COUNT(*) FROM dbo.s", dialect="tsql")["rows"] == [[4]]


@pytest.mark.parametrize("sql, want", [
    ("SELECT CAST(CAST('é' AS VARBINARY(4)) AS VARCHAR(4))", "é"),  # Second: it was '\xC3'
    ("SELECT CAST(0xC3A9 AS VARCHAR)", "é"),
    ("SELECT CONVERT(VARCHAR(10), 0xC3A9, 0)", "é"),
    ("SELECT LEN(CAST(0x4100 AS VARCHAR))", 2),  # 'A' and CHAR(0); it was 5 ('A\x00' escaped)
    ("SELECT CAST(0x41 AS CHAR(3))", "A  "),
])
def test_binary_to_text_reads_utf8(padded, sql, want):
    assert padded.execute(sql, dialect="tsql")["rows"] == [[want]]


def test_binary_that_isnt_utf8_stops_by_name(padded):
    with pytest.raises(Exception, match="converting binary that isn't UTF-8 text"):
        padded.execute("SELECT CAST(0xC3 AS VARCHAR(4))", dialect="tsql")


def test_a_bit_is_one_byte(padded):
    got = padded.execute("SELECT CONVERT(VARCHAR(10), CAST(CAST(1 AS BIT) AS BINARY(1)), 1)", dialect="tsql")
    assert got["rows"] == [["0x01"]]


def test_set_operation_rewrite_grows_linearly():
    from fabric_desktop.localdata import tsql
    cols = {"dbo": {"p": {"c": "CHAR(5)"}, "q": {"c": "CHAR(8)"}}}
    sizes = []
    for depth in range(1, 7):
        sql = " UNION ".join(["SELECT c FROM dbo.p"] + ["SELECT c FROM dbo.q"] * depth)
        sizes.append(len(tsql.translate(sql, cols)[0][0]))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) <= 1.5 * min(steps), sizes
