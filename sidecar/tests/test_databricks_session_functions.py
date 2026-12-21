"""Databricks' session functions in a Databricks SQL cell on this PC (WR-327): current_user(), user(),
session_user() and version() are refused by name, as in a Spark SQL or Snowflake cell, since DuckDB would
answer for itself ('duckdb', its own version). current_catalog() keeps the session's catalog, main.

https://docs.databricks.com/aws/en/sql/language-manual/functions/current_user,
https://docs.databricks.com/aws/en/sql/language-manual/functions/version"""

from __future__ import annotations

import pytest

from fabric_desktop import databricks_builtins_sql, databricks_coverage
from fabric_desktop import notebook  # noqa: F401  # imported first: it sets MPLBACKEND, which a refused CTAS's path loads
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
    yield run
    session.close()


@pytest.mark.parametrize("code, name", [
    ("SELECT current_user()", "current_user"), ("SELECT current_user", "current_user"),
    ("SELECT CURRENT_USER()", "current_user"), ("SELECT user()", "user"), ("SELECT session_user()", "session_user"),
    ("SELECT session_user", "session_user"), ("SELECT version()", "version"),
    ("SELECT upper(current_user())", "current_user"),
    ("SELECT id FROM VALUES (1) t(id) WHERE current_user() = 'a@b.com'", "current_user"),
    ("CREATE TABLE owned AS SELECT 1 AS id, current_user() AS owner", "current_user"),
])
def test_the_session_functions_are_refused_by_name(cell, code, name):
    said = cell(code)
    assert said.startswith(f"error: {name}() can't run on this PC the way it runs in Databricks, so nothing ran")
    assert "Databricks SQL warehouse" in said


def test_nothing_ran_when_refused(cell):
    cell("CREATE TABLE owned AS SELECT 1 AS id, current_user() AS owner")
    assert cell("SELECT count(*) FROM information_schema.tables WHERE table_name = 'owned'") == [[0]]


@pytest.mark.parametrize("code, rows", [
    ("SELECT 1 AS user", [[1]]),  # a column named user is a name, not the function
    ("SELECT id AS current_user_id FROM VALUES (7) t(id)", [[7]]),
    ("SELECT 'version()'", [["version()"]]),
    ("SELECT current_catalog()", [["main"]]),
])
def test_lookalikes_and_current_catalog_still_run(cell, code, rows):
    assert cell(code) == rows


def test_the_refused_names_match_spark_sqls():
    from fabric_desktop import sql
    assert set(databricks_builtins_sql._SESSION_REFUSED) == set(sql._SESSION_REFUSED)


@pytest.fixture(scope="module")
def rows():
    return databricks_coverage.coverage()


def test_every_function_that_differs_carries_a_recorded_reason(rows):
    differs = [r["name"] for r in rows if r["status"] == "differs"]
    unexplained = [n for n in differs if "stays" not in databricks_coverage.DATABRICKS_CHECKS.get(n, {})]
    assert unexplained == [], "give Databricks' value, refuse it by name, or add a 'stays' reason"
    stays = {r["name"]: r["note"] for r in rows if r["status"] == "differs"}
    assert stays == {"current_catalog": databricks_coverage.DATABRICKS_CHECKS["current_catalog"]["stays"]}


def test_a_stays_reason_is_only_kept_while_the_function_differs(rows):
    status = {r["name"]: r["status"] for r in rows}
    stale = [n for n, c in databricks_coverage.DATABRICKS_CHECKS.items() if "stays" in c and status[n] != "differs"]
    assert stale == []


@pytest.mark.parametrize("name", ["current_user", "user", "session_user", "version"])
def test_the_coverage_list_shows_them_refused(rows, name):
    row = next(r for r in rows if r["name"] == name)
    assert row["status"] == "refused" and "here it would" in row["note"]
