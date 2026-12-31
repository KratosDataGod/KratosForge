"""median, percentile and percentile_cont of an interval (WR-178), in Spark SQL and Databricks SQL on this PC.

Spark's Percentile (and percentile_cont and median, which it stands for) takes an ANSI interval and gives one of
the same kind: a year-month interval's months, or a day-time interval's microseconds, read as doubles,
interpolated, and cut toward zero (Percentile.generateOutput: toInt, toLong). DuckDB's quantile_cont took no
INTERVAL, so each stopped with a binder or cast error. Expected values are worked out from that rule here, not run
on Spark: UNVERIFIED there.
"""

from __future__ import annotations

import time

import pytest

from fabric_desktop.engines import local_sql as ls
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from fabric_desktop.spark_aggregates import MAX_NESTED_QUANTILES, MIXED_INTERVALS, NESTED_INTERVALS
from tests.cpu_time import gc_paused

DAY_NS = 86_400_000_000_000


def mdn(months: int = 0, days: int = 0, ns: int = 0) -> str:
    return f"MonthDayNano(months={months}, days={days}, nanoseconds={ns})"


@pytest.fixture(scope="module")
def session():
    s = ls.DuckDBAdapter().open_session(SessionConfig("nb"))
    for dialect in ("spark", "databricks"):
        code = (f"CREATE OR REPLACE TABLE iv_{dialect} AS SELECT * FROM VALUES "
                "(INTERVAL '1' DAY, INTERVAL '1' MONTH, 1), (INTERVAL '2' DAY, INTERVAL '2' MONTH, 1), "
                "(INTERVAL '36' HOUR, INTERVAL '4' MONTH, 1), (INTERVAL '-1' MICROSECOND, INTERVAL '-1' MONTH, 2), "
                "(INTERVAL '-2' MICROSECOND, INTERVAL '-2' MONTH, 2), (NULL, NULL, 3) AS t(d, m, g)")
        assert session_run(s, code, dialect)[0] == "ok"
    yield s
    s.close()


def session_run(s, code: str, dialect: str):
    result = s.execute(CellRequest(code, "sql", dialect=dialect))
    if result.status == "error":
        return "error", result.outputs[-1]["evalue"]
    return "ok", result.outputs[-1]


def rows(s, query: str, dialect: str) -> list:
    status, out = session_run(s, query.replace("iv", f"iv_{dialect}"), dialect)
    assert status == "ok", out
    return out["rows"]


DIALECTS = pytest.mark.parametrize("dialect", ["spark", "databricks"])


