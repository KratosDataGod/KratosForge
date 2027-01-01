"""Fuzz round 7, set operation and call types (WR-1146..1149, WR-1160). Answers are PySpark 3.5.5's (ANSI off for
Spark SQL, on for Databricks SQL), over t (id INT, i INT, m DECIMAL(10,2), d DOUBLE, s STRING, dt DATE).

- WR-1146: Databricks answered m UNION true and m UNION dt - dt (sqlglot typed a date minus a date as a DATE; it is
  Spark's INTERVAL DAY), and coalesce(dt - dt, 'x'), where Spark stops.
- WR-1147: Databricks gave a STRING column beside a date, a timestamp or a boolean as text; ANSI casts the text to
  that type, so 'é1' stops (CAST_INVALID_INPUT).
- WR-1148: CAST(i AS SMALLINT) UNION true answered: a cast written out as Spark casts (a TYPEOF CASE) went untyped.
- WR-1149: Spark SQL wrote an interval beside concat(s, 'x') or upper(s) as DuckDB's '2 months', not Spark's text.
- WR-1160: CAST(d AS FLOAT) UNION 1.5 stayed a FLOAT; Spark widens a FLOAT beside a decimal to a DOUBLE.
"""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

SETUP = ("CREATE OR REPLACE TEMP VIEW t AS SELECT * FROM VALUES (1, 7, CAST(2.50 AS DECIMAL(10,2)), 0.1D, 'é1', "
         "DATE'2024-01-02') AS v(id, i, m, d, s, dt)")


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    for dialect in ("spark", "databricks"):
        assert session.execute(CellRequest(SETUP, "sql", dialect)).status == "ok"
    yield session
    session.close()


def _query(session, sql, dialect):
    result = session.execute(CellRequest(sql, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return [[None if v is None else str(v) for v in row] for row in output["rows"]]


def _stops(got, code):
    assert isinstance(got, str) and got.startswith("error") and code in got, got
    assert "Conversion Error" not in got and "Binder Error" not in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql", [
    "SELECT CAST(i AS SMALLINT) AS r FROM t UNION ALL SELECT true",
    "SELECT CAST(i AS BIGINT) AS r FROM t UNION ALL SELECT true",
    "SELECT CAST(i AS TINYINT) AS r FROM t UNION ALL SELECT true",
    "SELECT m AS r FROM t UNION ALL SELECT dt - dt FROM t",
    "SELECT 1 AS r UNION ALL SELECT dt - dt FROM t",
])
def test_a_number_beside_a_boolean_or_a_date_difference_stops(session, sql, dialect):
    _stops(_query(session, sql, dialect), "INCOMPATIBLE_COLUMN_TYPE")


def test_the_refusal_names_a_date_difference_as_an_interval(session):
    got = _query(session, "SELECT m AS r FROM t UNION ALL SELECT dt - dt FROM t", "databricks")
    assert "INTERVAL DAY" in got and "DATE)" not in got, got


@pytest.mark.parametrize("sql, code", [
    ("SELECT dt AS r FROM t UNION ALL SELECT s FROM t", "CAST_INVALID_INPUT"),
    ("SELECT s AS r FROM t UNION ALL SELECT dt FROM t", "CAST_INVALID_INPUT"),
    ("SELECT CAST(dt AS TIMESTAMP) AS r FROM t UNION ALL SELECT s FROM t", "CAST_INVALID_INPUT"),
    ("SELECT true AS r UNION ALL SELECT s FROM t", "CAST_INVALID_INPUT"),
    ("SELECT coalesce(s, true) FROM t", "CAST_INVALID_INPUT"),
    ("SELECT INTERVAL '2' MONTH AS r UNION ALL SELECT concat(s, 'x') FROM t", "INCOMPATIBLE_COLUMN_TYPE"),
    ("SELECT INTERVAL '2' MONTH AS r UNION ALL SELECT upper(s) FROM t", "INCOMPATIBLE_COLUMN_TYPE"),
    ("SELECT dt - dt AS r FROM t UNION ALL SELECT 'x'", "INCOMPATIBLE_COLUMN_TYPE"),
    ("SELECT coalesce(dt - dt, 'x') FROM t", "DATATYPE_MISMATCH"),
])
def test_databricks_text_beside_another_type_takes_it_or_stops(session, sql, code):
    _stops(_query(session, sql, "databricks"), code)


@pytest.mark.parametrize("sql, want", [
    ("SELECT dt AS r FROM t UNION ALL SELECT '2024-05-06'", [["2024-01-02"], ["2024-05-06"]]),
    ("SELECT CAST(r AS STRING) FROM (SELECT dt AS r FROM t UNION ALL SELECT '2024-05-06')",
     [["2024-01-02"], ["2024-05-06"]]),
    ("SELECT typeof(r) FROM (SELECT dt AS r FROM t UNION ALL SELECT concat('2024-05-0', '6')) LIMIT 1", [["date"]]),
    ("SELECT coalesce(dt, s) FROM t", [["2024-01-02"]]),
])
def test_databricks_text_that_is_the_type_answers_as_it(session, sql, want):
    assert _query(session, sql, "databricks") == want


