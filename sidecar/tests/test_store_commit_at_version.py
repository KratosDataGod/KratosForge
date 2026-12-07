"""WR-182: a MERGE worked out from one version of a table commits only on that version. delta-rs 1.7 commits
a MERGE on top of another writer's commit that only added rows the MERGE didn't match, so two runs of
merge_keys at once each took the next surrogate key from the same version and gave two business keys one
key (test_keys.test_runs_at_once_never_give_two_business_keys_one_key failed 3 of 3 on 1.7). Here the other
commit lands exactly between merge_insert's own version check and its MERGE, so the test doesn't depend on
timing."""
from __future__ import annotations

import polars as pl
import pytest
from deltalake.exceptions import CommitFailedError

from fabric_desktop.meta import store as store_module
from fabric_desktop.meta.store import LocalStore

ARGS = ("LH_Keys", "keys", "customer")


def _keys(store):
    df, _ = store.read_at(*ARGS)
    return df.sort("customer_sk")


@pytest.fixture
def store(tmp_path):
    s = LocalStore(tmp_path, "dev")
    s.merge_insert(*ARGS, pl.DataFrame({"customer_bk": ["A"], "customer_sk": [1]}), on=["customer_bk"])
    return s


def _commit_first(monkeypatch, store, do):
    """check_held, called just before the MERGE commits, lets another writer commit first (once)."""
    real, done = store_module.check_held, []

    def other_writer_first():
        if not done:
            done.append(True)
            do()
        real()
    monkeypatch.setattr(store_module, "check_held", other_writer_first)


def test_merge_insert_at_a_version_fails_when_another_writer_added_rows_since(store, monkeypatch):
    version = store.version(*ARGS)
    _commit_first(monkeypatch, store, lambda: store.merge_insert(
        *ARGS, pl.DataFrame({"customer_bk": ["B"], "customer_sk": [2]}), on=["customer_bk"]))
    with pytest.raises(CommitFailedError):
        store.merge_insert(*ARGS, pl.DataFrame({"customer_bk": ["C"], "customer_sk": [2]}), on=["customer_bk"],
                           version=version)
    assert _keys(store).to_dicts() == [{"customer_bk": "A", "customer_sk": 1}, {"customer_bk": "B", "customer_sk": 2}]


def test_upsert_at_a_read_version_fails_when_another_writer_added_rows_since(store, monkeypatch):
    version = store.version(*ARGS)
    _commit_first(monkeypatch, store, lambda: store.merge_insert(
        *ARGS, pl.DataFrame({"customer_bk": ["B"], "customer_sk": [2]}), on=["customer_bk"]))
    with pytest.raises(CommitFailedError):
        store.upsert(*ARGS, pl.DataFrame({"customer_bk": ["C"], "customer_sk": [2]}), on=["customer_bk"],
                     read_version=version)
    assert _keys(store)["customer_bk"].to_list() == ["A", "B"]

