"""Tests that kill the nbsymbols.py mutants batch 665 found surviving (docs/quality/mutation/batch-665.md)."""

from __future__ import annotations

from fabric_desktop import nbsymbols


def test_a_global_on_the_first_line_is_found_after_its_keyword():
    # The global statement on line 1 is read from its own column: the "v" in the string before it isn't it.
    src = 'def f(): s = "v"; global v\n'
    found = nbsymbols.find_symbol([{"type": "code", "source": src}], 0, 0, "v")
    assert [(p["from"], p["to"], p["kind"]) for p in found["places"]] == [(25, 26, "reference")]
