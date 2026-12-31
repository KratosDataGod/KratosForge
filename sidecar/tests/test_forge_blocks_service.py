"""Forge Blocks for the notebook's Blocks panel and the Library page (forge_blocks_service.py)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from fabric_desktop import audit, server
from fabric_desktop import forge_blocks_service as fbs
from fabric_desktop.service import Service
from tests.cpu_time import gc_paused

CONFIG = {"source": "customers", "columns": ["customer_id", "email"]}


@pytest.fixture
def svc(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    return Service(client_id="x", root=tmp_path / "app")


def test_every_method_is_served_and_the_reads_are_read_only():
    assert fbs.METHODS <= server.METHODS
    reads = {"forge_blocks_catalog", "forge_block_describe", "forge_block_generate", "forge_library_list", "forge_library_get",
             "forge_lesson_info"}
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


# Lesson to notebook (WR-854). The exercise is picked by shape, not by id: the first DuckDB SQL
# exercise with a starter and a reference solution.
def _lesson():
    from fabric_desktop.academy import exercises, notebook_starter
    for ex in exercises.exercises("dp-700", include_drafts=False):
        if notebook_starter.supported(ex):
            return "dp-700", ex["id"], exercises.reference("dp-700", ex["id"])["solution"]
    pytest.skip("no DuckDB SQL exercise in the DP-700 pack")


def test_answer_from_reads_the_answer_text_without_running_anything():
    from fabric_desktop.academy.notebook_starter import answer_from
    assert answer_from(["x = 1", 'answer = "SELECT 1"', 'answer = """SELECT 2"""']) == "SELECT 2"
    assert answer_from(['answer = "SELECT 1"', "def (", 42]) == "SELECT 1"  # broken and odd cells are skipped
    for bad in (["answer = f'SELECT {x}'"], ["answer = open('x').read()"], ["answers = 'SELECT 1'"], []):
        with pytest.raises(ValueError, match="answer"):
            answer_from(bad)


def test_an_exercise_opens_as_a_notebook_and_check_my_work_grades_it(svc):
    pack, eid, solution = _lesson()
    nb = svc.forge_lesson_open(pack, eid)
    assert [c["type"] for c in nb["cells"]] == ["markdown", "code", "code"]
    assert svc.forge_lesson_open(pack, eid)["name"] == f"{nb['name']} (2)"  # never overwrites a notebook
    info = svc.forge_lesson_info(nb["name"])
    assert info["pack"] == pack and info["exercise"] == eid and isinstance(info["does_not_verify"], list)
    sources = [c["source"] for c in nb["cells"]]
    assert svc.forge_lesson_check(nb["name"], sources)["passed"] is False  # the starter isn't the answer
    from fabric_desktop.forge_blocks.render import py_string
    sources[2] = f"answer = {py_string(solution)}\n"
    done = svc.forge_lesson_check(nb["name"], sources)
    assert done["passed"] is True and done["lesson"]["exercise"] == eid
    saved = svc.forge_library_save_cells("mine", "My quarantine", [{"type": "code", "source": sources[2]}],
                                         lesson=f"{pack}/{eid}")
    assert saved["academy"] == f"{pack}/{eid}" and saved["origin"] == "notebook"


def test_a_plain_notebook_has_no_lesson(svc):
    svc.notebooks.save("Plain", [{"type": "code", "source": "answer = 'SELECT 1'"}], None, "local")
    assert svc.forge_lesson_info("Plain") is None
    with pytest.raises(ValueError, match="Academy exercise"):
        svc.forge_lesson_check("Plain", ["answer = 'SELECT 1'"])
    assert svc.forge_lesson_info("No such notebook") is None
    svc.notebooks.set_extra("Plain", "academy", {"pack": "dp-700", "exercise": 7})  # damaged link
    assert svc.forge_lesson_info("Plain") is None


def test_answer_from_parses_only_cells_that_set_answer_and_stops_at_its_budget(monkeypatch):
    import ast as _ast

    from fabric_desktop.academy import notebook_starter as ns
    parsed = []
    real = _ast.parse
    monkeypatch.setattr(ns.ast, "parse", lambda s, *a, **k: parsed.append(len(s)) or real(s, *a, **k))
    big = "x = 1\n" * 150_000  # about 900 KB of data, no answer
    assert ns.answer_from([big] * 499 + ['answer = "SELECT 1"']) == "SELECT 1"
    assert parsed == [len('answer = "SELECT 1"')]
    parsed.clear()
    heavy = "answer = 'x'\n" + "y = 2\n" * 150_000
    assert ns.answer_from([heavy] * 10 + ['answer = "late"']) == "x"  # past the 2 MB budget, later cells aren't read
    assert sum(parsed) <= ns.MAX_PARSED


def test_finding_the_answer_cell_stays_linear_on_blank_lines():
    import time

    from fabric_desktop.academy import notebook_starter as ns
    with gc_paused():
        start = time.thread_time()  # CPU time of this thread, not wall clock
        assert ns.answer_from(["\n" * 200_000, " \n" * 200_000, "    " * 100_000, 'answer = "SELECT 1"']) == "SELECT 1"
        assert time.thread_time() - start < 2  # the old pattern took minutes here
