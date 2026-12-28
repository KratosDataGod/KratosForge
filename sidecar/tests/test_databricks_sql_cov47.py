"""Databricks SQL cells on this PC (databricks_builtins_sql.py): statements the main tests don't walk. USE CATALOG
with more than one name and USE with three are syntax errors, as on Databricks; an identity column takes whole
numbers only, and a negative START WITH counts up by its INCREMENT BY; ALTER TABLE ... ADD COLUMNS adds each column
in order; and an ALTER TABLE with two actions is left whole, so the table isn't half changed."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture()
def cell():
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", "databricks"))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    run("CREATE TABLE t (id INT, name STRING); INSERT INTO t VALUES (1, 'a')")
    yield run
    session.close()


@pytest.mark.parametrize("code, why", [
    ("USE CATALOG main.default", "USE CATALOG takes one catalog name."),
    ("USE main.default.x", "a schema is named as schema or catalog.schema."),
    ("USE SCHEMA main.default.x", "a schema is named as schema or catalog.schema."),
])
def test_use_with_too_many_names_is_a_syntax_error(cell, code, why):
    assert cell(code) == f"error: [PARSE_SYNTAX_ERROR] {code}: {why}"
    assert cell("SELECT current_schema()") == [["default"]], "the current schema doesn't change"


@pytest.mark.parametrize("start, step", [("1.5", "1"), ("1", "0.5"), ("'1'", "1")])
def test_an_identity_column_takes_whole_numbers_only(cell, start, step):
    answer = cell(f"CREATE TABLE g (id BIGINT GENERATED ALWAYS AS IDENTITY (START WITH {start} INCREMENT BY {step}), v INT)")
    assert answer == ("error: This identity column can't run on this PC the way it runs in Databricks, because its START "
                      "WITH and INCREMENT BY must be whole numbers, so nothing ran. Run the cell on a Databricks SQL "
                      "warehouse, or write them as whole numbers.")
    assert cell("SELECT count(*) FROM information_schema.tables WHERE table_name = 'g'") == [[0]], "no table was made"


def test_a_negative_start_counts_up_by_its_increment(cell):
    assert cell("CREATE TABLE g (id BIGINT GENERATED ALWAYS AS IDENTITY (START WITH -5 INCREMENT BY 2), v INT)") == []
    cell("INSERT INTO g (v) VALUES (1), (2), (3)")
    assert cell("SELECT id, v FROM g ORDER BY v") == [[-5, 1], [-3, 2], [-1, 3]]


def test_add_columns_adds_each_in_order(cell):
    assert cell("ALTER TABLE t ADD COLUMNS (c INT, d STRING)") == []
    assert cell("SELECT * FROM t") == [[1, "a", None, None]]
    assert [r[0] for r in cell("DESCRIBE TABLE t")] == ["id", "name", "c", "d"]


def test_an_alter_with_two_actions_is_left_whole_and_changes_nothing(cell):
    assert cell("ALTER TABLE t ADD COLUMN a INT, ADD COLUMN b INT").startswith("error: ")
    assert [r[0] for r in cell("DESCRIBE TABLE t")] == ["id", "name"], "not half added"
