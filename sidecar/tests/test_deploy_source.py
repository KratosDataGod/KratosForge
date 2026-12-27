"""Deployment preview source side (PB-041, WR-528): reading a Fabric Git / fabric-cicd folder and parameter.yml."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from fabric_desktop import deploy_source as ds
from tests.module_time import own_module

WS = "11111111-1111-1111-1111-111111111111"


def item(root: Path, name: str, kind: str, files: dict[str, str], folder: str | None = None) -> Path:
    here = root / (folder or f"{name}.{kind}")
    here.mkdir(parents=True)
    (here / ".platform").write_text(json.dumps({"metadata": {"type": kind, "displayName": name},
                                                "config": {"version": "2.0", "logicalId": f"lid-{name}"}}), encoding="utf-8", newline="\n")
    for rel, text in files.items():
        (here / rel).parent.mkdir(parents=True, exist_ok=True)
        (here / rel).write_text(text, encoding="utf-8", newline="\n")
    return here


def target(items: list[dict] | None = None) -> ds.Target:
    return ds.Target(WS, "kf_tenant_test", items or [])


def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    item(root, "nb_silver", "Notebook", {"notebook-content.py": "# META lakehouse: dev-lh-id\nprint('dev-lh-id')\n"})
    item(root, "pl_daily", "DataPipeline", {"pipeline-content.json": json.dumps(
        {"properties": {"activities": [{"typeProperties": {"workspaceId": "dev-ws", "notebookId": "x"}}]}})})
    return root


def test_reads_items_from_platform_files(tmp_path):
    root = repo(tmp_path)
    got = ds.read_source(root)
    assert [(i.item_type, i.name, i.logical_id) for i in got["items"]] == [
        ("DataPipeline", "pl_daily", "lid-pl_daily"), ("Notebook", "nb_silver", "lid-nb_silver")]
    assert got["items"][1].files == {"notebook-content.py": b"# META lakehouse: dev-lh-id\nprint('dev-lh-id')\n"}
    assert got["findings"] == []


def test_nested_workspace_folders_and_item_subfolders(tmp_path):
    root = tmp_path / "r"
    item(root, "sm", "SemanticModel", {"definition/model.tmdl": "model", "definition/tables/T.tmdl": "table"}, "Sales/sm.SemanticModel")
    got = ds.read_source(root)
    [sm] = got["items"]
    assert sm.folder == "Sales/sm.SemanticModel"
    assert set(sm.files) == {"definition/model.tmdl", "definition/tables/T.tmdl"}


def test_unknown_or_definitionless_types_are_unsupported(tmp_path):
    root = tmp_path / "r"
    item(root, "old", "Dataflow1", {"x.json": "{}"})
    item(root, "fn", "UserDataFunction", {"x.json": "{}"})
    got = {i.name: i for i in ds.read_source(root)["items"]}
    assert not got["old"].supported and "no record" in got["old"].reason
    assert not got["fn"].supported and "definition API" in got["fn"].reason


def test_bad_platform_duplicate_and_folder_name(tmp_path):
    root = tmp_path / "r"
    (root / "broken.Notebook").mkdir(parents=True)
    (root / "broken.Notebook" / ".platform").write_text("{nope", encoding="utf-8", newline="\n")
    item(root, "a", "Notebook", {}, "a.Notebook")
    item(root, "a", "Notebook", {}, "copy.Notebook")
    ids = [f["id"] for f in ds.read_source(root)["findings"]]
    assert ids.count("source.platform") == 1
    assert "source.duplicate" in ids and "source.folder-name" in ids


def test_links_are_skipped(tmp_path):
    root = repo(tmp_path)
    (tmp_path / "secret.txt").write_text("s", encoding="utf-8", newline="\n")
    link = root / "nb_silver.Notebook" / "leak.txt"
    try:
        link.symlink_to(tmp_path / "secret.txt")
    except OSError:
        pytest.skip("no symlinks here")
    got = ds.read_source(root)
    nb = next(i for i in got["items"] if i.name == "nb_silver")
    assert "leak.txt" not in nb.files
    assert any(f["id"] == "source.link" for f in got["findings"])


def test_empty_folder_says_so(tmp_path):
    assert ds.read_source(tmp_path)["findings"][0]["id"] == "source.empty"


@pytest.mark.parametrize("folder", ["../x", "/abs", "a/../../b", "nul\0"])
def test_source_root_stays_in_the_repository(tmp_path, folder):
    with pytest.raises(ds.SourceError):
        ds.source_root(tmp_path, folder)


def test_source_root_relative_repo_refused(tmp_path):
    with pytest.raises(ds.SourceError):
        ds.source_root("relative", "")


def params(root: Path, text: str, name: str = "parameter.yml") -> None:
    (root / name).write_text(text, encoding="utf-8", newline="\n")


def test_find_replace_with_tokens_and_scopes(tmp_path):
    root = repo(tmp_path)
    params(root, """
