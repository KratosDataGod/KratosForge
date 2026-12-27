"""WR-396: array_contains, array_position and array_remove take the tightest common type of the array's elements
and the value in Spark 3.5.5 whether ANSI is on or off, and stop with DATATYPE_MISMATCH.ARRAY_FUNCTION_DIFF_TYPES
when there is none (a decimal array and an int, an int array and text). A Spark SQL cell refused these already;
a Databricks SQL cell (ANSI on) answered them, array_remove(array(1.5, 2.0, 1.0), 1) as [1.5, 2.0]. Databricks'
other calls keep ANSI's rules. Answers are PySpark 3.5.5's with spark.sql.ansi.enabled true."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def run():
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", "databricks"))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run("CREATE TABLE t AS SELECT array(1.5, 2.0, 1.0) d, array(1, 2) i, 1 n")).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("code", [
    "array_remove(array(1.5, 2.0, 1.0), 1)",
    "array_remove(d, n)",
    "array_position(array(1.5, 2.0), 2)",
    "array_remove(array(1, 2), 1.0)",
    "array_remove(array('a'), 1)",
    "array_contains(array(1, 2), '1')",
    "array_contains(i, '1')",
    "array_position(array(CAST(1 AS DECIMAL(3,1))), CAST(1 AS DECIMAL(4,2)))",
])
def test_no_common_type_stops_as_in_databricks(run, code):
    got = run(f"SELECT {code} FROM t")
    assert str(got).startswith("error") and "ARRAY_FUNCTION_DIFF_TYPES" in str(got), got


@pytest.mark.parametrize("code, want", [
    ("array_contains(array(1.5, 2.0), 2)", True),  # array_contains finds a common type for a decimal and an int
    ("array_remove(array(1, 2), 1L)", "[2]"),
    ("array_remove(array(1.5D), 1)", "[1.5]"),
    ("array_remove(array(DATE'2024-01-01'), TIMESTAMP'2024-01-01 00:00:00')", "[]"),
    ("array_remove(array(1, 2, NULL), NULL)", None),
    ("array_position(i, 2)", 2),
])
def test_a_common_type_answers_as_in_databricks(run, code, want):
    rows = run(f"SELECT {code} FROM t")
    assert rows is not None and len(rows) == 1 and rows[0][0] == want, rows



def test_a_typed_call_beside_others_with_columns(run):
    # a column in a call left to ANSI's rules (coalesce) is typed only where the array call needs it: typing
    # every marked call stopped with a KeyError (seen merged with WR-386)
    assert run("SELECT array_remove(i, n), coalesce(n, 2) FROM t") == [["[2]", 1]]
    assert run("SELECT array_position(i, n), array(n, 1.5) FROM t")[0][0] == 1


@pytest.mark.parametrize("code", [
    "array_except(array(1.5, 2.0), array(1, 2))",
    "array_intersect(array(1.5), array(1))",
    "array_union(array(1.5), array(1))",
    "arrays_overlap(array(1.5, 2.0), array(2, 3))",
    "array_union(array('a'), i)",
])
def test_two_arrays_with_no_common_type_stop_as_in_databricks(run, code):
    got = run(f"SELECT {code} FROM t")
    assert str(got).startswith("error") and "BINARY_ARRAY_DIFF_TYPES" in str(got), got


@pytest.mark.parametrize("code, want", [
    ("array_except(array(1L), array(1))", "[]"),  # bigint and int: a common type
    ("arrays_overlap(i, array(2L, 3L))", True),
    # Fifth on #3982: calls left to ANSI's rules keep Databricks' answers, not Spark SQL's
    ("array(DATE'2024-01-01', '2024-01-02')", "[datetime.date(2024, 1, 1), datetime.date(2024, 1, 2)]"),
    ("coalesce(1, '2')", 1),
])
def test_two_arrays_or_ansi_calls_answer_as_in_databricks(run, code, want):
    rows = run(f"SELECT {code} FROM t")
    assert rows is not None and len(rows) == 1 and rows[0][0] == want, rows


def test_a_map_s_text_key_after_an_int_key_stops_as_in_databricks(run):
    got = run("SELECT map(1, 'a', 'b', 'c') FROM t")  # ANSI's cast, not Spark SQL's DATA_DIFF_TYPES
    assert str(got).startswith("error") and "CAST_INVALID_INPUT" in str(got), got