@DIALECTS
def test_day_time_intervals(session, dialect):
    got = rows(session, "SELECT median(d), percentile(d, 0.25), percentile_cont(0.5) WITHIN GROUP (ORDER BY d), "
                        "percentile_cont(0.25) WITHIN GROUP (ORDER BY d DESC) FROM iv WHERE g = 1", dialect)
    # 1 day, 1.5 days, 2 days: the median is 1.5 days; a quarter is 1.25 days; DESC 0.25 is the 0.75 point
    assert got == [[mdn(days=1, ns=DAY_NS // 2), mdn(days=1, ns=DAY_NS // 4), mdn(days=1, ns=DAY_NS // 2),
                    mdn(days=1, ns=DAY_NS * 3 // 4)]]


@DIALECTS
def test_year_month_intervals_are_cut_to_whole_months(session, dialect):
    got = rows(session, "SELECT median(m), percentile(m, 0.25) FROM iv WHERE g = 1", dialect)
    assert got == [[mdn(months=2), mdn(months=1)]]  # 1, 2, 4 months: 2, and 1.5 cut to 1


@DIALECTS
def test_cut_toward_zero_by_group(session, dialect):
    got = rows(session, "SELECT g, median(d), median(m) FROM iv GROUP BY g ORDER BY g", dialect)
    # -1.5 microseconds is -1, as Spark's toLong cuts; -1.5 months is -1; a group of NULLs gives NULL
    assert got == [[1, mdn(days=1, ns=DAY_NS // 2), mdn(months=2)], [2, mdn(ns=-1000), mdn(months=-1)],
                   [3, None, None]]


@DIALECTS
def test_an_array_of_percentages(session, dialect):
    got = rows(session, "SELECT percentile(m, array(0.5, 1.0)) FROM iv WHERE g = 1", dialect)
    assert got == [[f"[{mdn(months=2)}, {mdn(months=4)}]"]]


@DIALECTS
def test_filter_and_window(session, dialect):
    got = rows(session, "SELECT percentile(m, 0.5) FILTER (WHERE m > INTERVAL '1' MONTH) FROM iv", dialect)
    assert got == [[mdn(months=3)]]  # the FILTER still compares the interval itself
    got = rows(session, "SELECT DISTINCT g, median(m) OVER (PARTITION BY g) FROM iv WHERE g < 3 ORDER BY g", dialect)
    assert got == [[1, mdn(months=2)], [2, mdn(months=-1)]]


@DIALECTS
def test_numbers_still_give_a_double(session, dialect):
    status, out = session_run(session, "SELECT median(g) FROM VALUES (1), (2) AS t(g)", dialect)
    assert (status, out["types"], out["rows"]) == ("ok", ["double"], [[1.5]])


@DIALECTS
def test_intervals_of_both_kinds_are_refused_by_name(session, dialect):
    status, message = session_run(session, "SELECT median(x) FROM VALUES (INTERVAL '1' MONTH), (INTERVAL '2' DAY) "
                                           "AS t(x)", dialect)
    assert status == "error"
    assert MIXED_INTERVALS.format(name="median") in message


# ---- one quantile inside another (WR-191): the inner one is worked out first, and the outer one reads an interval

@DIALECTS
def test_a_quantile_in_a_subquery_in_another_ones_filter(session, dialect):
    got = rows(session, "SELECT median(d) FILTER (WHERE d > (SELECT median(d) FROM iv WHERE g = 1)) AS m FROM iv "
                        "WHERE g = 1", dialect)
    assert got == [[mdn(days=2)]]  # only 2 days is past the median of 1, 1.5 and 2 days


@DIALECTS
def test_a_quantile_of_a_subquerys_quantile(session, dialect):
    got = rows(session, "SELECT median(x) AS m FROM (SELECT median(m) OVER (PARTITION BY g) AS x FROM iv WHERE g < 3)",
               dialect)
    assert got == [[mdn(months=2)]]  # 2, 2, 2, -1, -1 months: the median is 2


@DIALECTS
def test_a_quantile_of_a_quantile_in_a_derived_table(session, dialect):
    got = rows(session, "SELECT percentile(x, 0.5) AS p FROM (SELECT g, median(d) AS x FROM iv GROUP BY g) AS s",
               dialect)
    assert got == [[mdn(ns=64_799_999_999_000)]]  # 1.5 days and -1 microsecond: 64799999999.5 us, cut to whole us


@DIALECTS
def test_negative_microseconds_are_cut_toward_zero_not_rounded(session, dialect):
    # -1 and -2 microseconds: -1.5, which is -1 cut toward zero and would be -2 rounded half away from zero
    assert rows(session, "SELECT median(d) FROM iv WHERE g = 2", dialect) == [[mdn(ns=-1000)]]


def filter_nested(depth: int) -> str:
    """median(d) FILTER (WHERE d > (the same, one level down)), ``depth`` quantiles inside one another."""
    query = "SELECT median(d) FROM iv WHERE g = 1"
    for _ in range(depth - 1):
        query = f"SELECT median(d) FILTER (WHERE d > ({query})) FROM iv WHERE g = 1"
    return query


@DIALECTS
def test_two_quantiles_inside_one_another_in_a_filter(session, dialect):
    assert MAX_NESTED_QUANTILES == 2
    assert rows(session, filter_nested(2), dialect) == [[mdn(days=2)]]


@DIALECTS
@pytest.mark.parametrize("depth", [3, 6])
def test_deeper_filter_nesting_is_refused_without_growing(session, dialect, depth):
    """Each level used to copy the inner ones 4 times (depth 4 took minutes); refused past MAX_NESTED_QUANTILES."""
    with gc_paused():
        started = time.thread_time()
        status, message = session_run(session, filter_nested(depth).replace("iv", f"iv_{dialect}"), dialect)
        assert status == "error"
        assert NESTED_INTERVALS.format(name="median", max=MAX_NESTED_QUANTILES) in message
        assert time.thread_time() - started < 15  # a few seconds at most, however deep


def test_the_rewrite_grows_linearly_with_filter_and_derived_table_nesting():
    """Each level adds about as much SQL as the one before it (the rule for SQL rewrites), refused or not."""
    import duckdb
    import sqlglot

    from fabric_desktop.spark_aggregates import interval_quantiles
    conn = duckdb.connect()
    conn.execute("CREATE TABLE iv AS SELECT * FROM (VALUES (INTERVAL 1 DAY, 1), (INTERVAL 2 DAY, 1)) AS t(d, g)")

    def derived(depth: int) -> str:
        query = "SELECT median(d) AS d, 1 AS g FROM iv"
        for _ in range(depth - 1):
            query = f"SELECT median(d) AS d, 1 AS g FROM ({query})"
        return query

    def size(query: str) -> int:
        return len(interval_quantiles(sqlglot.parse_one(query, read="spark"), conn).sql("duckdb"))

    for nested in (filter_nested, derived):
        grown = [size(nested(depth)) for depth in (3, 6, 12)]
        assert grown[2] - grown[1] <= 2.5 * (grown[1] - grown[0]), (nested.__name__, grown)
    conn.close()
