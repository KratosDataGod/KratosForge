"""Mutation batch 677: the Fabric API capability matrix's flags and its markdown table, checked from the
module alone (the doc comparison in test_excellence_api_matrix reads docs/, so mutation runs leave it out)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from fabric_desktop.excellence import api_matrix as am, catalog

REG = catalog.registry()


def fake(*controls) -> SimpleNamespace:
    return SimpleNamespace(controls=lambda: list(controls))


def ctl(cid: str, kinds: tuple[str, ...]) -> SimpleNamespace:
    return SimpleNamespace(id=cid, evidence_kinds=kinds, optional_kinds=())


def _rows(text: str) -> dict[str, list[str]]:
    """Endpoint table rows by the call in their first cell."""
    out = {}
    for line in text.splitlines():
        if line.startswith("| [`"):
            call = line.split("[`", 1)[1].split("`]", 1)[0]
            out[call] = line
    return out


def test_an_endpoint_is_frozen():
    e = am.ENDPOINTS["get-workspace"]
    with pytest.raises(dataclasses.FrozenInstanceError):
        e.checked = None  # type: ignore[misc]


def test_only_get_definition_and_git_status_are_long_running():
    assert {i for i, e in am.ENDPOINTS.items() if e.long_running} == {"get-item-definition", "get-git-status"}


def test_no_endpoint_is_admin_only_and_every_one_is_checked_today():
    assert not any(e.admin_only for e in am.ENDPOINTS.values())
    assert {e.checked for e in am.ENDPOINTS.values()} == {am.CHECKED}


def test_markdown_rows_say_yes_or_no_for_long_running():
    rows = _rows(am.markdown(REG))
    assert len(rows) == len(am.ENDPOINTS)
    for e in am.ENDPOINTS.values():
        cells = rows[e.call].split(" | ")
        assert cells[4] == ("Yes" if e.long_running else "No"), e.id


def test_markdown_row_carries_notes_scopes_role_and_checked_date():
    e = am.ENDPOINTS["get-warehouse"]
    row = _rows(am.markdown(REG))[e.call]
    assert row.startswith(f"| [`{e.call}`]({e.reference}) {e.notes} | ")
    assert ", ".join(f"`{s}`" for s in e.scopes) in row
    assert f" | {e.role} | " in row
    assert row.endswith(f" | {am.CHECKED} |")


def test_markdown_row_without_notes_has_no_trailing_space():
    e = am.ENDPOINTS["get-workspace"]
    assert not e.notes
    assert f"| [`{e.call}`]({e.reference}) | " in am.markdown(REG)


def test_markdown_marks_admin_only_unchecked_and_unused(monkeypatch):
    e = am.ENDPOINTS["get-workspace"]
    monkeypatch.setitem(am.ENDPOINTS, e.id, dataclasses.replace(e, admin_only=True, checked=None))
    row = _rows(am.markdown(fake()))[e.call]
    assert f" | {e.role} (Fabric administrator) | " in row
    assert row.endswith(" | none | not checked |")


def test_markdown_lists_the_controls_that_use_an_endpoint():
    text = am.markdown(fake(ctl("B-2", ("workspace.info",)), ctl("A-1", ("workspace.info",))))
    row = _rows(text)[am.ENDPOINTS["get-workspace"].call]
    assert " | A-1, B-2 | " in row


def test_markdown_escapes_pipes_in_cells(monkeypatch):
    e = am.ENDPOINTS["get-workspace"]
    monkeypatch.setitem(am.ENDPOINTS, e.id, dataclasses.replace(e, role="Viewer | Member"))
    assert " | Viewer \\| Member | " in am.markdown(fake())


def test_markdown_local_row_and_evidence_table():
    text = am.markdown(fake(ctl("C-9", ("capacity.usage",))))
    assert f"| {am.LOCAL[am.LOCAL_USAGE]} | none | none | none | No | none | C-9 | n/a |" in text.splitlines()
    assert f"| {am.LOCAL[am.LOCAL_USAGE]} | none | none | none | No | none | none | n/a |" in am.markdown(fake()).splitlines()
    assert "| `capacity.usage` | `list-capacities`, `local:capacity-metrics-imports` |" in text.splitlines()
    assert text.endswith(" |\n")
    assert text.startswith("| Read | Scopes (any one) |")
    assert "\n\n| Evidence | Built from |\n| --- | --- |\n" in text
