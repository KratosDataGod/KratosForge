"""Lineage notes for a column the run drops (meta/lineage.py, WR-678): tests from mutation testing
(docs/quality/mutation/batch-806.md).

A [[derive]] column the contract leaves out is dropped before the write, and upstream() says so by name.
"""

from __future__ import annotations

from fabric_desktop.meta.lineage import upstream
from fabric_desktop.meta.templates import init_project

GROSS = '[[derive]]\ncolumn = "gross"\nexpr = "amount * 2"\n\n[[check]]\ncolumn = "order_id"'


def _project(tmp_path):
    p = init_project(tmp_path / "project", "3", "Chris", True)
    f = tmp_path / "project" / "metadata" / "entities" / "silver.orders.toml"
    text = f.read_text(encoding="utf-8")
    assert '[[check]]\ncolumn = "order_id"' in text
    f.write_text(text.replace('[[check]]\ncolumn = "order_id"', GROSS, 1), encoding="utf-8")
    p.reload()
    return p


def test_a_derived_column_the_contract_leaves_out_has_its_own_note(tmp_path):
    p = _project(tmp_path)
    e = p.entities["silver.orders"]
    assert "gross" in e.derived and "gross" not in e.columns
    step = upstream(p, "silver.orders", "gross")[0]
    assert step["how"] == "unknown"
    assert step["note"] == (
        "silver.orders doesn't write gross. Its [[derive]] makes gross, but [contract.columns] doesn't list it, "
        "so the run drops it before the write")


def test_a_column_nothing_makes_keeps_the_short_note(tmp_path):
    p = _project(tmp_path)
    assert upstream(p, "silver.orders", "nothing_here")[0]["note"] == "silver.orders doesn't write nothing_here"
