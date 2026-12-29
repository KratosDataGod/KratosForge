"""WR-385: a table column named like one of this PC's own lambda variables (kf_once, kf_p, kf_z, kf_i) no longer
changes an answer. DuckDB bound the column before the lambda variable in kf_once.kf_a and in a struct literal,
so a column named kf_once broke every read-once rewrite with a binder error, and a struct column named kf_p was
read in place of map_filter's entries. The variables are now written "=once" for kf_once, a name no Spark or Delta
column has unquoted, and their fields as "=once".kf_a. Answers match Spark 3.5.5."""

from __future__ import annotations

import re

import pytest

from fabric_desktop import sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

# columns named as this PC's lambda variables, each shaped so a wrong binding reads it: kf_p has the fields
# map_filter's entries have, kf_z the fields zip_with's pair has, kf_once the field a read-once part has
TABLE = ("CREATE TABLE t AS SELECT named_struct('key', 99, 'value', 'z') AS kf_p, "
         "named_struct('a', array(9), 'b', array(9)) AS kf_z, named_struct('kf_a', array(8, 8, 8, 8)) AS kf_once, "
         "7 AS kf_i, array(1, 2) AS a")

CASES = [
    ("SELECT map_filter(map(1, 'a', 2, 'b'), (k, v) -> k > 1) FROM t", [[[(2, "b")]]]),
    ("SELECT zip_with(a, array(5, 6), (x, y) -> x + y) FROM t", [[[6, 8]]]),
    ("SELECT transform_values(map(1, 'a'), (k, v) -> upper(v)) FROM t", [[[(1, "A")]]]),
    ("SELECT size(array(size(a))) FROM t", [[1]]),
    ("SELECT array_position(array(array_position(a, 2)), 2) FROM t", [[1]]),
    ("SELECT element_at(a, CAST(rand() AS INT) + 1) FROM t", [[1]]),
    ("SELECT sequence(1, 5, 2) FROM t", [[[1, 3, 5]]]),
    ("SELECT kf_once.kf_a[0], kf_p.key, kf_i FROM t", [[8, 99, 7]]),
]


@pytest.fixture(scope="module", params=["spark", "databricks"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    made = session.execute(CellRequest(TABLE, "sql", request.param))
    assert made.status == "ok", made.outputs

    def answer(text: str) -> list:
        result, _ = session._run_cell(CellRequest(text, "sql", request.param))
        assert result is not None
        return [list(row.values()) for row in result.to_pylist()]
    yield answer
    session.close()


@pytest.mark.parametrize(("query", "rows"), CASES, ids=[c[0] for c in CASES])
def test_a_column_named_as_a_lambda_variable_changes_no_answer(run, query, rows):
    assert run(query) == rows


def test_this_pcs_lambda_variables_are_written_in_brackets_and_their_fields_by_name():
    written = sql.duckdb_sql(sql.parse("SELECT size(array(size(a))), map_filter(m, (k, v) -> k > 1) FROM t",
                                       "spark")[0])
    assert '"=once"' in written and '"=p".key' in written
    assert not re.search(r"(?<![\"(\w'])_*kf_(once|p)\b(?!['\"])", written), written


def test_a_users_own_lambda_variable_and_column_keep_their_names():
    written = sql.duckdb_sql(sql.parse("SELECT transform(a, x -> x + kf_i), kf_once FROM t", "spark")[0])
    assert "kf_i" in written and '"=i"' not in written and '"=once"' not in written