@pytest.mark.parametrize("sql, want", [
    ("SELECT dt AS r FROM t UNION ALL SELECT s FROM t", [["2024-01-02"], ["é1"]]),
    ("SELECT INTERVAL '2' MONTH AS r UNION ALL SELECT concat(s, 'x') FROM t", [["INTERVAL '2' MONTH"], ["é1x"]]),
    ("SELECT INTERVAL '2' MONTH AS r UNION ALL SELECT upper(s) FROM t", [["INTERVAL '2' MONTH"], ["É1"]]),
    ("SELECT INTERVAL '2' MONTH AS r UNION ALL SELECT s FROM t", [["INTERVAL '2' MONTH"], ["é1"]]),
])
def test_spark_sql_text_beside_another_type_is_text_as_spark_writes_it(session, sql, want):
    assert _query(session, sql, "spark") == want


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql", [
    "SELECT typeof(r) FROM (SELECT CAST(d AS FLOAT) AS r FROM t UNION ALL SELECT 1.5)",
    "SELECT typeof(r) FROM (SELECT CAST(d AS FLOAT) AS r FROM t UNION ALL SELECT m FROM t)",
])
def test_a_float_beside_a_decimal_is_a_double(session, sql, dialect):
    assert _query(session, sql, dialect) == [["double"], ["double"]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_intersect_and_except_name_themselves(session, dialect):
    got = _query(session, "SELECT INTERVAL '1' DAY AS r EXCEPT SELECT 1", dialect)
    assert got.startswith("error: EXCEPT can't take"), got


def test_databricks_intersect_with_text_names_intersect(session):
    got = _query(session, "SELECT INTERVAL '1' DAY AS r INTERSECT SELECT 'x'", "databricks")
    assert got.startswith("error: INTERSECT can't take"), got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql, want", [
    ("SELECT CAST(i AS SMALLINT) AS r FROM t UNION ALL SELECT CAST(2 AS SMALLINT)", [["7"], ["2"]]),
    ("SELECT CAST(dt - dt AS STRING) FROM t", [["INTERVAL '0' DAY"]]),
])
def test_values_with_one_type_still_answer(session, sql, want, dialect):
    assert _query(session, sql, dialect) == want


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_a_date_difference_beside_null_is_an_interval_of_days(session, dialect):
    # Spark 3.5: struct<r:interval day>, [timedelta(0), None]. It was DuckDB's count of days (0) before WR-1303.
    day = _query(session, "SELECT INTERVAL '0' DAY", dialect)
    assert _query(session, "SELECT dt - dt AS r FROM t UNION ALL SELECT NULL", dialect) == day + [[None]]


@pytest.mark.parametrize("sql, spark, databricks", [
    ("SELECT string(r) FROM (SELECT CAST(4611686018427387904 AS BIGINT) AS r UNION ALL SELECT CAST(1 AS FLOAT))",
     [["4.611686E18"], ["1.0"]], [["4.611686018427388E18"], ["1.0"]]),
    ("SELECT typeof(r) FROM (SELECT i AS r FROM t UNION ALL SELECT CAST(1 AS FLOAT))",
     [["float"], ["float"]], [["double"], ["double"]]),
    ("SELECT typeof(coalesce(CAST(i AS SMALLINT), CAST(1 AS FLOAT))) FROM t", [["float"]], [["double"]]),
    ("SELECT typeof(greatest(i, CAST(1 AS FLOAT))) FROM t", [["float"]], [["double"]]),
])
def test_a_whole_number_beside_a_float_is_a_double_with_ansi_on(session, sql, spark, databricks):
    # Fuzz round 7 re-run: Databricks wrote a BIGINT beside a FLOAT as a FLOAT, losing digits (AnsiTypeCoercion
    # widens them to DOUBLE; Spark SQL keeps FLOAT)
    assert _query(session, sql, "spark") == spark
    assert _query(session, sql, "databricks") == databricks


