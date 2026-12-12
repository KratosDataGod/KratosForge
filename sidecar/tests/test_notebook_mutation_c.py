"""Mutation batch 820 (docs/quality/mutation/batch-820.md), targeted at this week's notebook.py code:
a cell's declared dependencies ("Depends on...", PB-085) keep at most 200 cell ids."""

from __future__ import annotations

from fabric_desktop import notebook as N


def test_a_declaration_keeps_200_ids_and_no_more():
    ids = [f"c{i}" for i in range(250)]
    assert N.depends_on_meta(ids) == ids[:200]
    assert len(N._cell_metadata({"depends_on": ids})["fabric_desktop"]["depends_on"]) == 200
    assert N.depends_on_meta(ids[:201]) == ids[:200]
    assert N.depends_on_meta(ids[:200]) == ids[:200]
