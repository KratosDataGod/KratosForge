"""WR-375: a Spark or Databricks SQL cell wrote sequence as DuckDB's generate_series, which counts up only, takes no
dates, and gives BIGINT elements: sequence(5, 1) was [] where Spark gives [5, 4, 3, 2, 1], sequence of two dates
stopped with a binder error, and aggregate(sequence(1, 9, 2), 0, (s, y) -> s * 2 + y) was refused (its BIGINT
elements against an INT start). The cell now writes spark_complex's sequence fix: it counts down without a step,
counts dates and timestamps by a day (or the step, added to start once per element, as Spark does), and its
elements are the wider of start's and stop's types. Answers are Spark 3.5.5's (session zone UTC)."""

from __future__ import annotations

import datetime

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = "CREATE TABLE t (k INT, b BIGINT, d DATE); INSERT INTO t VALUES (2, 2, DATE'2024-01-03')"


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run(TABLE)).startswith("error")
    yield run
    session.close()


def _days(*days: int) -> str:
    return str([datetime.date(2024, 1, day) for day in days])


@pytest.mark.parametrize("code, want", [
    ("SELECT sequence(5, 1) FROM t", "[5, 4, 3, 2, 1]"),
    ("SELECT sequence(k, 1) FROM t", "[2, 1]"),
    ("SELECT sequence(b, 0) FROM t", "[2, 1, 0]"),
    ("SELECT sequence(1, 9, 2) FROM t", "[1, 3, 5, 7, 9]"),
    ("SELECT sequence(5, 1, -2) FROM t", "[5, 3, 1]"),
    ("SELECT sequence(5, 5) FROM t", "[5]"),
    ("SELECT sequence(DATE'2024-01-03', DATE'2024-01-01') FROM t", _days(3, 2, 1)),
    ("SELECT sequence(DATE'2024-01-01', DATE'2024-01-03') FROM t", _days(1, 2, 3)),
    ("SELECT sequence(d, DATE'2024-01-01') FROM t", _days(3, 2, 1)),
    ("SELECT sequence(DATE'2024-01-01', DATE'2024-01-05', INTERVAL 2 DAY) FROM t", _days(1, 3, 5)),
    ("SELECT sequence(DATE'2024-01-31', DATE'2024-04-01', INTERVAL 1 MONTH) FROM t",
     str([datetime.date(2024, 1, 31), datetime.date(2024, 2, 29), datetime.date(2024, 3, 31)])),
    ("SELECT sequence(DATE'2024-01-31', DATE'2024-03-30', INTERVAL 1 MONTH) FROM t",
     str([datetime.date(2024, 1, 31), datetime.date(2024, 2, 29)])),  # 03-31 is past stop
])
def test_sequence_counts_as_spark(run, code, want):
    rows = run(code)
    assert rows is not None and len(rows) == 1 and str(rows[0][0]) == want, rows


@pytest.mark.parametrize("code, want", [
    ("SELECT typeof(sequence(1, 3)), typeof(sequence(b, 3)), typeof(sequence(1, b)) FROM t",
     [["array<int>", "array<bigint>", "array<bigint>"]]),
    ("SELECT typeof(sequence(CAST(1 AS TINYINT), CAST(3 AS TINYINT))) FROM t", [["array<tinyint>"]]),
    ("SELECT typeof(sequence(DATE'2024-01-01', DATE'2024-01-02')) FROM t", [["array<date>"]]),
    ("SELECT aggregate(sequence(1, 9, 2), 0, (s, y) -> s * 2 + y) FROM t", [[83]]),
    ("SELECT sequence(NULL, 3) FROM t", [[None]]),
])
def test_sequence_types_and_sizes(run, code, want):
    assert run(code) == want


