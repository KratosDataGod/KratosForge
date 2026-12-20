"""WR-352: mode(), percentile_disc() WITHIN GROUP, mode() WITHIN GROUP and approx_percentile() of a VARIANT stop
by name, as Databricks refuses to group or order one (WR-335, WR-336). DuckDB grouped and ordered the JSON text,
so 10 and 10.0 were two values to mode, and a percentile put '10' before '9'."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE t (n INT, v VARIANT, s STRUCT<a: VARIANT>); INSERT INTO t VALUES "
         "(1, parse_json('10'), named_struct('a', parse_json('1'))), (2, parse_json('9'), named_struct('a', parse_json('2'))), "
         "(3, parse_json('10.0'), named_struct('a', parse_json('1'))), (4, parse_json('10'), named_struct('a', parse_json('1')))")


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    assert _run(session, TABLE) is not None
    yield session
    session.close()


def _run(session, code):
    result = session.execute(CellRequest(code, "sql", "databricks"))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output.get("rows")


@pytest.mark.parametrize(("code", "stop"), [
    ("SELECT mode(v) FROM t", "mode() can't group"),
    ("SELECT mode(s.a) FROM t", "mode() can't group"),  # a VARIANT taken out of a struct
    ("SELECT mode(v) FILTER (WHERE n > 1) FROM t", "mode() can't group"),
    ("SELECT n % 2, mode(v) FROM t GROUP BY 1", "mode() can't group"),
    ("SELECT mode() WITHIN GROUP (ORDER BY v) FROM t", "mode() WITHIN GROUP can't group"),
    ("SELECT percentile_disc(0.5) WITHIN GROUP (ORDER BY v) FROM t", "percentile_disc() WITHIN GROUP can't order"),
    ("SELECT percentile_disc(0.5) WITHIN GROUP (ORDER BY v DESC) FROM t", "percentile_disc() WITHIN GROUP can't order"),
    ("SELECT percentile_disc(0.5) WITHIN GROUP (ORDER BY v) OVER (PARTITION BY n) FROM t",
     "percentile_disc() WITHIN GROUP can't order"),
    ("SELECT approx_percentile(v, 0.5) FROM t", "approx_percentile() can't order"),
    ("SELECT percentile_approx(v, array(0.5, 0.9), 100) FROM t", "approx_percentile() can't order"),
    ("SELECT approx_percentile(coalesce(v, v), 0.5) FROM t", "approx_percentile() can't order"),
    ("SELECT approx_percentile(DISTINCT v, 0.5) FROM t", "approx_percentile() can't order"),  # Second's review
    ("SELECT percentile_approx(DISTINCT v, 0.5) FROM t", "approx_percentile() can't order"),
])
def test_a_variant_grouped_or_ordered_by_an_aggregate_stops_by_name(session, code, stop):
    assert f"{stop} a VARIANT value on this PC" in _run(session, code)


@pytest.mark.parametrize(("code", "want"), [
    ("SELECT mode(v::int) FROM t", [[10]]),  # 10 and 10.0 are one value once cast
    ("SELECT mode(s.a::int) FROM t", [[1]]),
    ("SELECT percentile_disc(0.25) WITHIN GROUP (ORDER BY v::int) FROM t", [[9]]),
    ("SELECT mode() WITHIN GROUP (ORDER BY v::double) FROM t", [[10.0]]),
    ("SELECT approx_percentile(v::int, 0.5) FROM t", [[10]]),
    ("SELECT mode(n % 3) FROM t", [[1]]),  # no VARIANT: as before
    ("SELECT percentile_disc(0.25) WITHIN GROUP (ORDER BY n) FROM t", [[1]]),
    ("SELECT approx_percentile(n, 0.5) FROM t", [[2]]),
    ("SELECT count(v) FROM t", [[4]]),  # counted, not grouped
    ("SELECT approx_percentile(DISTINCT v::int, 0.5) FROM t", [[9]]),
    # percentile_cont WITHIN GROUP is left to Spark's own rewrite, which reads numbers and intervals (WR-358 stops
    # a VARIANT there); a cast one runs
    ("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY v::int) FROM t", [[10.0]]),  # 9, 10, 10, 10
])
def test_a_cast_variant_or_another_value_runs(session, code, want):
    assert _run(session, code) == want


@pytest.mark.parametrize(("code", "stop"), [
    # WR-358: Spark's cast to DOUBLE before these let DuckDB answer from the JSON value, where Databricks refuses
    ("SELECT median(v) FROM t", "median() can't order"),
    ("SELECT median(s.a) FROM t", "median() can't order"),
    ("SELECT median(v) OVER (PARTITION BY n % 2) FROM t", "median() can't order"),
    ("SELECT percentile(v, 0.5) FROM t", "percentile() can't order"),
    ("SELECT percentile(v, array(0.25, 0.75)) FROM t", "percentile() can't order"),
    ("SELECT percentile(coalesce(v, v), 0.5) FROM t", "percentile() can't order"),
    ("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY v) FROM t", "percentile_cont() WITHIN GROUP can't order"),
    ("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY v DESC) FROM t", "percentile_cont() WITHIN GROUP can't order"),
])
def test_a_variant_averaged_by_a_percentile_stops_by_name(session, code, stop):
    assert f"{stop} a VARIANT value on this PC" in _run(session, code)


@pytest.mark.parametrize(("code", "want"), [
    ("SELECT median(v::double) FROM t", [[10.0]]),  # the query's own cast to DOUBLE: a number
    ("SELECT median(v::int) FROM t", [[10.0]]),
    ("SELECT percentile(v::double, 0.5) FROM t", [[10.0]]),
    ("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY v::double) FROM t", [[10.0]]),
    ("SELECT median(n), percentile(n, 0.5) FROM t", [[2.5, 2.5]]),
])
def test_a_percentile_of_a_cast_variant_or_a_number_runs(session, code, want):
    assert _run(session, code) == want

