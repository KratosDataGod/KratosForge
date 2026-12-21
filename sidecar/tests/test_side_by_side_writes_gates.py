"""Side by side's two gates before anything runs (WR-831, WR-832).

WR-831: the confirm lists every table a run writes. A write whose table name the code works out when it runs
(``lakehouse.write_table(df, table_name(...))``) used to be dropped, so the TPC-H benchmark, which writes 22
answer tables that way, was said to write none and skipped the confirm. Now such a write makes the list
unknown (confirm_unknown needed), and for the TPC-H notebooks the tables their parameters name are listed.

WR-832: on a workspace marked Prod, one typed name at the start allows both runs. Before, this PC's run stopped
at the cell's Prod gate with no way to type the name, while the Fabric run wrote the same tables unasked."""

from __future__ import annotations

import copy

import pytest
from types import SimpleNamespace

from fabric_desktop import benchmark, depgraph
from fabric_desktop.benchmark import BENCHMARK_NOTEBOOK, DATA_NOTEBOOK
from fabric_desktop.lakehouse import ProdConfirmNeeded
from test_side_by_side_edges import LAKEHOUSE, CellKernel, CellsHost, Starter, record


def cells(name):
    return copy.deepcopy(benchmark.notebooks()[name])


def params_at(cs):
    return next(i for i, c in enumerate(cs) if "parameters" in ((c.get("meta") or {}).get("tags") or []))


class Host(Starter):
    """A starter that knows which workspaces are marked Prod and what the Parameters bar holds."""

    def __init__(self, root, prod=(), bar=None, names=None):
        super().__init__(root)
        self.prod, self.bar = {p.lower() for p in prod}, bar
        listed = [{"id": i, "displayName": n} for i, n in (names or {}).items()]

        def list_workspaces():
            if names is None:
                raise ConnectionError("offline")
            return listed

        self.fabric = SimpleNamespace(list_workspaces=list_workspaces)

    def _prod_marked(self, workspace_id):
        return str(workspace_id).lower() in self.prod

    def _publish_workspace(self, name, ref, workspace=None):
        # cloud_service._publish_workspace for an unsaved notebook: the workspace picked, else the lakehouse's.
        if workspace and workspace.get("workspace_id"):
            return {"workspace_id": workspace["workspace_id"], "workspace_name": workspace.get("workspace_name", "")}
        if ref and ref.get("workspace_id"):
            return {"workspace_id": ref["workspace_id"], "workspace_name": ref.get("workspace_name", "")}
        raise ValueError(f"Pick a workspace to publish {name} to.")

    def _bar_parameters(self, name, cs):
        if isinstance(self.bar, Exception):
            raise self.bar
        return self.bar

    def _checks(self, name):
        return {}


# ---- WR-831: reading the writes

@pytest.mark.parametrize("code", ["lakehouse.write_table(df, name)", "lakehouse.write_table(df, table=f'bench.{q}')",
                                  "df.write.saveAsTable(table_name(s, 'x'))", "df.write.saveAsTable(name=n)"])
def test_a_write_whose_table_name_is_worked_out_at_run_time_is_reported(code):
    a = depgraph.analyze(code)
    assert a["writes"] == [] and len(a["computed_writes"]) == 1
    assert "worked out when it runs" in a["computed_writes"][0]["text"]


@pytest.mark.parametrize("code, table", [("lakehouse.write_table(df, 'bench.q01')", "bench.q01"),
                                         ("lakehouse.write_table(df, table='dbo.sales')", "dbo.sales"),
                                         ("df.write.saveAsTable('orders')", "orders")])
def test_a_write_with_a_written_out_name_is_listed_as_before(code, table):
    a = depgraph.analyze(code)
    assert [w["name"] for w in a["writes"]] == [depgraph._table(table)] and a["computed_writes"] == []


def test_a_notebook_with_a_computed_write_is_unknown_and_wont_start_without_confirm_unknown(tmp_path):
    h = Host(tmp_path / "app")
    cs = [{"type": "code", "source": "for t in names:\n    lakehouse.write_table(df, t)"}]
    writes = h.side_by_side_writes(cs)
    assert writes["tables"] == [] and writes["unknown"] is True
    assert writes["reasons"] == ["Cell 1: write_table() writes a table whose name is worked out when it runs"]


