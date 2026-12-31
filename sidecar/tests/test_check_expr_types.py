"""A ``[[check]]`` or ``[[derive]]`` expression that parses but can't run on its columns' types: the save gate
works out what it gives from the contract's declared types (on an empty frame) and refuses it, so the run
never fails on it with a raw Polars error. Columns whose types aren't known keep today's behaviour."""

from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

import pytest

from fabric_desktop.meta import Engine, GateError, LocalStore, validate
from fabric_desktop.meta import engine as engine_mod
from fabric_desktop.meta.project import MAX_EXPR_DEPTH, MAX_EXPR_OPERATORS
from fabric_desktop.meta.templates import init_project
from tests.cpu_time import gc_paused

DAY1, DAY2 = dt.date(2026, 10, 1), dt.date(2026, 10, 2)
SAMPLE_CHECK = "name = \"returns_are_negative\"\nexpr = \"status <> 'returned' or amount < 0\""
SAMPLE_DERIVE = 'expr = "amount - coalesce(discount, 0)"'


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

    def errors(self) -> list[str]:
        return validate(self.p, DAY2)

    def run(self, name: str, backfill: str | None = None):
        return Engine(self.p, self.dev, DAY2).run(name, backfill=backfill)


def toml_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def with_check(r: Repo, expr: str, name: str = "rule", entity: str = "silver.orders") -> Repo:
    if entity == "silver.orders":
        return r.edit(entity, SAMPLE_CHECK, f'name = "{name}"\nexpr = {toml_str(expr)}')  # on_fail stays quarantine
    f = r.root / "metadata" / "entities" / f"{entity}.toml"
    f.write_text(f.read_text(encoding="utf-8") + f'\n[[check]]\nname = "{name}"\nexpr = {toml_str(expr)}\n',
                 encoding="utf-8")
    r.p.reload()
    return r


def with_derive(r: Repo, expr: str) -> Repo:
    return r.edit("silver.orders", SAMPLE_DERIVE, f"expr = {toml_str(expr)}")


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


# ---- a check that compares values of different types


def test_a_number_compared_with_text_is_refused_by_name(proj):
    errs = with_check(proj, "amount > 'abc'").errors()
    assert errs == [("silver.orders: [[check]] rule compares or combines values of different types (amount is a "
                     "number). Compare a column with a value of its own type, like amount > 0")]


def test_text_compared_with_a_number_is_refused(proj):
    errs = with_check(proj, "status > 1").errors()
    assert errs == [("silver.orders: [[check]] rule compares or combines values of different types (status is "
                     "text). Compare a column with a value of its own type, like status = 'some value'")]


def test_a_date_compared_with_text_is_refused_and_told_how_to_write_a_date(proj):
    errs = with_check(proj, "order_date > '2026-01-01'").errors()
    assert errs == [("silver.orders: [[check]] rule compares or combines values of different types (order_date is "
                     "a date). Compare a column with a value of its own type, like order_date > date '2026-01-01'")]
    proj.edit("silver.orders", "order_date > '2026-01-01'", "order_date > date '2026-01-01'")
    assert proj.errors() == []


def test_two_columns_of_different_types_are_both_named(proj):
    errs = with_check(proj, "amount + status > 0").errors()
    assert errs == [("silver.orders: [[check]] rule compares or combines values of different types (amount is a "
                     "number, status is text). Compare a column with a value of its own type, like amount > 0")]


def test_an_in_list_of_the_wrong_type_is_refused(proj):
    assert with_check(proj, "amount in ('a', 'b')").errors() == [
        ("silver.orders: [[check]] rule compares or combines values of different types (amount is a number). "
        "Compare a column with a value of its own type, like amount > 0")]


# ---- a check that doesn't give true or false


def test_a_number_is_not_true_or_false(proj):
    assert with_check(proj, "amount + 1").errors() == [
        "silver.orders: [[check]] rule gives a number, not true or false. Compare it, like amount + 1 > 0"]


def test_a_whole_number_is_refused_too_though_the_run_would_not_stop_on_it(proj):
    # ~ on a whole number is a bitwise not, so this one wouldn't even fail cleanly
    assert with_check(proj, "order_id + 1").errors() == [
        "silver.orders: [[check]] rule gives a number, not true or false. Compare it, like order_id + 1 > 0"]


def test_a_text_column_alone_is_not_true_or_false(proj):
    assert with_check(proj, "status").errors() == [
        "silver.orders: [[check]] rule gives text, not true or false. Compare it, like status = 'some value'"]


def test_a_date_column_alone_is_not_true_or_false(proj):
    assert with_check(proj, "order_date").errors() == [
        "silver.orders: [[check]] rule gives a date, not true or false. Compare it, like order_date > date '2026-01-01'"]


