"""deploy_preview_service.py from a targeted mutation run on #3843 (WR-529); see docs/quality/mutation/batch-818.md.

A link file that can't be read and a folder the source refuses both come back as a GitError of kind
"invalid", before any item definition is read. Uses the read-only Fabric stand-in of test_deploy_preview;
nothing is written to Fabric."""

from __future__ import annotations

import shutil

import pytest

from fabric_desktop import fabric_git
from fabric_desktop.git.cli import GitError
from fabric_desktop.git.repo import init
from tests.test_deploy_preview import WS, ReadOnlyFabric, Svc, git_home, source  # noqa: F401  (git_home is a fixture)

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def _svc(tmp_path, src):
    svc = Svc(tmp_path / "app", ReadOnlyFabric())
    svc.root.mkdir()
    svc.git_open(str(src))
    return svc


@needs_git
def test_a_link_file_that_cant_be_read_is_refused(tmp_path, git_home):  # noqa: F811
    src = source(tmp_path)
    init(src)
    (src / fabric_git.LINK_FILE).write_bytes(b"this is = = not toml\n")
    svc = _svc(tmp_path, src)
    with pytest.raises(GitError, match="can't be read") as info:
        svc.deploy_preview(str(src), "test")
    assert info.value.kind == "invalid" and svc.fabric.calls == []


@needs_git
def test_a_folder_the_source_refuses_is_an_invalid_git_error(tmp_path, git_home):  # noqa: F811
    src = source(tmp_path)
    r = init(src)
    fabric_git.write_link(r.root, "test", {"workspace_id": WS, "workspace_name": "w", "provider": "GitHub",
                                           "host": "", "owner": "c", "project": "", "repository": "s", "branch": "main",
                                           "folder": ""})
    svc = _svc(tmp_path, src)
    with pytest.raises(GitError) as info:
        svc.deploy_preview(str(src), "test", folder="../x")
    assert info.value.kind == "invalid"
    assert not any(c.startswith("get_item_definition") for c in svc.fabric.calls)
