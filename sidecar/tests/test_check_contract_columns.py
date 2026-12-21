"""A column a run doesn't have where it is read. ``_contract_out`` keeps the contract's columns and drops the
rest before checks run, and a dimension's surrogate key, a Type 2 dimension's history columns and soft-delete
marks are only added as the table is written, after checks. So a ``[[check]]`` (or an ``[scd]`` list, which the
merge reads after checks too) on a derived column left out of the contract, or on ``is_current``, passed the
save gate and failed the run with a raw Polars error. ``[[clean]] dedupe_keep`` sorts before ``[[derive]]``
runs and wasn't checked at all; ``[catalog.columns]`` described columns the table never gets. Real Delta
tables in a temp folder."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from fabric_desktop.meta import Engine, GateError, LocalStore, validate
from fabric_desktop.meta import engine as engine_mod
from fabric_desktop.meta.templates import init_project

DAY1, DAY2 = dt.date(2026, 10, 1), dt.date(2026, 10, 2)
ORDERS_CHECK = '[[check]]\nname = "returns_are_negative"'
GROSS = '[[derive]]\ncolumn = "gross"\nexpr = "amount * 2"\n\n'


class Repo:
    def __init__(self, root: Path):
        self.root = root
        self.p = init_project(root, "3", "Chris", True)
        self.dev = LocalStore(root / ".local" / "dev", "dev")

    def edit(self, name: str, old: str, new: str) -> Repo:
        f = self.root / "metadata" / "entities" / f"{name}.toml"
        text = f.read_text(encoding="utf-8")
        assert old in text, f"{old!r} not in {name}"
        f.write_text(text.replace(old, new, 1), encoding="utf-8")
        self.p.reload()
        return self

    def add(self, name: str, text: str) -> Repo:
        f = self.root / "metadata" / "entities" / f"{name}.toml"
        f.write_text(f.read_text(encoding="utf-8") + "\n" + text, encoding="utf-8")
        self.p.reload()
        return self

    def errors(self) -> list[str]:
        """The gate's messages, but the one for a derive the contract leaves out (WR-678, held in
        test_contract_drops_columns.py): these tests are about what reads such a column."""
        return [m for m in validate(self.p, DAY2) if not m.endswith("or take out the derive")]

    def run(self, name: str, backfill: str | None = "full"):
        return Engine(self.p, self.dev, DAY2).run(name, backfill=backfill)


def gross_check(r: Repo, check: str) -> Repo:
    """silver.orders derives gross, which isn't in its contract, and checks it."""
    return r.edit("silver.orders", ORDERS_CHECK, f"{GROSS}[[check]]\n{check}\non_fail = \"warn\"\n\n{ORDERS_CHECK}")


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


def bypassed_run(r: Repo, name: str, monkeypatch) -> object:
    """The gate refuses it; past the gate, the run fails as the message says it would."""
    assert r.errors()
    with pytest.raises(GateError):
        r.run(name)
    monkeypatch.setattr(engine_mod, "validate", lambda *a, **k: [])
    return r.run(name)


# ---- a [[check]] on a derived column the contract leaves out


def test_a_column_check_on_a_derived_column_not_in_the_contract_is_refused(proj):
    assert gross_check(proj, 'column = "gross"\nnot_null = true').errors() == [
        ("silver.orders: [[check]] gross uses gross, which isn't in [contract.columns], so the run drops it before "
        "checks. Add gross to the contract or check a contract column")]


def test_an_expression_check_on_it_is_refused_once_by_its_name(proj):
    assert gross_check(proj, 'name = "gross_sign"\nexpr = "gross >= 0 or amount < 0"').errors() == [
        ("silver.orders: [[check]] gross_sign uses gross, which isn't in [contract.columns], so the run drops it "
        "before checks. Add gross to the contract or check a contract column")]


def test_an_unnamed_expression_check_is_named_by_its_expression(proj):
    assert gross_check(proj, 'expr = "gross >= 0"').errors() == [
        ("silver.orders: [[check]] 'gross >= 0' uses gross, which isn't in [contract.columns], so the run drops it "
        "before checks. Add gross to the contract or check a contract column")]