@pytest.mark.parametrize("name, want", [
    (DATA_NOTEBOOK, sorted(f"tpch.{t}" for t in benchmark.TABLES)),
    (BENCHMARK_NOTEBOOK, [f"bench.q{n:02d}" for n in range(1, 23)]),
])
def test_the_tpch_notebooks_list_every_table_they_write(tmp_path, name, want):
    writes = Host(tmp_path / "app").side_by_side_writes(cells(name), name)
    assert writes["tables"] == want and writes["unknown"] is False and writes["reasons"] == []
    assert writes["schemaless"] == f"In a lakehouse without schemas they're named {want[0].replace('.', '_')} and so on."


def test_the_list_follows_the_parameter_cell_and_the_parameters_bar(tmp_path):
    cs = cells(BENCHMARK_NOTEBOOK)
    cs[params_at(cs)]["source"] = ('schema = "tpch"\noutput_schema = "bench2"\nqueries = [6, 1, 6]\n'
                                   f"TABLES = {benchmark.TABLES!r}")
    assert Host(tmp_path / "a").side_by_side_writes(cs, BENCHMARK_NOTEBOOK)["tables"] == ["bench2.q01", "bench2.q06"]
    bar = {"queries": {"value": [3]}, "output_schema": {"value": "bench_bar"}}
    assert Host(tmp_path / "b", bar=bar).side_by_side_writes(cs, BENCHMARK_NOTEBOOK)["tables"] == ["bench_bar.q03"]
    data = cells(DATA_NOTEBOOK)
    data[params_at(data)]["source"] = 'scale_factor = 0.1\nschema = "tpch_s"\nbatch_rows = 10\nTABLES = ["nation", "region"]'
    assert Host(tmp_path / "c").side_by_side_writes(data, DATA_NOTEBOOK)["tables"] == ["tpch_s.nation", "tpch_s.region"]


@pytest.mark.parametrize("bar", [ValueError("red"), {"output_schema": {"value": "dbo"}}])
def test_parameters_that_cant_be_read_or_leave_the_benchmark_fail_closed(tmp_path, bar):
    writes = Host(tmp_path / "app", bar=bar).side_by_side_writes(cells(BENCHMARK_NOTEBOOK), BENCHMARK_NOTEBOOK)
    assert writes["unknown"] is True and writes["tables"] == []
    assert "worked out when it runs" in writes["reasons"][0]


def test_without_its_name_a_benchmark_is_read_like_any_notebook(tmp_path):
    writes = Host(tmp_path / "app").side_by_side_writes(cells(BENCHMARK_NOTEBOOK))
    assert writes["unknown"] is True and writes["tables"] == []


def test_the_benchmark_wont_start_with_the_empty_confirm_it_used_to_get(tmp_path):
    """The bug: the app was told the benchmark writes nothing, so it confirmed [] and the run went ahead."""
    h = Host(tmp_path / "app")
    with pytest.raises(PermissionError, match="Confirm the tables it writes"):
        h.side_by_side_start(BENCHMARK_NOTEBOOK, cells(BENCHMARK_NOTEBOOK), LAKEHOUSE, confirm_writes=[])
    assert h._sbs_state() == {}, "nothing started"


# ---- WR-832: one typed name for both runs

def test_writes_say_when_the_lakehouse_is_in_a_prod_workspace_with_the_name_fabric_lists(tmp_path):
    ref = LAKEHOUSE | {"workspace_name": "what the caller says"}
    assert "prod" not in Host(tmp_path / "a").side_by_side_writes(cells(BENCHMARK_NOTEBOOK), BENCHMARK_NOTEBOOK, ref)
    marked = Host(tmp_path / "b", prod=["W"], names={"W": "Sales Prod"}).side_by_side_writes(
        cells(BENCHMARK_NOTEBOOK), BENCHMARK_NOTEBOOK, ref)
    assert marked["prod"] == {"workspace_id": "w", "workspace_name": "Sales Prod", "role": "lakehouse"}