@pytest.fixture(scope="module")
def quarter():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    setup = SETUP.replace("CAST(2.50 AS DECIMAL(10,2))", "CAST(1.25 AS DECIMAL(10,2))")
    for dialect in ("spark", "databricks"):
        assert session.execute(CellRequest(setup, "sql", dialect)).status == "ok"
    yield session
    session.close()


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql, want", [
    ("SELECT CAST(m AS DECIMAL(20,5)) AS r FROM t INTERSECT SELECT CAST(1 AS DECIMAL(38,0))", []),
    ("SELECT r FROM (SELECT CAST(m AS DECIMAL(20,5)) AS r FROM t UNION SELECT CAST(1 AS DECIMAL(38,0))) ORDER BY r",
     [["1.00000"], ["1.25000"]]),
    ("SELECT DISTINCT typeof(r) FROM (SELECT CAST(m AS DECIMAL(20,5)) AS r FROM t UNION SELECT CAST(1 AS DECIMAL(38,0)))",
     [["decimal(38,5)"]]),
])
def test_a_distinct_set_keeps_the_decimal_scale_spark_gives(quarter, sql, want, dialect):
    # Databricks SQL's VARIANT stop around a cast went untyped, so INTERSECT and UNION (distinct) took DuckDB's
    # decimal(38,0) and 1.25 matched 1 (fuzz round 7 re-run)
    assert _query(quarter, sql, dialect) == want


@pytest.mark.parametrize("sql, code", [
    ("SELECT r FROM (SELECT CAST(d AS FLOAT) AS r FROM t UNION SELECT s FROM t)", "CAST_INVALID_INPUT"),
    ("SELECT r FROM (SELECT 1 AS r INTERSECT SELECT concat(s, 'x') FROM t)", "CAST_INVALID_INPUT"),
    ("SELECT r FROM (SELECT 1 AS r EXCEPT ALL SELECT concat(s, 'x') FROM t)", "CAST_INVALID_INPUT"),
    ("SELECT r FROM (SELECT array(i) AS r FROM t UNION SELECT CAST(NULL AS INT))", "INCOMPATIBLE_COLUMN_TYPE"),
])
def test_databricks_distinct_sets_check_as_union_all_does(session, sql, code):
    _stops(_query(session, sql, "databricks"), code)


@pytest.mark.parametrize("sql, want", [
    ("SELECT string(r) FROM (SELECT nvl(m, d) AS r FROM t UNION SELECT 1)", [["1.0"], ["2.5"]]),
    ("SELECT string(r) FROM (SELECT coalesce(m, d) AS r FROM t EXCEPT ALL SELECT CAST(1 AS DECIMAL(38,0)))",
     [["2.5"]]),
])
def test_databricks_distinct_sets_read_a_call_inside_a_variant_stop_as_its_own_type(session, sql, want):
    # Fuzz round 7 re-run: reading the VARIANT stop's ELSE took nvl's first argument (a decimal), where Spark types
    # nvl(decimal, double) as a double
    assert sorted(_query(session, sql, "databricks")) == want


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql", [
    "SELECT r FROM (SELECT map('k', i) AS r FROM t UNION ALL SELECT struct(i AS x) FROM t)",
    "SELECT r FROM (SELECT map('k', i) AS r FROM t UNION SELECT struct(i AS x) FROM t)",
    "SELECT r FROM (SELECT array(i) AS r FROM t UNION ALL SELECT map('k', i) FROM t)",
])
def test_an_array_a_map_and_a_struct_beside_each_other_stop(session, sql, dialect):
    # Fuzz round 7 re-run: two different containers answered; Spark has no one type for them
    _stops(_query(session, sql, dialect), "INCOMPATIBLE_COLUMN_TYPE")


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_a_map_beside_a_struct_in_a_call_stops(session, dialect):
    _stops(_query(session, "SELECT coalesce(map('k', i), struct(i AS x)) FROM t", dialect), "DATA_DIFF_TYPES")


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql, want", [
    ("SELECT string(r) FROM (SELECT array(i) AS r FROM t UNION ALL SELECT array(2) FROM t)", [["[7]"], ["[2]"]]),
    ("SELECT string(r) FROM (SELECT map('k', i) AS r FROM t UNION ALL SELECT map('j', 2) FROM t)",
     [["{k -> 7}"], ["{j -> 2}"]]),
])
def test_one_kind_of_container_on_each_side_still_answers(session, sql, want, dialect):
    assert _query(session, sql, dialect) == want


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql, want", [
    ("SELECT typeof(r) FROM (SELECT CAST(1 AS DECIMAL(38,0)) AS r UNION ALL SELECT i + 0.5 FROM t)",
     [["decimal(38,1)"], ["decimal(38,1)"]]),
    ("SELECT string(r) FROM (SELECT CAST(1 AS DECIMAL(38,0)) AS r UNION ALL SELECT i + 0.5 FROM t)", [["1.0"], ["7.5"]]),
    ("SELECT typeof(r) FROM (SELECT m * 1.5 AS r FROM t UNION ALL SELECT 1)", [["decimal(13,3)"], ["decimal(13,3)"]]),
    ("SELECT string(r) FROM (SELECT m * 1.5 AS r FROM t UNION ALL SELECT 1)", [["3.750"], ["1.000"]]),
    ("SELECT typeof(coalesce(i + 0.5, CAST(1 AS DECIMAL(38,0)))) FROM t", [["decimal(38,1)"]]),
])
def test_decimal_arithmetic_beside_another_value_has_sparks_decimal_type(session, sql, want, dialect):
    # Fuzz round 7 re-run: i + 0.5 was typed a DOUBLE (sqlglot) and m * 1.5 decimal(12,2); Spark's DecimalPrecision
    # gives decimal(12,1) and decimal(13,3)
    assert _query(session, sql, dialect) == want


