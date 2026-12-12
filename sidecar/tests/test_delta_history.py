"""WR-665: deltalake 1.7 returns DeltaTable.history() as a generator (1.6 gave a list). Indexing one raises
TypeError, and a second pass over it finds nothing, so table health would miss its last VACUUM, and the
publish fingerprint check would fail. Every reader goes through delta_history.history, which gives a list
on both. These tests run on whichever deltalake is installed, and also with history() made a generator,
as 1.7 has it."""

from __future__ import annotations

import ast
import pathlib

import pyarrow as pa
import pytest
from deltalake import CommitProperties, DeltaTable, write_deltalake

from fabric_desktop import delta_history, maintenance, publish
from fabric_desktop.meta import data_health, restore

PKG = pathlib.Path(delta_history.__file__).parent

# Receivers of a .history(...) call that aren't a DeltaTable: the app's own history readers.
NOT_DELTA = {"delta_history", "exam", "project", "mds", "service", "self", "self.store", "store",
             "self._store(project, env)"}


@pytest.fixture(params=["as installed", "generator"])
def history_kind(request, monkeypatch):
    if request.param == "generator":
        own = DeltaTable.history
        monkeypatch.setattr(DeltaTable, "history", lambda self, limit=None: (c for c in own(self, limit)))
    return request.param


@pytest.fixture
def table(tmp_path):
    uri = str(tmp_path / "t")
    for i in range(3):
        write_deltalake(uri, pa.table({"a": [i]}), mode="append")
    return uri


def test_history_is_a_list_newest_first_and_can_be_read_twice(table, history_kind):
    got = delta_history.history(DeltaTable(table))
    assert isinstance(got, list) and [c["version"] for c in got] == [2, 1, 0]
    assert [c["version"] for c in got] == [c["version"] for c in got]
    assert [c["version"] for c in delta_history.history(DeltaTable(table), 2)] == [2, 1]


def test_health_finds_the_last_vacuum_after_looking_for_the_last_optimize(table, history_kind):
    write_deltalake(table, pa.table({"a": [8]}), mode="overwrite")  # versions 0-2 now have files to remove
    DeltaTable(table).vacuum(retention_hours=0, enforce_retention_duration=False, dry_run=False)
    write_deltalake(table, pa.table({"a": [9]}), mode="append")
    # found in the same history the OPTIMIZE search already went through: one append since VACUUM END
    assert maintenance.health(table, local=True)["versions_since_vacuum"] == 1


def test_publish_reads_the_last_commit(table, history_kind):
    write_deltalake(table, pa.table({"a": [7]}), mode="overwrite",
                    commit_properties=CommitProperties(custom_metadata={publish.ROWS_KEY: "fp-1"}))
    assert publish.unchanged(DeltaTable(table), "fp-1") is True
    assert publish.unchanged(DeltaTable(table), "fp-2") is False


def test_restore_lists_every_version(table, history_kind):
    assert [v["version"] for v in restore.versions(table, None, 7)] == [2, 1, 0]


def test_data_health_reads_the_loads(table, history_kind):
    found = data_health.check(lambda v: DeltaTable(table) if v is None else DeltaTable(table, version=v))
    assert found["version"] == 2 and len(found["volume"]["loads"]) == 3


def test_no_module_reads_a_delta_tables_history_directly():
    """A new reader has to use delta_history.history, or list(...) it where it can't import the app (the
    Academy's learner modules run on their own), or name a receiver here that isn't a DeltaTable."""
    found = []
    for path in sorted(PKG.rglob("*.py")):
        if "packs" in path.parts or path.name == "delta_history.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        listed = {id(n.args[0]) for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                  and n.func.id == "list" and len(n.args) == 1}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "history":
                if ast.unparse(node.func.value) not in NOT_DELTA and id(node) not in listed:
                    found.append(f"{path.relative_to(PKG)}:{node.lineno} {ast.unparse(node.func.value)}.history()")
    assert found == []


def test_no_test_reads_a_delta_tables_history_directly():
    """The same for the tests (WR-921): on 1.7 a test that reads a DeltaTable(...).history() generator twice
    sees nothing the second time, so an all(...) over it passes whatever the commits say. Tests read it through
    delta_history.history, or list(...) it. Only receivers written as DeltaTable(...) are checked: a delta-spark
    DeltaTable.forPath(...) (the learner's and Spark's own API) answers a DataFrame, not a generator."""
    found = []
    for path in sorted(pathlib.Path(__file__).parent.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        listed = {id(n.args[0]) for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                  and n.func.id == "list" and len(n.args) == 1}
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "history"
                    and isinstance(node.func.value, ast.Call) and isinstance(node.func.value.func, ast.Name)
                    and node.func.value.func.id == "DeltaTable" and id(node) not in listed):
                found.append(f"{path.name}:{node.lineno}")
    assert found == []
