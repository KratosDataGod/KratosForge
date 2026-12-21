"""Mutation batch 872 (docs/quality/mutation/batch-872.md): localdata/tsql.py on the lines #4074 (WR-801, WR-802,
WR-804) changed. Each test pins a T-SQL answer of the local engine that no earlier test checked:

- an int + a CASE with no ELSE, a simple CASE, a NULLIF of LEN, or a CASE, COALESCE or IIF holding LEN, overflows
  with Msg 8115 in T-SQL's type, as an int + an int does; LEN of varchar(max) is a bigint, and of a value cast to
  varchar(10) an int;
- text + a CASE of text that sqlglot leaves untyped (LEFT in its branches) is joined as text, with or without an
  ELSE, and with NULL in a branch; a CASE holding a number is never joined as text."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

INT_OVERFLOW = r"Msg 8115, Level 16: Arithmetic overflow error converting expression to data type int\."
SMALLINT_OVERFLOW = r"Msg 8115, Level 16: Arithmetic overflow error converting expression to data type smallint\."


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("batch872") / "app" / "local-data")
    e = local.engine(local.create("Batch 872")["id"])
    e.execute("CREATE TABLE dbo.f (id INT, i INT, j INT, s VARCHAR(10), t VARCHAR(10), m VARCHAR(MAX), "
              "si SMALLINT)", dialect="tsql")
    e.execute("INSERT INTO dbo.f VALUES (1, 2147483647, 2, 'abc', ' ', 'mm', 32767), "
              "(2, 1, 1, 'abc ', 'Ab', 'x', 1)", dialect="tsql")
    yield e
    local.close_all()


def rows(engine, select):
    return engine.execute(f"SELECT {select} FROM dbo.f ORDER BY id", dialect="tsql")["rows"]


@pytest.mark.parametrize("select", [
    "i + CASE WHEN id = 1 THEN j END",  # no ELSE: its NULL is no type
    "i + NULLIF(LEN(s), 0)",  # NULLIF has its value's type, and LEN is an int
    "i + COALESCE(LEN(s), 1)",
    "i + CASE WHEN id = 1 THEN LEN(s) ELSE 1 END",
    "i + IIF(id = 1, LEN(s), 1)",
    "i + LEN(CAST(m AS VARCHAR(10)))",  # varchar(10), not varchar(max): an int
])
def test_an_int_past_an_int_is_8115(engine, select):
    with pytest.raises(Exception, match=INT_OVERFLOW):
        rows(engine, select)


def test_a_simple_case_of_smallints_is_a_smallint(engine):
    # CASE id WHEN 1 THEN si END has its value's type, not the type of the id it compares
    with pytest.raises(Exception, match=SMALLINT_OVERFLOW):
        rows(engine, "si + CASE id WHEN 1 THEN si END")


@pytest.mark.parametrize("select, expected", [
    ("i + LEN(m)", [[2147483649], [2]]),  # LEN of varchar(max) is a bigint
    ("i + CASE WHEN id = 1 THEN CAST(j AS BIGINT) ELSE j END", [[2147483649], [2]]),  # a bigint branch: a bigint
])
def test_a_bigint_sum_answers(engine, select, expected):
    assert rows(engine, select) == expected


@pytest.mark.parametrize("select, expected", [
    ("'a' + CASE WHEN id = 1 THEN LEFT(s, 2) END", [["aab"], [None]]),
    ("CASE WHEN id = 1 THEN LEFT(s, 2) END + 'a'", [["aba"], [None]]),
    ("'a' + CASE WHEN id = 1 THEN NULL ELSE LEFT(t, 1) END", [[None], ["aA"]]),
    ("'a' + CASE WHEN id = 1 THEN LEFT(s, 2) ELSE LEFT(t, 1) END", [["aab"], ["aA"]]),
    ("'a' + CASE WHEN id = 1 THEN LEFT(s, 2) WHEN id = 2 THEN LEFT(t, 1) END", [["aab"], ["aA"]]),
])
def test_text_plus_an_untyped_case_of_text_joins(engine, select, expected):
    assert rows(engine, select) == expected


def test_a_case_holding_a_number_is_not_joined_as_text(engine):
    # LEFT('8', 1) + 1 is the int 9 in T-SQL, so '7' + the CASE is 16. Whatever the engine does, it never joins
    # the two as the text '79'.
    try:
        got = rows(engine, "'7' + CASE WHEN id = 1 THEN LEFT('8', 1) + 1 END")
    except Exception as e:  # noqa: BLE001 - a refusal or an error is not a wrong answer
        assert "79" not in str(e)
    else:
        assert got == [[16], [None]]