@pytest.mark.parametrize("sql, want", [
    ("SELECT string(r) FROM (SELECT dt - dt AS r FROM t UNION ALL SELECT 'a')", [["INTERVAL '0' DAY"], ["a"]]),
    ("SELECT string(r) FROM (SELECT date_sub(dt, 3) - dt AS r FROM t UNION ALL SELECT 'a')",
     [["INTERVAL '-3' DAY"], ["a"]]),
    ("SELECT string(r) FROM (SELECT dt - dt AS r FROM t UNION ALL SELECT concat(s, 'x') FROM t)",
     [["INTERVAL '0' DAY"], ["é1x"]]),
    ("SELECT r FROM (SELECT dt - dt AS r FROM t INTERSECT ALL SELECT coalesce(i, '9') FROM t)", []),
    ("SELECT coalesce(dt - dt, 'x') FROM t", [["INTERVAL '0' DAY"]]),
])
def test_spark_sql_writes_a_date_difference_beside_text_as_spark_does(session, sql, want):
    # WR-1161: it was DuckDB's '0' (a whole number), so INTERSECT ALL matched '9'-style text Spark doesn't
    assert _query(session, sql, "spark") == want


def test_spark_sql_date_difference_beside_text_is_text_in_a_distinct_union(session):
    got = _query(session, "SELECT r FROM (SELECT dt - dt AS r FROM t UNION SELECT 'a')", "spark")
    assert sorted(got) == [["INTERVAL '0' DAY"], ["a"]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_a_date_difference_text_and_a_boolean_stop(session, dialect):
    # three branches: the first two are text in Spark SQL, which a boolean beside it stops on (fuzz round 7)
    sql = "SELECT string(r) FROM (SELECT dt - dt AS r FROM t UNION ALL SELECT 'a' UNION ALL SELECT true)"
    _stops(_query(session, sql, dialect), "INCOMPATIBLE_COLUMN_TYPE")


@pytest.mark.parametrize("sql, code", [
    ("SELECT r FROM (SELECT array('a') AS r UNION ALL SELECT array(i) FROM t)", "CAST_INVALID_INPUT"),
    ("SELECT r FROM (SELECT array('a') AS r INTERSECT SELECT array(i) FROM t)", "CAST_INVALID_INPUT"),
    ("SELECT r FROM (SELECT array('a') AS r EXCEPT SELECT array(i) FROM t)", "CAST_INVALID_INPUT"),
    ("SELECT r FROM (SELECT array(1.5) AS r INTERSECT SELECT array(s) FROM t)", "CAST_INVALID_INPUT"),
])
def test_databricks_an_array_of_text_beside_an_array_of_numbers_casts_its_elements(session, sql, code):
    # Fuzz round 7 re-run: DuckDB answered with text arrays; ANSI casts the text elements, which stop on 'a'
    _stops(_query(session, sql, "databricks"), code)


@pytest.mark.parametrize("sql, want", [
    ("SELECT string(r) FROM (SELECT array('2') AS r UNION ALL SELECT array(i) FROM t)", [["[2]"], ["[7]"]]),
    ("SELECT typeof(r) FROM (SELECT array('2') AS r UNION ALL SELECT array(i) FROM t)",
     [["array<bigint>"], ["array<bigint>"]]),
    ("SELECT string(r) FROM (SELECT array('2.5') AS r UNION ALL SELECT array(1.5) FROM t)", [["[2.5]"], ["[1.5]"]]),
    ("SELECT string(r) FROM (SELECT array('2024-01-05') AS r UNION ALL SELECT array(dt) FROM t)",
     [["[2024-01-05]"], ["[2024-01-02]"]]),
    ("SELECT r FROM (SELECT array('2') AS r INTERSECT SELECT array(2) FROM t)", [["[2]"]]),
    ("SELECT string(r) FROM (SELECT array(CAST(NULL AS STRING), '3') AS r UNION ALL SELECT array(i) FROM t)",
     [["[null, 3]"], ["[7]"]]),
    ("SELECT string(r) FROM (SELECT array(' 4 ') AS r UNION ALL SELECT array(i) FROM t)", [["[4]"], ["[7]"]]),
])
def test_databricks_an_array_of_text_that_casts_answers_as_spark_does(session, sql, want):
    assert _query(session, sql, "databricks") == want


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql", [
    ("SELECT string(r) FROM (SELECT CAST('2024-01-01' AS TIMESTAMP) - INTERVAL '1' HOUR AS r UNION ALL "
    "SELECT INTERVAL '1' DAY UNION ALL SELECT concat(s, 'x') FROM t)"),
    ("SELECT string(r) FROM (SELECT CAST('2024-01-01' AS TIMESTAMP) + INTERVAL '1' DAY AS r UNION ALL "
    "SELECT INTERVAL '2' DAY)"),
    "SELECT string(r) FROM (SELECT CAST(dt AS TIMESTAMP) + INTERVAL '1' DAY AS r FROM t UNION ALL SELECT INTERVAL '2' DAY)",
])
def test_a_timestamp_shifted_by_an_interval_beside_an_interval_stops(session, sql, dialect):
    # Fuzz round 7 re-run: sqlglot left ts - INTERVAL '1' HOUR untyped, so the set answered (or hit a DuckDB cast)
    _stops(_query(session, sql, dialect), "INCOMPATIBLE_COLUMN_TYPE")


