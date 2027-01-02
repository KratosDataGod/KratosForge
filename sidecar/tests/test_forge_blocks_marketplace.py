"""Optional marketplace fields on Forge assets (WR-918): shape-checked when read, never granting anything,
and an integrity hash that is computed, never taken from a file."""

from __future__ import annotations

import json

import pytest

from fabric_desktop.forge_blocks import library

CELLS = [{"type": "code", "source": "print(1)"}]
MARKET = {"licence": "MIT", "price_class": "free", "entitlement": "academy.labs.local_exercises", "publisher": "KratosForge"}


def test_assets_without_marketplace_fields_are_unchanged(tmp_path):
    a = library.save(tmp_path, library.new_asset("Plain", CELLS))
    assert "marketplace" not in a and "marketplace" not in json.loads((tmp_path / f"{a['id']}.json").read_text())


def test_marketplace_fields_round_trip_through_save_load_export_and_import(tmp_path):
    a = library.save(tmp_path, library.new_asset("Shared", CELLS, marketplace=MARKET))
    assert library.load(tmp_path, a["id"])["marketplace"] == MARKET
    back = library.import_text(library.export_text(library.load(tmp_path, a["id"])))
    assert back["marketplace"] == MARKET and back["trusted"] is False


@pytest.mark.parametrize("bad", [
    "free", {"price_class": "premium"}, {"licence": "../etc"}, {"licence": ""}, {"entitlement": "everything"},
    {"entitlement": "Academy.Labs.All"}, {"publisher": ""}, {"publisher": "a\nb"}, {"grants": ["enterprise"]},
    {"trusted": True},
])
def test_bad_marketplace_fields_are_refused(bad, tmp_path):
    with pytest.raises(ValueError):
        library.new_asset("X", CELLS, marketplace=bad)
    a = library.save(tmp_path, library.new_asset("X", CELLS))
    path = tmp_path / f"{a['id']}.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "marketplace": bad}))
    assert library.list_assets(tmp_path) == [{"id": a["id"], "name": path.name, "damaged": True}]


def test_marketplace_fields_never_make_an_asset_trusted(tmp_path):
    a = library.save(tmp_path, library.new_asset("Paid", CELLS, marketplace={**MARKET, "price_class": "paid"}))
    assert library.load(tmp_path, a["id"], personal=False)["trusted"] is False
    assert library.import_text(library.export_text(a))["trusted"] is False


def test_integrity_is_computed_never_read(tmp_path):
    a = library.save(tmp_path, library.new_asset("Hash", CELLS))
    path = tmp_path / f"{a['id']}.json"
    stored = json.loads(path.read_text())
    assert "integrity" not in stored
    path.write_text(json.dumps({**stored, "integrity": "sha256:" + "0" * 64}))
    loaded = library.load(tmp_path, a["id"])
    assert loaded["integrity"] == library.integrity(loaded) != "sha256:" + "0" * 64
    exported = json.loads(library.export_text(loaded))
    tampered = {**exported, "cells": [{"type": "code", "source": "print(2)"}]}
    imported = library.import_text(json.dumps(tampered))
    assert imported["integrity"] == library.integrity(imported) != exported["integrity"]
