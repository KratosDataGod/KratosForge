"""Databricks SQL on this PC (databricks_builtins_sql): cases the batch 577 mutation run showed no test in
its set pinned (docs/quality/mutation/batch-577.md). Each runs in a DuckDB session of its own."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(autouse=True)
def _own_app_data(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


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


def test_time_from_micros_takes_counts_up_to_the_last_microsecond_of_the_day(cell):
    assert cell("SELECT time_from_micros(86399999999) AS t") == [["23:59:59.999999"]]
    assert cell("SELECT time_from_micros(86400000000) AS t").endswith(
        "time_from_micros() takes a count from 0 to under 86400000000 since midnight, as in Databricks")


@pytest.mark.parametrize(("low", "high"), [("1.5", "10.25"), ("10.25", "1.5")])
def test_uniform_of_two_decimals_has_the_type_of_the_one_with_more_digits_on_both_sides(cell, low, high):
    assert cell(f"SELECT typeof(uniform({low}, {high})) AS t") == [["decimal(4,2)"]]


@pytest.mark.parametrize("name", ["localtime", "current_time"])
def test_a_precision_out_of_range_names_the_function_it_was_given_to(cell, name):
    assert cell(f"SELECT {name}(7)") == (f"error: {name}() takes a precision from 0 to 6, an INTEGER literal, "
                                         "as in Databricks, not 7.")


@pytest.mark.parametrize(("bounds", "kind"), [
    ("10.5, 1.25", "decimal(3,2)"),   # DECIMAL(3,1) and DECIMAL(3,2): the second keeps more digits after the point
    ("CAST(1 AS DECIMAL(5)), CAST(2 AS DECIMAL(6, 3))", "decimal(6,3)"),   # DECIMAL(5) has scale 0
    ("CAST(1 AS DECIMAL(6, 3)), CAST(2 AS DECIMAL(5))", "decimal(5,0)"),
])
def test_uniform_of_decimals_reads_each_bounds_precision_and_scale(cell, bounds, kind):
    assert cell(f"SELECT typeof(uniform({bounds})) AS t") == [[kind]]


@pytest.mark.parametrize(("call", "words"), [("try_make_interval()", "try_make_interval() takes 1 or 7 arguments"),
                                             ("counter_diff() OVER (ORDER BY 1)", "counter_diff() takes 1 or 2 arguments")])
def test_a_call_with_no_arguments_is_refused_by_name(cell, call, words):
    assert cell(f"SELECT {call} AS t") == f"error: {words} in Databricks, not 0."


@pytest.mark.parametrize(("call", "ending"), [
    ("theta_sketch_agg(1)", "Run the cell on a Databricks SQL warehouse, or use approx_count_distinct."),
    ("tuple_sketch_agg_double(1, 1.0)", "Run the cell on a Databricks SQL warehouse, or use approx_count_distinct."),
    ("kll_sketch_agg_bigint(1)", "Run the cell on a Databricks SQL warehouse, or use percentile_approx."),
    ("approx_top_k_accumulate(1)", "whose bytes this PC can't make the same way. Run the cell on a Databricks SQL warehouse."),
])
def test_a_sketch_function_is_refused_with_the_function_to_use_instead(cell, call, ending):
    out = cell(f"SELECT {call} AS t")
    assert out.startswith("error: ") and out.endswith(ending)


def test_an_insert_without_a_column_list_gives_every_column_even_from_a_select(cell):
    assert cell("CREATE TABLE t (id BIGINT GENERATED ALWAYS AS IDENTITY, v INT)") == []
    assert cell("INSERT INTO t SELECT 5 AS x, 7 AS v").startswith(
        "error: A write that gives id a value can't run on this PC the way it runs in Databricks")


def test_an_ip_function_of_a_string_cast_answers_a_string(cell):
    assert cell("SELECT ip_network(CAST('10.1.2.3/8' AS STRING)) AS n, "
                "typeof(ip_network(CAST('10.1.2.3/8' AS STRING))) AS t") == [["10.0.0.0", "string"]]


def test_a_merge_with_only_when_not_matched_may_match_one_target_row_twice(cell):
    cell("CREATE TABLE tt (id INT); INSERT INTO tt VALUES (1)")
    cell("CREATE TABLE src (id INT, w INT); INSERT INTO src VALUES (1, 1), (1, 2), (2, 3)")
    assert cell("MERGE INTO tt USING src ON tt.id = src.id WHEN NOT MATCHED THEN INSERT (id) VALUES (src.id)") == [[1]]
    assert cell("SELECT id FROM tt ORDER BY id") == [[1], [2]]


@pytest.mark.parametrize(("table", "kind"), [("system.billing.usage", "system is a catalog of this PC's own engine"),
                                             ("other.information_schema.tables", "other is a Unity Catalog catalog")])
def test_only_the_system_catalogs_information_schema_is_the_sessions_own(cell, table, kind):
    out = cell(f"SELECT * FROM {table}")
    assert out.startswith(f"error: A table in the catalog {table.split('.')[0]} can't run on this PC") and kind in out


def test_use_schema_with_the_session_catalog_in_front_switches_schema(cell):
    assert cell("USE SCHEMA main.default") == []
    assert cell("SELECT current_schema() AS s") == [["default"]]
    assert cell("USE main.sales").startswith("error: [SCHEMA_NOT_FOUND] The schema `main`.`sales` cannot be found.")
