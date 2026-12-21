"""Mutation batch 561: semantic.py, re-scored with --kinds all. The two refusals that name what they couldn't
read keep their messages short: a table file's path is cut at 120 characters, and a model that wouldn't read
back names its first three lost objects, each cut at 80."""

from __future__ import annotations

import pytest

from fabric_desktop import semantic


def test_a_table_file_that_cant_be_read_is_named_by_its_first_120_characters(monkeypatch):
    def refuse(parts):
        raise ValueError("too deep")

    monkeypatch.setattr(semantic.tmdl, "to_bim", refuse)
    path = "definition/tables/" + "t" * 200 + ".tmdl"
    with pytest.raises(ValueError) as caught:
        semantic.table_names({path: "table x\n"}, ["gold.x"])
    assert str(caught.value) == f"{path[:120]} couldn't be read (too deep), so its table's name isn't known."


def test_a_model_that_wouldnt_read_back_names_three_objects_cut_at_80(monkeypatch):
    lost = [{"object": f"{i}" + "o" * 100} for i in range(5)]
    monkeypatch.setattr(semantic.tmdl, "from_bim", lambda bim: ({}, lost))
    with pytest.raises(ValueError) as caught:
        semantic.build([], [], "srv", "ep")
    names = ", ".join(str(r["object"])[:80] for r in lost[:3])
    assert str(caught.value) == f"The model wouldn't read back from TMDL as built ({names}), so it wasn't written."