def test_a_check_without_a_name_is_named_by_its_expression(proj):
    proj.edit("silver.orders", SAMPLE_CHECK, 'expr = "amount * 2"')
    assert proj.errors() == [
        "silver.orders: [[check]] 'amount * 2' gives a number, not true or false. Compare it, like amount * 2 > 0"]


def test_a_long_expression_is_compared_by_its_first_column_in_the_example(proj):
    expr = "coalesce(amount, discount, amount, discount, 0) * 100"
    assert with_check(proj, expr).errors() == [
        "silver.orders: [[check]] rule gives a number, not true or false. Compare it, like amount > 0"]


def test_a_check_on_a_bronze_entity_reads_its_contract_types_too(proj):
    # A check runs after the output contract has cast every column, so even a file source's types are known.
    assert with_check(proj, "amount - 1", entity="bronze.orders").errors() == [
        "bronze.orders: [[check]] rule gives a number, not true or false. Compare it, like amount - 1 > 0"]


# ---- checks that are fine


@pytest.mark.parametrize("expr", [
    "status <> 'returned' or amount < 0",
    "amount > 0 and status = 'shipped'",
    "coalesce(discount, 0) >= 0",
    "order_date > date '2026-01-01'",
    "order_date > 5",
    "status like 's%'",
    "status in ('shipped', 'returned')",
    "amount between 0 and 1000",
    "amount > 0 or null",
    "order_id > 1.5",
    "upper(status) = 'SHIPPED'",
    "length(status) < 20",
    "amount / 0 > 1",
    "case when amount > 0 then true else false end",
    "cast(status as int) > 0",  # fails on some rows' values, not on the types: the gate can't know the values
    "status is not null",
    "true",
    "net_amount <= amount",
])
def test_a_valid_check_still_passes(proj, expr):
    assert with_check(proj, expr).errors() == []


def test_null_is_let_through_because_the_engine_reads_it_as_false(repo):
    # The engine fills a check's nulls with false, so a check that gives only nulls fails every row; it runs.
    with_check(repo, "null")
    assert repo.errors() == []
    res = repo.run("silver.orders", backfill="full")
    assert res.status == "ok", res.message
    assert res.quarantined == 6


# ---- the gate and the run agree


def test_the_run_fails_on_what_the_gate_refuses(repo, monkeypatch):
    with_check(repo, "amount > 'abc'")
    assert repo.errors()
    with pytest.raises(GateError):
        repo.run("silver.orders", backfill="full")
    # Past the gate, the run fails on the same expression: the gate refuses only what the run can't do.
    monkeypatch.setattr(engine_mod, "validate", lambda *a, **k: [])
    res = repo.run("silver.orders", backfill="full")
    assert res.status == "failed" and "compare" in res.message


def test_the_run_fails_on_a_check_that_gives_a_number(repo, monkeypatch):
    with_check(repo, "amount + 1")
    assert repo.errors()
    monkeypatch.setattr(engine_mod, "validate", lambda *a, **k: [])
    res = repo.run("silver.orders", backfill="full")
    assert res.status == "failed" and "not supported" in res.message


def test_a_check_the_gate_passes_runs(repo):
    with_check(repo, "amount > 0 or status = 'returned'")
    assert repo.errors() == []
    res = repo.run("silver.orders", backfill="full")
    assert res.status == "ok", res.message


# ---- derive


def test_a_derive_that_combines_a_number_with_text_is_refused(proj):
    assert with_derive(proj, "amount - 'x'").errors() == [
        ("silver.orders: [[derive]] net_amount compares or combines values of different types (amount is a "
        "number). Compare a column with a value of its own type, like amount > 0")]


def test_a_derive_whose_result_cant_be_stored_as_its_contract_type_is_refused(proj):
    proj.edit("silver.orders", 'net_amount = "float64"', 'net_amount = "bool"')
    assert with_derive(proj, "order_date").errors() == [
        ("silver.orders: [[derive]] net_amount gives a date, which can't be stored as its contract type bool. "
        "Change the expression or the contract type of net_amount")]


def test_the_run_fails_on_a_derive_the_gate_refuses(repo, monkeypatch):
    repo.edit("silver.orders", 'net_amount = "float64"', 'net_amount = "bool"')
    with_derive(repo, "order_date")
    assert repo.errors()
    monkeypatch.setattr(engine_mod, "validate", lambda *a, **k: [])
    res = repo.run("silver.orders", backfill="full")
    assert res.status == "failed", res.message


