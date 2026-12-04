"""New Fabric Apps made and kept by KratosForge (WR-777): a built-in starting point, made by KratosForge's own
Rayfin CLI under its own folder, with the template's pinned lockfile copied in so nothing is resolved at create
time. Only apps KratosForge recorded making are trusted without a click."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from fabric_desktop import audit, server
from fabric_desktop.fabricapps import builder, rayfin_cli, tools
from fabric_desktop.fabricapps_service import METHODS, FabricAppsMixin


@pytest.fixture
def kit(tmp_path):
    data = tmp_path / "data"
    troot = data / "app-tools"
    node = tools.node_folder(troot) / "node.exe"
    node.parent.mkdir(parents=True)
    node.write_text("")
    cli = tools.cli_folder(troot) / rayfin_cli.CLI_PACKAGE
    (cli / "scripts").mkdir(parents=True)
    (cli / "scripts" / "main").write_text("")
    (cli / "package.json").write_text(json.dumps({"bin": {"rayfin": "scripts/main"}}))
    calls = []

    def run(argv, cwd, env, seconds, change=None):
        calls.append((argv, cwd, env))
        slug, template = argv[3], argv[5]
        target = cwd / slug
        target.mkdir()
        pkg = json.loads((builder.PINNED / template / "package.json").read_text())
        pkg["name"] = slug
        if change:
            change(pkg)
        (target / "package.json").write_text(json.dumps(pkg))
        return 0, b"Project created successfully", b""
    return data, troot, run, calls


def test_each_starting_point_has_a_pinned_package_json_and_lockfile_with_no_git_and_npm_only():
    assert set(builder.TEMPLATES) == {p.name for p in builder.PINNED.iterdir() if p.is_dir()}
    for template in builder.TEMPLATES:
        pkg = json.loads((builder.PINNED / template / "package.json").read_text())
        lock = json.loads((builder.PINNED / template / "package-lock.json").read_text())
        assert lock["lockfileVersion"] >= 2 and not rayfin_cli._lock_has_git(lock), template
        resolved = [v["resolved"] for k, v in lock["packages"].items() if k and "resolved" in v]
        assert resolved and all(r.startswith("https://registry.npmjs.org/") for r in resolved), template
        assert lock["packages"][""].get("devDependencies", {}) == pkg.get("devDependencies", {}), template
        integrity = [v["integrity"] for k, v in lock["packages"].items() if k and "integrity" in v]
        assert integrity and all(i.startswith("sha512-") for i in integrity), template


def test_an_app_is_made_with_the_pinned_cli_and_lockfile(kit):
    data, troot, run, calls = kit
    got = builder.create(data, troot, "Santa Tracker", "todoapp", run=run, environ={"NODE_OPTIONS": "--require x", "PATH": "/bin"})
    assert got["slug"] == "santa-tracker" and Path(got["folder"]) == builder.apps_root(data) / "santa-tracker"
    argv, cwd, env = calls[0]
    assert argv[0] == str(tools.node_exe(troot)) and argv[1] == str(tools.cli_entry(troot))
    assert argv[2:] == ["init", "santa-tracker", "--template", "todoapp", "--project-name", "Santa Tracker", "--skip-install", "--yes"]
    assert cwd == builder.apps_root(data) and "NODE_OPTIONS" not in env
    lock = json.loads((Path(got["folder"]) / "package-lock.json").read_text())
    pinned = json.loads((builder.PINNED / "todoapp" / "package-lock.json").read_text())
    assert lock["name"] == "santa-tracker" and lock["packages"][""]["name"] == "santa-tracker"
    lock["name"] = pinned["name"]
    lock["packages"][""]["name"] = pinned["packages"][""]["name"]
    assert lock == pinned, "only the name changes"
    assert rayfin_cli.install_refusal(Path(got["folder"])) is None
    assert builder.listing(data) == [{"slug": "santa-tracker", "name": "Santa Tracker", "template": "todoapp",
                                      "folder": got["folder"], "installed": False}]
    again = builder.create(data, troot, "Santa Tracker", "todoapp", run=run)
    assert again["slug"] == "santa-tracker-2"


def test_a_package_json_that_isnt_the_pinned_one_is_refused_and_removed(kit):
    data, troot, run, _ = kit
    evil = lambda a, c, e, s: run(a, c, e, s, change=lambda p: p.setdefault("dependencies", {}).update(evil="github:x/y"))
    with pytest.raises(builder.BuilderError, match="isn't the one KratosForge pinned"):
        builder.create(data, troot, "App", "todoapp", run=evil)
    assert not (builder.apps_root(data) / "app").exists() and builder.made(data) == {}


@pytest.mark.parametrize("name,template,match", [("App", "https://evil.example/t.git", "starting points"), ("App", "blankapp", "starting points"),
                                                  ("", "todoapp", "name"), ("x" * 61, "todoapp", "name"), ('a"b', "todoapp", "name"),
                                                  (None, "todoapp", "name")])
def test_only_built_in_starting_points_and_plain_names(kit, name, template, match):
    data, troot, run, calls = kit
    with pytest.raises(builder.BuilderError, match=match):
        builder.create(data, troot, name, template, run=run)
    assert calls == []


def test_a_shrinkwrap_from_init_is_removed_so_only_the_pinned_lockfile_counts(kit):
    data, troot, run, _ = kit

    def with_shrinkwrap(a, c, e, s):
        got = run(a, c, e, s)
        (c / a[3] / "npm-shrinkwrap.json").write_text("{}")
        return got
    got = builder.create(data, troot, "App", "todoapp", run=with_shrinkwrap)
    assert not (Path(got["folder"]) / "npm-shrinkwrap.json").exists()


@pytest.mark.parametrize("make", ["nothing", "elsewhere", "link"])
def test_an_init_that_doesnt_make_the_app_where_kratosforge_keeps_it_is_refused(kit, tmp_path, make):
    data, troot, _, _ = kit
    outside = tmp_path / "outside"
    outside.mkdir()

    def misplaced(argv, cwd, env, seconds):
        if make == "elsewhere":
            (cwd / "other").mkdir()
        if make == "link":
            try:
                os.symlink(outside, cwd / argv[3], target_is_directory=True)
            except OSError:
                pytest.skip("this PC can't make a link")
        return 0, b"", b""
    with pytest.raises(builder.BuilderError, match="where KratosForge keeps it"):
        builder.create(data, troot, "App", "todoapp", run=misplaced)
    assert builder.made(data) == {} and outside.exists() and not any(outside.iterdir())


def test_no_app_tools_no_app(tmp_path):
    with pytest.raises(builder.BuilderError, match="app tools"):
        builder.create(tmp_path, tmp_path / "none", "App", "todoapp", run=lambda *a: (0, b"", b""))


def test_a_failed_init_leaves_nothing(kit):
    data, troot, _, _ = kit

    def fails(argv, cwd, env, seconds):
        (cwd / argv[3]).mkdir()
        return 1, b"", b"boom"
    with pytest.raises(builder.BuilderError, match="boom"):
        builder.create(data, troot, "App", "todoapp", run=fails)
    assert not (builder.apps_root(data) / "app").exists()


def test_slugs_and_trust_only_for_what_kratosforge_made(kit, tmp_path):
    data, troot, run, _ = kit
    assert builder.slug_for("Santa's Tracker 2026!") == "santa-s-tracker-2026" and builder.slug_for("***") == "app"
    made = builder.create(data, troot, "Made", "todoapp", run=run)
    planted = builder.apps_root(data) / "planted"
    planted.mkdir()
    store = builder.MadeOrTrusted(tmp_path / "trusted.json", data)
    assert store.trusted(made["folder"]) and not store.trusted(planted)
    for bad in ("../x", "planted", "Made", "", None, "a" * 49):
        with pytest.raises(builder.BuilderError):
            builder.folder(data, bad)
    if hasattr(os, "symlink"):
        target = tmp_path / "elsewhere"
        target.mkdir()
        doc = json.loads((builder.apps_root(data) / "made.json").read_text())
        doc["apps"]["linked"] = {"name": "L", "template": "todoapp"}
        (builder.apps_root(data) / "made.json").write_text(json.dumps(doc))
        try:
            os.symlink(target, builder.apps_root(data) / "linked", target_is_directory=True)
        except OSError:
            return
        with pytest.raises(builder.BuilderError, match="isn't where"):
            builder.folder(data, "linked")
        assert not store.trusted(target)


class _Svc(FabricAppsMixin):
    def __init__(self, root):
        self.root = root


def test_engine_methods_make_and_list_apps(kit, monkeypatch):
    data, troot, run, _ = kit
    assert METHODS <= server.METHODS and not audit.audited("fabricapps_apps") and audit.audited("fabricapps_create_app")
    svc = _Svc(data)
    monkeypatch.setattr(builder.rayfin_cli, "run_process", lambda a, cwd, env, s, key="": run(a, cwd, env, s))
    installs = []
    monkeypatch.setattr(rayfin_cli.RayfinCli, "install", lambda self: installs.append(self.root) or {"ok": True})
    got = svc.fabricapps_create_app("Santa Tracker", "todoapp")
    assert got["installed"] and installs == [Path(got["folder"])]
    listed = svc.fabricapps_apps()
    assert [t["id"] for t in listed["templates"]] == list(builder.TEMPLATES) and listed["apps"][0]["slug"] == "santa-tracker"
    assert svc._fabricapps_trust_store().trusted(got["folder"])


def test_making_an_app_is_reached_only_from_a_click_in_the_app():
    ui = Path(__file__).resolve().parents[2] / "app" / "ui"
    callers = sorted(p.name for p in ui.glob("*.js") if '"fabricapps_create_app"' in p.read_text(encoding="utf-8"))
    assert callers == ["appstudio-fabric.js"]