@pytest.mark.parametrize("sql, spark, databricks", [
    (("SELECT string(r) FROM (SELECT CAST('2024-01-01' AS TIMESTAMP) - INTERVAL '1' HOUR AS r UNION ALL "
     "SELECT concat(s, 'x') FROM t)"), [["2023-12-31 23:00:00"], ["é1x"]], "CAST_INVALID_INPUT"),
    (("SELECT string(r) FROM (SELECT INTERVAL '1' HOUR + CAST('2024-01-01' AS TIMESTAMP) AS r UNION ALL "
     "SELECT CAST('2024-01-02' AS TIMESTAMP))"), [["2024-01-01 01:00:00"], ["2024-01-02 00:00:00"]], None),
])
def test_a_shifted_timestamp_is_a_timestamp(session, sql, spark, databricks):
    assert _query(session, sql, "spark") == spark
    got = _query(session, sql, "databricks")
    if databricks is None:
        assert got == spark
    else:
        _stops(got, databricks)


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql", [
    "SELECT x[0] FROM (SELECT array(1) AS x UNION ALL SELECT array(true))",
    "SELECT x[0] FROM (SELECT array(i) AS x FROM t UNION ALL SELECT array(dt) FROM t)",
])
def test_arrays_with_no_one_element_type_stop(session, sql, dialect):
    # WR-1085 (Coverage): array(1) beside array(true) answered 1 for true; Spark finds no element type and stops
    _stops(_query(session, sql, dialect), "INCOMPATIBLE_COLUMN_TYPE")


