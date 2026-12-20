"""Databricks SQL's FLOAT widening (WR-982..985, databricks_builtins_sql.ansi_float_widening): what the main tests
don't check. A FLOAT next to a whole number widens to a DOUBLE and the column keeps the name DuckDB gave it as
written, not the CAST's; an alias stays; pmod widens like %; nullif compares as a DOUBLE and gives back its FLOAT."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

F = 0.30000000447034836  # CAST(0.1 AS FLOAT) * 3 as a DOUBLE, as Databricks answers it
TENTH = 0.10000000149011612  # CAST(0.1 AS FLOAT) read as a DOUBLE


@pytest.fixture()
def cell():
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", "databricks"))
        output = result.outputs[-1] if result.outputs else {}
        assert result.status == "ok", output
        return output.get("columns"), output.get("rows")
    run("CREATE TABLE t (f FLOAT, i INT); INSERT INTO t VALUES (0.1, 3)")
    yield run
    session.close()


@pytest.mark.parametrize("code, names, row", [
    ("SELECT f * 3 FROM t", ["(f * 3)"], [F]),
    ("SELECT f * i, f + 1 FROM t", ["(f * i)", "(f + 1)"], [F, 1.1000000014901161]),
    ("SELECT f * 3 AS x FROM t", ["x"], [F]),
])
def test_a_widened_float_keeps_its_columns_name(cell, code, names, row):
    assert cell(code) == (names, [row])


def test_pmod_of_a_float_and_a_whole_number_is_a_double(cell):
    assert cell("SELECT pmod(f, 2) FROM t") == (["pmod(f, 2)"], [[TENTH]])


def test_nullif_compares_as_a_double_and_gives_back_its_float(cell):
    # CAST(0.1 AS FLOAT) isn't the double 0.1, so nothing is nulled; the value given back is the FLOAT
    assert cell("SELECT nullif(f, 0.1D) FROM t") == (["nullif(f, 0.1)"], [[TENTH]])
    assert cell("SELECT typeof(nullif(f, 0.1D)), typeof(f * 3) FROM t")[1] == [["float", "double"]]
    assert cell("SELECT nullif(f, CAST(0.1 AS FLOAT)) FROM t")[1] == [[None]]


def test_a_star_select_is_widened_too_and_keeps_the_tables_names(cell):
    assert cell("SELECT *, f * 3 FROM t")[1] == [[TENTH, 3, F]]
