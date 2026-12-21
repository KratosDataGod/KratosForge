"""Side by side runs only the TPC-H benchmark notebooks (PB-076), recognised by their code as well as
their name (benchmark.is_benchmark): a notebook renamed to a benchmark's name, or a benchmark whose code
was changed, is refused before anything is saved, signed in or run. Only the parameter values may
change, as plain values of the same kind, with the tables among the benchmark's and the queries among the 22."""

from __future__ import annotations

import copy

import pytest

from fabric_desktop import benchmark
from fabric_desktop.benchmark import BENCHMARK_NOTEBOOK, DATA_NOTEBOOK, is_benchmark
from fabric_desktop.side_by_side_service import BENCHMARK_ONLY
from test_side_by_side_edges import LAKEHOUSE, Starter


def cells(name):
    return copy.deepcopy(benchmark.notebooks()[name])


def params_at(cs):
    return next(i for i, c in enumerate(cs) if "parameters" in ((c.get("meta") or {}).get("tags") or []))


@pytest.mark.parametrize("name", [DATA_NOTEBOOK, BENCHMARK_NOTEBOOK])
def test_the_benchmark_notebooks_as_written_are_benchmarks(name):
    assert is_benchmark(name, cells(name))


def test_markdown_ids_and_surrounding_newlines_dont_matter():
    cs = cells(BENCHMARK_NOTEBOOK)
    cs[0]["source"] = "# My notes on the run"
    cs = [dict(c, cell_id=f"id{i}", source="\n" + c["source"] + "\n") for i, c in enumerate(cs)]
    cs.insert(2, {"type": "markdown", "source": "An extra note"})
    assert is_benchmark(BENCHMARK_NOTEBOOK, cs)


def test_parameter_values_may_change_within_the_benchmark():
    cs = cells(DATA_NOTEBOOK)
    cs[params_at(cs)]["source"] = ('scale_factor = 0.1\nschema = "tpch_small"\nbatch_rows = 500_000\n'
                                   'TABLES = ["region", "nation"]')
    assert is_benchmark(DATA_NOTEBOOK, cs)
    cs = cells(BENCHMARK_NOTEBOOK)
    cs[params_at(cs)]["source"] = ('schema = "tpch"\noutput_schema = "bench2"\nqueries = [1, 6]\n'
                                   f"TABLES = {benchmark.TABLES!r}")
    assert is_benchmark(BENCHMARK_NOTEBOOK, cs)


@pytest.mark.parametrize("source", [
    'scale_factor = 1\nschema = "tpch"\nbatch_rows = 2_000_000\nTABLES = ["orders", "customers_real"]',  # another table
    'scale_factor = 1\nschema = "tpch"\nbatch_rows = 2_000_000',  # a parameter dropped
    'scale_factor = 1\nschema = "tpch"\nbatch_rows = 2_000_000\nTABLES = []\nextra = 1',  # one added
    'scale_factor = "1"\nschema = "tpch"\nbatch_rows = 2_000_000\nTABLES = []',  # another kind of value
    'scale_factor = 1\nschema = "tpch"\nbatch_rows = 2_000_000\nTABLES = list(open("x"))',  # code, not a value
    'scale_factor = 1\nschema = "tpch"\nbatch_rows = 2_000_000\nTABLES = []\nimport os',
    'scale_factor = 1\nschema, other = "tpch", 1\nbatch_rows = 2_000_000\nTABLES = []',
    'scale_factor = (\n',  # not Python
    'scale_factor = True\nschema = "tpch"\nbatch_rows = 2_000_000\nTABLES = []',
])
def test_a_parameter_cell_that_isnt_the_benchmarks_values_is_refused(source):
    cs = cells(DATA_NOTEBOOK)
    cs[params_at(cs)]["source"] = source
    assert not is_benchmark(DATA_NOTEBOOK, cs)


@pytest.mark.parametrize("queries", ["[0]", "[23]", "[1, 'x']", "1"])
def test_queries_are_among_the_22(queries):
    cs = cells(BENCHMARK_NOTEBOOK)
    cs[params_at(cs)]["source"] = f'schema = "tpch"\noutput_schema = "bench"\nqueries = {queries}\nTABLES = []'
    assert not is_benchmark(BENCHMARK_NOTEBOOK, cs)


def test_changed_added_removed_or_reordered_code_is_refused():
    base = cells(BENCHMARK_NOTEBOOK)
    code = [i for i, c in enumerate(base) if c["type"] == "code" and i != params_at(base)]
    changed = copy.deepcopy(base)
    changed[code[-1]]["source"] += '\nlakehouse.write_table(answers[1], "dbo.customers")'
    added = copy.deepcopy(base) + [{"type": "code", "source": "print(1)"}]
    removed = [c for i, c in enumerate(base) if i != code[-1]]
    reordered = copy.deepcopy(base)
    reordered[code[-1]], reordered[code[-2]] = reordered[code[-2]], reordered[code[-1]]
    raw = copy.deepcopy(base)
    raw[code[-1]]["type"] = "raw"
    for cs in (changed, added, removed, reordered, raw):
        assert not is_benchmark(BENCHMARK_NOTEBOOK, cs)
    assert not is_benchmark(DATA_NOTEBOOK, base)  # the other benchmark's code under this name
    assert not is_benchmark("My notebook", base)
    assert not is_benchmark(BENCHMARK_NOTEBOOK, [])


