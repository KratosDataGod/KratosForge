"""Security review of #3835: the WR-719, WR-718 and WR-721 rewrites read each value once, so the SQL they write grows
linearly with nesting (the project's rule for SQL rewrites), not by a factor per level."""

from __future__ import annotations

from fabric_desktop.localdata.tsql import translate

COLUMNS = {"dbo": {"t": {"s": "VARCHAR(20)", "x": "INT"}}}


def _steps(make, depth: int = 6) -> tuple[list[int], list[int]]:
    sizes = [len(" ".join(translate(make(n), COLUMNS)[0])) for n in range(1, depth + 1)]
    return sizes, [b - a for a, b in zip(sizes, sizes[1:], strict=False)]


def _nested(template: str, seed: str, n: int) -> str:
    inner = seed
    for _ in range(n):
        inner = template.format(inner)
    return inner


def test_datefromparts_nested_in_its_own_year_grows_linearly():
    sizes, steps = _steps(lambda n: "SELECT " + _nested("YEAR(DATEFROMPARTS({}, 1, 1))", "x", n) + " FROM dbo.t")
    assert max(steps) - min(steps) <= 20, sizes


def test_a_number_cast_to_sized_text_nested_grows_linearly():
    # Security's case: the WR-716 length check read the number's text twice
    sizes, steps = _steps(lambda n: "SELECT " + _nested("CAST(CAST({} AS INT) AS VARCHAR(20))", "x", n) + " FROM dbo.t")
    assert max(steps[1:]) - min(steps[1:]) <= 20, sizes


def test_an_empty_text_check_nested_in_casts_grows_linearly():
    sizes, steps = _steps(lambda n: "SELECT " + _nested("CAST(CAST({} AS VARCHAR(20)) AS FLOAT)", "s", n)
                          + " FROM dbo.t")
    assert max(steps[1:]) - min(steps[1:]) <= 20, sizes


def test_a_concat_ws_separator_nested_grows_linearly():
    sizes, steps = _steps(lambda n: "SELECT " + _nested("CONCAT_WS({}, 'a', 'b')", "s", n) + " FROM dbo.t")
    assert max(steps[1:]) - min(steps[1:]) <= 20, sizes  # the first level binds the separator once


def test_a_checked_concat_ws_inside_another_concat_adds_no_type_note():
    # Quality's review of #3835: the separator check was untyped, so the CONCAT around it noted "Couldn't tell the type"
    for sql in ("SELECT CONCAT(CONCAT_WS(s, x, x), 'a') FROM dbo.t",
                "SELECT CONCAT_WS(',', CONCAT_WS(s, x, x), 'a') FROM dbo.t",
                "SELECT CONCAT(CONCAT(CONCAT_WS(s, x, x), 'a'), 'b') FROM dbo.t"):
        assert translate(sql, COLUMNS)[1] == [], sql
