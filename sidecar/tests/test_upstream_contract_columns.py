"""A column an upstream entity makes but leaves out of its ``[contract.columns]``: a ``[[derive]]``, a
``[hooks] adds`` column or a ``[[lookup]]`` key. The engine's ``_contract_out`` drops it, so the upstream's
table doesn't have it; only its contract's columns and those the write adds (a dimension's surrogate key, a
Type 2 dimension's history columns, soft-delete marks) are there. The save gate, lineage, change impact,
drift review and the OpenLineage export counted it as written, so a downstream entity that read it passed
the gate and failed at run time, and lineage drew an edge to a column that isn't there. An upstream that
keeps new columns (drift = "evolve") is left as it was: which columns reach its table depends on its source
at run time. Real Delta tables in a temp folder."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from fabric_desktop.meta import Engine, GateError, LocalStore, validate
from fabric_desktop.meta import change_impact, drift, lineage, openlineage
from fabric_desktop.meta import engine as engine_mod
from fabric_desktop.meta.project import entity_output, source_columns
from fabric_desktop.meta.templates import init_project

DAY1, DAY2 = dt.date(2026, 10, 1), dt.date(2026, 10, 2)
GROSS = '[[derive]]\ncolumn = "gross"\nexpr = "amount * 2"\n\n[[check]]\ncolumn = "order_id"'
FACT_SOURCE = '[source]\nentity = "silver.orders"'
FACT_CONTRACT = 'modified_at = "date"'
BUYER = ('[[lookup]]\ndim = "gold.dim_customer"\non = "customer_id"\nas = "buyer_sk"\n\n'
         '[[lookup]]\ndim = "gold.dim_customer"')
BY_BUYER = """name = "gold.sales_by_buyer"
owner = "Chris"

[source]
entity = "gold.fact_sales"

[load]
mode = "full"

[contract]
keys = ["order_id"]

[contract.columns]
order_id = "int64"
buyer_sk = "int64"

[[check]]
column = "order_id"
not_null = true
unique = true
"""


def gross_msg(entity: str = "gold.fact_sales", up: str = "silver.orders", col: str = "gross") -> str:
    return (f"{entity}: reads {col} from {up}, which isn't in {up}'s [contract.columns], so {up} doesn't write it. "
            f"Add {col} to {up}'s contract or read a column it writes")


class Repo:
    def __init__(self, root: Path):
        self.root = root
        self.p = init_project(root, "3", "Chris", True)
        self.dev = LocalStore(root / ".local" / "dev", "dev")

    def file(self, name: str) -> Path:
        return self.root / "metadata" / "entities" / f"{name}.toml"

    def edit(self, name: str, old: str, new: str) -> Repo:
        text = self.file(name).read_text(encoding="utf-8")
        assert old in text, f"{old!r} not in {name}"
        self.file(name).write_text(text.replace(old, new, 1), encoding="utf-8")
        self.p.reload()
        return self

    def write(self, name: str, text: str) -> Repo:
        self.file(name).write_text(text, encoding="utf-8")
        self.p.reload()
        return self

    def errors(self) -> list[str]:
        """The gate's messages, but the upstream's own one for a derive its contract leaves out (WR-678, held in
        test_contract_drops_columns.py): these tests are about what a reader of that column is told."""
        return [m for m in validate(self.p, DAY2) if not m.endswith("or take out the derive")]

    def run(self, name: str, backfill: str | None = "full"):
        return Engine(self.p, self.dev, DAY2).run(name, backfill=backfill)


def with_gross(r: Repo) -> Repo:
    """silver.orders derives gross, which isn't in its contract: valid on its own."""
    return r.edit("silver.orders", '[[check]]\ncolumn = "order_id"', GROSS)


def fact_derives(r: Repo, expr: str) -> Repo:
    """gold.fact_sales works its net_amount out with ``expr`` instead of reading it."""
    return r.edit("gold.fact_sales", "[[check]]", f'[[derive]]\ncolumn = "net_amount"\nexpr = "{expr}"\n\n[[check]]')


