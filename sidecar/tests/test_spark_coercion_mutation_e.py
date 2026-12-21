"""Kill tests for spark_coercion.py's UNION column typing (WR-987) and interval forms (WR-996)
(docs/quality/mutation/batch-864.md).

Spark types a set operation two SELECTs at a time, as the brackets nest them, so in Databricks SQL (ANSI on)
1 UNION ALL ('0.5' UNION ALL 2.5) is a double column, where left to right it would stop on '0.5' as a bigint.
A UNION column of arrays, maps or values of a type not known here gets no ANSI casts, and neither does a column of
text and NULL. A negated scaled interval and an interval plus a date are typed as before: an interval times a
fraction, negated, is left to DuckDB, and an interval plus a date is a date. Answers are PySpark 3.5.5's, with
spark.sql.ansi.enabled true for Databricks SQL and false for Spark SQL.
"""

from __future__ import annotations

import pytest

from fabric_desktop import spark_coercion
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

INT, BIGINT, TEXT = ("int", 3), ("int", 4), ("string",)
DEC = ("dec", 2, 1)
CODE = "INCOMPATIBLE_COLUMN_TYPE"


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _query(session, sql, dialect):
    result = session.execute(CellRequest(sql, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output.get("evalue") or output.get("text")
    return [list(row) for row in output["rows"]]


def test_left_to_right_nests_each_select_onto_the_ones_before():
    assert spark_coercion._left_to_right(1) == 0
    assert spark_coercion._left_to_right(3) == ((0, 1), 2)


@pytest.mark.parametrize("shape", [None, ((0, 1), 3)])  # unknown, or not this column's SELECTs
def test_set_steps_goes_left_to_right_without_a_shape_that_fits(shape):
    """1 and '0.5' are a bigint first, and the bigint with 1.5 a decimal: no double, as with (0, (1, 2))."""
    final, casts = spark_coercion._set_steps("UNION", CODE, [INT, TEXT, DEC], shape, ansi=True)
    assert final == ("dec", 21, 1)
    assert casts == {0: [(INT, BIGINT), (BIGINT, ("dec", 21, 1))],
                     1: [(TEXT, BIGINT), (BIGINT, ("dec", 21, 1))],
                     2: [(DEC, ("dec", 21, 1))]}
    assert spark_coercion._set_steps("UNION", CODE, [INT, TEXT, DEC], (0, (1, 2)), ansi=True)[0] == ("double",)


def test_ansi_set_plan_leaves_arrays_and_all_text():
    assert spark_coercion._ansi_set_plan("UNION", CODE, [("array", INT), ("array", INT)]) == {}
    assert spark_coercion._ansi_set_plan("UNION", CODE, [TEXT, ("null",)]) == {}


def test_databricks_brackets_without_an_outer_query_pair_first(session):
    """The set operation is the whole statement: its shape is still (0, (1, 2)), so '0.5' meets 2.5 first."""
    sql = "SELECT 1 c UNION ALL (SELECT '0.5' UNION ALL SELECT 2.5)"
    assert sorted(_query(session, sql, "databricks")) == [[0.5], [1.0], [2.5]]


def test_databricks_union_of_interval_arrays_answers(session):
    sql = ("SELECT element_at(c, 1) = INTERVAL '1' DAY AS a FROM (SELECT array(INTERVAL '1' DAY) c "
           "UNION ALL SELECT array(INTERVAL '2' DAY)) ORDER BY a")
    assert _query(session, sql, "databricks") == [[False], [True]]


def test_databricks_union_of_text_and_null_answers(session):
    sql = "SELECT c FROM (SELECT 'a' c UNION ALL SELECT NULL UNION ALL SELECT 'b') ORDER BY c"
    assert _query(session, sql, "databricks") == [[None], ["a"], ["b"]]


def test_spark_sql_keeps_the_decimal_scale_before_text(session):
    """1 with 0.10 is DECIMAL(12,2) before the column meets 'a': 1.00 and 0.10, not a double's 1.0 and 0.1."""
    sql = "SELECT CAST(c AS STRING) FROM (SELECT 1 c UNION ALL SELECT 0.10 UNION ALL SELECT 'a') ORDER BY c"
    assert _query(session, sql, "spark") == [["0.10"], ["1.00"], ["a"]]


def test_databricks_interval_plus_a_date_is_a_date(session):
    sql = "SELECT CAST(coalesce(INTERVAL '1' DAY + DATE'2024-01-01', DATE'2024-01-05') AS STRING) AS a"
    assert _query(session, sql, "databricks") == [["2024-01-02"]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_negated_interval_times_a_fraction_answers(session, dialect):
    sql = "SELECT coalesce(-(INTERVAL '3' DAY * 1.5), INTERVAL '1' DAY) = INTERVAL '-108' HOUR AS a"
    assert _query(session, sql, dialect) == [[True]]


def test_databricks_brackets_pair_first_in_a_later_column(session):
    """Each column of the set operation finds the same shape: the fourth column's '0.5' meets 2.5 first too."""
    sql = ("SELECT 1 a, 1 b, 1 x, 1 c UNION ALL "
           "(SELECT '1', '2', '3', '0.5' UNION ALL SELECT '4', '5', '6', 2.5)")
    assert sorted(_query(session, sql, "databricks")) == [[1, 1, 1, 1.0], [1, 2, 3, 0.5], [4, 5, 6, 2.5]]
