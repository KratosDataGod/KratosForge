"""An interval next to text, or next to another interval (WR-981, spark_coercion.py): the cases the main tests don't
walk. With ANSI on (Databricks SQL) an interval and text have no one type, either way round and inside arrays and
map values, so the cell stops by name; with ANSI off (Spark SQL) the interval is written as Spark writes it in text.
Two intervals of different units, and concat of plain values, keep working."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture()
def session():
    s = local_sql.DuckDBSession(SessionConfig("nb"))
    yield s
    s.close()


def run(session, code, dialect):
    result = session.execute(CellRequest(code, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output.get("rows")


@pytest.mark.parametrize("code, call, types", [
    ("SELECT array(INTERVAL '1' DAY, '1 day')", "array()", "interval day and string"),
    ("SELECT array('1 day', INTERVAL '1' DAY)", "array()", "string and interval day"),
    ("SELECT array(array(INTERVAL '1' DAY), array('x'))", "array()", "array<interval day> and array<string>"),
    ("SELECT map(1, INTERVAL '1' DAY, 2, '2 days')", "map()'s values", "interval day and string"),
])
def test_with_ansi_on_an_interval_and_text_have_no_one_type(session, code, call, types):
    answer = run(session, code, "databricks")
    assert answer.startswith(f"error: {call} can't take {types} values together, because Spark finds no one type "
                             "for them, so nothing ran. Spark stops on it too ([DATATYPE_MISMATCH."), answer


@pytest.mark.parametrize("code, row", [
    ("SELECT a[0], a[1] FROM (SELECT array(INTERVAL '1' DAY, '1 day') AS a)", ["INTERVAL '1' DAY", "1 day"]),
    ("SELECT a[0], a[1] FROM (SELECT array('1 day', INTERVAL '1' DAY) AS a)", ["1 day", "INTERVAL '1' DAY"]),
    ("SELECT a[0][0], a[1][0] FROM (SELECT array(array(INTERVAL '1' DAY), array('x')) AS a)", ["INTERVAL '1' DAY", "x"]),
])
def test_with_ansi_off_the_interval_is_written_as_spark_writes_it(session, code, row):
    assert run(session, code, "spark") == [row]


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
def test_two_intervals_and_plain_concat_keep_working(session, dialect):
    assert run(session, "SELECT typeof(a), CAST(DATE'2026-01-01' + a[1] AS STRING) "
                        "FROM (SELECT array(INTERVAL '1' DAY, INTERVAL '2' HOUR) AS a)", dialect) == [
        ["array<interval>", "2026-01-01 02:00:00"]]
    assert run(session, "SELECT concat(1, 'a'), size(concat(array(1), array(2L)))", dialect) == [["1a", 2]]
