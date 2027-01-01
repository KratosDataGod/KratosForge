"""WR-971: Databricks SQL's make_date of a month or day that doesn't exist stops with Spark's own message.

Databricks SQL runs with ANSI mode on, so make_date(2024, 2, 30) stops the query, as it did here, but with DuckDB's
"Date out of range: 2024-2-30" instead of the message Databricks gives. Messages are Spark 3.5.5's with ANSI on
(Invalid value for MonthOfYear ..., Invalid date 'FEBRUARY 30', the leap year one), with Databricks' error class and
its "ansi_mode" setting name. A NULL part is still NULL, and Spark SQL (ANSI off) still gives NULL for a bad date."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

BYPASS = " If necessary set ansi_mode to false to bypass this error."


@pytest.fixture(scope="module")
def session():
    opened = local_sql.DuckDBSession(SessionConfig("nb"))
    yield opened
    opened.close()


def _answer(session, text: str, dialect: str = "databricks") -> object:
    result = session.execute(CellRequest(f"SELECT {text}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    return output.get("rows")[0][0] if result.status == "ok" else "error: " + str(output.get("evalue"))


@pytest.mark.parametrize(("text", "message"), [
    ("make_date(2024, 2, 30)", "Invalid date 'FEBRUARY 30'."),
    ("make_date(2024, 4, 31)", "Invalid date 'APRIL 31'."),
    ("make_date(2024, 11, 31)", "Invalid date 'NOVEMBER 31'."),
    ("make_date(2023, 2, 29)", "Invalid date 'February 29' as '2023' is not a leap year."),
    ("make_date(1900, 2, 29)", "Invalid date 'February 29' as '1900' is not a leap year."),
    ("make_date(2024, 13, 1)", "Invalid value for MonthOfYear (valid values 1 - 12): 13."),
    ("make_date(2024, 0, 5)", "Invalid value for MonthOfYear (valid values 1 - 12): 0."),
    ("make_date(2024, -1, 5)", "Invalid value for MonthOfYear (valid values 1 - 12): -1."),
    ("make_date(2024, 1, 0)", "Invalid value for DayOfMonth (valid values 1 - 28/31): 0."),
    ("make_date(2024, 1, 32)", "Invalid value for DayOfMonth (valid values 1 - 28/31): 32."),
    ("make_date(2024, 13, 32)", "Invalid value for MonthOfYear (valid values 1 - 12): 13."),
    ("year(make_date(2024, 2, 30))", "Invalid date 'FEBRUARY 30'."),
    ("CAST(map('k', make_date(2024, 2, 30)) AS STRING)", "Invalid date 'FEBRUARY 30'."),
    ("next_day(make_date(2024, 2, 30), 'MON')", "Invalid date 'FEBRUARY 30'."),
])
def test_a_date_that_doesnt_exist_stops_with_spark_s_message(session, text: str, message: str) -> None:
    answer = _answer(session, text)
    assert isinstance(answer, str) and answer.endswith("[DATETIME_FIELD_OUT_OF_BOUNDS] " + message + BYPASS), answer
    assert "Date out of range" not in answer


@pytest.mark.parametrize(("text", "want"), [
    ("CAST(make_date(2024, 2, 29) AS STRING)", "2024-02-29"),
    ("CAST(make_date(2000, 2, 29) AS STRING)", "2000-02-29"),
    ("CAST(make_date(2024, 12, 31) AS STRING)", "2024-12-31"),
    ("CAST(make_date(1, 1, 1) AS STRING)", "0001-01-01"),
    ("make_date(2024, NULL, 1)", None),
    ("make_date(NULL, 13, 1)", None),
    ("make_date(2024, 13, NULL)", None),
    ("CAST(map('k', make_date(1, 1, 1)) AS STRING)", "{k -> 0001-01-01}"),
    ("CAST(named_struct('d', make_date(2024, 2, 29)) AS STRING)", "{2024-02-29}"),
])
def test_a_real_date_or_a_null_part_answers_as_before(session, text: str, want: object) -> None:
    assert _answer(session, text) == want


def test_each_row_is_checked_on_its_own(session) -> None:
    rows = session.execute(CellRequest(
        "SELECT CAST(make_date(2024, m, d) AS STRING) FROM VALUES (2, 29), (4, 30), (NULL, 31) AS v(m, d)",
        "sql", "databricks"))
    assert rows.status == "ok" and rows.outputs[-1]["rows"] == [["2024-02-29"], ["2024-04-30"], [None]]
    bad = _answer(session, "max(make_date(2024, m, d)) FROM VALUES (2, 29), (2, 30) AS v(m, d)")
    assert isinstance(bad, str) and "Invalid date 'FEBRUARY 30'." in bad


@pytest.mark.parametrize("text", ["make_date(2024, 2, 30)", "make_date(2024, 13, 1)", "make_date(2024, 1, 0)"])
def test_spark_sql_with_ansi_off_still_gives_null(session, text: str) -> None:
    assert _answer(session, text, "spark") is None


def test_each_part_is_read_once_so_nesting_grows_linearly() -> None:
    import sqlglot

    from fabric_desktop import sql
    statement = sqlglot.parse_one("SELECT make_date(y_part + 1, m_part + 1, d_part + 1) AS d FROM t", read="spark")
    text = sql.duckdb_sql(sql.spark_fixes(statement, databricks=True))
    assert [text.count(part) for part in ("y_part", "m_part", "d_part")] == [1, 1, 1], text


@pytest.mark.parametrize(("text", "want"), [
    ("CAST(try(make_date(2023, 2, 3)) AS STRING)", "2023-02-03"),
    ("try(make_date(2023, 2, 30))", None),
    ("try(make_date(2024, 13, 1))", None),
])
def test_inside_try_a_date_that_doesnt_exist_is_null(session, text: str, want: object) -> None:
    assert _answer(session, text) == want
