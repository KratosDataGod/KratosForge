"""WR-771: reading a Rayfin project into an App Studio app manifest, and the manifest's own rules."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import sys

import pytest

from fabric_desktop.fabricapps import manifest as mf
from fabric_desktop.fabricapps import rayfin_project as rp

WS = "11111111-2222-3333-4444-555555555555"
ITEM = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

# The layout of a working public app (the North Pole Mission Control Santa tracker, Rayfin CLI 1.36.2)
SANTA = """\
id: santa-tracker
name: santa-tracker
version: 1.0.0
services:
  auth:
    enabled: true
    fabric:
      enabled: true
      externalEntraExchange: true
    password:
      enabled: false
    allowedRedirectUris:
      - http://localhost:5173
  data:
    enabled: true
    path: packages/data
    buildCommand: npm run build
    dialect: mssql
  staticHosting:
    enabled: true
    path: packages/frontend
    folder: dist
    buildCommand: npm run build:fabric
    indexDocument: index.html
    assetAccess: public
    embedded:
      only: false
  functions:
    enabled: true
    auth:
      type: application
    path: "packages/functions"
    buildCommand: "npm run build"
"""

TEMPLATE = """\
apiVersion: v1
metadata:
  name: universal-app
  displayName: Use default template
entries:
  - path: .
    name: universal-app
"""

CONNECTORS = f"""
connectors:
  - name: inventory
    type: fabric-warehouse
    config:
      workspaceId: "{WS}"
      itemId: "{ITEM}"
    auth:
      type: application
    operations:
      - name: read
  - name: salesModel
    type: fabric-semanticmodel
    config:
      workspaceId: "{WS}"
      itemId: "{ITEM}"
    version: "1"
    operations:
      - name: executeQuery