@pytest.mark.parametrize("expr, contract", [
    ("amount - coalesce(discount, 0)", "float64"),
    ("amount", "string"),  # a number is stored as text
    ("status", "float64"),  # text that isn't a number goes to quarantine, as today: values, not types
    ("order_date", "string"),
    ("amount > 10", "bool"),
    ("order_id * 2", "int32"),
    ("null", "date"),
    ("cast(amount as int)", "decimal(10,2)"),
])
def test_a_derive_the_engine_can_store_still_passes(proj, expr, contract):
    proj.edit("silver.orders", 'net_amount = "float64"', f'net_amount = "{contract}"')
    assert with_derive(proj, expr).errors() == []


def test_a_derive_the_gate_passes_runs(repo):
    repo.edit("silver.orders", 'net_amount = "float64"', 'net_amount = "string"')
    repo.edit("silver.orders", "[contract]", "[contract]\noverwrite_schema = true")
    with_derive(repo, "amount")
    assert repo.errors() == []
    res = repo.run("silver.orders", backfill="full")
    assert res.status == "ok", res.message


def test_a_derive_from_an_earlier_derive_knows_its_type(proj):
    proj.edit("silver.orders", SAMPLE_DERIVE, 'expr = "status"\n\n[[derive]]\ncolumn = "flag"\nexpr = "net_amount > 0"')
    assert proj.errors() == [
        ("silver.orders: [[derive]] flag compares or combines values of different types (net_amount is text). "
        "Compare a column with a value of its own type, like net_amount = 'some value'"),
        ("silver.orders: [[derive]] flag isn't in [contract.columns], so the run drops it before writing "
         "silver.orders. Add flag to [contract.columns], or take out the derive")]


def test_a_renamed_source_column_keeps_its_type(proj):
    proj.edit("gold.fact_sales", '[source]\nentity = "silver.orders"', '[source]\nentity = "silver.orders"\n'
              'rename = { status = "state" }\n\n[[derive]]\ncolumn = "net_amount"\nexpr = "state + 1"')
    assert ("gold.fact_sales: [[derive]] net_amount compares or combines values of different types (state is text). "
            "Compare a column with a value of its own type, like state = 'some value'") in proj.errors()


# ---- columns whose types aren't known: today's behaviour


def test_a_derive_on_a_file_source_is_not_type_checked(proj):
    # A CSV's types are inferred when it is read, so the gate can't know them.
    f = proj.root / "metadata" / "entities" / "bronze.orders.toml"
    f.write_text(f.read_text(encoding="utf-8").replace('status = "string"', 'status = "string"\nflag = "string"')
                 + '\n[[derive]]\ncolumn = "flag"\nexpr = "amount > \'abc\'"\n', encoding="utf-8")
    proj.p.reload()
    assert proj.errors() == []


def test_a_derive_on_a_cleaned_column_whose_type_may_change_is_not_type_checked(proj):
    proj.edit("silver.orders", '[[clean]]\ndedupe_keep', '[[clean]]\ncolumn = "status"\nparse_date = ["yyyy-MM-dd"]'
              '\n\n[[clean]]\ndedupe_keep')
    assert with_derive(proj, "status + 1").errors() == []


def test_a_derive_overwritten_by_a_hook_is_not_cast_checked(proj):
    proj.edit("silver.orders", 'net_amount = "float64"', 'net_amount = "bool"')
    with_derive(proj, "order_date")
    proj.edit("silver.orders", "[[derive]]", '[hooks]\nafter_clean = "transforms.x:y"\n\n[[derive]]')
    assert not [m for m in proj.errors() if "[[derive]]" in m]


def test_a_check_on_a_column_a_hook_adds_is_not_type_checked(proj):
    # Left out of the contract, the run drops it before checks: that is the one thing said (see
    # test_check_contract_columns.py), not a type problem as well.
    proj.edit("silver.orders", SAMPLE_CHECK, 'name = "rule"\nexpr = "score + \'x\' > 0"')
    proj.edit("silver.orders", "[[derive]]", '[hooks]\nadds = ["score"]\nafter_clean = "transforms.x:y"\n\n[[derive]]')
    assert [m for m in proj.errors() if "[[check]]" in m] == [
        ("silver.orders: [[check]] rule uses score, which isn't in [contract.columns], so the run drops it before "
        "checks. Add score to the contract or check a contract column")]


def test_a_check_on_a_derived_column_with_a_contract_type_is_type_checked(proj):
    assert with_check(proj, "net_amount").errors() == [
        "silver.orders: [[check]] rule gives a number, not true or false. Compare it, like net_amount > 0"]


# ---- safe: unchanged parse messages, no values, quick on the largest expressions


def test_the_does_not_parse_message_is_unchanged(proj):
    assert with_check(proj, "amount >").errors() == [
        "silver.orders: check rule: expression 'amount >' does not parse (SQLInterfaceError)"]


def test_an_unknown_column_is_reported_as_before_and_not_typed(proj):
    assert with_check(proj, "nope > 'x'").errors() == ["silver.orders: check rule: uses unknown column nope"]


