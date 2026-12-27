"""Mutation batch 613: model_dictionary_service.py, the note an export gives when it protected a cell
(docs/quality/mutation/batch-613.md). A metadata project in a temporary folder."""

from __future__ import annotations

from fabric_desktop import csv_cells
from tests.test_model_dictionary import svc  # noqa: F401 - the fixture is used by name


def test_an_export_with_nothing_to_protect_has_no_note(svc, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path / "home")
    out = svc.meta_model_dictionary_export()
    assert out["protected"] == 0
    assert out["notes"] == []


def test_an_export_that_protected_a_cell_says_so_and_offers_no_raw_values(svc, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path / "home")
    svc.mesh_save_about("gold.fact_sales", {"description": "=1+1"})
    out = svc.meta_model_dictionary_export()
    assert out["protected"] == 1
    assert out["notes"] == [csv_cells.note(1, can_keep_raw=False)]
    assert "Keep raw values" not in out["notes"][0]
