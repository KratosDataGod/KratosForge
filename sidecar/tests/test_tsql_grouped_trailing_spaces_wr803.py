"""WR-803: GROUP BY and SELECT DISTINCT of a text column make 'abc' and 'abc ' one group, as T-SQL compares text
without its trailing spaces. The group shows MIN(column), one of its own values (T-SQL shows one of them and doesn't
say which). UNION, INTERSECT and EXCEPT do the same since WR-1112; a SELECT * of them keeps a note."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData, tsql


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = local.engine(local.create("Grouped text")["id"])
    e.execute("CREATE TABLE dbo.f (id INT, j INT, s VARCHAR(10))", dialect="tsql")
    e.execute("INSERT INTO dbo.f VALUES (1, 2, 'abc'), (2, 1, 'abc '), (3, 1, 'abc'), (4, 1, 'x  '), (5, 1, NULL)",
              dialect="tsql")
    yield e
    local.close_all()


def rows(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"]


@pytest.mark.parametrize("sql, expected", [
    ("SELECT s, COUNT(*) FROM dbo.f GROUP BY s ORDER BY s", [[None, 1], ["abc", 3], ["x  ", 1]]),
    ("SELECT DISTINCT s FROM dbo.f ORDER BY s", [[None], ["abc"], ["x  "]]),
    ("SELECT DISTINCT s, j FROM dbo.f WHERE s IS NOT NULL ORDER BY s, j", [["abc", 1], ["abc", 2], ["x  ", 1]]),
    ("SELECT UPPER(s) AS u, COUNT(*) AS n FROM dbo.f GROUP BY s HAVING s = 'abc'", [["ABC", 3]]),
    ("SELECT f.s FROM dbo.f AS f WHERE f.s LIKE 'a%' GROUP BY f.s", [["abc"]]),
    ("SELECT COUNT(*) FROM (SELECT s FROM dbo.f GROUP BY s) AS g", [[3]]),
])
def test_text_that_differs_in_trailing_spaces_is_one_group(engine, sql, expected):
    assert rows(engine, sql) == expected


def test_a_group_shows_one_of_its_own_values(engine):
    (value,), = rows(engine, "SELECT s FROM dbo.f WHERE s LIKE 'x%' GROUP BY s")
    assert value == "x  "  # never RTRIM's 'x', which no row holds


def test_set_operations_are_rewritten_too():
    # WR-1112: an INTERSECT compares RTRIM of its text columns, so it has no note
    _, notes = tsql.translate("SELECT s FROM dbo.f INTERSECT SELECT 'abc  '",
                              {"dbo": {"f": {"s": "VARCHAR(10)"}}})
    assert not any("trailing spaces" in n for n in notes)


def test_a_set_operation_with_a_star_keeps_the_note():
    _, notes = tsql.translate("SELECT * FROM dbo.f UNION SELECT 'abc  '", {"dbo": {"f": {"s": "VARCHAR(10)"}}})
    assert any("trailing spaces" in n for n in notes)


def test_a_rewritten_group_has_no_note():
    _, notes = tsql.translate("SELECT s, COUNT(*) FROM dbo.f GROUP BY s", {"dbo": {"f": {"s": "VARCHAR(10)"}}})
    assert not any("trailing spaces" in n for n in notes)


def test_the_sql_grows_linearly_with_the_columns():
    def size(n):
        names = [f"c{i}" for i in range(n)]
        cols = {"dbo": {"w": {c: "VARCHAR(10)" for c in names}}}
        return len(tsql.translate(f"SELECT DISTINCT {', '.join(names)} FROM dbo.w", cols)[0][-1])
    assert size(40) <= 2.2 * size(20)
