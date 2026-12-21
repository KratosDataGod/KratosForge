"""Mutation batch 797: jsonfile.rename (WR-696) raises the error that names the file and the program holding it
(docs/quality/mutation/batch-797.md)."""

from __future__ import annotations

from pathlib import Path

import pytest

from fabric_desktop import jsonfile
from tests.module_time import own_time


def test_rename_still_refused_raises_the_error_that_names_the_holder(tmp_path, monkeypatch):
    held = PermissionError(13, "Old.ipynb couldn't be renamed: Defender has it open")
    seen = []

    def busy(self, target):
        raise PermissionError(13, "busy")

    def named(exc, path, doing="saved"):
        seen.append((exc, Path(path).name))
        return held

    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", lambda s: None)
    monkeypatch.setattr(jsonfile.file_locks, "locked_error", named)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Path, "rename", busy)
        with pytest.raises(PermissionError) as raised:
            jsonfile.rename(tmp_path / "Old.ipynb", tmp_path / "New.ipynb")
    assert raised.value is held and isinstance(raised.value.__cause__, PermissionError)
    assert raised.value.__cause__.strerror == "busy"
    assert len(seen) == 1 and seen[0][1] == "Old.ipynb"
