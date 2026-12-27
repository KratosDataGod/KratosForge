"""WR-950: the catalog's column list (WR-690, #3904) on the edges. Each column is listed once, contract columns
first in contract order, and a note or a classification saved for a column the table doesn't have is never
shown and never counts as the table's strictest label."""

from __future__ import annotations

from fabric_desktop.meta import mesh
from tests.test_meta_mesh_mutation import _entity, proj  # noqa: F401 - the sample project fixture


def _names(cat):
    return [c["name"] for c in cat["columns"]]


def test_each_column_is_listed_once_with_the_contract_s_first(proj):  # noqa: F811
    for e in proj.entities.values():
        names = _names(mesh.merged_catalog(proj, e, {}))
        assert len(names) == len(set(names)), e.name
        assert names[:len(e.columns)] == list(e.columns), e.name


def test_a_note_saved_for_a_dropped_column_is_not_shown_or_counted(proj):  # noqa: F811
    _entity(proj, "silver.orders", '[[derive]]\ncolumn = "gross"\nexpr = "amount * 2"\n')
    proj.reload()
    e = proj.entities["silver.orders"]
    key = f"{mesh.project_name(proj)}:{e.name}"
    saved = {f"{key}#gross": {"description": "Twice the amount", "classification": "restricted"}}
    cat = mesh.merged_catalog(proj, e, saved)
    assert "gross" not in _names(cat)
    assert mesh.strictest_classification(cat)[0] != "restricted"


def test_a_note_saved_for_a_listed_column_wins_over_the_starter_text(proj):  # noqa: F811
    e = proj.entities["silver.orders"]
    col = next(iter(e.columns))
    key = f"{mesh.project_name(proj)}:{e.name}"
    cat = mesh.merged_catalog(proj, e, {f"{key}#{col}": {"description": "Saved text", "classification": "confidential"}})
    listed = next(c for c in cat["columns"] if c["name"] == col)
    assert listed["description"] == "Saved text" and listed["classification"] == "confidential"
    assert mesh.strictest_classification(cat) == ("confidential", f"silver.orders.{col}")