def test_messages_never_hold_polars_error_text_or_the_expression_s_values(proj):
    errs = with_check(proj, "amount > 'secret-value'").errors()
    assert len(errs) == 1
    assert "secret-value" not in errs[0] and "error occurred" not in errs[0] and "f64" not in errs[0]


def test_a_bad_regular_expression_is_refused(proj):
    assert with_check(proj, "regexp_like(status, '[')").errors() == [
        "silver.orders: [[check]] rule has a pattern that isn't a valid regular expression. Fix the pattern"]


@pytest.mark.parametrize("expr, refused", [
    (" + ".join(["amount"] * (MAX_EXPR_OPERATORS + 2)), "does not parse"),  # over the cap: refused before Polars
    (" + ".join(["amount"] * (MAX_EXPR_OPERATORS - 1)), "gives a number"),
    ("(" * MAX_EXPR_DEPTH + "amount" + ")" * MAX_EXPR_DEPTH + " + 'x' > 0", "different types"),
    ("coalesce(" * (MAX_EXPR_DEPTH - 1) + "amount" + ")" * (MAX_EXPR_DEPTH - 1) + " > 'x'", "different types"),
    ("cast(" * (MAX_EXPR_DEPTH - 1) + "amount" + " as double)" * (MAX_EXPR_DEPTH - 1) + " > 'x'", "different types"),
])
def test_the_largest_expressions_the_caps_allow_are_typed_quickly(proj, expr, refused):
    with_check(proj, expr)
    with gc_paused():
        t0 = time.thread_time()
        errs = proj.errors()
        assert time.thread_time() - t0 < 5
    assert len(errs) == 1 and refused in errs[0], errs


# ---- projects that run, which the derive type check must not refuse (mutation survivors on #3635)


def test_a_derive_the_lookup_overwrites_is_not_checked_against_its_contract_type(repo):
    # A list can't be stored as int64, but the [[lookup]] runs after the derive and puts the dimension's
    # key in customer_sk, so the run stores a number.
    repo.edit("gold.fact_sales", "[[lookup]]", '[[derive]]\ncolumn = "customer_sk"\n'
              "expr = \"string_to_array(status, ',')\"\n\n[[lookup]]")
    assert repo.errors() == []
    res = repo.run("gold.fact_sales", backfill="full")
    assert res.status == "ok", res.message


def test_the_entity_s_own_key_column_has_the_key_store_s_type_not_the_source_s(repo):
    # bronze.orders writes customer_sk as text, but silver.orders' [[keys]] puts a whole-number key in it
    # before [[derive]] runs, so customer_sk * 0 adds a number.
    repo.edit("bronze.orders", 'status = "string"', 'status = "string"\ncustomer_sk = "string"')
    f = repo.root / "metadata" / "entities" / "bronze.orders.toml"
    f.write_text(f.read_text(encoding="utf-8") + "\n[[derive]]\ncolumn = \"customer_sk\"\n"
                 "expr = \"concat('c', cast(customer_id as varchar))\"\n", encoding="utf-8")
    repo.p.reload()
    with_derive(repo, "amount - coalesce(discount, 0) + customer_sk * 0")
    assert repo.errors() == []
    for name in ("bronze.orders", "silver.orders"):
        res = repo.run(name, backfill="full")
        assert res.status == "ok", (name, res.message)


def test_two_columns_renamed_onto_one_name_are_said_once_as_a_clash(proj):
    # The clash is what the run fails on. Which of the two columns' types the name has isn't known, so the
    # derive that reads it isn't refused for a type as well (status's text taken for amount's number).
    proj.edit("gold.fact_sales", '[source]\nentity = "silver.orders"', '[source]\nentity = "silver.orders"\n'
              'rename = { status = "amount" }\n\n[[derive]]\ncolumn = "net_amount"\nexpr = "amount - 1"')
    assert proj.errors() == [
        ("gold.fact_sales: source rename gives two columns the name amount (status and amount itself), and a "
         "table can't hold both; rename amount too, or pick another new name")]


def test_a_derive_whose_type_isn_t_known_forgets_the_column_s_earlier_type(repo):
    # status is text in silver.orders, but the first derive gives it a number (customer_sk, gold.fact_sales'
    # own lookup key, has no known type here). The second derive mustn't be checked against text.
    repo.edit("gold.fact_sales", "[[check]]", '[[derive]]\ncolumn = "status"\nexpr = "customer_sk + 0"\n\n'
              '[[derive]]\ncolumn = "net_amount"\nexpr = "status * 1.0"\n\n[[check]]')
    assert repo.errors() == []
    res = repo.run("gold.fact_sales", backfill="full")
    assert res.status == "ok", res.message