def with_buyer(r: Repo) -> Repo:
    """gold.fact_sales looks up buyer_sk, which isn't in its contract, and gold.sales_by_buyer reads it."""
    r.edit("gold.fact_sales", '[[lookup]]\ndim = "gold.dim_customer"', BUYER)
    return r.write("gold.sales_by_buyer", BY_BUYER)


@pytest.fixture
def proj(tmp_path):
    r = Repo(tmp_path / "project")
    assert r.errors() == []
    return r


@pytest.fixture
def repo(tmp_path):
    r = Repo(tmp_path / "project")
    results = Engine(r.p, r.dev, DAY1).run_many()
    assert [x.status for x in results] == ["ok"] * 6, [(x.entity, x.message) for x in results]
    return r


def bypassed_run(r: Repo, names: list[str], monkeypatch) -> object:
    """The gate refuses it; past the gate, the last run fails as the message says it would."""
    assert r.errors()
    with pytest.raises(GateError):
        r.run(names[-1])
    monkeypatch.setattr(engine_mod, "validate", lambda *a, **k: [])
    for n in names[:-1]:
        res = r.run(n)
        assert res.status == "ok", (n, res.message)
    return r.run(names[-1])


# ---- what an upstream writes


def test_a_derived_column_left_out_of_the_contract_is_not_written(proj):
    with_gross(proj)
    up = proj.p.entities["silver.orders"]
    assert "gross" not in entity_output(proj.p, up)
    assert set(entity_output(proj.p, up)) == up.table_columns()
    assert "gross" not in source_columns(proj.p, proj.p.entities["gold.fact_sales"])


def test_what_the_write_adds_is_written(proj):
    dim = proj.p.entities["gold.dim_customer"]
    assert {"customer_sk", "valid_from", "valid_to", "is_current"} <= set(entity_output(proj.p, dim))


def test_a_lookup_key_left_out_of_the_contract_is_not_written(proj):
    with_buyer(proj)
    assert "buyer_sk" not in entity_output(proj.p, proj.p.entities["gold.fact_sales"])


# ---- the save gate


def test_a_derive_that_reads_a_dropped_column_is_refused(proj):
    assert fact_derives(with_gross(proj), "gross / 2").errors() == [gross_msg()]


def test_a_contract_column_copied_from_a_dropped_column_is_refused(proj):
    with_gross(proj).edit("gold.fact_sales", FACT_CONTRACT, f'{FACT_CONTRACT}\ngross = "float64"')
    assert proj.errors() == [gross_msg()]


def test_a_lookup_key_left_out_of_the_upstream_contract_is_refused_downstream(proj):
    assert with_buyer(proj).errors() == [gross_msg("gold.sales_by_buyer", "gold.fact_sales", "buyer_sk")]


def test_a_hook_column_left_out_of_the_contract_is_refused_downstream(proj):
    proj.edit("silver.orders", "[[derive]]", '[hooks]\nadds = ["score"]\nafter_clean = "transforms.x:y"\n\n[[derive]]')
    fact_derives(proj, "score * 1.0")
    errs = proj.errors()
    assert gross_msg(col="score") in errs
    assert not [m for m in errs if "unknown column score" in m]


def test_a_dropped_column_read_under_its_renamed_name_is_named_both_ways(proj):
    with_gross(proj).edit("gold.fact_sales", FACT_SOURCE, f'{FACT_SOURCE}\nrename = {{ gross = "gross_amount" }}')
    fact_derives(proj, "gross_amount / 2")
    assert proj.errors() == [
        ("gold.fact_sales: reads gross (renamed to gross_amount) from silver.orders, which isn't in silver.orders's "
         "[contract.columns], so silver.orders doesn't write it. Add gross to silver.orders's contract or read a "
         "column it writes")]


def test_a_lookup_on_a_dropped_column_is_refused(proj):
    with_gross(proj).edit("gold.fact_sales", 'on = "customer_id"', 'on = "gross"')
    assert gross_msg() in proj.errors()
    assert not [m for m in proj.errors() if "unknown column gross" in m]


def test_a_dedupe_on_a_dropped_column_is_refused_once(proj):
    with_gross(proj).edit("gold.fact_sales", "[[check]]", '[[clean]]\ndedupe_keep = "newest:gross"\n\n[[check]]')
    assert proj.errors() == [gross_msg()]


