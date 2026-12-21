"""Mutation batch 624: git_service.py re-scored (docs/quality/mutation/batch-624.md). Which platform holds the
catalog when platforms have function ids, a platform repository with no commit, the ignored files check
taking no lock, a new folder made a repository of a kind, and abort merge asking first by default.
Stand-ins for the platform and the repository, and one real temporary repository: nothing reaches a remote
or Fabric."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from fabric_desktop.git import scopes
from fabric_desktop.git.cli import GitError
from fabric_desktop.git_service import GitMixin


class _Svc(GitMixin):
    pass


def test_the_catalog_platform_is_found_by_its_function_id_not_its_path():
    catalog = SimpleNamespace(functions_id="f-prod", path="shared")
    dev = SimpleNamespace(functions_id="f-dev", path="shared")
    s = _Svc()
    s._catalog = lambda: catalog
    s._distinct_platforms = lambda: [("prod", catalog), ("dev", dev)]
    s._deployed = lambda env: {"env": env}
    s._keys_config = lambda: {}
    envs, clients, cat_env = s._deployed_envs()
    assert cat_env == "prod"
    assert envs == {"prod": {"env": "prod"}, "dev": {"env": "dev"}}
    assert clients == {"prod": catalog, "dev": dev}


def test_a_platform_repository_with_no_commit_is_refused():
    s = _Svc()
    s._platform_repo = lambda repo: SimpleNamespace(status=lambda: {"commit": None})
    with pytest.raises(GitError, match="^Commit the platform files first.$") as caught:
        s.git_platform_deploy("repo")
    assert caught.value.kind == "invalid"


def test_abort_merge_asks_first_unless_confirmed():
    seen = []
    s = _Svc()
    s._repo = lambda repo: SimpleNamespace(abort_merge=lambda confirm: seen.append(confirm) or {"confirm": confirm})
    assert s.git_abort_merge("repo") == {"confirm": False}
    assert s.git_abort_merge("repo", confirm=True) == {"confirm": True}
    assert seen == [False, True]


def test_the_ignored_files_check_takes_no_lock():
    calls = []

    def git(*args, **kw):
        calls.append((args[0], kw))
        return "domains/hidden.toml\0"

    s = _Svc()
    s._platform_repo = lambda repo: SimpleNamespace(status=lambda: {"commit": "abc"}, git=git)
    with pytest.raises(GitError, match="^Git ignores domains/hidden.toml, so it isn't in any commit."):
        s.git_platform_deploy("repo")
    assert calls == [("ls-files", {"read_only": True})]


def test_a_new_folder_can_be_made_a_repository_of_a_kind(tmp_path):
    s = _Svc()
    s.root = tmp_path / "app"
    s.root.mkdir()
    new = tmp_path / "team-notebooks"
    status = s.git_init(str(new), kind="notebooks")
    assert (new / ".git").is_dir() and (new / scopes.MARKER).is_file()
    assert isinstance(status, dict)
