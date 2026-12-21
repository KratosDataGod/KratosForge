"""WR-772: Fabric App preflight. Each rule has a case where it fires and a case where it stays quiet."""

from __future__ import annotations

import json
import sys

import pytest

from fabric_desktop.fabricapps import manifest as mf
from fabric_desktop.fabricapps import preflight as pf
from fabric_desktop.fabricapps import rayfin_project as rp

WS = "11111111-2222-3333-4444-555555555555"
ITEM = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def base():
    """A capacity app with nothing to report: protected site, local redirect, app database on mssql."""
    m = mf.new("Ops app", "ops-app")
    m["workspace_kind"] = "capacity"
    m["auth"]["redirect_uris"] = ["http://localhost:5173"]
    m["database"] = {"kind": "app-database", "dialect": "mssql"}
    return m


def source(**kw):
    s = {"name": "src", "type": "fabric-warehouse", "workspace_id": WS, "item_id": ITEM,
         "identity": "application", "operations": ["read"]}
    s.update(kw)
    return s


def ids(result):
    return [f["id"] for f in result["findings"]]


def test_base_is_clean_and_ready():
    got = pf.check(base())
    assert got == {"ready": True, "findings": []}


# (rule id, level, change that makes it fire)
MANIFEST_RULES = [
    ("workspace.unknown", "info", lambda m: m.update(workspace_kind="unknown")),
    ("pro.functions", "error", lambda m: (m.update(workspace_kind="pro"), m["database"].update(dialect="postgresql"),
                                          m["functions"].update(enabled=True, identity="application"))),
    ("pro.storage", "error", lambda m: (m.update(workspace_kind="pro"), m["database"].update(dialect="postgresql"),
                                        m["storage"].update(enabled=True))),
    ("pro.public", "error", lambda m: (m.update(workspace_kind="pro", audience="public"), m["database"].update(dialect="postgresql"),
                                       m["hosting"].update(access="public")), ["hosting.public"]),
    ("pro.dialect", "error", lambda m: m.update(workspace_kind="pro")),
    ("capacity.dialect", "warning", lambda m: m["database"].update(dialect="postgresql")),
    ("data.dialect", "error", lambda m: m["database"].update(dialect=None)),
    ("storage.needs-data", "error", lambda m: (m["storage"].update(enabled=True), m["database"].update(kind="none", dialect=None))),
    ("functions.identity", "error", lambda m: m["functions"].update(enabled=True, identity="delegated")),
    ("auth.off", "error", lambda m: m["auth"].update(enabled=False)),
    ("auth.no-fabric", "error", lambda m: m["auth"].update(fabric_sso=False, email_sign_in_local=True)),
    ("auth.no-local-redirect", "warning", lambda m: m["auth"].update(redirect_uris=["https://app.example.com/"])),
    ("source.model-identity", "error", lambda m: m["sources"].append(
        source(type="fabric-semanticmodel", identity="application", operations=["executeQuery"]))),
    ("source.app-writes", "warning", lambda m: m["sources"].append(
        source(type="fabric-sqldatabase", operations=["read", "update"]))),
    ("audience.external", "info", lambda m: m.update(audience="partner")),
    ("audience.public-protected", "warning", lambda m: m.update(audience="public")),
    ("hosting.public", "info", lambda m: (m.update(audience="public"), m["hosting"].update(access="public"))),
]


RULES = [(r[0], r[1], r[2], r[3] if len(r) > 3 else []) for r in MANIFEST_RULES]  # 4th: findings that come with it


@pytest.mark.parametrize("rule, level, change, also", RULES, ids=[r[0] for r in RULES])
def test_manifest_rule_fires(rule, level, change, also):
    m = base()
    change(m)
    got = pf.check(m)
    assert ids(got) == [rule] + also, got
    assert got["findings"][0]["level"] == level
    assert got["findings"][0]["fix"]
    assert got["ready"] is (level != "error")