def test_spark_sql_an_array_of_text_beside_a_boolean_array_stops(session):
    _stops(_query(session, "SELECT x[0] FROM (SELECT array('2') AS x UNION ALL SELECT array(true))", "spark"),
           "INCOMPATIBLE_COLUMN_TYPE")


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_arrays_spark_widens_still_answer(session, dialect):
    sql = "SELECT string(x) FROM (SELECT array(1) AS x UNION ALL SELECT array(2.5))"
    assert _query(session, sql, dialect) == [["[1.0]"], ["[2.5]"]]
    assert _query(session, "SELECT x[0] FROM (SELECT array(1) AS x UNION ALL SELECT array('a'))", "spark") == [
        ["1"], ["a"]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql, want", [
    ("SELECT typeof(coalesce((i + 0.5) + 0.5, 1)) FROM t", [["decimal(13,1)"]]),
    ("SELECT typeof(r) FROM (SELECT (i + 0.5) * 2 AS r FROM t UNION ALL SELECT 1)", [["decimal(14,1)"]] * 2),
    ("SELECT string(r) FROM (SELECT (i + 0.5) * 2 AS r FROM t UNION ALL SELECT 1)", [["15.0"], ["1.0"]]),
    ("SELECT typeof(r) FROM (SELECT m + 0.125 AS r FROM t UNION ALL SELECT 1)", [["decimal(13,3)"]] * 2),
    ("SELECT typeof(r) FROM (SELECT m * m AS r FROM t UNION ALL SELECT 1)", [["decimal(21,4)"]] * 2),
    ("SELECT typeof(r) FROM (SELECT CAST(m AS DECIMAL(38,10)) * 1.5 AS r FROM t UNION ALL SELECT 1)",
     [["decimal(38,8)"]] * 2),
    ("SELECT typeof(r) FROM (SELECT CAST(m AS DECIMAL(38,2)) + 0.5 AS r FROM t UNION ALL SELECT 1)",
     [["decimal(38,2)"]] * 2),
    ("SELECT typeof(r) FROM (SELECT CAST(i AS BIGINT) - 0.5 AS r FROM t UNION ALL SELECT 1)", [["decimal(22,1)"]] * 2),
    ("SELECT typeof(r) FROM (SELECT ((i + 0.5)) - (m * 2) AS r FROM t UNION ALL SELECT 1)", [["decimal(14,2)"]] * 2),
    ("SELECT typeof(r) FROM (SELECT (i + d) + 0.5 AS r FROM t UNION ALL SELECT 1)", [["double"]] * 2),
    # Fifth re-check: arithmetic inside its own parentheses, and a negative whole-number literal
    ("SELECT typeof(coalesce((i + 0.5), 1)) FROM t", [["decimal(12,1)"]]),
    ("SELECT typeof(r) FROM (SELECT ((i + 0.5) * 2) AS r FROM t UNION ALL SELECT 1)", [["decimal(14,1)"]] * 2),
    ("SELECT typeof(if(true, ((i + 0.5) + 0.5), 1)) FROM t", [["decimal(13,1)"]]),
    ("SELECT typeof(coalesce(((((i + 0.5)) + 0.5)), 1)) FROM t", [["decimal(13,1)"]]),
    ("SELECT typeof(coalesce((i + 0.5) * -2, 1)) FROM t", [["decimal(14,1)"]]),
    ("SELECT typeof(r) FROM (SELECT ((i + 0.5) * -2) AS r FROM t UNION ALL SELECT 1)", [["decimal(14,1)"]] * 2),
    ("SELECT typeof(coalesce((i + 0.5) * -2.5, 1)) FROM t", [["decimal(15,2)"]]),
    # Fifth's second re-check: decimal values sqlglot types DOUBLE keep Spark's decimal; real doubles stay double
    ("SELECT typeof(coalesce(i / 2.0, 1)) FROM t", [["decimal(17,6)"]]),
    ("SELECT typeof(coalesce(-(i + 0.5), 1)) FROM t", [["decimal(12,1)"]]),
    ("SELECT typeof(coalesce(abs(i + 0.5), 1)) FROM t", [["decimal(12,1)"]]),
    ("SELECT typeof(coalesce((i + 0.5) % 2, 1)) FROM t", [["decimal(11,1)"]]),
    ("SELECT typeof(coalesce(round(i + 0.5, 0), 1)) FROM t", [["decimal(12,0)"]]),
    ("SELECT typeof(r) FROM (SELECT (i + 0.5) / 2 AS r FROM t UNION ALL SELECT 1)", [["decimal(17,6)"]] * 2),
    ("SELECT typeof(coalesce(m * 1e0, 1)) FROM t", [["double"]]),
    ("SELECT typeof(coalesce(i / 2, 1)) FROM t", [["double"]]),
    ("SELECT typeof(coalesce(sqrt(m), 1)) FROM t", [["double"]]),
    ("SELECT typeof(coalesce(-d, 1)) FROM t", [["double"]]),
])
def test_decimal_arithmetic_has_sparks_exact_precision_and_scale(session, sql, want, dialect):
    # Fifth on #4119: nested sums read sqlglot's DOUBLE, and a whole-number literal is a decimal of its own digits
    # (2 is decimal(1,0)); past 38 digits Spark keeps the whole digits and gives up scale down to 6
    assert _query(session, sql, dialect) == want


_TEXT_BESIDE = [  # Fifth and Fourth on #4119: a decimal sqlglot typed DOUBLE, beside text, a boolean or a decimal
    ("i / 2.0", "3.500000", "3.5"), ("-(i + 0.5)", "-7.5", "-7.5"), ("abs(i + 0.5)", "7.5", "7.5"),
    ("(i + 0.5) % 2", "1.5", "1.5"), ("round(i + 0.5, 0)", "8", "8.0"), ("(i + 0.5) / 2", "3.750000", "3.75"),
]


@pytest.mark.parametrize("value, spark, databricks", _TEXT_BESIDE)
def test_a_decimal_sqlglot_typed_double_beside_text_is_typed_as_spark(session, value, spark, databricks):
    sql = f"SELECT typeof(r), string(r) FROM (SELECT {value} AS r FROM t UNION ALL SELECT '1')"
    assert _query(session, sql, "spark") == [["string", spark], ["string", "1"]]
    assert _query(session, sql, "databricks") == [["double", databricks], ["double", "1.0"]]


