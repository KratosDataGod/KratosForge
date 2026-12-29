"""Mutation batch 625: git/scopes.py, a locations.toml nested too deeply to read
(docs/quality/mutation/batch-625.md)."""

from __future__ import annotations

from fabric_desktop.git import scopes


def test_a_locations_file_nested_too_deeply_is_named_and_attaches_nothing(tmp_path):
    (tmp_path / scopes.LOCATIONS).write_bytes(b"dev = " + b"[" * 10_000 + b"]" * 10_000 + b"\n")
    out = scopes.read_locations(tmp_path)
    assert out == {"envs": {"dev": None, "test": None, "prod": None}, "exists": True,
                   "problem": "locations.toml wasn't read, because it's nested too deeply. Move its deepest "
                              "settings up a level, then try again."}
