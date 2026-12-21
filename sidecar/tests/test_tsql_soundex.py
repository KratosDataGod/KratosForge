"""WR-742: SOUNDEX on the local engine gives the four-character code Microsoft Learn's page describes, and DIFFERENCE
is refused with its reason.

Expected codes are Learn's SOUNDEX and DIFFERENCE examples and the National Archives' Soundex examples that Learn's
page points to; no Fabric Warehouse was called. Text Learn's page doesn't settle stops with a message naming SOUNDEX.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata.tsql import translate


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("soundex") / "app" / "local-data")
    e = local.engine(local.create("Soundex")["id"])
    e.execute("CREATE TABLE dbo.people AS SELECT * FROM (VALUES (1, 'Smith'), (2, 'Smythe'), (3, NULL), "
              "(4, 'Schmidt')) v(id, name)")
    yield e
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("SOUNDEX Smith (Learn A)", "SELECT SOUNDEX('Smith')", "S530"),
    ("SOUNDEX Smythe (Learn A)", "SELECT SOUNDEX('Smythe')", "S530"),
    ("SOUNDEX Green (Learn DIFFERENCE A)", "SELECT SOUNDEX('Green')", "G650"),
    ("SOUNDEX Greene (Learn DIFFERENCE A)", "SELECT SOUNDEX('Greene')", "G650"),
    ("SOUNDEX Blotchet-Halls (Learn DIFFERENCE B)", "SELECT SOUNDEX('Blotchet-Halls')", "B432"),
    ("SOUNDEX H keeps one code (Archives)", "SELECT SOUNDEX('Ashcraft')", "A261"),
    ("SOUNDEX first letter's code (Archives)", "SELECT SOUNDEX('Pfister')", "P236"),
    ("SOUNDEX vowel keeps codes apart (Archives)", "SELECT SOUNDEX('Tymczak')", "T522"),
    ("SOUNDEX Washington (Archives)", "SELECT SOUNDEX('Washington')", "W252"),
    ("SOUNDEX Gutierrez (Archives)", "SELECT SOUNDEX('Gutierrez')", "G362"),
    ("SOUNDEX Jackson (Archives)", "SELECT SOUNDEX('Jackson')", "J250"),
    ("SOUNDEX Honeyman (Archives)", "SELECT SOUNDEX('Honeyman')", "H555"),
    ("SOUNDEX padded with zeros", "SELECT SOUNDEX('Lee')", "L000"),
    ("SOUNDEX upper-cases the first letter", "SELECT SOUNDEX('smith')", "S530"),
    ("SOUNDEX NULL", "SELECT SOUNDEX(NULL)", None),
]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_documented_answer(engine, sql, want):
    assert first(engine, sql) == want


def test_a_column_and_a_match_on_codes(engine):
    rows = engine.execute("SELECT id, SOUNDEX(name) FROM dbo.people ORDER BY id", dialect="tsql")["rows"]
    assert rows == [[1, "S530"], [2, "S530"], [3, None], [4, "S530"]]
    assert first(engine, "SELECT COUNT(*) FROM dbo.people WHERE SOUNDEX(name) = SOUNDEX('Smith')") == 3


def test_trailing_spaces_and_text_after_a_full_code_dont_change_it(engine):
    assert first(engine, "SELECT SOUNDEX('Smith   ')") == "S530"
    assert first(engine, "SELECT SOUNDEX('Blotchet 2')") == "B432"


@pytest.mark.parametrize("text", ["", " Smith", "Ab-c", "Lee 2", "Øster", "123"])
def test_text_learn_doesnt_settle_is_refused_by_name(engine, text):
    with pytest.raises(Exception, match="on the local engine: SOUNDEX here takes only text of letters A to Z"):
        engine.execute(f"SELECT SOUNDEX(N'{text}')", dialect="tsql")


def test_difference_is_refused_with_its_reason_and_an_alternative(engine):
    with pytest.raises(ValueError, match=r"DIFFERENCE isn't mapped yet, because .*Compare SOUNDEX\(a\) = SOUNDEX\(b\)"):
        engine.execute("SELECT DIFFERENCE('Green', 'Greene')", dialect="tsql")


def test_the_text_is_read_once_so_nesting_stays_linear():
    sizes, inner = [], "'x'"
    for _ in range(4):
        inner = f"LEFT(SOUNDEX({inner}), 1)"
        sizes.append(len(translate(f"SELECT {inner}", {})[0][0]))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) - min(steps) <= 10, sizes


def test_a_column_named_like_a_lambda_is_refused_by_name(tmp_path):
    # DuckDB reads a column before a lambda's own name, so __kf_ names beside a rewrite stop instead
    with pytest.raises(ValueError, match="on the local engine: a column named __kf_soundex"):
        translate("SELECT SOUNDEX(__kf_soundex) FROM dbo.t", {})
    local = LocalData(tmp_path / "app" / "local-data")
    try:
        e = local.engine(local.create("Clash")["id"])
        e.execute("CREATE TABLE dbo.t AS SELECT 'Robert' AS name, 'x' AS __kf_parts")
        with pytest.raises(Exception, match="on the local engine: a column named __kf_parts"):
            e.execute("SELECT SOUNDEX(name) FROM dbo.t", dialect="tsql")
        assert e.execute("SELECT name FROM dbo.t", dialect="tsql")["rows"] == [["Robert"]]
    finally:
        local.close_all()