@pytest.mark.parametrize("code, want", [
    ("SELECT sequence(TIMESTAMP'2024-01-01 00:00:00', TIMESTAMP'2024-01-03 00:00:00') FROM t",
     [datetime.datetime(2024, 1, day) for day in (1, 2, 3)]),
    ("SELECT sequence(TIMESTAMP'2024-01-03 00:00:00', TIMESTAMP'2024-01-01 00:00:00') FROM t",
     [datetime.datetime(2024, 1, day) for day in (3, 2, 1)]),
    ("SELECT sequence(TIMESTAMP'2024-01-01 00:00:00', TIMESTAMP'2024-01-01 02:00:00', INTERVAL 1 HOUR) FROM t",
     [datetime.datetime(2024, 1, 1, hour) for hour in (0, 1, 2)]),
    ("SELECT sequence(DATE'2024-01-01', TIMESTAMP'2024-01-02 00:00:00') FROM t",
     [datetime.datetime(2024, 1, day) for day in (1, 2)]),  # a date with a timestamp counts timestamps
])
def test_timestamps_count_by_a_day_or_the_step(run, code, want):
    rows = run(code)
    utc = datetime.timezone.utc
    assert rows is not None and str(rows[0][0]) == str([w.replace(tzinfo=utc) for w in want]).replace(
        "datetime.timezone.utc", "zoneinfo.ZoneInfo(key='UTC')"), rows



@pytest.mark.parametrize("code, want", [
    ("SELECT sequence(DATE'2024-01-01', DATE'2024-01-10', interval kf_i day) FROM kf_shadow", _days(1, 3, 5, 7, 9)),
    ("SELECT sequence(DATE'2024-01-31', kf_v, interval 1 month) FROM kf_shadow",
     str([datetime.date(2024, 1, 31), datetime.date(2024, 2, 29)])),
])
def test_columns_named_like_the_rewrite_lambdas_keep_their_values(run, code, want):
    """Start, stop and step are read once, outside the rewrite's lambdas (kf_i ->, kf_v ->), so a column with
    either name isn't shadowed (Security on #3920). Answers are Spark 3.5.5's."""
    assert not str(run("CREATE OR REPLACE TABLE kf_shadow (kf_i INT, kf_v DATE); "
                       "INSERT INTO kf_shadow VALUES (2, DATE'2024-03-30')")).startswith("error")
    rows = run(code)
    assert rows is not None and len(rows) == 1 and str(rows[0][0]) == want, rows


ILLEGAL = "requirement failed: Illegal sequence boundaries: {} to {} by {}"


@pytest.mark.parametrize("code, shown", [
    ("SELECT sequence(1, 5, -1) FROM t", ("1", "5", "-1")),
    ("SELECT sequence(1, 5, 0) FROM t", ("1", "5", "0")),
    ("SELECT sequence(5, 1, 1) FROM t", ("5", "1", "1")),
    ("SELECT sequence(5, 1, 0) FROM t", ("5", "1", "0")),
    ("SELECT sequence(k, 5, k - 2) FROM t", ("2", "5", "0")),
    ("SELECT sequence(DATE'2024-01-01', DATE'2024-01-05', INTERVAL -1 DAY) FROM t", ("2024-01-01", "2024-01-05", "-1 day")),
    ("SELECT sequence(DATE'2024-01-05', DATE'2024-01-01', INTERVAL 1 DAY) FROM t", ("2024-01-05", "2024-01-01", "1 day")),
])
def test_a_step_that_cannot_reach_stop_stops_as_in_spark(run, code, shown):
    """WR-381: Spark 3.5.5 stops on these ("Illegal sequence boundaries"), where DuckDB's series gave []."""
    got = run(code)
    assert str(got).startswith("error") and ILLEGAL.format(*shown) in str(got), got


@pytest.mark.parametrize("code, want", [
    ("SELECT sequence(1, 1, 0) FROM t", "[1]"),
    ("SELECT sequence(1, 1, -1) FROM t", "[1]"),
    ("SELECT sequence(5, 1, -2) FROM t", "[5, 3, 1]"),
    ("SELECT sequence(1, 5, CAST(NULL AS INT)) FROM t", "None"),
    ("SELECT sequence(DATE'2024-01-05', DATE'2024-01-01', INTERVAL -2 DAY) FROM t", _days(5, 3, 1)),
])
def test_a_step_that_reaches_stop_answers_as_in_spark(run, code, want):
    rows = run(code)
    assert rows is not None and len(rows) == 1 and str(rows[0][0]) == want, rows


