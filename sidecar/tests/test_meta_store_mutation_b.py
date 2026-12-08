"""Mutation batch 579 (docs/quality/mutation/batch-579.md): meta/store.py's held-file message for a local write,
said only when the log shows no new commit, and any other failure raised as it was."""

from __future__ import annotations

from pathlib import Path

import pytest

from fabric_desktop import file_locks
from fabric_desktop.meta import store as S
from fabric_desktop.meta.store import LocalStore

HELD = ("Generic LocalFileSystem error: Unable to open file C:\\t\\part-0.parquet: The process cannot access "
        "the file because it is being used by another process. (os error 32)")


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(file_locks, "holders", lambda p: [])
    return LocalStore(tmp_path / "dev", "dev")


def _log(store) -> Path:
    return Path(store.uri("silver", "dbo", "t")) / "_delta_log"


def test_a_held_file_with_no_new_commit_is_said_so(store):
    with pytest.raises(OSError) as info:
        with store._held_named("silver", "dbo", "t"):
            raise OSError(HELD)
    assert str(info.value).startswith("Writing dbo.t stopped because another program")
    assert "(part-0.parquet). Nothing was committed." in str(info.value)
    assert isinstance(info.value.__cause__, OSError) and str(info.value.__cause__) == HELD


def test_another_failure_is_raised_as_it_was(store):
    err = OSError("disk full")
    with pytest.raises(OSError) as info:
        with store._held_named("silver", "dbo", "t"):
            raise err
    assert info.value is err


def test_a_held_file_after_the_first_commit_appeared_is_raised_as_it_was(store):
    err = OSError(HELD)
    with pytest.raises(OSError) as info:
        with store._held_named("silver", "dbo", "t"):  # no log folder yet
            _log(store).mkdir(parents=True)
            (_log(store) / "00000000000000000000.json").write_bytes(b"{}\n")
            raise err
    assert info.value is err


def test_the_latest_commit_is_minus_one_without_a_log(tmp_path):
    assert S._latest_commit(tmp_path / "missing") == -1
    (tmp_path / "log").mkdir()
    assert S._latest_commit(tmp_path / "log") == -1
    (tmp_path / "log" / "00000000000000000003.json").write_bytes(b"{}\n")
    (tmp_path / "log" / "00000000000000000004.crc").write_bytes(b"{}\n")
    assert S._latest_commit(tmp_path / "log") == 3


def test_nothing_happens_without_a_failure(store):
    with store._held_named("silver", "dbo", "t"):
        pass


@pytest.mark.parametrize("mode", ["overwrite", "append"])
def test_a_write_that_fails_for_another_reason_raises_that_error(store, monkeypatch, mode):
    import polars as pl

    tries = []

    def write_deltalake(target, data, **kw):
        tries.append(1)
        raise OSError("disk full")
    monkeypatch.setattr(S, "write_deltalake", write_deltalake)
    with pytest.raises(OSError, match="^disk full$"):
        store.write("silver", "dbo", "t", pl.DataFrame({"a": [1]}), mode=mode)
    assert tries == [1]
