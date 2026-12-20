"""WR-809: a time(n) table column is written as text with its own n digits, and time(0) and time(3) columns round.

DuckDB's TIME keeps 6 digits whatever n was written, and a table column's type came back as plain TIME, which the
text rewrites read as time(7): CAST(t AS VARCHAR) of a time(6) or time(3) column gave 7 digits, and a time(0) or
time(3) column kept every digit it was given. A failed column check (a VARCHAR(n)'s length, a datetime2(n)'s or
time(n)'s digits) now stops with its own sentence, not DuckDB's CHECK text around it."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData, tsql_errors, tsql_precision


@pytest.fixture()
def engine(tmp_path):
    local = LocalData(tmp_path / "app" / "local-data")
    e = local.engine(local.create("time(n) columns")["id"])
    e.execute("CREATE TABLE dbo.t (id INT, t0 TIME(0), t3 TIME(3), t6 TIME(6), t2 TIME(2), v VARCHAR(3))",
              dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES (1, '12:30:00.6', '12:30:00.1235', '12:30:00', '12:30:00.125', 'abc')",
              dialect="tsql")
    yield e
    local.close_all()


def row(engine, sql):
    return list(engine.execute(sql, dialect="tsql")["rows"][0])


def test_time_0_and_3_round_as_t_sql_does(engine):
    t0, t3, t2 = row(engine, "SELECT t0, t3, t2 FROM dbo.t")
    assert (str(t0), str(t3)[:12], str(t2)[:11]) == ("12:30:01", "12:30:00.124", "12:30:00.13")


@pytest.mark.parametrize("sql, shown", [
    ("SELECT CAST(t0 AS VARCHAR(20)) FROM dbo.t", "12:30:01"),
    ("SELECT CAST(t3 AS VARCHAR(20)) FROM dbo.t", "12:30:00.124"),
    ("SELECT CAST(t6 AS VARCHAR(20)) FROM dbo.t", "12:30:00.000000"),
    ("SELECT CAST(t2 AS VARCHAR(20)) FROM dbo.t", "12:30:00.13"),
    ("SELECT CAST(CAST('12:30' AS TIME) AS VARCHAR(20))", "12:30:00.0000000"),
])
def test_a_time_column_is_written_with_its_own_digits(engine, sql, shown):
    assert row(engine, sql)[0] == shown


def test_update_rounds_a_time_3_column(engine):
    engine.execute("UPDATE dbo.t SET t3 = '01:02:03.4567', t0 = '01:02:03.4' WHERE id = 1", dialect="tsql")
    assert row(engine, "SELECT CAST(t3 AS VARCHAR(20)), CAST(t0 AS VARCHAR(20)) FROM dbo.t") == ["01:02:03.457",
                                                                                                  "01:02:03"]


def test_an_unrounded_write_stops_with_the_sentence_alone(engine):
    with pytest.raises(Exception) as caught:
        engine.execute("INSERT INTO dbo.t SELECT * FROM dbo.t UNION ALL "
                       "SELECT 2, CAST('01:00:00.5' AS TIME(1)), NULL, NULL, NULL, NULL", dialect="tsql")
    assert str(caught.value) == tsql_precision.message("t0", "time", 0)


def test_a_too_long_text_stops_with_the_sentence_alone(engine):
    with pytest.raises(Exception) as caught:
        engine.execute("INSERT INTO dbo.t (id, v) SELECT 3, 'abcdef' UNION ALL SELECT 4, NULL", dialect="tsql")
    assert str(caught.value) == "String or binary data would be truncated in table 'dbo.t', column 'v'."


@pytest.mark.parametrize("n, kept", [(0, "no digits"), (1, "1 digit"), (3, "3 digits")])
def test_the_message_says_digit_counts_plainly(n, kept):
    assert f"which keeps {kept} of a second" in tsql_precision.message("c", "time", n)


def test_another_check_text_is_left_to_duckdb():
    text = ("Constraint Error: CHECK constraint failed on table t with expression CHECK((x > 0)) "
            "(Error: something else)")
    assert tsql_errors.warehouse(text, "INSERT INTO t VALUES (0)", "insert") is None


def test_time_digits_are_recorded_for_every_n_duckdb_cannot_hold():
    for n in range(6):
        text = ("CASE WHEN ((\"microsecond\"(a) % 10) != 0) THEN (\"error\"('"
                + tsql_precision.message("a", "time", n).replace("'", "''") + "')) ELSE true END")
        assert tsql_precision.recorded(text) == ("a", f"TIME({n})")