@pytest.mark.parametrize("sql, spark, databricks", [
    ("SELECT r FROM (SELECT i / 2.0 AS r FROM t UNION ALL SELECT 'a')", [["3.500000"], ["a"]], "CAST_INVALID_INPUT"),
    ("SELECT typeof(coalesce(i / 2.0, 'x')), string(coalesce(i / 2.0, 'x')) FROM t", [["string", "3.500000"]],
     [["double", "3.5"]]),
    ("SELECT r FROM (SELECT abs(i + 0.5) AS r FROM t UNION ALL SELECT true)", "INCOMPATIBLE_COLUMN_TYPE",
     "INCOMPATIBLE_COLUMN_TYPE"),
    ("SELECT typeof(CASE WHEN i > 0 THEN i / 2.0 ELSE m END) FROM t", [["decimal(17,6)"]], [["decimal(17,6)"]]),
    ("SELECT typeof(CASE WHEN i > 0 THEN i / 2.0 ELSE 1 END) FROM t", [["decimal(17,6)"]], [["decimal(17,6)"]]),
    ("SELECT typeof(CASE WHEN i > 0 THEN i / 2.0 ELSE d END) FROM t", [["double"]], [["double"]]),
    ("SELECT typeof(coalesce(((i / 2.0) + 0.5) + 0.5, 1)) FROM t", [["decimal(19,6)"]], [["decimal(19,6)"]]),
])
def test_a_decimal_of_unknown_digits_keeps_the_text_and_boolean_rules(session, sql, spark, databricks):
    for dialect, want in (("spark", spark), ("databricks", databricks)):
        got = _query(session, sql, dialect)
        if isinstance(want, str):
            assert isinstance(got, str) and want in got, (dialect, got)
        else:
            assert got == want, dialect


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql, want", [
    # Fifth on #4119: a CASE, if or coalesce left as written, read by an outer call, keeps its own decimal type
    (("SELECT typeof(coalesce(CASE WHEN i > 0 THEN i / 7.0 ELSE m END, 1)), "
     "string(coalesce(CASE WHEN i > 0 THEN i / 7.0 ELSE m END, 1)) FROM t"), [["decimal(17,6)", "1.000000"]]),
    ("SELECT typeof(coalesce(if(i > 0, i / 7.0, m), 1)), string(coalesce(if(i > 0, i / 7.0, m), 1)) FROM t",
     [["decimal(17,6)", "1.000000"]]),
    ("SELECT typeof(coalesce(coalesce(i / 7.0, m), 1)), string(coalesce(coalesce(i / 7.0, m), 1)) FROM t",
     [["decimal(17,6)", "1.000000"]]),
    (("SELECT typeof(coalesce(CASE WHEN i > 0 THEN i / 7.0 ELSE d END, 1)), "
     "string(coalesce(CASE WHEN i > 0 THEN i / 7.0 ELSE d END, 1)) FROM t"), [["double", "1.0"]]),
    ("SELECT typeof(coalesce(greatest(i / 7.0, m), 1)) FROM t", [["decimal(17,6)"]]),
    # division, remainder, round, floor and ceil of decimals: Spark's DecimalPrecision and RoundBase
    ("SELECT typeof(coalesce(m / 3, 1)), typeof(coalesce(m / m, 1)), typeof(coalesce(m / 0.25, 1)) FROM t",
     [["decimal(16,6)", "decimal(23,13)", "decimal(16,6)"]]),
    ("SELECT typeof(coalesce(CAST(m AS DECIMAL(38,10)) / 3, 1)), typeof(coalesce(m / CAST(i AS BIGINT), 1)) FROM t",
     [["decimal(38,10)", "decimal(33,23)"]]),
    ("SELECT typeof(coalesce(m % 3, 1)), typeof(coalesce(-(m / 3), 1)), typeof(coalesce(abs(m / 3), 1)) FROM t",
     [["decimal(12,2)", "decimal(16,6)", "decimal(16,6)"]]),
    (("SELECT typeof(coalesce(round(m, 1), 1)), typeof(coalesce(round(m / 3, 2), 1)), "
     "typeof(coalesce(floor(m), 1)), typeof(coalesce(ceil(m / 3), 1)) FROM t"),
     [["decimal(11,1)", "decimal(12,2)", "decimal(10,0)", "decimal(10,0)"]]),
    # a call's values inside -x, abs or a division (the typed copy marks them with whole numbers, not kinds)
    ("SELECT typeof(coalesce(abs(coalesce(m, 1)), 2)) FROM t", [["decimal(12,2)"]]),
    ("SELECT typeof(coalesce(CASE WHEN i > 0 THEN m ELSE 1 END / 2, 1)) FROM t", [["decimal(16,6)"]]),
    ("SELECT typeof(coalesce(-(if(i > 0, m, 1)), 2)) FROM t", [["decimal(12,2)"]]),
    # Fifth's nits: a negative literal in parentheses keeps the column's digits; 32 parenthesized sums reach 38
    ("SELECT typeof(coalesce((i + 0.5) * -(2), 1)) FROM t", [["decimal(23,1)"]]),
    ("SELECT typeof(coalesce(" + "(" * 32 + "i" + " + 0.5)" * 32 + ", 1)) FROM t", [["decimal(38,1)"]]),
    # sqlglot gives sum(m) m's own type, where Spark adds 10 digits: left as written
    ("SELECT typeof(coalesce(sum(m) / 2, 1)) FROM t", [["decimal(24,6)"]]),
])
def test_decimal_division_and_rounding_have_sparks_types(session, sql, want, dialect):
    assert _query(session, sql, dialect) == want


