"""Readiness evidence report (WR-912): recorded evidence counts, signals only point, nothing is gated."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fabric_desktop.commercial import catalog as cat
from fabric_desktop.commercial import readiness as rd
from fabric_desktop.commercial.__main__ import main as cli_main

REPO = Path(__file__).resolve().parents[2]


def raw() -> dict:
    return json.loads(cat.CATALOG_PATH.read_text(encoding="utf-8"))


def test_the_inventory_path_points_at_the_repo_inventory():
    assert rd.INVENTORY_PATH == REPO / "docs" / "product" / "FEATURE_INVENTORY.json"
    inventory = rd.load_inventory()
    assert inventory is not None and all(ref.startswith("FEAT-") for ref in inventory)


def test_a_missing_inventory_is_unknown_not_empty(tmp_path):
    assert rd.load_inventory(tmp_path / "nope.json") is None
    rep = rd.report(cat.load(), None)
    assert rep["inventory"] is False
    assert all(item["inventory_built"] is None for item in rep["features"])
    # Only catalog-side signals remain; nothing from the inventory is claimed.
    inventory_only = {"automated_tests", "known_limitations", "reliability"}
    assert not any(item["criteria"][name]["signal"] for item in rep["features"] for name in inventory_only)
    assert "Inventory not found" in rd.text(rep)


def test_the_report_covers_every_capability_and_criterion():
    catalog = cat.load()
    rep = rd.report(catalog, rd.load_inventory())
    assert [item["feature"] for item in rep["features"]] == [f.id for f in catalog.features]
    assert all(list(item["criteria"]) == list(catalog.readiness_criteria) for item in rep["features"])
    assert rep["summary"]["features"] == len(catalog.features)
    assert sum(rep["summary"]["by_readiness"].values()) == len(catalog.features)


def test_signals_never_count_as_recorded_evidence():
    rep = rd.report(cat.load(), rd.load_inventory())
    for item in rep["features"]:
        assert item["recorded"] == sum(1 for c in item["criteria"].values() if c["recorded"])
        assert set(item["missing"]) == {n for n, c in item["criteria"].items() if not c["recorded"]}
    # The shipped catalog records no evidence yet, so nothing is fully evidenced and nothing is sellable,
    # however many signals there are.
    assert rep["summary"]["fully_evidenced"] == [] and rep["summary"]["sellable"] == 0
    assert any(item["signals"] for item in rep["features"])


def test_recorded_evidence_is_reported_per_criterion():
    data = raw()
    target = data["features"][0]
    target["readiness_evidence"] = {name: f"note for {name}" for name in data["readiness_criteria"]}
    catalog = cat.from_dict(data)
    rep = rd.report(catalog, rd.load_inventory())
    item = rep["features"][0]
    assert item["recorded"] == len(data["readiness_criteria"]) and item["missing"] == []
    assert item["criteria"]["security"]["recorded"] == "note for security"
    assert rep["summary"]["fully_evidenced"] == [target["id"]]


def test_inventory_signals_come_from_the_mapped_rows():
    catalog = cat.load()
    inventory = rd.load_inventory()
    assert inventory is not None
    feature = next(f for f in catalog.features if f.inventory)
    rows = [inventory[ref] for ref in feature.inventory]
    hints = rd.signals(feature, inventory)
    if any(row.get("tests") for row in rows):
        assert "test file" in (hints.get("automated_tests") or "")
    else:
        assert "automated_tests" not in hints
    fake = {ref: {"id": ref, "status": "Planned", "verification": "Unverified"} for ref in feature.inventory}
    bare = rd.signals(feature, fake)
    assert not {"automated_tests", "known_limitations", "reliability"} & set(bare)
    assert rd.assess(feature, catalog, fake)["inventory_built"] is False


def test_gap_summary_counts_built_capabilities_only():
    catalog = cat.load()
    rep = rd.report(catalog, rd.load_inventory())
    built = sum(1 for f in catalog.features if f.status != "planned")
    for gap in rep["summary"]["gaps_in_built"]:
        assert 0 <= gap["with_signal"] <= gap["features"] <= built


def test_the_report_does_not_change_the_catalog():
    before = raw()
    rd.report(cat.load(), rd.load_inventory())
    assert raw() == before
    assert cat.load().mode == "community_preview"


@pytest.mark.parametrize("args,code,needle", [
    (["readiness"], 0, "Readiness for catalog"),
    (["readiness", "academy.progress.ranks"], 0, "academy.progress.ranks ("),
    (["readiness", "academy.nope.nothing"], 1, "Unknown capability"),
])
def test_cli_readiness(capsys, args, code, needle):
    assert cli_main(args) == code
    assert needle in capsys.readouterr().out


def test_cli_readiness_json(capsys):
    assert cli_main(["readiness", "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["summary"]["features"] == len(cat.load().features)


def test_signal_keys_are_readiness_criteria():
    catalog = cat.load()
    inventory = rd.load_inventory()
    for feature in catalog.features:
        assert set(rd.signals(feature, inventory)) <= set(catalog.readiness_criteria), feature.id


def test_inventory_built_needs_every_mapped_row_built():
    catalog = cat.load()
    feature = next(f for f in catalog.features if len(f.inventory) >= 2)
    first, *rest = feature.inventory
    mixed = {first: {"id": first, "status": "Implemented"}, **{r: {"id": r, "status": "Planned"} for r in rest}}
    assert rd.assess(feature, catalog, mixed)["inventory_built"] is False
    built = {r: {"id": r, "status": "Implemented"} for r in feature.inventory}
    assert rd.assess(feature, catalog, built)["inventory_built"] is True


def test_cli_readiness_json_for_one_capability(capsys):
    assert cli_main(["readiness", "academy.progress.ranks", "--json"]) == 0
    item = json.loads(capsys.readouterr().out)
    assert item["feature"] == "academy.progress.ranks" and "criteria" in item
    assert cli_main(["readiness", "academy.nope.nothing", "--json"]) == 1
