"""WR-972: Databricks SQL's next_day of a day name Spark doesn't know stops with ILLEGAL_DAY_OF_WEEK.

Spark reads MO, MON or MONDAY in any case (DateTimeUtils.getDayOfWeekFromString) and, with ANSI on as in Databricks
SQL, stops on any other text. Here next_day(d, '') silently answered the next Monday, 'bogus' stopped with DuckDB's
"Scalar Function next_day does not exist", and next_day(NULL, 'bogus') stopped where Spark gives NULL. Answers are
Spark 3.5.5's with ANSI on, in UTC; the message carries Databricks' error class. Spark SQL (ANSI off) is unchanged."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    opened = local_sql.DuckDBSession(SessionConfig("nb"))
    yield opened
    opened.close()


def _answer(session, text: str, dialect: str = "databricks") -> object:
    result = session.execute(CellRequest(f"SELECT {text}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    return output.get("rows")[0][0] if result.status == "ok" else "error: " + str(output.get("evalue"))


@pytest.mark.parametrize("day", ["", "bogus", " MON", "MONDAYS", "M", "MONDAY ", "lun"])
def test_a_day_name_spark_doesnt_know_stops(session, day: str) -> None:
    answer = _answer(session, f"next_day(DATE'2024-01-01', '{day}')")
    assert isinstance(answer, str) and answer.endswith(f"[ILLEGAL_DAY_OF_WEEK] Illegal input for day of week: {day}."), \
        answer
    assert "does not exist" not in answer


@pytest.mark.parametrize(("text", "want"), [
    ("next_day(DATE'2024-01-01', 'MON')", "2024-01-08"),
    ("next_day(DATE'2024-01-03', 'wed')", "2024-01-10"),
    ("next_day(DATE'2024-01-03', 'Sunday')", "2024-01-07"),
    ("next_day(DATE'2024-01-06', 'su')", "2024-01-07"),
    ("next_day(DATE'2024-01-07', 'SAT')", "2024-01-13"),
    ("next_day('2024-02-28', 'TH')", "2024-02-29"),
    ("next_day(TIMESTAMP'2024-02-28 23:30:00', 'fri')", "2024-03-01"),
    ("CAST(map('k', next_day(DATE'2024-01-01', 'TU')) AS STRING)", "{k -> 2024-01-02}"),
])
def test_a_day_name_spark_knows_answers_as_spark(session, text: str, want: str) -> None:
    answer = _answer(session, text)
    assert str(answer) == want


@pytest.mark.parametrize("text", ["next_day(NULL, 'bogus')", "next_day(DATE'2024-01-01', NULL)",
                                  "next_day(CAST(NULL AS DATE), '')"])
def test_a_null_argument_is_null(session, text: str) -> None:
    assert _answer(session, text) is None


def test_text_that_isnt_a_date_still_stops_as_a_cast(session) -> None:
    answer = _answer(session, "next_day('x', 'MON')")
    assert isinstance(answer, str) and "[CAST_INVALID_INPUT]" in answer


def test_each_row_is_checked_on_its_own(session) -> None:
    rows = session.execute(CellRequest(
        "SELECT CAST(next_day(DATE'2024-01-01', w) AS STRING) FROM VALUES ('mo'), ('FRIDAY'), (NULL) AS v(w)",
        "sql", "databricks"))
    assert rows.status == "ok" and rows.outputs[-1]["rows"] == [["2024-01-08"], ["2024-01-05"], [None]]


@pytest.mark.parametrize("day", ["", "bogus"])
def test_spark_sql_with_ansi_off_still_gives_null(session, day: str) -> None:
    assert _answer(session, f"next_day(DATE'2024-01-01', '{day}')", "spark") is None


def test_each_argument_is_read_once_so_nesting_grows_linearly() -> None:
    import sqlglot

    from fabric_desktop import sql
    statement = sqlglot.parse_one("SELECT next_day(d_part + 1, coalesce(w_part, 'MON')) AS d FROM t", read="spark")
    text = sql.duckdb_sql(sql.spark_fixes(statement, databricks=True))
    assert [text.count(part) for part in ("d_part", "w_part")] == [1, 1], text


@pytest.mark.parametrize(("text", "want"), [
    ("CAST(try(next_day(DATE'2024-01-01', 'MON')) AS STRING)", "2024-01-08"),
    ("try(next_day(DATE'2024-01-01', 'bogus'))", None),
    ("try(next_day(DATE'2024-01-01', ''))", None),
])
def test_inside_try_a_day_name_spark_doesnt_know_is_null(session, text: str, want: object) -> None:
    assert _answer(session, text) == want
