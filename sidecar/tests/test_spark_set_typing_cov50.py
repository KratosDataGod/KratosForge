"""spark_coercion lines merged with #4058, #4061 and #4085 (WR-987, WR-995, WR-996) that no test reached (WR-1026):
a UNION column of numbers only keeps DuckDB's own widening in both dialects (three SELECTs in Spark SQL, and no text
in Databricks SQL), and in Databricks SQL (ANSI on) array() folds its text first, so text beside a number is that
number type, and text that isn't a number stops (CAST_INVALID_INPUT) as Spark does. Answers are Spark 3.5's."""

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
    return output.get("types"), output.get("rows")


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
def test_three_numeric_selects_widen_to_double(session, dialect):
    code = "SELECT x FROM (SELECT 1 AS x UNION ALL SELECT 2L UNION ALL SELECT 2.5D) ORDER BY 1"
    assert run(session, code, dialect) == (["double"], [[1.0], [2.0], [2.5]])


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
def test_two_numeric_selects_widen_to_double(session, dialect):
    code = "SELECT x FROM (SELECT 1 AS x UNION ALL SELECT 2.5D) ORDER BY 1"
    assert run(session, code, dialect) == (["double"], [[1.0], [2.5]])


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
def test_text_only_selects_stay_text(session, dialect):
    code = "SELECT x FROM (SELECT 'a' AS x UNION ALL SELECT 'b') ORDER BY 1"
    assert run(session, code, dialect) == (["string"], [["a"], ["b"]])


def test_databricks_array_of_text_and_a_number_is_that_number_type(session):
    code = ("SELECT typeof(array(1, '2')), array(1, '2')[1] + 1, "
            "typeof(array('3', 2.5D)), array('3', 2.5D)[0], array(2.5D, '3')[1]")
    assert run(session, code, "databricks")[1] == [["array<bigint>", 3, "array<double>", 3.0, 3.0]]


def test_spark_sql_array_of_text_and_a_number_is_text(session):
    code = "SELECT typeof(array(1, '2')), array(1, '2')[0], typeof(array('3', 2.5D)), array('3', 2.5D)[1]"
    assert run(session, code, "spark")[1] == [["array<string>", "1", "array<string>", "2.5"]]


@pytest.mark.parametrize("code", ["SELECT array('a', 1)", "SELECT array(1, 'a')"])
def test_databricks_array_text_that_isnt_a_number_stops(session, code):
    answer = run(session, code, "databricks")
    assert answer == ("error: [CAST_INVALID_INPUT] The value 'a' of the type \"STRING\" cannot be cast to \"BIGINT\" "
                      "because it is malformed. Use try_cast to tolerate malformed input and return NULL instead.")


# Values read from columns are typed here rather than by spark_branch_types, which types literals first.
def test_databricks_array_of_a_text_column_and_a_number_column_is_that_number_type(session):
    code = ("SELECT typeof(array(n, s)), array(n, s)[1] + 1, typeof(array(s, d)), array(s, d)[0] "
            "FROM (SELECT 1 AS n, '2' AS s, 2.5D AS d)")
    assert run(session, code, "databricks")[1] == [["array<bigint>", 3, "array<double>", 2.0]]


def test_databricks_array_of_a_text_column_that_isnt_a_number_stops(session):
    answer = run(session, "SELECT array(s, n) FROM (SELECT 1 AS n, 'a' AS s)", "databricks")
    assert answer == ("error: [CAST_INVALID_INPUT] The value 'a' of the type \"STRING\" cannot be cast to \"BIGINT\" "
                      "because it is malformed. Use try_cast to tolerate malformed input and return NULL instead.")


def test_spark_sql_array_of_text_and_number_columns_is_text(session):
    code = "SELECT typeof(array(s, d)), array(s, d)[1] FROM (SELECT '3' AS s, 2.5D AS d)"
    assert run(session, code, "spark")[1] == [["array<string>", "2.5"]]


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize("code, want", [
    ("SELECT x FROM (SELECT n AS x FROM (SELECT 1 AS n) UNION ALL SELECT d FROM (SELECT 2.5D AS d)) ORDER BY 1",
     (["double"], [[1.0], [2.5]])),
    ("SELECT x FROM (SELECT s AS x FROM (SELECT 'a' AS s) UNION ALL SELECT t FROM (SELECT 'b' AS t)) ORDER BY 1",
     (["string"], [["a"], ["b"]])),
])
def test_union_of_number_only_or_text_only_columns_keeps_duckdb_widening(session, code, want, dialect):
    assert run(session, code, dialect) == want


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
def test_three_interval_selects_stay_intervals(session, dialect):
    code = ("SELECT count(*), count(x), count(CASE WHEN x = INTERVAL '2' DAY THEN 1 END), "
            "count(CASE WHEN x > INTERVAL '36' HOUR THEN 1 END) FROM "
            "(SELECT INTERVAL '1' DAY AS x UNION ALL SELECT INTERVAL '2' DAY UNION ALL SELECT NULL)")
    assert run(session, code, dialect)[1] == [[3, 2, 1, 1]]