def test_a_business_key_on_a_dropped_column_is_refused_once(proj):
    with_gross(proj).edit("gold.fact_sales", "[[check]]", '[[keys]]\ntable = "order"\nbusiness_key = "gross"\n\n[[check]]')
    assert proj.errors() == [gross_msg()]


def test_a_column_nothing_makes_keeps_its_message(proj):
    fact_derives(proj, "ghost / 2")
    assert proj.errors() == ["gold.fact_sales: derive net_amount: uses unknown column ghost"]


def test_reading_what_the_write_adds_still_passes(proj):
    proj.write("gold.current_customers", BY_BUYER.replace("gold.sales_by_buyer", "gold.current_customers")
               .replace("gold.fact_sales", "gold.dim_customer").replace('order_id"', 'customer_sk"')
               .replace('order_id = "int64"\nbuyer_sk = "int64"',
                        'customer_sk = "int64"\nis_current = "bool"\nvalid_from = "date"'))
    assert proj.errors() == []


def test_a_rename_onto_a_dropped_column_s_name_is_no_clash(proj):
    # silver.orders doesn't write gross, so renaming amount to gross gives the rows one gross, not two.
    with_gross(proj).edit("gold.fact_sales", FACT_SOURCE, f'{FACT_SOURCE}\nrename = {{ amount = "gross" }}')
    assert proj.errors() == []


def test_a_clean_rule_alone_on_a_dropped_column_is_not_refused(proj):
    # The clean step skips a column the rows don't have, so the run doesn't fail on it: as before.
    with_gross(proj).edit("gold.fact_sales", "[[check]]", '[[clean]]\ncolumn = "gross"\ntrim = true\n\n[[check]]')
    assert proj.errors() == []


def test_an_upstream_that_keeps_new_columns_keeps_today_s_behaviour(proj):
    # drift = "evolve": which columns reach the table depends on the source at run time, so the gate can't say.
    with_gross(proj).edit("silver.orders", "[contract]", '[contract]\ndrift = "evolve"')
    assert fact_derives(proj, "gross / 2").errors() == []
    assert "gross" in entity_output(proj.p, proj.p.entities["silver.orders"])


# ---- real runs, past the gate


def test_the_run_fails_on_a_derive_from_a_dropped_column(repo, monkeypatch):
    fact_derives(with_gross(repo), "gross / 2")
    res = bypassed_run(repo, ["silver.orders", "gold.fact_sales"], monkeypatch)
    assert res.status == "failed"
    assert res.message.startswith("ColumnNotFoundError") and "gross" in res.message


def test_the_run_fails_on_a_contract_column_copied_from_a_dropped_column(repo, monkeypatch):
    with_gross(repo).edit("gold.fact_sales", FACT_CONTRACT, f'{FACT_CONTRACT}\ngross = "float64"')
    res = bypassed_run(repo, ["silver.orders", "gold.fact_sales"], monkeypatch)
    assert res.status == "failed"
    assert res.message == "schema drift: the source no longer has gross"


def test_the_run_fails_on_a_dropped_lookup_key(repo, monkeypatch):
    with_buyer(repo)
    res = bypassed_run(repo, ["gold.fact_sales", "gold.sales_by_buyer"], monkeypatch)
    assert res.status == "failed"
    assert res.message == "schema drift: the source no longer has buyer_sk"


def test_what_the_gate_passes_runs(repo, monkeypatch):
    # silver.orders' own refusal of the derive it drops (WR-678) aside, as in Repo.errors.
    monkeypatch.setattr(engine_mod, "validate", lambda *a, **k: [
        m for m in validate(*a, **k) if not m.endswith("or take out the derive")])
    with_gross(repo).edit("gold.fact_sales", FACT_SOURCE, f'{FACT_SOURCE}\nrename = {{ amount = "gross" }}')
    repo.edit("gold.fact_sales", "[[check]]", '[[clean]]\ncolumn = "gross"\ntrim = true\n\n[[check]]')
    repo.edit("gold.fact_sales", FACT_CONTRACT, f'{FACT_CONTRACT}\ngross = "float64"')
    assert repo.errors() == []
    for name in ("silver.orders", "gold.fact_sales"):
        res = repo.run(name)
        assert res.status == "ok", (name, res.message)
    # gross is silver.orders' amount, renamed: not the derive silver.orders drops.
    fact = repo.dev.read("LH_Gold", "dbo", "fact_sales")
    orders = repo.dev.read("LH_Silver", "dbo", "orders")
    assert sorted(fact["gross"].to_list()) == sorted(orders["amount"].to_list())