find_replace:
  - find_value: dev-lh-id
    replace_value: {TEST: "$items.Lakehouse.lh_silver.$id", PROD: prod-lh}
    item_type: Notebook
  - find_value: dev-sql.contoso
    replace_value: {TEST: test-sql}
key_value_replace:
  - find_key: $.properties.activities[0].typeProperties.workspaceId
    replace_value: {TEST: "$workspace.$id"}
""")
    got = ds.prepare(root, "", "TEST", target([{"id": "lh-test-id", "type": "Lakehouse", "displayName": "lh_silver"}]))
    by = {i.name: i for i in got["items"]}
    assert by["nb_silver"].files["notebook-content.py"] == b"# META lakehouse: lh-test-id\nprint('lh-test-id')\n"
    pipe = json.loads(by["pl_daily"].files["pipeline-content.json"])
    assert pipe["properties"]["activities"][0]["typeProperties"]["workspaceId"] == WS
    assert [(r["item"], r["count"]) for r in got["replacements"]] == [("nb_silver.Notebook", 2), ("pl_daily.DataPipeline", 1)]
    unmatched = [f for f in got["findings"] if f["id"] == "param.unmatched"]
    assert len(unmatched) == 1 and "dev-sql.contoso" in unmatched[0]["text"]
    assert unmatched[0]["fix"] == "Check the find value in parameter.yml."


def test_source_files_are_not_changed(tmp_path):
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: dev-lh-id, replace_value: {TEST: x}}\n")
    before = (root / "nb_silver.Notebook" / "notebook-content.py").read_bytes()
    ds.prepare(root, "", "TEST", target())
    assert (root / "nb_silver.Notebook" / "notebook-content.py").read_bytes() == before


def test_item_not_yet_in_target_is_pending(tmp_path):
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: dev-lh-id, replace_value: {TEST: '$items.Notebook.nb_silver.$id'}}\n")
    got = ds.prepare(root, "", "TEST", target())
    nb = next(i for i in got["items"] if i.name == "nb_silver")
    assert b"<id of Notebook nb_silver after deploy>" in nb.files["notebook-content.py"]
    assert any(f["id"] == "param.pending-item" for f in got["findings"])


def test_unsupported_tokens_and_sections_are_reported(tmp_path):
    root = repo(tmp_path)
    params(root, """
spark_pool:
  - instance_pool_id: abc
semantic_model_binding: {default: {connection_id: x}}
find_replace:
  - {find_value: dev-lh-id, replace_value: {TEST: "$items.Lakehouse.lh.$sqlendpoint"}}
  - {find_value: print, replace_value: {TEST: "$ENV:FOO"}}