@pytest.mark.parametrize("code, want", [
    # an element of an inner sequence is typed as the inner one's elements (WR-382); answers are Spark 3.5.5's
    ("SELECT sequence(element_at(sequence(k, 1), 1), 1) FROM t", "[2, 1]"),
    ("SELECT sequence(element_at(sequence(3, 1), 1), 1) FROM t", "[3, 2, 1]"),
    ("SELECT sequence(1, element_at(sequence(5, 3), 1)) FROM t", "[1, 2, 3, 4, 5]"),
    ("SELECT sequence(sequence(4, 1)[0], sequence(1, 2)[1]) FROM t", "[4, 3, 2]"),
    ("SELECT sequence(element_at(sequence(k, 1), 1), 1, -1) FROM t", "[2, 1]"),
    ("SELECT typeof(sequence(element_at(sequence(k, 1), 1), 1)) FROM t", "array<int>"),
    ("SELECT typeof(sequence(element_at(sequence(b, 1), 1), 1)) FROM t", "array<bigint>"),
    ("SELECT sequence(DATE'2024-01-01', element_at(sequence(DATE'2024-01-03', DATE'2024-01-01'), 1)) FROM t",
     _days(1, 2, 3)),
    # a sequence inside size or a search is read once, and so written as Spark's
    ("SELECT size(sequence(5, 1)) FROM t", "5"),
    ("SELECT array_size(sequence(5, 1)) FROM t", "5"),
    ("SELECT size(reverse(sequence(3, 1))) FROM t", "3"),
    ("SELECT array_position(sequence(5, 1), 4) FROM t", "2"),
    ("SELECT array_contains(sequence(5, 1), 4) FROM t", "True"),
    ("SELECT array_position(array(3, 4), size(sequence(5, 1))) FROM t", "0"),
    ("SELECT flatten(array(sequence(0, -3))) FROM t", "[0, -1, -2, -3]"),
    ("SELECT flatten(array(sequence(2, 1), sequence(1, 2))) FROM t", "[2, 1, 1, 2]"),
    ("SELECT flatten(flatten(array(array(array(1)), array(array(2, 3))))) FROM t", "[1, 2, 3]"),
])
def test_sequences_inside_other_calls_answer_as_in_spark(run, code, want):
    rows = run(code)
    assert rows is not None and len(rows) == 1 and str(rows[0][0]) == want, rows


def test_nested_flatten_grows_the_sql_linearly():
    """Each flatten reads its argument once when it holds one written later, so nesting grows linearly (WR-382)."""
    from fabric_desktop import sql

    def size(depth: int) -> int:
        query = "SELECT " + "flatten(array(" * depth + "array(1)" + "))" * depth + " FROM t"
        return len(sql.duckdb_sql(sql.parse(query, "spark")[0]))
    small, middle, large = size(2), size(4), size(8)
    assert large - middle < 2.5 * (middle - small)


DATE_STEP = "sequence step must be an interval day to second of day granularity if start and end values are dates"


@pytest.mark.parametrize("code, want", [
    # Spark 3.5.5: a date step of 0, or of part of a day, stops; start = stop is [start] by any other step
    ("SELECT sequence(DATE'2024-01-01', DATE'2024-01-01', INTERVAL 0 DAY) FROM t", DATE_STEP),
    ("SELECT sequence(DATE'2024-01-05', DATE'2024-01-01', INTERVAL 0 DAY) FROM t", DATE_STEP),
    ("SELECT sequence(DATE'2024-01-01', DATE'2024-01-03', INTERVAL 12 HOUR) FROM t", DATE_STEP),
    ("SELECT sequence(DATE'2024-01-01', DATE'2024-01-01', INTERVAL -1 DAY) FROM t", _days(1)),
    ("SELECT sequence(DATE'2024-01-01', DATE'2024-01-01', INTERVAL 1 MONTH) FROM t", _days(1)),
])
def test_date_steps_and_equal_bounds_answer_as_in_spark(run, code, want):
    got = run(code)
    if want == DATE_STEP:
        assert str(got).startswith("error") and DATE_STEP in str(got), got
    else:
        assert got is not None and len(got) == 1 and str(got[0][0]) == want, got


