"""A Git repository on this PC: the branches the other tests leave. Status lines this version doesn't read,
a discard of only new files, a new file gone before it's thrown away, notebooks that can't be read as
notebooks, and a stash line that isn't one. Git runs on a copied local repository; nothing reaches a remote."""

from __future__ import annotations

import json

from fabric_desktop.git.repo import notebook_text
from tests.test_git import first_commit, git_home, repo, write  # noqa: F401  (fixtures)


def _status_with(repo, extra):  # noqa: F811
    """``status`` reading Git's own answer with ``extra`` entries added to it."""
    real = repo.git

    def git(*args, **kw):
        out = real(*args, **kw)
        return out + "\0".join(extra) + "\0" if args[0] == "status" else out

    return git


def test_status_header_and_entry_kinds_it_doesnt_know_are_left_out(repo, monkeypatch):  # noqa: F811
    write(repo.root, "notes.txt", "new\n")
    before = repo.status()
    # "# stash" comes with --show-stash and "!" with --ignored: neither is a change to show.
    monkeypatch.setattr(repo, "git", _status_with(repo, ["# stash 3", "! build/out.bin"]))
    after = repo.status()
    assert after == before
    assert [e["path"] for e in after["untracked"]] == ["notes.txt"]
    assert after["staged"] == [] and after["unstaged"] == [] and after["conflicts"] == []


def test_discarding_only_new_files_deletes_them_and_restores_nothing(repo, monkeypatch):  # noqa: F811
    write(repo.root, "a.txt", "new\n")
    write(repo.root, "b/c.txt", "new too\n")
    called = []
    real = repo.git
    monkeypatch.setattr(repo, "git", lambda *a, **kw: called.append(a[0]) or real(*a, **kw))
    st = repo.discard(["a.txt", "b/c.txt"], confirm=True)
    assert "restore" not in called  # nothing tracked to restore
    assert not (repo.root / "a.txt").exists() and not (repo.root / "b/c.txt").exists()
    assert st["untracked"] == [] and st["changed"] == 0


def test_a_new_file_gone_before_its_discard_is_skipped_not_an_error(repo, monkeypatch):  # noqa: F811
    write(repo.root, "a.txt", "new\n")
    real_status = repo.status
    seen = real_status()
    (repo.root / "a.txt").unlink()  # gone between the listing and the discard
    (repo.root / "a.txt").mkdir()  # and a folder there now: not a file, so not deleted
    monkeypatch.setattr(repo, "status", lambda: seen)
    repo.discard(["a.txt"], confirm=True)
    assert (repo.root / "a.txt").is_dir()


def _nb(source):
    return json.dumps({"cells": [{"cell_type": "code", "source": [source], "outputs": []}], "metadata": {},
                       "nbformat": 4, "nbformat_minor": 5}, indent=1)


def test_a_notebook_that_isnt_json_is_diffed_as_text(repo):  # noqa: F811
    write(repo.root, "nb.ipynb", _nb("x = 1\n"))
    repo.stage_all()
    repo.commit("Notebook")
    write(repo.root, "nb.ipynb", "not json any more\n")
    assert notebook_text(b"not json any more\n") is None
    d = repo.diff("nb.ipynb")
    assert d["view"] == "text" and d["binary"] is False
    added = [l["text"] for h in d["hunks"] for l in h["lines"] if l["kind"] == "+"]
    assert added == ["not json any more"]


def test_a_notebook_that_isnt_text_is_shown_as_binary(repo):  # noqa: F811
    write(repo.root, "nb.ipynb", _nb("x = 1\n"))
    repo.stage_all()
    repo.commit("Notebook")
    (repo.root / "nb.ipynb").write_bytes(b"\x89PNG\0\0\x01\x02")
    d = repo.diff("nb.ipynb")
    assert d["view"] == "text" and d["binary"] is True


def test_a_stash_line_without_its_three_parts_is_left_out(repo, monkeypatch):  # noqa: F811
    listing = "stash@{0}\x002026-12-01T10:00:00+00:00\x00WIP on main: abc first\nstash@{1}\x00half a line\n"
    real = repo._try
    monkeypatch.setattr(repo, "_try", lambda *a, **kw: listing if a[:2] == ("stash", "list") else real(*a, **kw))
    assert repo.stashes() == [{"ref": "stash@{0}", "date": "2026-12-01T10:00:00+00:00", "message": "WIP on main: abc first"}]