def test_no_prod_workspace_needs_no_name_and_allows_nothing(tmp_path):
    assert Host(tmp_path / "app")._sbs_prod_allowance(LAKEHOUSE, {"workspace_id": "w"}, ["t"], "") == frozenset()
    assert Host(tmp_path / "b")._sbs_prod_allowance(None, {"workspace_id": "w"}, ["t"], "") == frozenset()


@pytest.mark.parametrize("typed", ["", "sales prod", "Sales Prod ", "w"])
def test_a_prod_lakehouse_waits_for_its_name_exactly(tmp_path, typed):
    ref = LAKEHOUSE | {"workspace_name": "Sales Prod"}
    names = {"w": "Sales Prod"}
    with pytest.raises(ProdConfirmNeeded, match="writes 22 tables in Sales Prod, a Prod workspace, on this PC and then "
                                                "in Fabric. Nothing ran because its name wasn't typed. Start it again and type Sales Prod when it asks."):
        Host(tmp_path / "app", prod=["w"], names=names)._sbs_prod_allowance(ref, {"workspace_id": "w"}, ["t"] * 22, typed)


def test_the_typed_name_allows_the_lakehouses_workspace(tmp_path):
    ref = {"workspace_id": "W-1", "workspace_name": "Sales Prod", "lakehouse_id": "l", "name": "LH"}
    host = Host(tmp_path / "app", prod=["w-1"], names={"W-1": "Sales Prod"})
    assert host._sbs_prod_allowance(ref, {"workspace_id": "W-1"}, ["t"], "Sales Prod") == frozenset({"w-1"})


def test_the_name_to_type_comes_from_fabric_not_from_the_request(tmp_path):
    """A caller can't supply both the name and the typed text (Security, WR-832)."""
    ref = LAKEHOUSE | {"workspace_name": "anything"}
    host = Host(tmp_path / "app", prod=["w"], names={"w": "Sales Prod"})
    with pytest.raises(ProdConfirmNeeded, match="type Sales Prod when it asks"):
        host._sbs_prod_allowance(ref, {"workspace_id": "w", "workspace_name": "anything"}, ["t"], "anything")


def test_offline_the_name_to_type_is_the_workspace_id(tmp_path):
    host = Host(tmp_path / "app", prod=["w"])  # listing workspaces fails
    with pytest.raises(ProdConfirmNeeded, match="type w when it asks"):
        host._sbs_prod_allowance(LAKEHOUSE | {"workspace_name": "Sales Prod"}, {"workspace_id": "w"}, ["t"], "Sales Prod")
    assert host._sbs_prod_allowance(LAKEHOUSE, {"workspace_id": "w"}, ["t"], "w") == frozenset({"w"})


def test_publishing_into_a_prod_workspace_asks_for_that_workspaces_name(tmp_path):
    h = Host(tmp_path / "app", prod=["pub"], names={"pub": "Publish Prod"})
    ws = {"workspace_id": "pub", "workspace_name": "Publish Prod"}
    with pytest.raises(ProdConfirmNeeded) as said:
        h._sbs_prod_allowance(LAKEHOUSE, ws, ["t"], "")
    assert str(said.value) == ("Side by side publishes this notebook to Publish Prod, a Prod workspace, and runs it there. "
                               "Nothing ran because its name wasn't typed. Start it again and type Publish Prod when it asks.")
    assert h._sbs_prod_allowance(LAKEHOUSE, ws, [], "Publish Prod") == frozenset({"pub"})