@pytest.mark.parametrize("change", [
    lambda m: m["sources"].append(source(type="fabric-semanticmodel", identity="delegated", operations=["executeQuery"])),
    lambda m: m["sources"].append(source(type="fabric-sqlanalytics", operations=["read"])),
    lambda m: m["sources"].append(source(type="fabric-sqldatabase", identity="delegated", operations=["read", "update"])),
    lambda m: m["functions"].update(enabled=True, identity="application"),
    lambda m: m["storage"].update(enabled=True),
    lambda m: m["auth"].update(redirect_uris=["http://127.0.0.1:5173"]),
    lambda m: (m.update(workspace_kind="pro"), m["database"].update(dialect="postgresql")),
    lambda m: m["hosting"].update(enabled=False, access="public"),
])
def test_manifest_rules_stay_quiet(change):
    m = base()
    change(m)
    assert pf.check(m)["findings"] == []


def test_bad_manifest_is_refused():
    m = base()
    m["audience"] = "all"
    with pytest.raises(mf.ManifestError):
        pf.check(m)


def test_folder_must_be_absolute(tmp_path):
    with pytest.raises(ValueError, match="Pick the folder"):
        pf.check(base(), "relative")
    with pytest.raises(ValueError, match="Pick the folder"):
        pf.check(base(), tmp_path / "missing")


# ---------------------------------------------------------------- the project's own files


def app(tmp_path, entity="", package=None, name="app"):
    root = tmp_path / name
    (root / "packages" / "data" / "src").mkdir(parents=True)
    if entity:
        (root / "packages" / "data" / "src" / "Thing.ts").write_text(entity, encoding="utf-8")
    if package is not None:
        (root / "package.json").write_text(json.dumps(package), encoding="utf-8")
    return root


GOOD_ENTITY = """
@entity()
@role('authenticated', ['read'])
export class Thing {
  @uuid() id!: string;
  @text({ max: 80 }) name!: string;
  @text({ optional: true, max: 400 }) note?: string;
}
"""


def test_clean_project_is_quiet(tmp_path):
    root = app(tmp_path, GOOD_ENTITY, {"devDependencies": {"@microsoft/rayfin-cli": "^2.1.0"}})
    assert pf.check(base(), root)["findings"] == []


@pytest.mark.parametrize("entity, rule, where", [
    ("  @text() name!: string;\n", "data.text-no-max", "packages/data/src/Thing.ts:1"),
    ("\n\n  @text({ optional: true }) note?: string;\n", "data.text-no-max", "packages/data/src/Thing.ts:3"),
    ("@authenticated('*')\nexport class Thing {}\n", "data.all-signed-in", "packages/data/src/Thing.ts"),
    ("@authenticated(\"*\")\n", "data.all-signed-in", "packages/data/src/Thing.ts"),
    ("  @manyToMany(() => Tag) tags!: Tag[];\n", "data.many-to-many", "packages/data/src/Thing.ts"),
    ("@role('anonymous', ['read'])\n", "data.anonymous", ""),
])
def test_entity_rules_fire(tmp_path, entity, rule, where):
    got = pf.check(base(), app(tmp_path, entity))
    assert ids(got) == [rule]
    assert got["findings"][0]["where"] == where


def test_anonymous_in_a_pro_workspace_is_an_error(tmp_path):
    m = base()
    m.update(workspace_kind="pro")
    m["database"]["dialect"] = "postgresql"
    got = pf.check(m, app(tmp_path, "@anonymous('read')\n"))
    assert ids(got) == ["pro.anonymous", "data.anonymous"]
    assert "ANONYMOUS_DATA_ACCESS_BLOCKED_BY_TENANT_ADMIN" in got["findings"][1]["text"]
    assert got["ready"] is False


def test_sources_in_skipped_folders_and_declarations_are_not_read(tmp_path):
    root = app(tmp_path)
    for folder in ("node_modules/pkg", "dist", ".hidden"):
        (root / folder).mkdir(parents=True)
        (root / folder / "x.ts").write_text("@text() a!: string;\n", encoding="utf-8")
    (root / "types.d.ts").write_text("@text() a!: string;\n", encoding="utf-8")
    assert pf.check(base(), root)["findings"] == []


def test_huge_source_file_is_skipped(tmp_path):
    root = app(tmp_path, "@text() a!: string;\n" + "//" + "x" * pf.MAX_SOURCE_BYTES)
    assert pf.check(base(), root)["findings"] == []


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
def test_linked_sources_are_not_followed(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "Bad.ts").write_text("@text() a!: string;\n", encoding="utf-8")
    root = app(tmp_path)
    (root / "linked").symlink_to(outside, target_is_directory=True)
    (root / "Bad.ts").symlink_to(outside / "Bad.ts")
    assert pf.check(base(), root)["findings"] == []


