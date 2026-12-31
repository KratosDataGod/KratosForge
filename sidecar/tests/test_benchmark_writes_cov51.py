"""benchmark.writes and parameter_values (WR-831): the values that don't say which tables a TPC-H notebook
writes give None, so side by side asks as it does for code it can't read, never an empty list of tables."""
import pytest

from fabric_desktop import benchmark
from fabric_desktop.benchmark import BENCHMARK_NOTEBOOK, DATA_NOTEBOOK


@pytest.mark.parametrize("name, values", [
    (DATA_NOTEBOOK, {"TABLES": ["nation"]}),                       # no schema
    (DATA_NOTEBOOK, {"schema": "tpch"}),                           # no TABLES
    (DATA_NOTEBOOK, {"schema": "tpch", "TABLES": "nation"}),       # TABLES not a list
    (BENCHMARK_NOTEBOOK, {"queries": [1]}),                        # no output_schema
    (BENCHMARK_NOTEBOOK, {"output_schema": "bench"}),              # no queries
    (BENCHMARK_NOTEBOOK, {"output_schema": "bench", "queries": 6}),
    (DATA_NOTEBOOK, {"schema": "dbo", "TABLES": ["nation"]}),      # leaves the benchmark's own schemas
    ("Sales load", {"schema": "tpch", "TABLES": ["nation"]}),      # not a benchmark notebook
])
def test_values_that_dont_say_give_none(name, values):
    assert benchmark.writes(name, values) is None


def test_a_table_or_query_named_twice_is_listed_once_in_order():
    assert benchmark.writes(DATA_NOTEBOOK, {"schema": "tpch", "TABLES": ["region", "nation", "region"]}) == [
        "tpch.nation", "tpch.region"]
    assert benchmark.writes(BENCHMARK_NOTEBOOK, {"output_schema": "bench", "queries": [12, 3, 12]}) == [
        "bench.q03", "bench.q12"]


def test_parameter_values_need_the_parameter_cell():
    data = [c for c in benchmark.notebooks()[DATA_NOTEBOOK] if c["type"] == "code"]
    at = next(i for i, c in enumerate(data) if "parameters" in ((c.get("meta") or {}).get("tags") or []))
    assert benchmark.parameter_values(DATA_NOTEBOOK, data[:at]) is None, "fewer code cells than the benchmark's"
    assert benchmark.parameter_values(DATA_NOTEBOOK, []) is None
    assert benchmark.parameter_values("Sales load", data) is None, "not a benchmark: no parameter cell to read"
    got = benchmark.parameter_values(DATA_NOTEBOOK, data)
    assert got is not None and got["schema"].lower().startswith("tpch") and set(got["TABLES"]) == set(benchmark.TABLES)