@pytest.mark.parametrize("check", ['accepted_values = [1.0, 2.0]', 'range = { min = 0 }', 'unique = true'])
def test_every_check_that_reads_its_column_is_refused(proj, check):
    errs = gross_check(proj, f'column = "gross"\n{check}').errors()
    assert len(errs) == 1 and "[[check]] gross uses gross, which isn't in [contract.columns]" in errs[0]


def test_a_check_on_a_column_nothing_has_keeps_the_unknown_column_message_alone(proj):
    assert gross_check(proj, 'column = "ghost"\nnot_null = true').errors() == [
        "silver.orders: check on unknown column ghost"]
    proj.edit("silver.orders", 'column = "ghost"\nnot_null = true', 'name = "g"\nexpr = "ghost > 0"')
    assert proj.errors() == ["silver.orders: check g: uses unknown column ghost"]


def test_system_columns_are_unknown_to_a_check_as_before(proj):
    # _run_id and _loaded_at are stamped on as the table is written, after checks.
    assert gross_check(proj, 'name = "r"\nexpr = "_run_id is not null"').errors() == [
        "silver.orders: check r: uses unknown column _run_id"]


def test_adding_the_derived_column_to_the_contract_clears_it_and_the_run_checks_it(repo):
    gross_check(repo, 'column = "gross"\nnot_null = true')
    repo.edit("silver.orders", 'net_amount = "float64"', 'net_amount = "float64"\ngross = "float64"')
    assert repo.errors() == []
    res = repo.run("silver.orders")
    assert res.status == "ok", res.message


def test_the_run_fails_on_the_check_the_gate_refuses(repo, monkeypatch):
    gross_check(repo, 'column = "gross"\nnot_null = true')
    res = bypassed_run(repo, "silver.orders", monkeypatch)
    assert res.status == "failed"
    assert res.message.startswith("ColumnNotFoundError") and "gross" in res.message


def test_the_run_fails_on_the_expression_check_the_gate_refuses(repo, monkeypatch):
    gross_check(repo, 'name = "gross_sign"\nexpr = "gross >= 0"')
    res = bypassed_run(repo, "silver.orders", monkeypatch)
    assert res.status == "failed"
    assert res.message.startswith("ColumnNotFoundError") and "gross" in res.message


def test_a_custom_check_with_a_column_setting_is_not_refused(proj):
    # A python check reads the rows itself; its column setting is never read by the run.
    gross_check(proj, 'column = "gross"\npython = "transforms.nothing:here"')
    assert not [m for m in proj.errors() if "isn't in [contract.columns]" in m]


def test_a_lookup_column_left_out_of_the_contract_is_refused(proj):
    proj.edit("gold.fact_sales", 'customer_sk = "int64"\n', "")
    proj.add("gold.fact_sales", '[[check]]\ncolumn = "customer_sk"\nnot_null = true\non_fail = "warn"\n')
    assert proj.errors() == [
        ("gold.fact_sales: [[check]] customer_sk uses customer_sk, which isn't in [contract.columns], so the run "
        "drops it before checks. Add customer_sk to the contract or check a contract column")]


# ---- a [[check]] on a column the run adds as it writes


def test_a_check_on_is_current_is_refused(proj):
    proj.add("gold.dim_customer", '[[check]]\nname = "cur"\nexpr = "is_current"\non_fail = "warn"\n')
    assert proj.errors() == [
        ("gold.dim_customer: [[check]] cur uses is_current, which the run adds when it writes the table, after "
        "checks. Check a column the rows have before the write instead")]


def test_listing_valid_from_in_the_contract_does_not_make_it_there_for_checks(proj):
    proj.edit("gold.dim_customer", 'email = "string"', 'email = "string"\nvalid_from = "date"')
    proj.add("gold.dim_customer", '[[check]]\ncolumn = "valid_from"\nnot_null = true\non_fail = "warn"\n')
    assert proj.errors() == [
        ("gold.dim_customer: [[check]] valid_from uses valid_from, which the run adds when it writes the table, "
        "after checks. Check a column the rows have before the write instead")]


def test_the_run_fails_on_is_current(repo, monkeypatch):
    repo.add("gold.dim_customer", '[[check]]\nname = "cur"\nexpr = "is_current"\non_fail = "warn"\n')
    res = bypassed_run(repo, "gold.dim_customer", monkeypatch)
    assert res.status == "failed"
    assert res.message.startswith("ColumnNotFoundError") and "is_current" in res.message