@pytest.mark.parametrize("dialect, want", [("spark", [["2.6457513110645907"], ["1"]]),
                                           ("databricks", [["2.6457513110645907"], ["1.0"]])])
def test_a_double_function_beside_text_keeps_sparks_types(session, dialect, want):
    # sqrt is a double to Spark: Databricks casts '1' to it, Spark SQL makes the double text
    assert _query(session, "SELECT string(r) FROM (SELECT sqrt(i) AS r FROM t UNION ALL SELECT '1')", dialect) == want


@pytest.mark.parametrize("sql, want", [
    ("SELECT typeof(r) FROM (SELECT array('2024-01-05') AS r UNION ALL SELECT array(dt) FROM t)",
     [["array<date>"]] * 2),
    ("SELECT typeof(r) FROM (SELECT array('true') AS r UNION ALL SELECT array(true))", [["array<boolean>"]] * 2),
    ("SELECT string(r) FROM (SELECT array('true') AS r UNION ALL SELECT array(true))", [["[true]"]] * 2),
    (("SELECT typeof(r) FROM (SELECT array('2024-01-05 10:00:00') AS r UNION ALL SELECT array(CAST(dt AS TIMESTAMP)) "
     "FROM t)"), [["array<timestamp>"]] * 2),
    (("SELECT string(r) FROM (SELECT array('2024-01-05 10:00:00') AS r UNION ALL SELECT array(CAST(dt AS TIMESTAMP)) "
     "FROM t)"), [["[2024-01-05 10:00:00]"], ["[2024-01-02 00:00:00]"]]),
])
def test_databricks_an_array_of_text_takes_a_date_timestamp_or_boolean_element_type(session, sql, want):
    assert _query(session, sql, "databricks") == want


@pytest.mark.parametrize("sql", [
    "SELECT r FROM (SELECT array('x') AS r UNION ALL SELECT array(true))",
    "SELECT r FROM (SELECT array('x') AS r UNION ALL SELECT array(dt) FROM t)",
])
def test_databricks_text_that_is_no_date_or_boolean_stops_in_an_array(session, sql):
    _stops(_query(session, sql, "databricks"), "CAST_INVALID_INPUT")


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("level", ["({e} / 2)", "CASE WHEN i > 0 THEN {e} / 7 ELSE 0.5 END", "abs(({e} / 2.5) % 1.5)",
                                   "ceil(-({e} / 3))", "coalesce(ceil(-({e} / 3)), 1)"])
def test_typing_nested_division_grows_linearly(session, monkeypatch, level, dialect):
    # Security and Fourth on #4119: each level of (e / 2) worked its operands out twice (2x per level on Databricks, whose
    # divisor check is a CASE); a typed copy's node keeps its kind, so the work grows with the query's size
    from fabric_desktop import spark_branch_types
    calls = {"n": 0}
    kind_of = spark_branch_types._kind_of

    def counted(node, copies):
        calls["n"] += 1
        return kind_of(node, copies)

    monkeypatch.setattr(spark_branch_types, "_kind_of", counted)
    counts = []
    for depth in (6, 12):
        expression = "i"
        for _ in range(depth):
            expression = level.format(e=expression)
        calls["n"] = 0
        _query(session, f"SELECT {expression} AS r FROM t UNION ALL SELECT 'x'", dialect)
        counts.append(calls["n"])
    assert 0 < counts[1] <= 2.5 * counts[0], counts


@pytest.mark.parametrize("sql", ["SELECT (dt - dt) AS r FROM t UNION ALL SELECT 'x'",
                                 "SELECT ((dt - dt)) AS r FROM t UNION ALL SELECT 'x'"])
def test_a_date_difference_in_parentheses_beside_text_is_spark_s_text(session, sql):
    # Spark 3.5: struct<r:string> ["INTERVAL '0' DAY", 'x'], as without the parentheses. It was '0' before WR-1364.
    assert _query(session, sql, "spark") == [["INTERVAL '0' DAY"], ["x"]]


def test_databricks_stops_on_a_date_difference_in_parentheses_beside_text(session):
    # Spark 3.5 with ANSI on: [INCOMPATIBLE_COLUMN_TYPE]. It was CAST_INVALID_INPUT before WR-1364.
    answer = _query(session, "SELECT (dt - dt) AS r FROM t UNION ALL SELECT 'x'", "databricks")
    assert answer.startswith("error:") and "INCOMPATIBLE_COLUMN_TYPE" in answer
