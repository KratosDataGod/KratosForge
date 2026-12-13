"""Deployment preview source side: a test that kills the survivor of the targeted mutation run on #3886
and #3907 (docs/quality/mutation/batch-832.md). A folder that can't be listed is named with the
system's own short words for why (its strerror), or the whole error when it has none."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fabric_desktop import deploy_source as ds
from tests.module_time import own_module


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    here = root / "nb.Notebook"
    here.mkdir(parents=True)
    (here / ".platform").write_bytes(json.dumps({"metadata": {"type": "Notebook", "displayName": "nb"},
                                                 "config": {"logicalId": "lid-nb"}}).encode("utf-8"))
    (here / "notebook-content.py").write_bytes(b"print(1)\n")
    return root


@pytest.mark.parametrize("exc, why", [
    (PermissionError(13, "Permission denied"), "Permission denied"),
    (OSError("the share went away"), "the share went away"),
])
def test_a_root_that_cant_be_listed_says_why_in_the_systems_words(tmp_path, monkeypatch, exc, why):
    root = _repo(tmp_path)

    def walk(top, onerror=None, followlinks=False):   # as os.walk does when it can't list its top folder
        onerror(exc)
        return iter(())

    own_module(monkeypatch, ds, "os").walk = walk
    (f,) = ds.read_source(root)["findings"]
    assert (f["id"], f["where"]) == ("source.unreadable-folder", "(root)")
    assert f["text"] == f"A folder can't be read ({why}), so any items in it aren't in the preview."