""")
    ids = [f["id"] for f in ds.prepare(root, "", "TEST", target())["findings"]]
    assert "param.spark_pool" in ids and "param.semantic_model_binding" in ids
    assert ids.count("param.token") == 2


def test_all_key_regex_and_ignore_case(tmp_path):
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: 'lakehouse: (DEV-LH-ID)', is_regex: true, ignore_case: true, replace_value: {_ALL_: z}}\n")
    got = ds.prepare(root, "", "PROD", target())
    nb = next(i for i in got["items"] if i.name == "nb_silver")
    assert nb.files["notebook-content.py"] == b"# META lakehouse: z\nprint('dev-lh-id')\n"


def test_regex_replaces_group_one_literally(tmp_path):
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: 'print\\(.(dev-lh-id)', is_regex: true, replace_value: {TEST: '\\1 \\g<0>'}}\n")
    nb = next(i for i in ds.prepare(root, "", "TEST", target())["items"] if i.name == "nb_silver")
    assert nb.files["notebook-content.py"] == b"# META lakehouse: dev-lh-id\nprint('\\1 \\g<0>')\n"


def test_regex_needs_a_group(tmp_path):
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: 'dev-lh-id', is_regex: true, replace_value: {TEST: q}}\n")
    assert [f["id"] for f in ds.load_parameters(root, "TEST")["findings"]] == ["param.rule"]


def test_key_value_replace_reads_json_by_content_and_names_yaml(tmp_path):
    root = tmp_path / "r"
    item(root, "v", "VariableLibrary", {"variables.txt": '{"id": "a"}', "settings.yml": "id: a\n"})
    params(root, "key_value_replace:\n  - {find_key: '$.id', replace_value: {TEST: b}}\n")
    got = ds.prepare(root, "", "TEST", target())
    assert got["items"][0].files["variables.txt"] == b'{\n  "id": "b"\n}\n'
    assert any(f["id"] == "param.yaml-files" for f in got["findings"])


@pytest.mark.parametrize("pattern", ["(a+)+b", "(\\\\w*)*x", "(?:x|y+){2,}"])
def test_nested_quantifiers_are_refused(tmp_path, pattern):
    root = repo(tmp_path)
    params(root, f"find_replace:\n  - {{find_value: '{pattern}', is_regex: true, replace_value: {{TEST: q}}}}\n")
    ids = [f["id"] for f in ds.prepare(root, "", "TEST", target())["findings"]]
    assert "param.rule" in ids


def test_missing_environment_is_skipped_and_named(tmp_path):
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: dev-lh-id, replace_value: {PPE: a, PROD: b}}\n")
    got = ds.prepare(root, "", "TEST", target())
    ids = [f["id"] for f in got["findings"]]
    assert "param.no-env" in ids and "param.env-missing" in ids and got["replacements"] == []


def test_aliases_are_refused(tmp_path):
    root = repo(tmp_path)
    params(root, "a: &x [1, 2]\nb: *x\n")
    assert ds.load_parameters(root, "TEST")["findings"][0]["id"] == "param.read"


def test_bad_yaml_and_shapes(tmp_path):
    root = repo(tmp_path)
    params(root, "find_replace: [\n")
    assert ds.load_parameters(root, "TEST")["findings"][0]["id"] == "param.read"
    params(root, "- just a list\n")
    assert ds.load_parameters(root, "TEST")["findings"][0]["id"] == "param.shape"
    params(root, "find_replace:\n  - {replace_value: {TEST: a}}\n  - {find_value: x, replace_value: [1]}\n  - {find_value: x, replace_value: {_ALL_: 1, TEST: 2}}\n")
    assert [f["id"] for f in ds.load_parameters(root, "TEST")["findings"]] == ["param.rule"] * 3


def test_extend_stays_inside_the_folder(tmp_path):
    root = repo(tmp_path)
    (tmp_path / "outside.yml").write_text("find_replace: []\n", encoding="utf-8", newline="\n")
    (root / "more.yml").write_text("find_replace:\n  - {find_value: print, replace_value: {TEST: echo}}\nextend: [x.yml]\n", encoding="utf-8", newline="\n")
    params(root, "extend: [more.yml, ../outside.yml, missing.yml]\n")
    got = ds.load_parameters(root, "TEST")
    assert [r.source for r in got["rules"]] == ["more.yml"]
    ids = [f["id"] for f in got["findings"]]
    assert ids.count("param.extend") == 2 and "param.extend-nested" in ids


def test_no_parameter_file(tmp_path):
    assert ds.load_parameters(repo(tmp_path), "TEST") == {"file": None, "rules": [], "findings": []}


@pytest.mark.parametrize("path, expected", [
    ("$.a.b", [("key", "a"), ("key", "b")]),
    ("$['a b'][2][*]", [("key", "a b"), ("idx", 2), ("any", None)]),
    ("$..id", [("deep", "id")]),
])
def test_jsonpath_parse(path, expected):
    assert ds.parse_jsonpath(path) == expected


@pytest.mark.parametrize("path", ["a.b", "$[?(@.x)]", "$[0:2]", "$"])
def test_jsonpath_refused(path):
    with pytest.raises(ValueError):
        ds.parse_jsonpath(path)


def test_jsonpath_deep_and_star_replace(tmp_path):
    root = tmp_path / "r"
    item(root, "p", "DataPipeline", {"pipeline-content.json": json.dumps(
        {"a": [{"id": 1}, {"id": 2, "inner": {"id": 3}}], "b": {"id": 4}})})
    params(root, "key_value_replace:\n  - {find_key: '$..id', replace_value: {TEST: new}}\n")
    got = ds.prepare(root, "", "TEST", target())
    doc = json.loads(got["items"][0].files["pipeline-content.json"])
    assert doc == {"a": [{"id": "new"}, {"id": "new", "inner": {"id": "new"}}], "b": {"id": "new"}}
    assert got["replacements"][0]["count"] == 4


def test_file_path_scope(tmp_path):
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: dev-lh-id, replace_value: {TEST: q}, file_path: 'pl_daily.DataPipeline/*'}\n")
    got = ds.prepare(root, "", "TEST", target())
    assert got["replacements"] == [] and any(f["id"] == "param.unmatched" for f in got["findings"])


def test_prepare_needs_an_environment(tmp_path):
    with pytest.raises(ds.SourceError):
        ds.prepare(repo(tmp_path), "", "", target())


# ------------------------------------------------------------------ Security review of #3838


@pytest.mark.parametrize("pattern", ["((a+))+$", "(a|a)*$", "((?:a|b)+)+c"])
def test_slow_regexes_are_stopped(tmp_path, monkeypatch, pattern):
    monkeypatch.setattr(ds, "REGEX_SECONDS", 1.5)
    root = tmp_path / "r"
    item(root, "n", "Notebook", {"notebook-content.py": "x" + "a" * 40 + "!\n"})
    (root / "parameter.yml").write_text("find_replace:\n  - find_value: '" + pattern + "'\n    is_regex: true\n"
                                        "    replace_value: {TEST: q}\n", encoding="utf-8", newline="\n")
    got = ds.prepare(root, "", "TEST", target())
    ids = [f["id"] for f in got["findings"]]
    assert "param.regex-timeout" in ids
    assert got["items"][0].files["notebook-content.py"] == ("x" + "a" * 40 + "!\n").encode()


def test_regex_runs_out_of_process(tmp_path, monkeypatch):
    calls = []
    real = ds.subprocess.run

    def spy(argv, **kw):
        calls.append(argv)
        return real(argv, **kw)

    monkeypatch.setattr(ds.subprocess, "run", spy)
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: 'lakehouse: (dev-lh-id)', is_regex: true, replace_value: {TEST: z}}\n"
                 "  - {find_value: print, replace_value: {TEST: echo}}\n")
    got = ds.prepare(root, "", "TEST", target())
    assert [c[1:] for c in calls] == [["-m", "fabric_desktop.deploy_regex"]]  # only the regex rule
    assert [r["count"] for r in got["replacements"]] == [1, 1]


def test_deeply_nested_yaml_is_refused_not_crashed(tmp_path):
    root = repo(tmp_path)
    params(root, "[" * 50000)
    assert ds.load_parameters(root, "TEST")["findings"][0]["id"] == "param.read"
    params(root, "extend: [deep.yml]\n")
    (root / "deep.yml").write_text("[" * 50000, encoding="utf-8", newline="\n")
    assert [f["id"] for f in ds.load_parameters(root, "TEST")["findings"]] == ["param.read"]


def test_token_values_are_escaped_in_a_regex_find(tmp_path):
    root = repo(tmp_path)
    (root / "w.Notebook").mkdir()
    (root / "w.Notebook" / ".platform").write_text(json.dumps({"metadata": {"type": "Notebook", "displayName": "w"}}), encoding="utf-8", newline="\n")
    (root / "w.Notebook" / "notebook-content.py").write_text("ws = kf(a+)+.test end\nws = kfaaa.test end\n", encoding="utf-8", newline="\n")
    params(root, "find_replace:\n  - {find_value: 'ws = ($workspace.$name) end', is_regex: true, replace_value: {TEST: done}}\n")
    got = ds.prepare(root, "", "TEST", ds.Target(WS, "kf(a+)+.test", []))
    w = next(i for i in got["items"] if i.name == "w")
    assert w.files["notebook-content.py"] == b"ws = done end\nws = kfaaa.test end\n"
    assert ds.resolve_tokens("$workspace.$name", ds.Target(WS, "a.b*", []), [], escape=True)[0] == "a\\.b\\*"


def test_plain_find_puts_backslashes_in_as_written(tmp_path):
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: dev-lh-id, replace_value: {TEST: 'C:\\x\\1'}}\n")
    nb = next(i for i in ds.prepare(root, "", "TEST", target())["items"] if i.name == "nb_silver")
    assert nb.files["notebook-content.py"] == b"# META lakehouse: C:\\x\\1\nprint('C:\\x\\1')\n"


def test_token_value_that_would_break_a_regex(tmp_path):
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: '$workspace.$name x(y)', is_regex: true, replace_value: {TEST: q}}\n")
    got = ds.prepare(root, "", "TEST", ds.Target(WS, "Sales [Dev", []))
    assert any(f["id"] == "param.unmatched" for f in got["findings"])


def test_worker_failure_is_a_finding(tmp_path, monkeypatch):
    monkeypatch.setattr(ds, "_run_regex", lambda *a: (_ for _ in ()).throw(ds.RegexFailed("bad pattern")))
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: '(dev)', is_regex: true, replace_value: {TEST: q}}\n")
    assert "param.rule" in [f["id"] for f in ds.prepare(root, "", "TEST", target())["findings"]]


def test_junctions_count_as_links(tmp_path, monkeypatch):
    root = repo(tmp_path)
    monkeypatch.setattr(Path, "is_junction", lambda self: self.name == "pl_daily.DataPipeline")
    assert [i.name for i in ds.read_source(root)["items"]] == ["nb_silver"]


def test_total_regex_budget_skips_the_rest(tmp_path, monkeypatch):
    monkeypatch.setattr(ds, "REGEX_SECONDS", 1.0)
    monkeypatch.setattr(ds, "REGEX_TOTAL_SECONDS", 1.5)
    root = tmp_path / "r"
    item(root, "n", "Notebook", {"notebook-content.py": "a" * 40 + "!\n"})
    rule = "  - {find_value: '(a|a)*$', is_regex: true, replace_value: {TEST: q}}\n"
    (root / "parameter.yml").write_text("find_replace:\n" + rule * 5, encoding="utf-8", newline="\n")
    started = __import__("time").monotonic()
    got = ds.prepare(root, "", "TEST", target())
    assert __import__("time").monotonic() - started < 6
    ids = [f["id"] for f in got["findings"]]
    assert ids.count("param.regex-timeout") == 2
    budget = [f for f in got["findings"] if f["id"] == "param.regex-budget"]
    assert len(budget) == 1 and budget[0]["text"].startswith("3 regex rules")


def test_worker_runs_without_a_console_window(tmp_path, monkeypatch):
    seen = {}
    real = ds.subprocess.run

    def spy(argv, **kw):
        seen.update(kw)
        return real(argv, **kw)

    monkeypatch.setattr(ds.subprocess, "run", spy)
    monkeypatch.setattr(ds.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: '(dev)-lh', is_regex: true, replace_value: {TEST: q}}\n")
    try:
        ds.prepare(root, "", "TEST", target())
    except ValueError:
        pass  # creationflags is Windows-only; on other systems run refuses it, which is fine here
    assert seen["creationflags"] == 0x08000000


def test_pattern_that_breaks_after_tokens_is_refused_in_process(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ds, "_run_regex", lambda *a: calls.append(a) or {})
    root = repo(tmp_path)
    params(root, "find_replace:\n  - {find_value: '(dev)$items.Notebook.x.$sqlendpoint[', is_regex: true, replace_value: {TEST: q}}\n")
    got = ds.load_parameters(root, "TEST")
    assert [f["id"] for f in got["findings"]] == ["param.rule"] and calls == []


def test_missing_pyyaml_is_a_finding_not_a_crash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = repo(tmp_path)
    params(root, "find_replace: []\n")
    monkeypatch.setitem(sys.modules, "yaml", None)
    got = ds.load_parameters(root, "TEST")
    assert [(f["id"], f["fix"]) for f in got["findings"]] == [("param.pyyaml-missing", "Reinstall KratosForge to restore it.")]
    assert got["findings"][0]["text"] == "parameter.yml can't be read here, because this engine is missing the PyYAML package."


def test_a_file_that_cant_be_read_is_named_and_its_item_isnt_compared(tmp_path, monkeypatch):
    # A file locked by another program, or one without permission, used to stop the whole preview with a raw
    # error. Only the item holding it is set aside, and the finding names the file.
    root = repo(tmp_path)
    locked = root / "nb_silver.Notebook" / "notebook-content.py"
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes",
                        lambda self: (_ for _ in ()).throw(PermissionError(13, "Permission denied")) if self == locked else real(self))
    got = ds.read_source(root)
    nb, pl = {i.name: i for i in got["items"]}["nb_silver"], {i.name: i for i in got["items"]}["pl_daily"]
    assert (nb.complete, pl.complete) == (False, True)
    assert "can't be read, so it wasn't compared" in nb.reason
    assert [(f["id"], f["where"]) for f in got["findings"]] == [("source.unreadable", "nb_silver.Notebook/notebook-content.py")]
    assert pl.files  # the other item is read as before


def test_a_folder_that_cant_be_listed_is_named(tmp_path, monkeypatch):
    # os.walk skips a folder it can't list. Inside an item, that left the item looking changed (files missing);
    # outside one, its items were left out without a word.
    root = repo(tmp_path)
    (root / "nb_silver.Notebook" / "lib").mkdir()
    (root / "nb_silver.Notebook" / "lib" / "util.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    item(root, "nb_gold", "Notebook", {"notebook-content.py": "print(2)\n"}, folder="gold/nb_gold.Notebook")
    blocked = {root / "nb_silver.Notebook" / "lib", root / "gold"}

    def walk(top, onerror=None, followlinks=False):   # as os.walk does when it can't list a folder it goes into
        for dirpath, dirnames, filenames in os.walk(top, onerror=onerror, followlinks=followlinks):
            yield dirpath, dirnames, filenames
            for d in [d for d in dirnames if Path(dirpath) / d in blocked]:   # still there after the caller pruned
                dirnames.remove(d)
                onerror(PermissionError(13, "Permission denied", os.path.join(dirpath, d)))

    own_module(monkeypatch, ds, "os").walk = walk
    got = ds.read_source(root)
    names = {i.name: i for i in got["items"]}
    assert set(names) == {"nb_silver", "pl_daily"}
    assert names["nb_silver"].complete is False and names["pl_daily"].complete is True
    assert sorted((f["id"], f["where"]) for f in got["findings"]) == [
        ("source.unreadable", "nb_silver.Notebook/lib"), ("source.unreadable-folder", "gold")]


def test_item_files_over_the_total_limit_stop_the_read(tmp_path, monkeypatch):
    # The 512 MB guard counts every item's files together; reaching the limit exactly is still read.
    root = repo(tmp_path)
    total = sum(len(data) for i in ds.read_source(root)["items"] for data in i.files.values())
    monkeypatch.setattr(ds, "MAX_TOTAL_BYTES", total)
    assert {i.name for i in ds.read_source(root)["items"]} == {"nb_silver", "pl_daily"}
    monkeypatch.setattr(ds, "MAX_TOTAL_BYTES", total - 1)
    with pytest.raises(ds.SourceError, match="over 512 MB of item files"):
        ds.read_source(root)


def test_only_the_first_twenty_unreadable_files_are_named(tmp_path, monkeypatch):
    # An item with many locked files names 20 of them, and its reason still counts them all.
    root = tmp_path / "repo"
    root.mkdir()
    here = item(root, "nb_many", "Notebook", {f"f{n:02}.py": "x = 1\n" for n in range(25)})
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes",
                        lambda self: (_ for _ in ()).throw(PermissionError(13, "Permission denied"))
                        if self.parent == here and self.name != ".platform" else real(self))
    got = ds.read_source(root)
    (nb,) = got["items"]
    assert nb.complete is False and nb.reason.startswith("25 of its files or folders can't be read")
    assert [f["where"] for f in got["findings"]] == [f"nb_many.Notebook/f{n:02}.py" for n in range(20)]


def test_an_item_folder_that_cant_be_listed_names_the_item_folder(tmp_path, monkeypatch):
    # os.walk reports the item's own folder when it can't list it; the finding names that folder, not "x/.".
    root = repo(tmp_path)
    blocked = root / "nb_silver.Notebook"
    real_walk = os.walk

    def walk(top, onerror=None, followlinks=False):   # as os.walk does when it can't list its top folder
        if Path(top) == blocked:
            onerror(PermissionError(13, "Permission denied", os.fspath(top)))
            return
        yield from real_walk(top, onerror=onerror, followlinks=followlinks)

    own_module(monkeypatch, ds, "os").walk = walk
    got = ds.read_source(root)
    names = {i.name: i for i in got["items"]}
    assert names["nb_silver"].complete is False and names["nb_silver"].files == {}
    assert names["pl_daily"].complete is True
    assert [(f["id"], f["where"]) for f in got["findings"]] == [("source.unreadable", "nb_silver.Notebook")]
