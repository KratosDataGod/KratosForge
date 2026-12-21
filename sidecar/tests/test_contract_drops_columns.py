"""WR-678: a column a ``[hooks]`` function adds, or a ``[[derive]]`` makes, that ``[contract.columns]`` doesn't
list is dropped by ``_contract_out`` before the write. The save gate let that through without a word, and the run
dropped the data silently. The gate now refuses it by name, unless a later derive or lookup reads it
first. Lineage says the same as the run: the column is written only when the contract lists it."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pytest

from fabric_desktop.meta import Engine, GateError, LocalStore, validate
from fabric_desktop.meta import engine as engine_mod
from fabric_desktop.meta.lineage import entity_columns_names, upstream
from fabric_desktop.meta.templates import init_project

DAY1 = dt.date(2026, 10, 1)
CHECKS = '[[check]]\ncolumn = "order_id"'
HOOK = '''import polars as pl


def add_score(df, ctx):
    return df.with_columns(pl.lit(7).alias("score"))
'''


class Repo:
    def __init__(self, root: Path):
        self.root = root
        self.p = init_project(root, "3", "Chris", True)
        self.dev = LocalStore(root / ".local" / "dev", "dev")
        (root / "transforms" / "wr678.py").write_text(HOOK, encoding="utf-8")

    def edit(self, old: str, new: str) -> Repo:
        f = self.root / "metadata" / "entities" / "silver.orders.toml"
        text = f.read_text(encoding="utf-8")
        assert old in text, old
        f.write_text(text.replace(old, new, 1), encoding="utf-8")
        self.p.reload()
        return self

    def hook(self, point: str = "after_clean", listed: bool = False) -> Repo:
        if listed:
            self.edit('net_amount = "float64"\n', 'net_amount = "float64"\nscore = "int32"\n')
        return self.edit(CHECKS, f'[hooks]\n{point} = "transforms.wr678:add_score"\nadds = ["score"]\nowner = "Chris"\ntest = "transforms/wr678.py"\n\n{CHECKS}')

    def errors(self) -> list[str]:
        return validate(self.p, DAY1)


@pytest.fixture
def r(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(tmp_path / "project"))
    repo = Repo(tmp_path / "project")
    yield repo
    for name in [m for m in sys.modules if m == "transforms" or m.startswith("transforms.")]:
        del sys.modules[name]


def dropped(col: str, how: str) -> str:
    if how == "hook":
        return (f"silver.orders: [hooks] adds {col}, but [contract.columns] doesn't list it, so the run drops it "
                f"before writing silver.orders. Add {col} to [contract.columns], or take it out of adds")
    return (f"silver.orders: [[derive]] {col} isn't in [contract.columns], so the run drops it before writing "
            f"silver.orders. Add {col} to [contract.columns], or take out the derive")


@pytest.mark.parametrize("point", ["after_clean", "before_write"])
def test_a_hook_column_the_contract_leaves_out_is_refused_by_name(r, point):
    assert r.errors() == []
    assert r.hook(point).errors() == [dropped("score", "hook")]


@pytest.mark.parametrize("point", ["after_clean", "before_write"])
def test_a_hook_column_the_contract_lists_is_written_and_lineage_says_so(r, point):
    r.hook(point, listed=True)
    assert r.errors() == []
    results = Engine(r.p, r.dev, DAY1).run_many()
    assert [x.status for x in results] == ["ok"] * 6, [(x.entity, x.message) for x in results]
    written = Engine(r.p, r.dev, DAY1).read_entity("silver.orders")
    assert written.height and set(written["score"].to_list()) == {7}
    assert "score" in entity_columns_names(r.p, "silver.orders")
    assert upstream(r.p, "silver.orders", "score")[0]["how"] == "custom"


def test_past_the_gate_the_run_drops_it_as_the_message_says_and_lineage_agrees(r, monkeypatch):
    r.hook()
    with pytest.raises(GateError):
        Engine(r.p, r.dev, DAY1).run_many()
    monkeypatch.setattr(engine_mod, "validate", lambda *a, **k: [])
    results = Engine(r.p, r.dev, DAY1).run_many()
    assert [x.status for x in results] == ["ok"] * 6, [(x.entity, x.message) for x in results]
    written = Engine(r.p, r.dev, DAY1).read_entity("silver.orders")
    assert written.height and "score" not in written.columns
    assert "score" not in entity_columns_names(r.p, "silver.orders")
    assert upstream(r.p, "silver.orders", "score")[0]["note"] == (
        "silver.orders doesn't write score. Its [hooks] adds score, but [contract.columns] doesn't list it, so the "
        "run drops it before the write")


def test_a_derived_column_the_contract_leaves_out_is_refused_by_name(r):
    r.edit("[[check]]\ncolumn = \"order_id\"", '[[derive]]\ncolumn = "gross"\nexpr = "amount * 2"\n\n[[check]]\ncolumn = "order_id"')
    assert r.errors() == [dropped("gross", "derive")]


def test_a_derived_column_a_later_derive_reads_is_a_step_not_lost_data(r):
    r.edit('[[derive]]\ncolumn = "net_amount"\nexpr = "amount - coalesce(discount, 0)"',
           '[[derive]]\ncolumn = "off"\nexpr = "coalesce(discount, 0)"\n\n'
           '[[derive]]\ncolumn = "net_amount"\nexpr = "amount - off"')
    assert r.errors() == []


def test_a_hook_column_a_lookup_joins_on_is_used_before_the_write(r):
    r.edit(CHECKS, '[hooks]\nafter_clean = "transforms.wr678:add_score"\nadds = ["score"]\nowner = "Chris"\ntest = "transforms/wr678.py"\n\n'
           '[[lookup]]\ndim = "gold.dim_customer"\non = "score"\nas = "score_key"\n\n' + CHECKS)
    assert dropped("score", "hook") not in r.errors()


def test_with_hooks_at_both_points_a_column_one_adds_for_the_other_is_not_refused(r):
    r.edit(CHECKS, '[hooks]\nafter_clean = "transforms.wr678:add_score"\nbefore_write = "transforms.wr678:add_score"\n'
           'adds = ["score"]\nowner = "Chris"\ntest = "transforms/wr678.py"\n\n' + CHECKS)
    assert r.errors() == []