"""


def project(tmp_path, yml=SANTA, template=TEMPLATE):
    (tmp_path / "rayfin").mkdir()
    (tmp_path / "rayfin" / "rayfin.yml").write_text(yml, encoding="utf-8")
    if template is not None:
        (tmp_path / "rayfin-template.yml").write_text(template, encoding="utf-8")
    return tmp_path


def snapshot(root):
    out = {}
    for dirpath, _, names in os.walk(root):
        for n in names:
            p = os.path.join(dirpath, n)
            st = os.stat(p)
            out[p] = (st.st_mtime_ns, hashlib.sha256(open(p, "rb").read()).hexdigest())
    return out


# ---------------------------------------------------------------- import


def test_santa_tracker_layout_becomes_its_manifest(tmp_path):
    got = rp.read_project(project(tmp_path))
    m = got["manifest"]
    assert m["identity"] == {"id": "santa-tracker", "name": "santa-tracker", "version": "1.0.0", "description": ""}
    assert m["audience"] == "public"
    assert m["auth"] == {"enabled": True, "fabric_sso": True, "external_entra_exchange": True,
                         "email_sign_in_local": False, "redirect_uris": ["http://localhost:5173"]}
    assert m["database"] == {"kind": "app-database", "dialect": "mssql"}
    assert m["functions"] == {"enabled": True, "identity": "application"}
    assert m["storage"] == {"enabled": False}
    assert m["hosting"] == {"enabled": True, "access": "public", "embedded_only": False}
    assert m["template"] == {"name": "universal-app"}
    assert m["sources"] == []
    assert got["files"] == ["rayfin/rayfin.yml", "rayfin-template.yml"]
    assert [f["id"] for f in got["findings"]] == ["import.audience"]
    assert mf.validate(m) == []


def test_import_changes_nothing_in_the_folder(tmp_path):
    root = project(tmp_path, SANTA + CONNECTORS)
    before = snapshot(root)
    rp.read_project(root)
    assert snapshot(root) == before


def test_manifest_round_trips(tmp_path):
    m = rp.read_project(project(tmp_path, SANTA + CONNECTORS))["manifest"]
    text = mf.dumps(m)
    assert mf.loads(text) == m
    assert mf.dumps(mf.loads(text)) == text


def test_protected_hosting_is_internal_and_no_template_is_fine(tmp_path):
    got = rp.read_project(project(tmp_path, SANTA.replace("assetAccess: public", "assetAccess: protected"), None))
    assert got["manifest"]["audience"] == "internal"
    assert got["manifest"]["template"] == {"name": None}
    assert got["files"] == ["rayfin/rayfin.yml"]


def test_connectors_become_sources_with_their_identity(tmp_path):
    m = rp.read_project(project(tmp_path, SANTA + CONNECTORS))["manifest"]
    assert m["sources"] == [
        {"name": "inventory", "type": "fabric-warehouse", "workspace_id": WS, "item_id": ITEM,
         "identity": "application", "operations": ["read"]},
        # semantic models are delegated only; the CLI leaves auth out for them
        {"name": "salesModel", "type": "fabric-semanticmodel", "workspace_id": WS, "item_id": ITEM,
         "identity": "delegated", "operations": ["executeQuery"]},
    ]


def test_sql_connector_without_auth_defaults_to_app_identity(tmp_path):
    yml = SANTA + CONNECTORS.replace("    auth:\n      type: application\n", "")
    m = rp.read_project(project(tmp_path, yml))["manifest"]
    assert m["sources"][0]["identity"] == "application"


@pytest.mark.parametrize("change, finding", [
    (("type: fabric-warehouse", "type: fabric-kql"), "import.connector-type"),
    ((f'workspaceId: "{WS}"', 'workspaceId: "<workspace-id>"'), "import.connector-invalid"),
    (("      - name: read", "      - name: delete"), "import.connector-invalid"),
    (("name: salesModel", "name: inventory"), "import.connector-invalid"),
])
def test_bad_connectors_are_left_out_with_a_finding(tmp_path, change, finding):
    yml = SANTA + CONNECTORS.replace(*change, 1)
    got = rp.read_project(project(tmp_path, yml))
    assert len(got["manifest"]["sources"]) == 1
    assert finding in [f["id"] for f in got["findings"]]


def test_secret_in_rayfin_yml_is_named_never_copied(tmp_path):
    yml = SANTA + "  storage:\n    enabled: false\n    clientSecret: s3cr3t-VALUE-123\n"
    got = rp.read_project(project(tmp_path, yml))
    secrets = [f for f in got["findings"] if f["id"] == "import.secret"]
    assert secrets and secrets[0]["level"] == "error"
    assert "services.storage.clientSecret" in secrets[0]["text"]
    assert "s3cr3t" not in json.dumps(got)


def test_secret_shaped_text_is_found_too(tmp_path):
    yml = SANTA.replace("buildCommand: npm run build\n", "buildCommand: npm run build --token=not-a-real-one\n", 1)
    got = rp.read_project(project(tmp_path, yml))
    assert "import.secret" in [f["id"] for f in got["findings"]]
    assert "not-a-real-one" not in json.dumps(got)


@pytest.mark.parametrize("old, new, finding", [
    ("assetAccess: public", "assetAccess: everyone", "import.asset-access"),
    ("dialect: mssql", "dialect: sqlite", "import.dialect"),
    ("      type: application\n    path", "      type: caller\n    path", "import.functions-identity"),
    ("  data:\n    enabled: true", "  data:\n    enabled: yes please", "import.not-a-flag"),
    ("      - http://localhost:5173", "      - javascript:alert(1)", "import.redirect"),
    ("  functions:", "  queues:\n    enabled: true\n  functions:", "import.service"),
])
def test_unexpected_values_are_findings_not_failures(tmp_path, old, new, finding):
    assert old in SANTA
    got = rp.read_project(project(tmp_path, SANTA.replace(old, new, 1)))
    assert finding in [f["id"] for f in got["findings"]]
    assert mf.validate(got["manifest"]) == []


def test_bad_id_and_name_fall_back(tmp_path):
    root = tmp_path / "My App!"
    root.mkdir()
    yml = SANTA.replace("id: santa-tracker", "id: Santa Tracker!!").replace("name: santa-tracker", "name: '<script>'")
    m = rp.read_project(project(root, yml))["manifest"]
    assert m["identity"]["id"] == "my-app"
    found = [f["id"] for f in rp.read_project(root)["findings"]]
    assert "import.id" in found and "import.name" in found
    assert m["identity"]["name"] == "Fabric app"  # "My App!" has a character a name can't
    assert mf.validate(m) == []


# ---------------------------------------------------------------- refusals


@pytest.mark.parametrize("yml, words", [
    ("a: &x {b: 1}\nc: *x\n", "anchors or aliases"),
    ("a: &x 1\n", "anchors or aliases"),
    ("base: {b: 1}\nc:\n  <<: {b: 2}\n", "merge key"),
    ("name: one\nname: two\n", "second time"),
    ("services:\n  auth: {enabled: true}\n  auth: {enabled: false}\n", "second time"),
    ("a: [\n", "isn't valid YAML"),
    ("[" * 40 + "]" * 40 + "\n", "nested more than"),
    ("? [1, 2]\n: x\n", "isn't text"),
])
def test_hostile_yaml_is_refused(tmp_path, yml, words):
    with pytest.raises(rp.ProjectError, match=words):
        rp.read_project(project(tmp_path, yml))


def test_alias_bomb_is_refused_before_it_expands(tmp_path):
    lines = ["a0: &a0 [x, x, x, x, x, x, x, x, x, x]"]
    lines += [f"a{i}: &a{i} [*a{i-1}, *a{i-1}, *a{i-1}, *a{i-1}, *a{i-1}]" for i in range(1, 12)]
    with pytest.raises(rp.ProjectError, match="anchors or aliases"):
        rp.read_project(project(tmp_path, "\n".join(lines) + "\n"))


def test_large_file_is_refused(tmp_path):
    with pytest.raises(rp.ProjectError, match="larger than"):
        rp.read_project(project(tmp_path, SANTA + "# " + "x" * rp.MAX_FILE + "\n"))


def test_large_file_is_never_read_whole(tmp_path, monkeypatch):
    root = project(tmp_path)
    with open(root / "rayfin" / "rayfin.yml", "r+b") as fh:
        fh.truncate(3 * 1024 ** 3)  # sparse: 3 GB on paper, nothing on disk

    def whole(*_a, **_k):
        raise AssertionError("read the whole file")

    monkeypatch.setattr(type(root), "read_bytes", whole)
    with pytest.raises(rp.ProjectError, match="larger than"):
        rp.read_project(root)


def test_numeric_secret_is_named(tmp_path):
    got = rp.read_project(project(tmp_path, SANTA + "  storage:\n    enabled: false\n    password: 123456\n"))
    assert "services.storage.password" in " ".join(f["text"] for f in got["findings"] if f["id"] == "import.secret")
    assert "123456" not in json.dumps(got)


def test_more_connectors_than_a_manifest_holds_are_capped(tmp_path):
    many = "connectors:\n" + "".join(
        f"  - name: c{i}\n    type: fabric-warehouse\n    config: {{workspaceId: \"{WS}\", itemId: \"{ITEM}\"}}\n"
        f"    operations: [{{name: read}}]\n" for i in range(mf.MAX_SOURCES + 5))
    got = rp.read_project(project(tmp_path, SANTA + many))
    assert len(got["manifest"]["sources"]) == mf.MAX_SOURCES
    assert "import.connector-count" in [f["id"] for f in got["findings"]]


def test_more_redirects_than_a_manifest_holds_are_capped(tmp_path):
    uris = "".join(f"      - http://localhost:{5000 + i}\n" for i in range(mf.MAX_REDIRECTS + 3))
    got = rp.read_project(project(tmp_path, SANTA.replace("      - http://localhost:5173\n", uris)))
    assert len(got["manifest"]["auth"]["redirect_uris"]) == mf.MAX_REDIRECTS
    assert [f["id"] for f in got["findings"] if f["id"].startswith("import.redirect")] == ["import.redirect-count"]


def test_not_utf8_is_refused(tmp_path):
    root = project(tmp_path)
    (root / "rayfin" / "rayfin.yml").write_bytes(b"name: \xff\xfe\n")
    with pytest.raises(rp.ProjectError, match="UTF-8"):
        rp.read_project(root)


def test_template_is_read_with_the_same_rules(tmp_path):
    with pytest.raises(rp.ProjectError, match="rayfin-template.yml"):
        rp.read_project(project(tmp_path, SANTA, "metadata: &m {name: x}\nother: *m\n"))


@pytest.mark.parametrize("yml", ["- just\n- a list\n", "plain text\n", ""])
def test_not_a_mapping_is_refused(tmp_path, yml):
    with pytest.raises(rp.ProjectError, match="named settings"):
        rp.read_project(project(tmp_path, yml))


def test_folder_must_be_absolute_and_a_rayfin_project(tmp_path):
    with pytest.raises(rp.ProjectError, match="Pick the folder"):
        rp.read_project("relative/folder")
    with pytest.raises(rp.ProjectError, match="Pick the folder"):
        rp.read_project(tmp_path / "missing")
    with pytest.raises(rp.ProjectError, match="no rayfin/rayfin.yml"):
        rp.read_project(tmp_path)


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
def test_link_out_of_the_folder_is_refused(tmp_path):
    outside = tmp_path / "outside.yml"
    outside.write_text(SANTA, encoding="utf-8")
    root = tmp_path / "app"
    (root / "rayfin").mkdir(parents=True)
    (root / "rayfin" / "rayfin.yml").symlink_to(outside)
    with pytest.raises(rp.ProjectError, match="leads outside"):
        rp.read_project(root)


def test_folder_in_place_of_the_file_is_refused(tmp_path):
    (tmp_path / "rayfin" / "rayfin.yml").mkdir(parents=True)
    with pytest.raises(rp.ProjectError, match="isn't a file"):
        rp.read_project(tmp_path)


# ---------------------------------------------------------------- the manifest's rules


def good():
    m = mf.new("Sales app", "sales-app")
    m["sources"] = [{"name": "model", "type": "fabric-semanticmodel", "workspace_id": WS, "item_id": ITEM,
                     "identity": "delegated", "operations": ["executeQuery"]}]
    return m


def test_new_manifest_is_valid():
    assert mf.validate(good()) == []
    assert mf.validate(mf.new("A", "a")) == []


@pytest.mark.parametrize("change, words", [
    (lambda m: m.update(extra=1), "doesn't know: extra"),
    (lambda m: m.pop("hosting"), "missing hosting"),
    (lambda m: m.update(manifest=2), "version 2"),
    (lambda m: m.update(audience="everyone"), "audience must be one of"),
    (lambda m: m.update(workspace_kind="free"), "workspace_kind must be one of"),
    (lambda m: m["identity"].update(id="Bad Id"), "identity.id"),
    (lambda m: m["identity"].update(name=""), "identity.name"),
    (lambda m: m["identity"].update(version="1 0"), "identity.version"),
    (lambda m: m["identity"].update(description="x" * 2001), "identity.description"),
    (lambda m: m["auth"].update(enabled="yes"), "auth.enabled must be true or false"),
    (lambda m: m["auth"].update(redirect_uris=["file:///c:/x"]), "auth.redirect_uris"),
    (lambda m: m["auth"].update(redirect_uris="http://localhost"), "auth.redirect_uris"),
    (lambda m: m["database"].update(kind="lakehouse"), "database.kind"),
    (lambda m: m["database"].update(dialect="sqlite"), "database.dialect"),
    (lambda m: m["functions"].update(identity="caller"), "functions.identity"),
    (lambda m: m["storage"].update(enabled=1), "storage.enabled"),
    (lambda m: m["hosting"].update(access="open"), "hosting.access"),
    (lambda m: m["template"].update(name="../x"), "template.name"),
    (lambda m: m.update(sources={}), "sources must be a list"),
    (lambda m: m.update(sources=[good()["sources"][0]] * 51), "sources must be a list"),
    (lambda m: m["sources"].append(dict(m["sources"][0], name="MODEL")), "Two sources are called MODEL"),
    (lambda m: m["sources"][0].update(type="fabric-kql"), "sources.0.type"),
    (lambda m: m["sources"][0].update(type=["x"]), "sources.0.type"),
    (lambda m: m["sources"][0].update(workspace_id="me"), "sources.0.workspace_id"),
    (lambda m: m["sources"][0].update(operations=[]), "sources.0.operations"),
    (lambda m: m["sources"][0].update(operations=["read"]), "can't do"),
    (lambda m: m["sources"][0].update(identity="owner"), "sources.0.identity"),
    (lambda m: m["sources"][0].update(name="1bad"), "sources.0.name"),
    (lambda m: m["identity"].update(description="password=hunter2hunter2"), "looks like a secret"),
    (lambda m: m["sources"][0].update(apiKey="x"), "looks like a secret"),
])
def test_manifest_problems(change, words):
    m = good()
    change(m)
    problems = mf.validate(m)
    assert any(words in p for p in problems), problems
    with pytest.raises(mf.ManifestError):
        mf.dumps(m)
    with pytest.raises(mf.ManifestError):
        mf.loads(json.dumps(m))


def test_not_a_mapping():
    assert mf.validate([]) == ["The manifest must be a set of named settings."]


def test_loads_refuses_bad_json_and_large_text():
    with pytest.raises(mf.ManifestError, match="valid JSON"):
        mf.loads("{")
    with pytest.raises(mf.ManifestError, match="valid JSON"):
        mf.loads("[" * 100_000 + "]" * 100_000)
    with pytest.raises(mf.ManifestError, match="larger than"):
        mf.loads(" " * (mf.MAX_BYTES + 1))


def test_loads_gives_a_copy():
    text = mf.dumps(good())
    a = mf.loads(text)
    b = copy.deepcopy(a)
    a["sources"][0]["operations"].append("x")
    assert mf.loads(text) == b
