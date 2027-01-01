"""WR-397: explode_outer and posexplode_outer of a map a call builds (map_concat) give Spark's key and value rows.

map_concat is rewritten (its repeated-key stop) before the outer generators are marked, and the rewrite didn't keep
the mark on the generator's argument, so the map form was never written and DuckDB stopped with its length(MAP)
binder error. spark_complex._put now carries that mark. Answers are Spark 3.5.5's, with ANSI off (Spark SQL) and on
(Databricks SQL); rows are compared sorted, as neither orders them."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

VIEW = ("CREATE OR REPLACE TEMP VIEW u AS SELECT * FROM VALUES (1, map('a', 1, 'b', 2)), "
        "(2, CAST(NULL AS MAP<STRING, INT>)) AS v(id, m)")


@pytest.fixture(scope="module", params=["spark", "databricks"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    assert session.execute(CellRequest(VIEW, "sql", request.param)).status == "ok"

    def answer(text: str) -> object:
        result = session.execute(CellRequest(text, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue"))
        return sorted(str(list(row)) for row in output.get("rows"))
    answer.dialect = request.param  # type: ignore[attr-defined]
    yield answer
    session.close()


@pytest.mark.parametrize(("query", "want"), [
    ("SELECT id, explode_outer(map_concat(m, map('y', 1))) FROM u",
     ["[1, 'a', 1]", "[1, 'b', 2]", "[1, 'y', 1]", "[2, None, None]"]),
    ("SELECT id, posexplode_outer(map_concat(m, map('y', 1))) FROM u",
     ["[1, 0, 'a', 1]", "[1, 1, 'b', 2]", "[1, 2, 'y', 1]", "[2, None, None, None]"]),
    ("SELECT id, explode_outer(map_filter(map_concat(m, map('y', 1)), (k, v) -> v > 1)) FROM u",
     ["[1, 'b', 2]", "[2, None, None]"]),
    ("SELECT id, explode_outer(map_zip_with(m, map('a', 5), (k, v1, v2) -> v2)) FROM u",
     ["[1, 'a', 5]", "[1, 'b', None]", "[2, None, None]"]),
    ("SELECT id, explode_outer(transform_values(m, (k, v) -> v * 10)) FROM u",
     ["[1, 'a', 10]", "[1, 'b', 20]", "[2, None, None]"]),
    ("SELECT id, k, v FROM u LATERAL VIEW OUTER explode(map_concat(m, map('y', 1))) t AS k, v",
     ["[1, 'a', 1]", "[1, 'b', 2]", "[1, 'y', 1]", "[2, None, None]"]),
])
def test_an_outer_generator_of_a_built_map_answers_as_in_spark(run, query, want):
    assert run(query) == want


def test_a_size_inside_the_built_map_is_the_dialect_s(run):
    null_size = "None" if run.dialect == "databricks" else "-1"  # Spark SQL's legacy size of NULL
    got = run("SELECT id, explode_outer(map_concat(map('x', size(m)), map('y', 1))) FROM u")
    assert got == sorted(["[1, 'x', 2]", "[1, 'y', 1]", f"[2, 'x', {null_size}]", "[2, 'y', 1]"]), got


def test_a_repeated_key_still_stops(run):
    got = run("SELECT id, explode_outer(map_concat(m, map('a', 1))) FROM u")
    assert "DUPLICATED_MAP_KEY" in str(got), got