def test_a_surrogate_key_the_source_gives_is_there_for_checks(repo):
    # silver.customers writes customer_sk ([[keys]]), so gold.dim_customer's rows have it before the merge.
    repo.add("gold.dim_customer", '[[check]]\ncolumn = "customer_sk"\nnot_null = true\non_fail = "warn"\n')
    assert repo.errors() == []
    res = repo.run("gold.dim_customer")
    assert res.status == "ok", res.message


def test_a_surrogate_key_only_the_write_makes_is_refused(proj, monkeypatch):
    proj.edit("gold.dim_customer", 'surrogate_key = "customer_sk"', 'surrogate_key = "cust_key"')
    proj.edit("gold.dim_customer", 'customer_sk = "int64"', 'cust_key = "int64"')
    assert proj.errors() == []
    proj.add("gold.dim_customer", '[[check]]\ncolumn = "cust_key"\nnot_null = true\non_fail = "warn"\n')
    assert proj.errors() == [
        ("gold.dim_customer: [[check]] cust_key uses cust_key, which the run adds when it writes the table, after "
        "checks. Check a column the rows have before the write instead")]


def test_the_run_fails_on_a_surrogate_key_only_the_write_makes(repo, monkeypatch):
    repo.edit("gold.dim_customer", 'surrogate_key = "customer_sk"', 'surrogate_key = "cust_key"')
    repo.edit("gold.dim_customer", 'customer_sk = "int64"', 'cust_key = "int64"')
    repo.add("gold.dim_customer", '[[check]]\ncolumn = "cust_key"\nnot_null = true\non_fail = "warn"\n')
    res = bypassed_run(repo, "gold.dim_customer", monkeypatch)
    assert res.status == "failed"
    assert res.message.startswith("ColumnNotFoundError") and "cust_key" in res.message


# ---- [scd] tracked and type1: the merge reads them after the contract too


def test_a_tracked_derived_column_not_in_the_contract_is_refused(proj):
    proj.edit("gold.dim_customer", 'tracked = ["segment", "city"]', 'tracked = ["segment", "city", "region"]')
    proj.edit("gold.dim_customer", "[contract]", '[[derive]]\ncolumn = "region"\nexpr = "upper(city)"\n\n[contract]')
    assert proj.errors() == [
        ("gold.dim_customer: [scd] tracked lists region, which isn't a column gold.dim_customer writes; add it to "
        "[contract.columns] or take it out of tracked")]
    proj.edit("gold.dim_customer", 'email = "string"', 'email = "string"\nregion = "string"')
    assert proj.errors() == []


def test_the_run_fails_on_the_tracked_column_the_gate_refuses(repo, monkeypatch):
    repo.edit("gold.dim_customer", 'tracked = ["segment", "city"]', 'tracked = ["segment", "city", "region"]')
    repo.edit("gold.dim_customer", "[contract]", '[[derive]]\ncolumn = "region"\nexpr = "upper(city)"\n\n[contract]')
    res = bypassed_run(repo, "gold.dim_customer", monkeypatch)
    assert res.status == "failed"
    assert res.message.startswith("ColumnNotFoundError") and "region" in res.message


# ---- [[clean]] dedupe_keep: sorts before [[derive]] runs


def test_dedupe_keep_on_a_derived_column_is_refused(proj):
    proj.edit("silver.orders", 'dedupe_keep = "newest:modified_at"', 'dedupe_keep = "newest:net_amount"')
    assert proj.errors() == [
        ("silver.orders: [[clean]] dedupe_keep sorts by net_amount, which the rows don't have when the clean step "
        "runs (it isn't a source column). Sort by a column the source gives, like dedupe_keep = "
        '"newest:modified_at"')]


def test_dedupe_keep_on_a_column_nothing_has_is_refused(proj):
    proj.edit("silver.orders", 'dedupe_keep = "newest:modified_at"', 'dedupe_keep = "newest:changed"')
    assert proj.errors() == [
        ("silver.orders: [[clean]] dedupe_keep sorts by changed, which the rows don't have when the clean step "
        "runs (it isn't a source column). Sort by a column the source gives, like dedupe_keep = "
        '"newest:modified_at"')]


