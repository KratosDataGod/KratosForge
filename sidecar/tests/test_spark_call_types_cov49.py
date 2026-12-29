"""spark_branch_types lines merged with #4039 (WR-933) that no test reached (WR-1017): in Databricks SQL (ANSI on) a
call whose values have no one Spark type is left to spark_coercion, which stops it with Spark's own error class,
as Spark SQL (ANSI off) already did."""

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


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize("code, call", [
    ("SELECT coalesce(1, array(1))", "coalesce()"),
    ("SELECT nvl(1, array(1))", "coalesce()"),
    ("SELECT if(true, 1, array(1))", "if()"),
    ("SELECT CASE WHEN true THEN 1 ELSE array(1) END", "CASE"),
])
def test_a_number_and_an_array_have_no_one_type_in_either_dialect(session, code, call, dialect):
    answer = run(session, code, dialect)
    assert answer == (f"error: {call} can't take int and array<int> values together, because Spark finds no one "
                      "type for them, so nothing ran. Spark stops on it too ([DATATYPE_MISMATCH.DATA_DIFF_TYPES]). "
                      "Cast the values to one type first, such as CAST(value AS STRING)."), answer


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
def test_values_with_one_type_still_run(session, dialect):
    assert run(session, "SELECT coalesce(NULL, 2L), if(false, 1, 2.5D)", dialect) == [[2, 2.5]]
