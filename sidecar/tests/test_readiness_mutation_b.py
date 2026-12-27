"""Mutation batch 615: readiness.py re-scored (docs/quality/mutation/batch-615.md). The Ready to work row for
folders in OneDrive (#3191): which folders it names, and how it lists one, two or three of them."""

from __future__ import annotations

import pytest

from fabric_desktop import known_folders, readiness


@pytest.fixture
def in_onedrive(monkeypatch):
    marked: set[str] = set()
    monkeypatch.setattr(known_folders, "in_onedrive", lambda path: path in marked or path == "")
    monkeypatch.setattr(known_folders, "local_folder", lambda: "LOCAL")
    return marked


def _listed(row: dict) -> str:
    assert row["status"] == "warn" and row["key"] == "onedrive"
    assert row["doc"] == "troubleshooting.md#files-in-onedrive" and row["fix"] == ""
    assert "such as LOCAL, then open it from there." in row["text"]
    return row["text"].removeprefix("These folders are in OneDrive: ").split(". OneDrive uploads")[0]


def test_one_folder_in_onedrive_is_named_alone(in_onedrive):
    in_onedrive.add("p1")
    assert _listed(readiness.onedrive_check({"A": "p1", "B": "p2"})) == "A (p1)"


def test_two_folders_are_joined_by_and(in_onedrive):
    in_onedrive.update({"p1", "p2"})
    assert _listed(readiness.onedrive_check({"A": "p1", "B": "p2", "C": "p3"})) == "A (p1) and B (p2)"


def test_three_folders_are_listed_with_commas_and_a_last_and(in_onedrive):
    in_onedrive.update({"p1", "p2", "p3"})
    assert _listed(readiness.onedrive_check({"A": "p1", "B": "p2", "C": "p3"})) == "A (p1), B (p2) and C (p3)"


def test_a_folder_with_no_path_is_never_named(in_onedrive):
    row = readiness.onedrive_check({"Unset": "", "B": "p2"})
    assert row["status"] == "ok"
    assert row["text"] == "None of the folders KratosForge keeps files in are in OneDrive."