def test_dedupe_keep_without_a_column_is_refused(proj):
    proj.edit("silver.orders", 'dedupe_keep = "newest:modified_at"', 'dedupe_keep = "newest"')
    assert proj.errors() == [
        ("silver.orders: [[clean]] dedupe_keep doesn't name a column to sort by. Name one after the colon, "
         'like dedupe_keep = "newest:modified_at"')]


@pytest.mark.parametrize("which", ["newst", "Newest", "last", " newest"])
def test_dedupe_keep_in_a_direction_the_run_doesn_t_know_is_refused(proj, which):
    proj.edit("silver.orders", 'dedupe_keep = "newest:modified_at"', f'dedupe_keep = "{which}:modified_at"')
    assert proj.errors() == [
        (f'silver.orders: [[clean]] dedupe_keep starts with "{which}", which isn\'t newest or oldest, so the run '
         'would keep the oldest row of each key. Start it with newest: or oldest:, like dedupe_keep = '
         '"newest:modified_at"')]


def _dupes(r: Repo) -> None:
    """Order 100 a second time in bronze.orders' files, modified later and with another amount."""
    folder = r.root / ".local" / "dev" / "LH_Bronze" / "Files" / "landing" / "orders"
    lines = next(iter(sorted(folder.glob("*.csv")))).read_text(encoding="utf-8").splitlines()
    row = next(line.split(",") for line in lines[1:] if line.startswith("100,"))
    cols = lines[0].split(",")
    row[cols.index("amount")], row[cols.index("modified_at")] = "999.00", "2026-10-02"
    (folder / "orders_2026-10-02.csv").write_text(lines[0] + "\n" + ",".join(row) + "\n", encoding="utf-8")


@pytest.mark.parametrize("which, amount", [("newest", 999.0), ("oldest", None), ("newst", None)])
def test_the_run_keeps_the_newest_only_for_newest(repo, monkeypatch, which, amount):
    # The engine keeps the last row of a key, sorted, for newest and the first for any other word: a typo runs,
    # and quietly keeps the oldest. That is what the gate refuses.
    _dupes(repo)
    repo.edit("silver.orders", 'dedupe_keep = "newest:modified_at"', f'dedupe_keep = "{which}:modified_at"')
    assert bool(repo.errors()) == (which == "newst")
    monkeypatch.setattr(engine_mod, "validate", lambda *a, **k: [])
    for name in ("bronze.orders", "silver.orders"):
        res = repo.run(name)
        assert res.status == "ok", (name, res.message)
    kept = repo.dev.read("LH_Silver", "dbo", "orders").filter(order_id=100)["amount"].to_list()
    assert len(kept) == 1 and (kept[0] == amount if amount else kept[0] != 999.0)


def test_the_run_fails_on_the_dedupe_the_gate_refuses(repo, monkeypatch):
    repo.edit("silver.orders", 'dedupe_keep = "newest:modified_at"', 'dedupe_keep = "newest:net_amount"')
    res = bypassed_run(repo, "silver.orders", monkeypatch)
    assert res.status == "failed"
    assert res.message.startswith("ColumnNotFoundError") and "net_amount" in res.message


# ---- [catalog.columns]: what the table has


def test_the_catalog_of_a_derived_column_not_in_the_contract_is_refused(repo, monkeypatch):
    repo.edit("silver.orders", ORDERS_CHECK, f"{GROSS}[catalog.columns.gross]\ndescription = \"x\"\n\n{ORDERS_CHECK}")
    assert repo.errors() == [
        ("silver.orders: catalog describes column gross, which isn't in [contract.columns], so the run drops it and "
        "the table doesn't have it. Add gross to the contract or take it out of [catalog.columns]")]
    monkeypatch.setattr(engine_mod, "validate", lambda *a, **k: [])
    assert repo.run("silver.orders").status == "ok"
    assert "gross" not in Engine(repo.p, repo.dev, DAY2).read_entity("silver.orders").columns  # never in the table


def test_the_catalog_of_columns_the_write_adds_is_kept(proj):
    proj.add("gold.dim_customer", '[catalog.columns.is_current]\ndescription = "x"\n'
             '[catalog.columns.customer_sk]\ndescription = "y"\n')
    assert proj.errors() == []
