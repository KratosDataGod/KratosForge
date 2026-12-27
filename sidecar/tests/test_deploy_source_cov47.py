"""Deployment preview's source side (deploy_source.py): paths the main tests don't walk. An extended parameter
file that can't be read is named and its rules left out; a regex rule leaves a binary file alone; a JSONPath rule
skips files outside its scope and JSON that's only a value; and a finding names a folder only when it's under
the one read."""

from __future__ import annotations

import json

from fabric_desktop import deploy_source as ds
from tests.test_deploy_source import item, params, repo, target


def test_an_extended_file_that_cant_be_read_is_named_and_its_rules_left_out(tmp_path):
    root = repo(tmp_path)
    (root / "broken.yml").write_text("find_replace: [\n", encoding="utf-8", newline="\n")
    (root / "good.yml").write_text("find_replace:\n  - {find_value: print, replace_value: {TEST: echo}}\n",
                                   encoding="utf-8", newline="\n")
    params(root, "extend: [broken.yml, good.yml]\n")
    got = ds.load_parameters(root, "TEST")
    assert [r.source for r in got["rules"]] == ["good.yml"]
    [read] = [f for f in got["findings"] if f["id"] == "param.read"]
    assert read["level"] == "error" and read["text"].startswith("broken.yml can't be read: ") and read["where"] == "broken.yml"


def test_an_extended_file_nested_too_deeply_is_named(tmp_path):
    root = repo(tmp_path)
    (root / "deep.yml").write_text("a: " + "[" * 5000 + "]" * 5000 + "\n", encoding="utf-8", newline="\n")
    params(root, "extend: [deep.yml]\n")
    got = ds.load_parameters(root, "TEST")
    assert got["rules"] == []
    assert [(f["id"], f["level"], f["text"]) for f in got["findings"]] == [
        ("param.read", "error", "deep.yml is nested too deeply to read.")]


def test_a_regex_rule_leaves_a_binary_file_alone_and_replaces_in_the_text_beside_it(tmp_path):
    root = tmp_path / "r"
    here = item(root, "nb", "Notebook", {"notebook-content.py": "lakehouse: dev-lh-id\n"})
    (here / "builtin").mkdir()
    (here / "builtin" / "logo.bin").write_bytes(b"\xff\xfe dev-lh-id \x80")
    params(root, "find_replace:\n  - {find_value: 'lakehouse: (dev-lh-id)', is_regex: true, replace_value: {TEST: prod-lh}}\n")
    got = ds.prepare(root, "", "TEST", target())
    [nb] = got["items"]
    assert nb.files["notebook-content.py"] == b"lakehouse: prod-lh\n"
    assert nb.files["builtin/logo.bin"] == b"\xff\xfe dev-lh-id \x80"
    assert [r["file"] for r in got["replacements"]] == ["notebook-content.py"]


def test_a_jsonpath_rule_skips_files_outside_its_scope_and_json_that_is_only_a_value(tmp_path):
    root = tmp_path / "r"
    item(root, "p", "DataPipeline", {"pipeline-content.json": json.dumps({"id": "a"}), "count.json": "5"})
    item(root, "q", "DataPipeline", {"pipeline-content.json": json.dumps({"id": "a"})})
    params(root, "key_value_replace:\n  - {find_key: '$.id', replace_value: {TEST: b}, item_name: p}\n")
    got = ds.prepare(root, "", "TEST", target())
    by = {i.name: i for i in got["items"]}
    assert json.loads(by["p"].files["pipeline-content.json"]) == {"id": "b"}
    assert by["p"].files["count.json"] == b"5", "a bare number has no keys to replace"
    assert json.loads(by["q"].files["pipeline-content.json"]) == {"id": "a"}, "another item is out of the rule's scope"
    assert [(r["item"], r["file"], r["count"]) for r in got["replacements"]] == [("p.DataPipeline", "pipeline-content.json", 1)]


def test_a_finding_names_a_folder_only_when_it_is_under_the_one_read(tmp_path):
    base = tmp_path / "repo"
    assert ds._under(base, str(base / "a" / "b")) == "a/b"
    assert ds._under(base, base) == ""
    assert ds._under(base, str(tmp_path / "elsewhere")) == "", "outside the folder read: not named"
    assert ds._under(base, None) == ""
    assert ds._under(base, 7) == "", "a name that isn't a path"
    assert ds._under(base, bytes(base / "c")) == "c"