def test_onedrive_folder_is_an_error(tmp_path):
    root = app(tmp_path / "OneDrive - Contoso", GOOD_ENTITY)
    got = pf.check(base(), root)
    assert ids(got) == ["folder.onedrive"]


@pytest.mark.parametrize("version, fires", [("^1.36.0-alpha", True), ("1.2.3", True), ("~2.1.0", False), ("21.0.0", False)])
def test_rayfin_1_is_noted(tmp_path, version, fires):
    got = pf.check(base(), app(tmp_path, package={"devDependencies": {"@microsoft/rayfin-cli": version}}))
    assert ids(got) == (["cli.v1"] if fires else [])


@pytest.mark.parametrize("package", ["{", "[1]", '{"dependencies": []}'])
def test_unreadable_package_json_is_quiet(tmp_path, package):
    root = app(tmp_path)
    (root / "package.json").write_text(package, encoding="utf-8")
    assert pf.check(base(), root)["findings"] == []


def test_large_static_site_is_flagged(tmp_path, monkeypatch):
    root = app(tmp_path)
    site = root / "packages" / "frontend" / "dist"
    site.mkdir(parents=True)
    (site / "index.html").write_text("<html></html>", encoding="utf-8")
    assert pf.check(base(), root, "packages/frontend/dist")["findings"] == []
    monkeypatch.setattr(pf, "STATIC_LIMIT", 5)
    got = pf.check(base(), root, "packages/frontend/dist")
    assert ids(got) == ["hosting.too-large"]
    m = base()
    m["hosting"]["enabled"] = False
    assert pf.check(m, root, "packages/frontend/dist")["findings"] == []


def test_static_folder_outside_the_project_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr(pf, "STATIC_LIMIT", 0)
    (tmp_path / "big").mkdir()
    (tmp_path / "big" / "x").write_text("x" * 10, encoding="utf-8")
    root = app(tmp_path)
    assert pf.check(base(), root, "../big")["findings"] == []


# ---------------------------------------------------------------- with import


SANTA_ENTITY = """
@entity()
@authenticated('*')
export class Season {
  @text({ max: 60, unique: true }) key!: string;
}
"""


def test_santa_tracker_layout_end_to_end(tmp_path):
    root = app(tmp_path, SANTA_ENTITY, {"devDependencies": {"@microsoft/rayfin-cli": "^1.36.0-alpha"}})
    (root / "rayfin").mkdir()
    (root / "rayfin" / "rayfin.yml").write_text("""\
id: santa-tracker
name: santa-tracker
version: 1.0.0
services:
  auth: {enabled: true, fabric: {enabled: true}, allowedRedirectUris: ["http://localhost:5173"]}
  data: {enabled: true, dialect: mssql}
  staticHosting: {enabled: true, path: packages/frontend, folder: dist, assetAccess: public}
  functions: {enabled: true, auth: {type: application}}
""", encoding="utf-8")
    got = rp.read_project(root)
    assert got["static_folder"] == "packages/frontend/dist"
    m = got["manifest"]
    m["workspace_kind"] = "capacity"
    result = pf.check(m, root, got["static_folder"])
    assert result["ready"] is True
    assert ids(result) == ["data.all-signed-in", "hosting.public", "cli.v1"]
    m["workspace_kind"] = "pro"
    result = pf.check(m, root, got["static_folder"])
    assert result["ready"] is False
    assert {"pro.functions", "pro.public", "pro.dialect"} <= set(ids(result))


@pytest.mark.parametrize("path, folder, expected", [
    ("packages/frontend", "dist", "packages/frontend/dist"),
    (None, "dist", "dist"),
    ("../elsewhere", "dist", None),
    ("/abs", "dist", None),
    ("\\abs", "dist", None),
    ("C:x", "dist", None),
    ("app", "..\\..\\out", None),
    (["x"], "dist", None),
])
def test_static_folder_from_rayfin_yml(path, folder, expected):
    assert rp._static_folder({"path": path, "folder": folder}) == expected


def test_findings_sort_errors_first():
    m = base()
    m.update(workspace_kind="unknown")
    m["auth"]["redirect_uris"] = []
    m["database"]["dialect"] = None
    assert [f["level"] for f in pf.check(m)["findings"]] == ["error", "warning", "info"]
