"""Mutation-testing kills for prove_service.py (docs/quality/mutation-testing.md, batch 584): which saved
lines count as proofs."""

from __future__ import annotations

from pathlib import Path

import pytest

from fabric_desktop.prove_service import ProveMixin


@pytest.fixture(autouse=True)
def _app_data(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


class Bare(ProveMixin):
    def __init__(self, root: Path):
        self.root = root


def test_a_saved_line_that_is_json_but_not_a_proof_is_skipped(tmp_path):
    bare = Bare(tmp_path / "app")
    bare.root.mkdir(parents=True)
    bare._proofs_file.write_bytes(
        b'{"id": "p1", "pc": {}}\n'
        b'{"pc": {}}\n'
        b'{"id": 3}\n'
        b'["id", "p2"]\n'
        b'"p3"\n'
        b'{"id": "p4"}\n')
    assert [r["id"] for r in bare._proofs_saved()] == ["p1", "p4"]
