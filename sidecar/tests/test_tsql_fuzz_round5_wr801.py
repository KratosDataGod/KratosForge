"""Fuzz round 5's T-SQL findings (/mnt/project-files/fuzz/round5-findings.md, checked against Microsoft's documented
rules: trailing spaces don't count when text is compared, INT arithmetic past an int is Msg 8115, LEN is an int).

- WR-801: a comparison with LEFT, RIGHT, REPLACE, COALESCE or text + on one side counted trailing spaces.
- WR-802: an int + LEN(...), or + a CASE, COALESCE or NULLIF of ints, went past an int without Msg 8115: DuckDB's
  LENGTH is a BIGINT, and a CASE took a branch's widened type. LEN of varchar(max) stays a bigint.
- WR-804: text + stopped with DuckDB's "No function matches '+(VARCHAR, VARCHAR)'" inside a LIKE, and where a side
  was itself a + of text or a COALESCE of text.
Both WR-801 and WR-804 came from the comparisons' padding being written before + on text was joined: a LIKE copies
its value, and the copy kept the +."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = local.engine(local.create("Fuzz round 5")["id"])
    e.execute("CREATE TABLE dbo.f (id INT, i INT, j INT, s VARCHAR(10), t VARCHAR(10))", dialect="tsql")
    e.execute("INSERT INTO dbo.f VALUES (1, 2147483647, 2, 'abc', ' '), (2, 1, 1, 'abc ', 'Ab'), "
              "(3, 1, 1, 'abc', NULL)", dialect="tsql")
    yield e
    local.close_all()


def ids(engine, where):
    return [r[0] for r in engine.execute(f"SELECT id FROM dbo.f WHERE {where} ORDER BY id", dialect="tsql")["rows"]]


@pytest.mark.parametrize("where, expected", [
    ("LEFT(t, 1) = ''", [1]),
    ("LEFT(t, 1) > LEFT('b', 0)", [2]),
    ("RIGHT(t, 1) = ''", [1]),
    ("REPLACE(t, 'z', 'y') = ''", [1]),
    ("(COALESCE('x', s) + UPPER(' ')) <> 'x'", []),
    ("s + ' ' = 'abc'", [1, 2, 3]),
])
def test_trailing_spaces_dont_count_in_a_comparison(engine, where, expected):
    assert ids(engine, where) == expected


@pytest.mark.parametrize("sql", [
    "SELECT i + LEN('a') FROM dbo.f WHERE id = 1",
    "SELECT LEN(s) + 2147483647 FROM dbo.f WHERE id = 1",
    "SELECT i + CASE WHEN id = 1 THEN 2147483647 / j ELSE i END FROM dbo.f WHERE id = 1",
    "SELECT i + COALESCE(NULL, j, 1) FROM dbo.f WHERE id = 1",
    "SELECT i + NULLIF(j, 0) FROM dbo.f WHERE id = 1",
])
def test_int_overflow_through_len_case_coalesce_and_nullif_is_8115(engine, sql):
    with pytest.raises(Exception, match=r"Msg 8115, Level 16: Arithmetic overflow error converting expression to "
                                         r"data type int\."):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, value", [
    ("SELECT i + LEN(s) FROM dbo.f WHERE id = 2", 4),
    ("SELECT CAST(i AS BIGINT) + LEN(s) FROM dbo.f WHERE id = 1", 2147483650),
    ("SELECT i + LEN(CAST(s AS VARCHAR(MAX))) FROM dbo.f WHERE id = 1", 2147483650),
])
def test_in_range_and_bigint_sums_still_answer(engine, sql, value):
    assert engine.execute(sql, dialect="tsql")["rows"] == [[value]]


@pytest.mark.parametrize("sql, rows", [
    ("SELECT id FROM dbo.f WHERE (t + t) LIKE 'A%' ORDER BY id", [[2]]),
    ("SELECT '' + COALESCE(s, LEFT('x', 1), 'z') FROM dbo.f ORDER BY id", [["abc"], ["abc "], ["abc"]]),
    ("SELECT ' ' + (LEFT('x', 2) + CONCAT(s, ' ')) FROM dbo.f ORDER BY id", [[" xabc "], [" xabc  "], [" xabc "]]),
    ("SELECT s + t FROM dbo.f ORDER BY id", [["abc "], ["abc Ab"], [None]]),
    ("SELECT '1' + 1", [[2]]),
])
def test_text_plus_joins_inside_like_and_when_nested(engine, sql, rows):
    assert engine.execute(sql, dialect="tsql")["rows"] == rows
