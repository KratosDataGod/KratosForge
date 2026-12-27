"""WR-705, Security's pre-PR read: what a script can't grow without end.

- IF, WHILE, BEGIN ... END and TRY ... CATCH nested more than 200 deep are refused by name before anything runs,
  instead of reaching Python's recursion limit while the script is read.
- A run keeps the first 1,000 PRINT and RAISERROR messages, up to 1 MB, and a note counts the rest, so a long loop
  can't grow one answer without end.
"""

from __future__ import annotations

import re

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata import tsql_script as ts

DEEP = "more than 200 deep, so the local engine didn't run any of it"


@pytest.fixture()
def engine(tmp_path):
    local = LocalData(tmp_path / "app" / "local-data")
    e = local.engine(local.create("Limits")["id"])
    e.execute("CREATE TABLE dbo.t AS SELECT 1 AS id")
    yield e
    local.close_all()


def run(engine, sql):
    return engine.execute(sql, dialect="tsql")


def notes(out):
    return out["translation"]["notes"]


def test_200_nested_ifs_run(engine):
    assert run(engine, "IF 1 = 1 " * 200 + "PRINT 'in'")["messages"] == ["in"]


def test_200_nested_try_blocks_run(engine):
    sql = "BEGIN TRY " * 200 + "PRINT 'in' " + "END TRY BEGIN CATCH END CATCH " * 200
    assert run(engine, sql)["messages"] == ["in"]


@pytest.mark.parametrize("sql", [
    "IF 1 = 1 " * 201 + "PRINT 'in'",
    "WHILE 1 = 0 " * 201 + "PRINT 'in'",
    "BEGIN " * 201 + "PRINT 'in' " + "END " * 201,
    "BEGIN TRY " * 201 + "PRINT 'in' " + "END TRY BEGIN CATCH END CATCH " * 201,
    "IF 1 = 1 " * 5000 + "PRINT 'in'",  # far past Python's recursion limit
])
def test_201_nested_blocks_are_refused_before_anything_runs(engine, sql):
    with pytest.raises(ValueError, match=re.escape(DEEP)):
        run(engine, "INSERT INTO dbo.t VALUES (2); " + sql)
    assert [list(r) for r in run(engine, "SELECT COUNT(*) FROM dbo.t")["rows"]] == [[1]]


def test_blocks_side_by_side_dont_add_up():
    ts.compile_script("BEGIN PRINT 'a' END " * 500)


def test_a_loops_messages_stop_at_1000_and_a_note_counts_the_rest(engine):
    out = run(engine, "DECLARE @i INT = 0; WHILE @i < 1500 BEGIN SET @i += 1; PRINT @i END")
    assert out["messages"] == [str(i) for i in range(1, 1001)]
    assert any("so 500 later ones weren't kept" in n for n in notes(out))


def test_messages_stop_at_1_mb(engine):
    out = run(engine, "DECLARE @i INT = 0; WHILE @i < 200 BEGIN SET @i += 1; PRINT REPLICATE('x', 8000) END")
    assert len(out["messages"]) == 125 and sum(len(m) for m in out["messages"]) == 1_000_000
    assert any("so 75 later ones weren't kept" in n for n in notes(out))


def test_raiserror_messages_share_the_cap(engine):
    out = run(engine, "DECLARE @i INT = 0; WHILE @i < 1001 BEGIN SET @i += 1; RAISERROR('m', 10, 1) END; "
                      "RAISERROR('late', 16, 1)")
    assert len(out["messages"]) == 1000 and "late" not in out["messages"][-1]
    assert any("so 2 later ones weren't kept" in n for n in notes(out))


def test_a_short_script_has_no_note(engine):
    out = run(engine, "PRINT 'a'")
    assert out["messages"] == ["a"] and not any("weren't kept" in n for n in notes(out))


def test_one_dropped_message_is_named_in_the_singular(engine):
    out = run(engine, "DECLARE @i INT = 0; WHILE @i < 1001 BEGIN SET @i += 1; PRINT @i END")
    assert any("so 1 later one wasn't kept." in n for n in notes(out))


def test_a_loop_that_catches_the_same_unnumbered_error_keeps_one_note(engine, monkeypatch):
    kept = []
    real = ts._Run.run

    def spy(self):
        out = real(self)
        kept.append(list(self.notes))
        return out

    monkeypatch.setattr(ts._Run, "run", spy)
    out = run(engine, "DECLARE @i INT = 0; WHILE @i < 50 BEGIN SET @i += 1; "
                      "BEGIN TRY SELECT REGEXP_LIKE('a', '(') END TRY BEGIN CATCH SELECT ERROR_NUMBER() END CATCH END")
    assert [list(r) for r in out["rows"]] == [[None]]
    assert sum("were NULL in a CATCH block" in n for n in kept[0]) == 1  # not once a pass


def _compile_seconds(sql):
    import time
    start = time.perf_counter()
    ts.compile_script(sql)
    return time.perf_counter() - start


@pytest.mark.parametrize("statement", ["SET @x = @x + 1;\n", "IF @x = 0 SET @x = 1;\n"])
def test_a_long_flat_script_is_read_in_linear_time(statement):
    """Parallel's pre-PR read: each statement was parsed after the whole script before it, blanked, so 2,000 SETs
    took 44 s. Now it's parsed on its own: four times the statements take about four times as long."""
    small = _compile_seconds("DECLARE @x INT = 0;\n" + statement * 500)
    large = _compile_seconds("DECLARE @x INT = 0;\n" + statement * 2000)
    assert large < 6 * small


@pytest.mark.parametrize("sql, place", [
    ("DECLARE @x INT = 1;\nSET @x = 2;\n\nSELECT FROM WHERE;", "line: 4, col: 17"),
    ("DECLARE @x INT = 1;\nSET @x = 2;\nIF @x = 1\n  SELECT (;", "Line 4, Col: 10"),
    ("DECLARE @x INT = 1;\n\n\nSET @x = (1;", "Line 4, Col: 18"),
])
def test_a_statement_that_cant_be_read_still_names_the_users_line(sql, place):
    with pytest.raises(ValueError, match=re.escape(place)):
        ts.compile_script(sql)
