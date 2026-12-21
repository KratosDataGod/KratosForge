"""WR-372: size and cardinality of a NULL array or map are NULL in Databricks SQL, where ANSI mode is on, and -1 in Spark
SQL with ANSI off (spark.sql.legacy.sizeOfNull), as Apache Spark 3.5.5 answers each. The Databricks cell gave -1."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    run.dialect = request.param  # type: ignore[attr-defined]
    assert not str(run("CREATE TABLE q (a ARRAY<INT>, m MAP<STRING, INT>); INSERT INTO q VALUES "
                       "(array(1, 2), map('a', 1)), (NULL, NULL)")).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("code, given, null", [
    ("SELECT size(a), size(m), cardinality(a), cardinality(m) FROM q", [2, 1, 2, 1], [None] * 4),
    ("SELECT size(NULL)", None, [None]),
    ("SELECT size(CAST(NULL AS MAP<STRING, INT>))", None, [None]),
    ("SELECT size(map('a', rand()))", None, [1]),  # a map literal, never NULL
    ("SELECT size(array())", None, [0]),
    ("SELECT array_size(a) FROM q", [2], [None]),  # NULL in both, as before
])
def test_size_of_null_is_null_with_ansi_on_and_minus_1_with_it_off(run, code, given, null):
    got = run(code)
    want_null = null if run.dialect == "databricks" or code.startswith("SELECT array_size") or null in ([1], [0]) \
        else [-1] * len(null)
    assert got == ([given] if given is not None else []) + [want_null], got