def test_a_notebook_renamed_to_the_benchmark_is_refused_before_anything_runs(tmp_path):
    s = Starter(tmp_path)
    saved = []
    s.notebooks = type("N", (), {"save": lambda self, *a: saved.append(a)})()
    mine = [{"type": "code", "source": 'lakehouse.write_table(df, "dbo.customers")'}]
    with pytest.raises(ValueError) as e:
        s.side_by_side_start(BENCHMARK_NOTEBOOK, mine, LAKEHOUSE, confirm_writes=["dbo.customers"])
    assert str(e.value) == BENCHMARK_ONLY and saved == []


@pytest.mark.parametrize("queries, ok", [("list(range(1, 23))", True), ("list(range(5, 9))", True),
                                         ("list(range(0, 3))", False), ("list(range(1, 100_000))", False),
                                         ("list(range(5000))", False), ("list(range(1001))", False),
                                         ("list(range(1, n))", False), ("list(map(int, '12'))", False),
                                         ("list(range(1, 23), x=1)", False)])
def test_queries_may_be_a_range_as_the_benchmark_writes_them(queries, ok):
    cs = cells(BENCHMARK_NOTEBOOK)
    cs[params_at(cs)]["source"] = (f'schema = "tpch"\noutput_schema = "bench"\nqueries = {queries}\n'
                                   f"TABLES = {benchmark.TABLES!r}")
    assert is_benchmark(BENCHMARK_NOTEBOOK, cs) is ok


@pytest.mark.parametrize("schema, ok", [('"tpch"', True), ('"tpch_small"', True), ('"TPCH2"', True),
                                        ('"dbo"', False), ('"my_tpch"', False), ('"tpch.dbo"', False),
                                        ('"tpch; DROP"', False), ('""', False), ('"tpch" + "x" * 70', False)])
def test_the_data_goes_only_to_a_tpch_schema(schema, ok):
    cs = cells(DATA_NOTEBOOK)
    cs[params_at(cs)]["source"] = f"scale_factor = 1\nschema = {schema}\nbatch_rows = 2_000_000\nTABLES = []"
    assert is_benchmark(DATA_NOTEBOOK, cs) is ok


@pytest.mark.parametrize("output, ok", [('"bench"', True), ('"bench_run2"', True), ('"dbo"', False), ('"tpch"', False)])
def test_the_answers_go_only_to_a_bench_schema(output, ok):
    cs = cells(BENCHMARK_NOTEBOOK)
    cs[params_at(cs)]["source"] = f'schema = "tpch"\noutput_schema = {output}\nqueries = [1]\nTABLES = []'
    assert is_benchmark(BENCHMARK_NOTEBOOK, cs) is ok


@pytest.mark.parametrize("sf, rows, ok", [("0.1", "1", True), ("100", "2_000_000", True), ("100.5", "1", False),
                                          ("0", "1", False), ("-1", "1", False), ("100_000", "1", False),
                                          ("1", "0", False), ("1", "1.5", False)])
def test_the_scale_factor_and_batch_size_are_bounded(sf, rows, ok):
    cs = cells(DATA_NOTEBOOK)
    cs[params_at(cs)]["source"] = f'scale_factor = {sf}\nschema = "tpch"\nbatch_rows = {rows}\nTABLES = []'
    assert is_benchmark(DATA_NOTEBOOK, cs) is ok


def test_the_parameters_bar_cant_take_it_outside_its_tables(tmp_path, monkeypatch):
    s = Starter(tmp_path)
    monkeypatch.setattr(s, "_checks", lambda name: {}, raising=False)
    monkeypatch.setattr(s, "_bar_parameters", lambda name, cs: {"schema": {"value": "dbo", "type": "string"}}, raising=False)
    saved = []
    s.notebooks = type("N", (), {"save": lambda self, *a: saved.append(a)})()
    with pytest.raises(ValueError, match="Parameters bar's values take the benchmark outside"):
        s.side_by_side_start(DATA_NOTEBOOK, cells(DATA_NOTEBOOK), LAKEHOUSE, confirm_unknown=True,
                             confirm_writes=s.side_by_side_writes(cells(DATA_NOTEBOOK))["tables"])
    assert saved == []


def test_a_range_is_only_read_up_to_1000_values():
    assert benchmark._parameters("q = list(range(1000))") == {"q": list(range(1000))}
    assert benchmark._parameters("q = list(range(1001))") is None
    assert benchmark._parameters("q = list(range(5, 1006))") is None
