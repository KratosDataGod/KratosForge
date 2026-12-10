"""Forge Blocks for the notebook's Blocks panel and the Library page (forge_blocks_service.py)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from fabric_desktop import audit, server
from fabric_desktop import forge_blocks_service as fbs
from fabric_desktop.service import Service

CONFIG = {"source": "customers", "columns": ["customer_id", "email"]}


@pytest.fixture
def svc(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    return Service(client_id="x", root=tmp_path / "app")


def test_every_method_is_served_and_the_reads_are_read_only():
    assert fbs.METHODS <= server.METHODS
    reads = {"forge_blocks_catalog", "forge_block_describe", "forge_block_generate", "forge_library_list", "forge_library_get"}
    assert not any(audit.audited(m) for m in reads)
    assert all(audit.audited(m) for m in fbs.METHODS - reads)  # saves, favorites, imports and copies are audited


def test_the_catalog_and_generate_answer_the_panel(svc):
    cat = svc.forge_blocks_catalog()
    assert "quality.required_fields" in {b["id"] for b in cat["blocks"]}
    assert cat["engines"]["polars"] and cat["runtimes"]["fabric_spark"]
    bad = svc.forge_block_generate("quality.required_fields", {"source": "customers"}, "polars")
    assert bad["ok"] is False and "columns" in bad["errors"]
    good = svc.forge_block_generate("quality.required_fields", CONFIG, "polars")
    assert good["ok"] is True and "required = ['customer_id', 'email']" in good["code"]
    # Columns that aren't text are ignored, never trusted.
    assert svc.forge_block_generate("quality.required_fields", CONFIG, "polars", columns=[1, 2])["ok"] is True
    assert svc.forge_block_generate("quality.required_fields", CONFIG, "polars", columns=["id"])["ok"] is False


def test_my_library_saves_lists_and_trusts_what_this_pc_saved(svc, tmp_path):
    saved = svc.forge_library_save_block("mine", "quality.required_fields", CONFIG, "duckdb", "Customers", lesson="dq-1")
    assert (tmp_path / "app" / "forge-library" / f"{saved['id']}.json").is_file()
    listed = svc.forge_library_list("mine")
    assert listed["personal"] is True and [a["name"] for a in listed["assets"]] == ["Customers"]
    assert listed["assets"][0]["trusted"] is True and listed["assets"][0]["customized"] is False
    asset = svc.forge_library_get("mine", saved["id"])
    assert asset["academy"] == "dq-1" and asset["cells"][1]["source"].startswith("# kratosforge:block id=quality.required_fields")
    svc.forge_library_favorite("mine", saved["id"], True)
    assert svc.forge_library_list("mine", favorites=True)["assets"][0]["favorite"] is True


def test_an_import_is_never_trusted_even_if_its_file_says_so(svc):
    saved = svc.forge_library_save_block("mine", "quality.required_fields", CONFIG, "polars", "Mine")
    text = json.dumps({**svc.forge_library_get("mine", saved["id"]), "name": "Theirs", "trusted": True, "origin": "personal"})
    imported = svc.forge_library_import("mine", text)
    assert imported["trusted"] is False
    theirs = [a for a in svc.forge_library_list("mine")["assets"] if a["name"] == "Theirs"]
    assert theirs[0]["trusted"] is False and theirs[0]["origin"] == "imported"


def test_places_are_named_never_given_as_paths(svc, tmp_path):
    for bad in (str(tmp_path), "../mine", "C:\\", ""):
        with pytest.raises(ValueError, match="Pick My library"):
            svc.forge_library_list(bad)
    with pytest.raises(ValueError):
        svc.forge_library_get("mine", "../../secrets")


def test_a_project_library_is_never_trusted_and_a_copy_keeps_that(svc, tmp_path):
    if not shutil.which("git"):
        pytest.skip("git is not installed")
    repo = tmp_path / "team-repo"
    repo.mkdir()
    svc.git_init(str(repo))
    places = svc.forge_library_list("mine")["places"]
    assert [(p["label"], p["personal"]) for p in places] == [("My library", True), ("team-repo", False)]
    team = places[1]["id"]
    saved = svc.forge_library_save_block(team, "keys.hash_key", {"source": "df", "columns": ["id"]}, "polars", "Key")
    assert (repo / "forge-library" / f"{saved['id']}.json").is_file()
    assert svc.forge_library_list(team)["assets"][0]["trusted"] is False
    # Copied from the project into My library, it stays untrusted; from My library to the project it reads untrusted there.
    copy = svc.forge_library_copy(team, saved["id"], "mine")
    assert svc.forge_library_get("mine", copy["id"])["trusted"] is False
    mine = svc.forge_library_save_block("mine", "keys.hash_key", {"source": "df", "columns": ["id"]}, "polars", "Mine")
    shared = svc.forge_library_copy("mine", mine["id"], team, name="Shared key")
    assert shared["name"] == "Shared key" and svc.forge_library_get(team, shared["id"])["trusted"] is False


def test_a_library_folder_that_is_a_link_elsewhere_is_refused(svc, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "app").mkdir(parents=True, exist_ok=True)
    try:
        (tmp_path / "app" / "forge-library").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks need a privilege on this system")
    with pytest.raises(ValueError, match="points somewhere else"):
        svc.forge_library_list("mine")
