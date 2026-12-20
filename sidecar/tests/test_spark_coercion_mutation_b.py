"""Mutation tests for spark_coercion.py's interval typing from WR-981 (docs/quality/mutation/batch-840.md).

Spark SQL (ANSI off) names an interval type by its fields (interval day, interval day to hour), widens two
intervals of one family to the span of their fields, compares an interval IN a list of intervals as intervals,
and writes an interval of two fields next to text with both. Answers are PySpark 3.5.5's."""

from __future__ import annotations

import pytest
from sqlglot import exp

from fabric_desktop import spark_coercion
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, code):
    result = session.execute(CellRequest(f"SELECT {code} AS a", "sql", "spark"))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    rows = output.get("rows")
    assert rows is not None and len(rows) == 1, rows
    return rows[0][0]


def test_an_interval_in_a_list_of_intervals_compares_as_an_interval(session):
    # no text in the list, so nothing is written as text: one day is 24 hours
    assert _run(session, "INTERVAL '1' DAY IN (INTERVAL '24' HOUR)") is True


def test_a_refusal_names_each_interval_by_its_fields(session):
    got = _run(session, "size(array(INTERVAL '1' DAY, INTERVAL '2' HOUR, INTERVAL '1' MONTH))")
    assert "array() can't take interval day, interval hour and interval month values together" in got
    got = _run(session, "size(map('a', INTERVAL '1 day 2 hours', 'b', INTERVAL '1' YEAR))")
    assert "map()'s values can't take interval day to hour and interval year values together" in got


def test_an_interval_of_two_fields_next_to_text_is_written_with_both(session):
    assert _run(session, "CAST(array('x', INTERVAL '1 day 2 hours') AS STRING)") == "[x, INTERVAL '1 02' DAY TO HOUR]"


@pytest.mark.parametrize("a, b, want", [
    (("dt", "DAY", "DAY"), ("dt", "HOUR", "HOUR"), ("dt", "DAY", "HOUR")),
    (("dt", "DAY", "HOUR"), ("dt", "MINUTE", "MINUTE"), ("dt", "DAY", "MINUTE")),
    (("dt", "MINUTE", "MINUTE"), ("dt", "DAY", "HOUR"), ("dt", "DAY", "MINUTE")),
    (("dt", "HOUR", "SECOND"), ("dt", "MINUTE", "MINUTE"), ("dt", "HOUR", "SECOND")),
    (("ym", "YEAR", "YEAR"), ("ym", "MONTH", "MONTH"), ("ym", "YEAR", "MONTH")),
])
def test_two_intervals_of_one_family_widen_to_the_span_of_their_fields(a, b, want):
    assert spark_coercion._wider_interval(("interval", *a), ("interval", *b)) == ("interval", *want)


def test_intervals_of_two_families_have_no_wider_type():
    assert spark_coercion._wider_interval(("interval", "dt", "DAY", "DAY"), ("interval", "ym", "YEAR", "YEAR")) is None


@pytest.mark.parametrize("text", [
    "1:30",  # no unit Spark's literal names: no kind
    "1 year 2 days",  # years with days: a mix Spark stops on, so no one interval type
])
def test_an_interval_with_no_one_kind_has_no_type(text):
    assert spark_coercion._spark_type(exp.Interval(this=exp.Literal.string(text))) is None


def test_an_interval_literal_has_its_fields_as_its_type():
    node = exp.Interval(this=exp.Literal.string("1"), unit=exp.var("DAY"))
    assert spark_coercion._spark_type(node) == ("interval", "dt", "DAY", "DAY")
