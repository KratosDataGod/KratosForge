"""App Studio's new-app builder (builder.py): what the main builder tests don't walk. The listing leaves out a
made.json entry whose folder isn't there; a template file that can't be read stops the install with a plain
message; the lockfile takes the project's name only where it has one to take; and a path that can't be resolved
is never trusted."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fabric_desktop.fabricapps import builder


def _made(data: Path, apps: dict) -> None:
    root = builder.apps_root(data)
    root.mkdir(parents=True, exist_ok=True)
    (root / "made.json").write_text(json.dumps({"apps": apps}), encoding="utf-8")


def test_the_listing_leaves_out_an_app_whose_folder_is_gone(tmp_path):
    _made(tmp_path, {"kept": {"name": "Kept", "template": "todoapp"}, "gone": {"name": "Gone", "template": "dataapp"}})
    (builder.apps_root(tmp_path) / "kept").mkdir()
    out = builder.listing(tmp_path)
    assert [a["slug"] for a in out] == ["kept"]
    assert out[0]["installed"] is False and out[0]["name"] == "Kept"


@pytest.fixture
def pins(tmp_path, monkeypatch):
    """A pinned template 't' under tmp: its package.json and lockfile, and a project folder to pin into."""
    pinned = tmp_path / "pins"
    (pinned / "t").mkdir(parents=True)
    pkg = {"name": "template-name", "dependencies": {"left-pad": "1.3.0"}}
    (pinned / "t" / "package.json").write_text(json.dumps(pkg), encoding="utf-8")
    monkeypatch.setattr(builder, "PINNED", pinned)
    project = tmp_path / "project"
    project.mkdir()

    def lock(doc):
        (pinned / "t" / "package-lock.json").write_text(json.dumps(doc), encoding="utf-8")

    def package(doc):
        (project / "package.json").write_text(json.dumps(doc), encoding="utf-8")
    return project, lock, package


def test_the_lockfile_takes_the_projects_name_at_the_top_and_in_its_root_package(pins):
    project, lock, package = pins
    lock({"name": "template-name", "packages": {"": {"name": "template-name"}, "node_modules/left-pad": {}}})
    package({"name": "my-tracker", "dependencies": {"left-pad": "1.3.0"}})
    builder.pin_lockfile(project, "t")
    out = json.loads((project / "package-lock.json").read_text(encoding="utf-8"))
    assert out["name"] == "my-tracker" and out["packages"][""]["name"] == "my-tracker"
    assert out["packages"]["node_modules/left-pad"] == {}


def test_a_lockfile_without_a_root_package_has_only_its_top_name_changed(pins):
    project, lock, package = pins
    lock({"name": "template-name", "packages": {"": "not a package"}})
    package({"name": "my-tracker", "dependencies": {"left-pad": "1.3.0"}})
    builder.pin_lockfile(project, "t")
    out = json.loads((project / "package-lock.json").read_text(encoding="utf-8"))
    assert out == {"name": "my-tracker", "packages": {"": "not a package"}}


def test_a_package_json_without_a_name_keeps_the_pinned_lockfile_as_it_is(pins):
    project, lock, package = pins
    pinned = {"name": "template-name", "packages": {"": {"name": "template-name"}}}
    lock(pinned)
    package({"name": 7, "dependencies": {"left-pad": "1.3.0"}})
    builder.pin_lockfile(project, "t")
    assert json.loads((project / "package-lock.json").read_text(encoding="utf-8")) == pinned


@pytest.mark.parametrize("body", [b"{not json", b"\xff\xfe\x00broken", b"[" * 100_000])
def test_a_package_json_that_cant_be_read_stops_the_install_with_a_plain_message(pins, body):
    project, lock, _ = pins
    lock({"name": "template-name"})
    (project / "package.json").write_bytes(body)
    with pytest.raises(builder.BuilderError, match=r"^KratosForge couldn't read the new app's package\.json\. Try making the app again\.$"):
        builder.pin_lockfile(project, "t")
    assert not (project / "package-lock.json").exists()


def test_a_missing_pinned_lockfile_is_named(pins):
    project, _, package = pins
    package({"name": "my-tracker", "dependencies": {"left-pad": "1.3.0"}})
    with pytest.raises(builder.BuilderError, match=r"package-lock\.json"):
        builder.pin_lockfile(project, "t")


def test_a_path_that_cant_be_resolved_is_not_trusted(tmp_path, monkeypatch):
    _made(tmp_path, {"kept": {"name": "Kept", "template": "todoapp"}})
    app = builder.apps_root(tmp_path) / "kept"
    app.mkdir()
    assert builder.trusted_by_making(tmp_path, app) is True
    real = Path.resolve

    def resolve(self, *a, **kw):
        if self.name == "kept" and self.parent.name == "elsewhere":
            raise OSError("too many links")
        return real(self, *a, **kw)
    monkeypatch.setattr(Path, "resolve", resolve)
    assert builder.trusted_by_making(tmp_path, tmp_path / "elsewhere" / "kept") is False