def test_a_dimension_s_written_columns_are_there_to_read(repo):
    repo.write("gold.current_customers", BY_BUYER.replace("gold.sales_by_buyer", "gold.current_customers")
               .replace("gold.fact_sales", "gold.dim_customer").replace('order_id"', 'customer_sk"')
               .replace('order_id = "int64"\nbuyer_sk = "int64"',
                        'customer_sk = "int64"\nis_current = "bool"\nvalid_from = "date"'))
    assert repo.errors() == []
    res = repo.run("gold.current_customers")
    assert res.status == "ok", res.message


# ---- lineage, change impact, drift review and OpenLineage say the same


def test_lineage_doesn_t_list_a_lookup_key_the_contract_leaves_out(proj):
    with_buyer(proj)
    assert "buyer_sk" not in lineage.entity_columns(proj.p, "gold.fact_sales")
    assert "buyer_sk" not in lineage.entity_columns_names(proj.p, "gold.fact_sales")
    rec = lineage.entity_columns(proj.p, "gold.sales_by_buyer")["buyer_sk"]
    assert rec["inputs"] == [{"entity": "gold.fact_sales", "column": "buyer_sk", "missing": True}]
    assert lineage.downstream(proj.p, "gold.fact_sales", "buyer_sk") == []
    steps = lineage.upstream(proj.p, "gold.sales_by_buyer", "buyer_sk")
    assert [(s["entity"], s["column"]) for s in steps] == [("gold.sales_by_buyer", "buyer_sk")]


def test_lineage_marks_a_derive_from_a_dropped_column_missing_and_draws_no_edge(proj):
    fact_derives(with_gross(proj), "gross / 2")
    rec = lineage.entity_columns(proj.p, "gold.fact_sales")["net_amount"]
    assert rec["inputs"] == [{"entity": "silver.orders", "column": "gross", "missing": True}]
    assert lineage.downstream(proj.p, "silver.orders", "gross") == []


def test_change_impact_doesn_t_know_a_column_the_upstream_doesn_t_write(proj):
    with_buyer(proj)
    with pytest.raises(LookupError):
        change_impact.column_impact(proj.p, "gold.fact_sales", "buyer_sk", "drop")


def test_change_impact_of_dropping_a_contract_column_the_entity_derives(proj):
    # silver.orders derives net_amount: dropped from its contract, the run drops it, and gold.fact_sales
    # (which reads it) breaks. The derive still finds amount and discount in the source.
    out = change_impact.column_impact(proj.p, "silver.orders", "net_amount", "drop")
    assert any(i["name"] == "gold.fact_sales" and i["severity"] == "breaks" for i in out["items"])


def test_drift_review_doesn_t_expect_a_dropped_column(proj):
    with_gross(proj)
    want = drift.expected(proj.p, proj.p.entities["gold.fact_sales"])
    assert "gross" not in want and want["net_amount"] == "float64"
    with_buyer(proj)
    assert "buyer_sk" not in drift.expected(proj.p, proj.p.entities["gold.sales_by_buyer"])


def test_openlineage_draws_no_edge_to_a_dropped_column(proj):
    fact_derives(with_gross(proj), "gross / 2")
    names = openlineage.Names(proj.p, "dev", None)
    run = {"status": "ok", "run_id": "r1", "started_at": "2026-10-02T00:00:00+00:00", "seconds": 1}
    ev = openlineage.entity_event(proj.p, names, "gold.fact_sales", run)
    fields = ev["outputs"][0]["facets"].get("columnLineage", {}).get("fields", {})
    assert all(f["field"] != "gross" for c in fields.values() for f in c["inputFields"])
    assert "net_amount" not in fields
    read = {f["name"] for i in ev["inputs"] for f in i["facets"]["schema"]["fields"]}
    assert "gross" not in read and "order_id" in read