def test_writes_ask_for_the_publish_workspace_name_when_only_it_is_prod(tmp_path):
    # UX on #4113: start checks the publish workspace too, so the app must be told to ask for its name,
    # from where start reads it: the workspace passed, or the lakehouse from the repository's locations.
    h = Host(tmp_path / "app", prod=["pub"], names={"pub": "Publish Prod"})
    cs = cells(BENCHMARK_NOTEBOOK)
    ws = {"workspace_id": "pub", "workspace_name": "what the caller says"}
    assert h.side_by_side_writes(cs, BENCHMARK_NOTEBOOK, LAKEHOUSE, workspace=ws)["prod"] == {
        "workspace_id": "pub", "workspace_name": "Publish Prod", "role": "publish"}
    assert "prod" not in h.side_by_side_writes(cs, BENCHMARK_NOTEBOOK, LAKEHOUSE)
    located = LAKEHOUSE | {"workspace_id": "pub"}
    assert h.side_by_side_writes(cs, BENCHMARK_NOTEBOOK, None, location_ref=located)["prod"]["workspace_id"] == "pub"
    # Two Prod workspaces: no prompt can allow both; start refuses with why.
    both = Host(tmp_path / "b", prod=["w", "pub"])
    two = both.side_by_side_writes(cs, BENCHMARK_NOTEBOOK, LAKEHOUSE, workspace=ws)
    assert "prod" not in two and two["prod_refused"].startswith("The lakehouse and the workspace it publishes to are both Prod")


def test_two_different_prod_workspaces_cant_be_allowed_by_one_name(tmp_path):
    h = Host(tmp_path / "app", prod=["w", "pub"])
    with pytest.raises(PermissionError, match="both Prod workspaces"):
        h._sbs_prod_allowance(LAKEHOUSE | {"workspace_name": "A"}, {"workspace_id": "pub", "workspace_name": "B"}, [], "A")


def test_the_start_refuses_a_prod_lakehouse_without_the_name_before_signing_in(tmp_path, monkeypatch):
    h = Host(tmp_path / "app", prod=["w"], names={"w": "P"})
    signed = []
    h.notebooks = type("N", (), {"save": lambda self, *a: {"cell_ids": [f"c{i}" for i in range(len(a[1]))]}})()
    h.auth = type("A", (), {"storage_token": lambda self: signed.append(1), "fabric_token": lambda self: signed.append(1)})()
    monkeypatch.setattr(h, "_publish_workspace", lambda name, ref, ws: {"workspace_id": "w", "workspace_name": "P"},
                        raising=False)
    cs = cells(BENCHMARK_NOTEBOOK)
    tables = h.side_by_side_writes(cs, BENCHMARK_NOTEBOOK)["tables"]
    with pytest.raises(ProdConfirmNeeded, match="type P when it asks"):
        h.side_by_side_start(BENCHMARK_NOTEBOOK, cs, LAKEHOUSE | {"workspace_name": "P"}, confirm_writes=tables)
    assert signed == [] and h._sbs_state() == {}


@pytest.mark.parametrize("allowed", [frozenset({"w"}), None])
def test_this_pcs_cells_run_with_the_allowance_the_start_took_and_no_other(tmp_path, allowed):
    host = CellsHost(tmp_path / "app")
    k = CellKernel({"status": "ok", "outputs": []})
    k.prod_allowed = frozenset({"left-over"})  # from an earlier cell run: never carried into this one
    r = record() | ({"_prod_allowed": allowed} if allowed is not None else {})
    during = []
    k.on_start = lambda: during.append(k.prod_allowed)
    host._sbs_cells(r, k, [{"source": "a"}], [0])
    assert during == [allowed or frozenset()]
    assert k.prod_allowed == frozenset()  # cleared after the run, so the session kernel keeps none


def test_the_allowance_is_cleared_even_when_a_cell_raises(tmp_path):
    host = CellsHost(tmp_path / "app")
    k = CellKernel({"status": "ok", "outputs": []}, on_start=lambda: (_ for _ in ()).throw(RuntimeError("kernel died")))
    with pytest.raises(RuntimeError):
        host._sbs_cells(record() | {"_prod_allowed": frozenset({"w"})}, k, [{"source": "a"}], [0])
    assert k.prod_allowed == frozenset()


def test_run_cell_never_carries_an_allowance(tmp_path):
    from fabric_desktop.service import Service
    s = Service(root=tmp_path / "app")
    kernel = s.sessions.kernel("nb")
    kernel.prod_allowed = frozenset({"w"})  # left by a side-by-side run in this session
    s.run_cell("x = 1", notebook="nb")
    assert kernel.prod_allowed == frozenset()
