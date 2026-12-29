"""Mutation batch 594 (docs/quality/mutation/batch-594.md): the Windows held-file and staged-commit helpers
in retrying.py, each pinned by what it returns or raises."""

from __future__ import annotations

import pytest
from deltalake.exceptions import CommitFailedError

from fabric_desktop import file_locks, retrying
from tests.module_time import own_time

HELD = ("Generic LocalFileSystem error: Unable to open file C:\\t\\part-0.parquet: The process cannot access "
        "the file because it is being used by another process. (os error 32)")
STAGED = ("Generic LocalFileSystem error: Unable to open file C:\\t\\_delta_log\\00000000000000000003.json#1: "
          "Access is denied. (os error 5)")


def test_windows_file_held_needs_an_os_error_and_one_of_the_two_codes():
    assert retrying.windows_file_held(OSError(HELD)) is True
    assert retrying.windows_file_held(OSError("locked (os error 33)")) is True
    assert retrying.windows_file_held(RuntimeError(HELD)) is False  # not an OSError
    assert retrying.windows_file_held(OSError("denied (os error 5)")) is False
    assert retrying.windows_file_held(OSError("nothing")) is False


def test_held_file_path_is_the_named_file_only():
    assert retrying.held_file_path(OSError(HELD)) == "C:\\t\\part-0.parquet"
    assert retrying.held_file_path(OSError("no path here")) is None


def test_held_write_message_is_none_for_any_other_failure():
    assert retrying.held_write_message("The write", OSError("disk full")) is None


def test_held_write_message_names_the_file_without_a_known_holder(monkeypatch):
    seen = []
    monkeypatch.setattr(file_locks, "holders", lambda p: seen.append(p) or [])
    msg = retrying.held_write_message("The write", OSError(HELD))
    assert seen == ["C:\\t\\part-0.parquet"]
    assert msg == ("The write stopped because another program, such as OneDrive, a virus scanner or the search "
                   "indexer, has one of the table's files open (part-0.parquet). Nothing was committed. Wait a "
                   "moment and run it again. If the project is in a folder OneDrive syncs, pause syncing while "
                   "you work.")


def test_held_write_message_without_a_path_asks_nobody(monkeypatch):
    monkeypatch.setattr(file_locks, "holders", lambda p: pytest.fail("asked without a path"))
    msg = retrying.held_write_message("The write", OSError("busy (os error 32)"))
    assert msg is not None and "files open. Nothing" in msg


def test_held_write_message_names_the_holder(monkeypatch):
    monkeypatch.setattr(file_locks, "holders", lambda p: ["Microsoft Excel", "OneDrive"])
    assert retrying.held_write_message("The write", OSError(HELD)) == (
        "The write stopped because part-0.parquet, one of the table's files, is open in Microsoft Excel, "
        "OneDrive. Nothing was committed. Close it there, or wait for it to finish, and run it again.")


def test_held_file_message():
    assert retrying.held_file_message("VACUUM") == (
        "VACUUM stopped because another program has one of the table's files open, such as a virus scanner, "
        "the search indexer or OneDrive. The table's rows are unchanged. Try again in a moment.")


def test_lost_commit_and_commit_conflict():
    conflict = retrying.lost_commit(OSError(STAGED), "the table")
    assert isinstance(conflict, CommitFailedError)
    assert str(conflict).startswith("Another writer committed the table at the same moment")
    assert retrying.lost_commit(OSError("disk full"), "the table") is None
    assert isinstance(retrying.commit_conflict("x"), CommitFailedError)


def _failing(n: int, exc: Exception, calls: list):
    def fn():
        calls.append(1)
        if len(calls) <= n:
            raise exc
        return "done"
    return fn


def test_local_commit_returns_the_answer_and_tries_six_times(monkeypatch):
    monkeypatch.setattr(own_time(monkeypatch, retrying), "sleep", lambda s: None)
    calls: list = []
    assert retrying.local_commit(_failing(5, OSError(STAGED), calls), "t") == "done"
    assert len(calls) == 6
    calls.clear()
    with pytest.raises(CommitFailedError) as info:
        retrying.local_commit(_failing(6, OSError(STAGED), calls), "the table")
    assert len(calls) == 6
    assert isinstance(info.value.__cause__, OSError)


def test_local_commit_raises_another_os_error_as_it_is(monkeypatch):
    monkeypatch.setattr(own_time(monkeypatch, retrying), "sleep", lambda s: None)
    calls: list = []
    err = OSError("disk full")
    with pytest.raises(OSError) as info:
        retrying.local_commit(_failing(1, err, calls), "t")
    assert info.value is err and len(calls) == 1
    held = OSError("_delta_log/00000000000000000001.json (os error 32)")  # a log race, not a staged commit
    calls.clear()
    with pytest.raises(OSError) as info:
        retrying.local_commit(_failing(9, held, calls), "t")
    assert info.value is held and len(calls) == 6