@pytest.mark.parametrize("code, want", [
    # Spark 3.5.5: a NULL start or stop gives NULL, and a stop cast from text counts by day (WR-389)
    ("SELECT sequence(DATE'2024-01-01', CAST(NULL AS DATE)) FROM t", "None"),
    ("SELECT sequence(DATE'2024-01-01', NULL) FROM t", "None"),
    ("SELECT sequence(NULL, DATE'2024-01-01') FROM t", "None"),
    ("SELECT sequence(TIMESTAMP'2024-01-01 00:00:00', NULL) FROM t", "None"),
    ("SELECT sequence(DATE'2024-01-01', CAST('2024-01-03' AS DATE)) FROM t", _days(1, 2, 3)),
])
def test_a_null_or_cast_stop_answers_as_in_spark(run, code, want):
    rows = run(code)
    assert rows is not None and len(rows) == 1 and str(rows[0][0]) == want, rows


def test_a_date_step_of_hours_stops(run):  # WR-390: Spark 3.5.5's words
    got = run("SELECT sequence(DATE'2024-01-01', DATE'2024-01-02', INTERVAL 6 HOURS) FROM t")
    assert str(got).startswith("error") and DATE_STEP in str(got), got


@pytest.mark.parametrize("code, want", [
    # Spark 3.5.5 with Databricks' ANSI casts: to_date as start or stop counts by day (WR-391)
    ("SELECT sequence(DATE'2024-01-01', to_date('2024-01-03')) FROM t", _days(1, 2, 3)),
    ("SELECT sequence(to_date('2024-01-03'), DATE'2024-01-01') FROM t", _days(3, 2, 1)),
    ("SELECT sequence(to_date('2024-01-01'), to_date(CAST(d AS STRING))) FROM t", _days(1, 2, 3)),
    ("SELECT sequence(DATE'2024-01-01', to_date(NULL)) FROM t", "None"),
    ("SELECT size(sequence(DATE'2024-01-01', to_date('2024-01-03'))) FROM t", "3"),
])
def test_a_to_date_start_or_stop_counts_by_day(run, code, want):
    rows = run(code)
    assert rows is not None and len(rows) == 1 and str(rows[0][0]) == want, rows


def test_databricks_try_to_date_and_malformed_to_date_ends():  # WR-391: Databricks' own functions and ANSI stop
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    try:
        def run(code):
            result = session.execute(CellRequest(code, "sql", "databricks"))
            output = result.outputs[-1] if result.outputs else {}
            return output.get("rows") if result.status == "ok" else "error: " + str(output.get("evalue"))
        assert str(run("SELECT sequence(DATE'2024-01-01', try_to_date('2024-01-02'))")[0][0]) == _days(1, 2)
        assert run("SELECT sequence(DATE'2024-01-01', try_to_date('nope'))") == [[None]]
        both = run("SELECT sequence(try_to_date('2024-01-01'), try_to_date('2024-01-03'))")
        assert str(both[0][0]) == _days(1, 2, 3), both  # both ends Databricks' own (Security on #3983)
        assert str(run("SELECT sequence(try_to_date('2024-01-03'), DATE'2024-01-01')")[0][0]) == _days(3, 2, 1)
        assert run("SELECT sequence(try_to_date('nope'), try_to_date('2024-01-03'))") == [[None]]
        got = run("SELECT sequence(DATE'2024-01-01', to_date('nope'))")
        assert str(got).startswith("error") and "CAST_INVALID_INPUT" in str(got), got
    finally:
        session.close()
