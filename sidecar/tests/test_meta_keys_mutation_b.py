"""meta/keys.py: source system and key table files of the wrong shape, the one source entity, and what a key
assignment says (mutation batch 699, docs/quality/mutation/batch-699.md)."""

from __future__ import annotations

from types import SimpleNamespace

import polars as pl
import pytest

from fabric_desktop.meta import keys as K
from fabric_desktop.meta.project import Entity
from fabric_desktop.meta.store import LocalStore


@pytest.fixture(autouse=True)
def _own_app_data(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


@pytest.fixture
def root(tmp_path):
    K.keys_dir(tmp_path / "project").mkdir(parents=True)
    return tmp_path / "project"


def _systems(root, data: bytes):
    (K.keys_dir(root) / K.SOURCE_SYSTEMS_FILE).write_bytes(data)
    return K.load_source_systems(root)


def test_a_source_systems_file_that_isnt_utf8_is_named_and_nothing_is_loaded(root):
    systems, errors = _systems(root, b'[[source_system]]\nname = "\xff"\n')
    assert systems == []
    assert errors == [(f"keys/{K.SOURCE_SYSTEMS_FILE} wasn't loaded, because it isn't UTF-8 text, or holds a number "
                       "too long or lists or tables nested too deep to read. Fix the file, then reload.")]


@pytest.mark.parametrize("text", ["source_system = 5\n", 'source_system = ["a"]\n',
                                  '[[source_system]]\nid = 1\nconnection = "dev"\n'])
def test_source_systems_of_the_wrong_shape_are_named_and_nothing_is_loaded(root, text):
    systems, errors = _systems(root, text.encode())
    assert systems == []
    assert len(errors) == 1 and errors[0].startswith(
        f"keys/{K.SOURCE_SYSTEMS_FILE} wasn't loaded, because each source system must be a [[source_system]] table")


def test_a_key_table_named_otherwise_shows_its_name_cut_at_80_characters(root):
    (K.keys_dir(root) / "vendor.toml").write_text('name = "' + "s" * 100 + '"\n', encoding="utf-8")
    _, errors = K.load_key_tables(root)
    assert errors == ["keys/vendor.toml: file name must match its name (" + "s" * 79 + chr(0x2026) + ")"]


def test_source_entity_takes_one_entity_name(tmp_path):
    assert K.source_entity(Entity("silver.orders", {"source": {"entity": "bronze.orders"}}, tmp_path)) == "bronze.orders"
    with pytest.raises(ValueError, match=r"^silver\.orders: \[source\] entity takes one entity name"):
        K.source_entity(Entity("silver.orders", {"source": {"entity": ["bronze.orders"]}}, tmp_path))


def test_assign_says_how_many_keys_are_new_and_their_range_or_none(tmp_path):
    kt = K.KeyTable("customer", {}, tmp_path / "customer.toml")
    project = SimpleNamespace(key_tables={"customer": kt})
    e = Entity("silver.orders", {"keys": [{"table": "customer", "business_key": ["id"]}]}, tmp_path / "orders.toml")
    store = LocalStore(tmp_path / "keys", "dev")
    df = pl.DataFrame({"id": ["A", "B", None]})
    assert K.assign(store, project, e, df)[1] == [
        "customer_sk: 2 new (1 to 2), 0 existing, 1 without a business key (-1)"]
    assert K.assign(store, project, e, df)[1] == ["customer_sk: 0 new, 2 existing, 1 without a business key (-1)"]
