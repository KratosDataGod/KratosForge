"""Deployment preview source side: tests that kill the survivors of mutation batches 808 and 810
(docs/quality/mutation/batch-808.md, docs/quality/mutation/batch-810.md)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from fabric_desktop import deploy_source as ds

WS = "11111111-1111-1111-1111-111111111111"


def item(root: Path, name: str, kind: str, files: dict[str, str], folder: str | None = None) -> Path:
    here = root / (folder if folder is not None else f"{name}.{kind}")
    here.mkdir(parents=True, exist_ok=True)
    (here / ".platform").write_bytes(json.dumps({"metadata": {"type": kind, "displayName": name},
                                                 "config": {"logicalId": f"lid-{name}"}}).encode("utf-8"))
    for rel, text in files.items():
        (here / rel).parent.mkdir(parents=True, exist_ok=True)
        (here / rel).write_bytes(text.encode("utf-8"))
    return here


def target(items: list[dict] | None = None) -> ds.Target:
    return ds.Target(WS, "kf_test", items or [])


def params(root: Path, text: str) -> None:
    (root / "parameter.yml").write_bytes(text.encode("utf-8"))


def ids(findings: list[dict]) -> list[str]:
    return [f["id"] for f in findings]


def fake_sizes(monkeypatch: pytest.MonkeyPatch, sizes: dict[str, int]) -> None:
    """Path.stat reports these sizes for files of these names, so a test of a size limit needs no big file."""
    real = Path.stat

    def stat(self: Path, *a, **k):
        st = real(self, *a, **k)
        if self.name not in sizes:
            return st
        return os.stat_result((st.st_mode, st.st_ino, st.st_dev, st.st_nlink, st.st_uid, st.st_gid,
                               sizes[self.name], int(st.st_atime), int(st.st_mtime), int(st.st_ctime)))

    monkeypatch.setattr(Path, "stat", stat)


# ------------------------------------------------------------------ limits


def test_limits_are_fabrics():
    assert (ds.MAX_ITEMS, ds.MAX_FILES_PER_ITEM, ds.MAX_PATTERN, ds.MAX_RULES) == (1000, 1000, 500, 500)
    assert ds.MAX_FILE_BYTES == 25 * 1024 * 1024
    assert ds.MAX_TOTAL_BYTES == 512 * 1024 * 1024
    assert ds.MAX_PARAMETER_BYTES == 1024 * 1024


def test_more_than_a_thousand_items_stops_at_a_thousand(tmp_path):
    root = tmp_path / "r"
    for n in range(1001):
        item(root, f"n{n:04}", "Notebook", {})
    got = ds.read_source(root)
    assert len(got["items"]) == 1000
    assert ids(got["findings"]) == ["source.too-many"]


def test_a_thousand_files_in_an_item_are_read_and_one_more_is_refused(tmp_path):
    root = tmp_path / "r"
    here = item(root, "ok", "Notebook", {f"f{n:04}.txt": "x" for n in range(1000)})
    got = ds.read_source(root)
    assert got["findings"] == [] and len(got["items"][0].files) == 1000
    (here / "f1000.txt").write_bytes(b"x")
    got = ds.read_source(root)
    assert ids(got["findings"]) == ["source.item-files"]
    assert len(got["items"][0].files) == 1000


def test_file_size_limit_is_25_mb(tmp_path, monkeypatch):
    root = tmp_path / "r"
    item(root, "nb", "Notebook", {"at.py": "a", "over.py": "b"})
    fake_sizes(monkeypatch, {"at.py": 25 * 1024 * 1024, "over.py": 25 * 1024 * 1024 + 1})
    got = ds.read_source(root)
    assert set(got["items"][0].files) == {"at.py"}
    assert [(f["id"], f["where"]) for f in got["findings"]] == [("source.file-size", "nb.Notebook/over.py")]


def test_total_size_limit_is_512_mb_to_the_byte(tmp_path, monkeypatch):
    root = tmp_path / "r"
    names = {f"f{n:02}.bin": 25 * 1024 * 1024 for n in range(20)}
    names["last.bin"] = 12 * 1024 * 1024
    item(root, "nb", "Notebook", dict.fromkeys(names, "x"))
    fake_sizes(monkeypatch, names)
    assert len(ds.read_source(root)["items"][0].files) == 21  # exactly 512 MB is allowed
    names["last.bin"] += 1
    with pytest.raises(ds.SourceError, match="over 512 MB"):
        ds.read_source(root)


def test_parameter_file_limit_is_one_mb(tmp_path):
    root = tmp_path / "r"
    item(root, "nb", "Notebook", {"a.py": "x"})
    body = b"find_replace: []\n"
    (root / "parameter.yml").write_bytes(body + b"#" * (1024 * 1024 - len(body) - 1) + b"\n")
    assert ds.load_parameters(root, "TEST")["findings"] == []
    (root / "parameter.yml").write_bytes(body + b"#" * (1024 * 1024 - len(body)) + b"\n")
    [f] = ds.load_parameters(root, "TEST")["findings"]
    assert f["id"] == "param.read" and "over 1 MB" in f["text"]


def test_find_text_of_500_characters_is_allowed_and_501_refused(tmp_path):
    root = tmp_path / "r"
    item(root, "nb", "Notebook", {"a.py": "x"})
    params(root, f"find_replace:\n  - {{find_value: {'a' * 500}, replace_value: {{TEST: b}}}}\n"
                 f"  - {{find_value: {'a' * 501}, replace_value: {{TEST: b}}}}\n")
    got = ds.load_parameters(root, "TEST")
    assert [len(r.find) for r in got["rules"]] == [500]
    assert ids(got["findings"]) == ["param.rule"] and "over 500 characters" in got["findings"][0]["text"]


def test_500_rules_are_read_and_the_501st_is_not(tmp_path):
    root = tmp_path / "r"
    item(root, "nb", "Notebook", {"a.py": "x"})
    rules = "".join(f"  - {{find_value: v{n}, replace_value: {{TEST: b}}}}\n" for n in range(500))
    params(root, "find_replace:\n" + rules)
    got = ds.load_parameters(root, "TEST")
    assert len(got["rules"]) == 500 and got["findings"] == []
    params(root, "find_replace:\n" + rules + "  - {find_value: extra, replace_value: {TEST: b}}\n")
    got = ds.load_parameters(root, "TEST")
    assert len(got["rules"]) == 500 and ids(got["findings"]) == ["param.too-many"]


# ------------------------------------------------------------------ reading the folder


def test_summary_names_the_item():
    it = ds.SourceItem("Notebook", "nb", "lid", "nb.Notebook", {"b.py": b"", "a.py": b""}, supported=False, reason="r")
    assert it.summary() == {"type": "Notebook", "name": "nb", "logical_id": "lid", "folder": "nb.Notebook",
                            "files": ["a.py", "b.py"], "supported": False, "complete": True, "reason": "r"}


def test_source_root_messages(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"x")
    (tmp_path / "x").mkdir()
    with pytest.raises(ds.SourceError, match="Pick the repository folder"):
        ds.source_root(tmp_path / "missing", "")
    with pytest.raises(ds.SourceError, match="Pick the repository folder"):
        ds.source_root(tmp_path / "a.txt", "")
    cwd = os.getcwd()
    try:
        os.chdir(tmp_path)
        with pytest.raises(ds.SourceError, match="Pick the repository folder"):
            ds.source_root("x", "")  # a folder that exists, named relatively
    finally:
        os.chdir(cwd)
    with pytest.raises(ds.SourceError, match="isn't valid"):
        ds.source_root(tmp_path, "x\0")
    with pytest.raises(ds.SourceError, match="must be inside"):
        ds.source_root(tmp_path, "x/../x")
    assert ds.source_root(tmp_path, "x") == tmp_path / "x"


@pytest.mark.parametrize(("platform", "why"), [
    (b"[1]", "not an object"),
    (b'{"metadata": {"displayName": "n"}}', "no type or displayName"),
    (b'{"metadata": {"type": "Notebook"}}', "no type or displayName"),
    (b'{"metadata": {"type": "Notebook", "displayName": ""}}', "no type or displayName"),
    (b'{"metadata": {"type": 5, "displayName": "n"}}', "no type or displayName"),
])
def test_bad_platform_says_why(tmp_path, platform, why):
    (tmp_path / "n.Notebook").mkdir()
    (tmp_path / "n.Notebook" / ".platform").write_bytes(platform)
    got = ds.read_source(tmp_path)
    assert got["items"] == []
    [f] = got["findings"]
    assert f["id"] == "source.platform" and why in f["text"] and f["where"] == "n.Notebook/.platform"


def test_an_item_at_the_root_is_named_root(tmp_path):
    item(tmp_path, "nb", "Notebook", {}, folder="")
    item(tmp_path / "sub", "nb2", "Notebook", {}, folder="wrong")
    got = ds.read_source(tmp_path)
    assert [f["where"] for f in got["findings"]] == ["(root)"]
    item(tmp_path, "nb3", "Notebook", {}, folder="other")
    got = ds.read_source(tmp_path / "sub")
    assert [(f["id"], f["where"]) for f in got["findings"]] == [("source.folder-name", "wrong")]


def test_a_folder_whose_link_check_fails_is_not_read(tmp_path, monkeypatch):
    item(tmp_path, "a", "Notebook", {})
    item(tmp_path, "b", "Notebook", {})
    real = Path.is_symlink

    def is_symlink(self: Path) -> bool:
        if self.name == "b.Notebook":
            raise OSError("denied")
        return real(self)

    monkeypatch.setattr(Path, "is_symlink", is_symlink)
    assert [i.name for i in ds.read_source(tmp_path)["items"]] == ["a"]


def test_parameter_file_that_is_a_link_is_refused(tmp_path):
    item(tmp_path / "r", "nb", "Notebook", {"a.py": "x"})
    (tmp_path / "real.yml").write_bytes(b"find_replace: []\n")
    try:
        (tmp_path / "r" / "parameter.yml").symlink_to(tmp_path / "real.yml")
    except OSError:
        pytest.skip("this PC can't make links")
    [f] = ds.load_parameters(tmp_path / "r", "TEST")["findings"]
    assert f["id"] == "param.read" and "it's a link" in f["text"]


# ------------------------------------------------------------------ parameter.yml values


@pytest.mark.parametrize("extra", ["item_type: 5", "item_name: [1]", "file_path: {a: b}", "item_type: [a, 2]"])
def test_scopes_must_be_text_or_a_list_of_text(tmp_path, extra):
    item(tmp_path, "nb", "Notebook", {"a.py": "x"})
    params(tmp_path, f"find_replace:\n  - {{find_value: x, replace_value: {{TEST: y}}, {extra}}}\n")
    got = ds.load_parameters(tmp_path, "TEST")
    assert got["rules"] == []
    assert ids(got["findings"]) == ["param.rule"] and "text or a list of text" in got["findings"][0]["text"]


def test_extend_must_be_a_list_of_names(tmp_path):
    item(tmp_path, "nb", "Notebook", {"a.py": "x"})
    params(tmp_path, "extend: 5\n")
    assert ids(ds.load_parameters(tmp_path, "TEST")["findings"]) == ["param.extend"]


@pytest.mark.parametrize("value", ["true", "[1]", "{a: 1}", "null"])
def test_replace_value_must_be_text(tmp_path, value):
    item(tmp_path, "nb", "Notebook", {"a.py": "x"})
    params(tmp_path, f"find_replace:\n  - {{find_value: x, replace_value: {{TEST: {value}}}}}\n")
    got = ds.load_parameters(tmp_path, "TEST")
    assert got["rules"] == [] and ids(got["findings"]) == ["param.rule"]
    assert "the value for TEST must be text" in got["findings"][0]["text"]


def test_numbers_are_text_for_replace_value(tmp_path):
    item(tmp_path, "nb", "Notebook", {"a.py": "x"})
    params(tmp_path, "find_replace:\n  - {find_value: x, replace_value: {TEST: 5}}\n")
    assert [r.replace for r in ds.load_parameters(tmp_path, "TEST")["rules"]] == ["5"]


def test_a_rule_is_plain_and_case_sensitive_unless_told(tmp_path):
    rule = ds.Rule("find_replace", 0, "A.C", "z")
    assert (rule.is_regex, rule.ignore_case) == (False, False)
    it = ds.SourceItem("Notebook", "nb", "", "nb.Notebook", {"a.py": b"abc A.C a.c"})
    got = ds.apply_parameters([it], [rule], target())
    assert got["items"][0].files["a.py"] == b"abc z a.c"


# ------------------------------------------------------------------ tokens, scopes, JSONPath


def test_unknown_item_token_is_left_as_written():
    text, unresolved, pending = ds.resolve_tokens("id=$items.Notebook.missing.$id;", target(), [])
    assert (text, unresolved, pending) == ("id=$items.Notebook.missing.$id;", ["$items.Notebook.missing.$id"], [])


def test_star_on_a_text_value_matches_nothing(tmp_path):
    item(tmp_path, "p", "DataPipeline", {"p.json": json.dumps({"a": "text", "b": 5})})
    params(tmp_path, "key_value_replace:\n  - {find_key: '$.a[*]', replace_value: {TEST: z}}\n"
                     "  - {find_key: '$.b.*', replace_value: {TEST: z}}\n")
    got = ds.prepare(tmp_path, "", "TEST", target())
    assert got["replacements"] == []
    assert ids(got["findings"]) == ["param.unmatched", "param.unmatched"]


def test_item_type_item_name_and_file_path_scopes_leave_other_files(tmp_path):
    a = ds.SourceItem("Notebook", "nb", "", "nb.Notebook", {"a.py": b"v", "b.py": b"v"})
    b = ds.SourceItem("DataPipeline", "pl", "", "pl.DataPipeline", {"a.py": b"v"})
    c = ds.SourceItem("Notebook", "other", "", "other.Notebook", {"a.py": b"v"})
    rules = [ds.Rule("find_replace", 0, "v", "1", item_type=["Notebook"], item_name=["nb"], file_path=["a.py"])]
    got = ds.apply_parameters([a, b, c], rules, target())
    assert [it.files for it in got["items"]] == [{"a.py": b"1", "b.py": b"v"}, {"a.py": b"v"}, {"a.py": b"v"}]
    assert [(r["item"], r["file"]) for r in got["replacements"]] == [("nb.Notebook", "a.py")]


def test_regex_rule_that_scopes_out_every_file(tmp_path):
    it = ds.SourceItem("Notebook", "nb", "", "nb.Notebook", {"a.py": b"v1"})
    rule = ds.Rule("find_replace", 0, "v(1)", "2", is_regex=True, file_path=["none.py"])
    got = ds.apply_parameters([it], [rule], target())
    assert got["replacements"] == [] and ids(got["findings"]) == ["param.unmatched"]


def test_worker_that_fails_raises_regex_failed():
    with pytest.raises(ds.RegexFailed, match="unterminated subpattern"):
        ds._run_regex("(", False, "x", {(0, "a.py"): "a"})


def test_file_path_names_the_item_folder_too(tmp_path):
    a = ds.SourceItem("Notebook", "nb", "", "ws/nb.Notebook", {"a.py": b"v"})
    b = ds.SourceItem("Notebook", "top", "", "", {"a.py": b"v"})
    rules = [ds.Rule("find_replace", 0, "v", "1", file_path=["./ws/nb.Notebook/a.py"]),
             ds.Rule("find_replace", 1, "v", "2", file_path=["a.py"], item_name=["top"])]
    got = ds.apply_parameters([a, b], rules, target())
    assert [it.files for it in got["items"]] == [{"a.py": b"1"}, {"a.py": b"2"}]


# ------------------------------------------------------------------ batch 810


def test_findings_come_errors_first_then_warnings_then_info(tmp_path):
    item(tmp_path, "nb", "Notebook", {"a.py": "dev"}, folder="wrong")
    params(tmp_path, "find_replace:\n  - {find_value: dev, replace_value: {TEST: $ENV:X}}\n  - 5\n")
    got = ds.prepare(tmp_path, "", "TEST", target())
    assert [(f["level"], f["id"]) for f in got["findings"]] == [
        ("error", "param.rule"), ("warning", "source.folder-name"), ("info", "param.token")]


def test_a_folder_that_cant_be_resolved_is_outside(tmp_path, monkeypatch):
    (tmp_path / "x").mkdir()

    def resolve(self: Path, strict: bool = False) -> Path:
        raise OSError("denied")

    monkeypatch.setattr(Path, "resolve", resolve)
    with pytest.raises(ds.SourceError, match="There's no folder"):
        ds.source_root(tmp_path, "x")


def test_a_platform_file_over_one_mb_is_refused(tmp_path, monkeypatch):
    item(tmp_path, "nb", "Notebook", {})
    fake_sizes(monkeypatch, {".platform": 1024 * 1024 + 1})
    got = ds.read_source(tmp_path)
    assert got["items"] == []
    [f] = got["findings"]
    assert f["id"] == "source.platform" and "a link or too large" in f["text"]


def test_environment_name_up_to_100_characters(tmp_path):
    item(tmp_path, "nb", "Notebook", {})
    assert ds.prepare(tmp_path, "", "E" * 100, target())["environment"] == "E" * 100
    with pytest.raises(ds.SourceError, match="Pick the environment"):
        ds.prepare(tmp_path, "", "E" * 101, target())


def test_rule_labels_and_wheres_count_from_one(tmp_path):
    assert ds.Rule("find_replace", 0, "a", "b").label == "find_replace #1"
    item(tmp_path, "nb", "Notebook", {"a.py": "x"})
    params(tmp_path, "find_replace:\n  - {find_value: x, replace_value: {TEST: y}}\n  - text\n"
                     "  - {replace_value: {TEST: y}}\n  - {find_value: '', replace_value: {TEST: y}}\n"
                     "key_value_replace:\n  - {find_value: $.a, replace_value: {TEST: y}}\n")
    got = ds.load_parameters(tmp_path, "TEST")
    assert [(f["where"], f["text"]) for f in got["findings"]] == [
        ("parameter.yml · find_replace #2", "This rule can't be used: each rule must be a mapping."),
        ("parameter.yml · find_replace #3", "This rule can't be used: find_value is missing."),
        ("parameter.yml · find_replace #4", "This rule can't be used: find_value is missing."),
        ("parameter.yml · key_value_replace #1", "This rule can't be used: find_key is missing."),
    ]


def test_env_token_is_info_and_other_tokens_warn(tmp_path):
    it = ds.SourceItem("Notebook", "nb", "", "nb.Notebook", {"a.py": b"a b"})
    rules = [ds.Rule("find_replace", 0, "a", "$ENV:X"), ds.Rule("find_replace", 1, "b", "$items.Notebook.nb.$name")]
    got = ds.apply_parameters([it], rules, target())
    assert [(f["id"], f["level"]) for f in got["findings"]] == [("param.token", "info"), ("param.token", "warning")]


@pytest.mark.parametrize(("count", "where_end"), [(10, "#10"), (11, "#10 and more")])
def test_regex_budget_names_ten_rules_then_says_and_more(monkeypatch, count, where_end):
    monkeypatch.setattr(ds, "REGEX_TOTAL_SECONDS", 0.0)
    it = ds.SourceItem("Notebook", "nb", "", "nb.Notebook", {"a.py": b"v"})
    rules = [ds.Rule("find_replace", n, "(v)", "1", is_regex=True) for n in range(count)]
    [f] = ds.apply_parameters([it], rules, target())["findings"]
    assert f["id"] == "param.regex-budget" and f"{count} regex rules weren't" in f["text"]
    assert f["where"].startswith("find_replace #1, ") and f["where"].endswith(where_end)


def test_worker_error_is_its_last_line_cut_to_300_characters(monkeypatch):
    class Done:
        returncode = 1
        stdout = b""
        stderr = b"first line\n" + b"y" * 400 + b"\n"

    monkeypatch.setattr(ds.subprocess, "run", lambda *a, **k: Done())
    with pytest.raises(ds.RegexFailed) as exc:
        ds._run_regex("(a)", False, "x", {(0, "a.py"): "a"})
    assert str(exc.value) == "y" * 300


def test_worker_error_message_is_the_whole_last_line():
    with pytest.raises(ds.RegexFailed) as exc:
        ds._run_regex("(", False, "x", {(0, "a.py"): "a"})
    assert str(exc.value).startswith("re.")


def test_hidden_subfolders_of_an_item_are_not_read(tmp_path):
    item(tmp_path, "nb", "Notebook", {"a.py": "x", ".cache/b.py": "y", "sub/c.py": "z"})
    assert set(ds.read_source(tmp_path)["items"][0].files) == {"a.py", "sub/c.py"}


def test_missing_environment_names_the_environments_there(tmp_path):
    item(tmp_path, "nb", "Notebook", {"a.py": "x"})
    params(tmp_path, "find_replace:\n  - {find_value: x, replace_value: {PROD: y, DEV: z}}\n")
    got = ds.load_parameters(tmp_path, "TEST")
    env = [f for f in got["findings"] if f["id"] == "param.env-missing"]
    assert [f["fix"] for f in env] == ["Its environments are DEV, PROD. Check the environment's name."]


def test_platform_file_of_exactly_one_mb_is_read(tmp_path, monkeypatch):
    item(tmp_path, "nb", "Notebook", {})
    fake_sizes(monkeypatch, {".platform": 1024 * 1024})
    assert [i.name for i in ds.read_source(tmp_path)["items"]] == ["nb"]


def test_pending_item_is_named_by_type_and_name():
    src = [ds.SourceItem("Lakehouse", "lh", "", "lh.Lakehouse")]
    it = ds.SourceItem("Notebook", "nb", "", "nb.Notebook", {"a.py": b"v"})
    rule = ds.Rule("find_replace", 0, "v", "$items.Lakehouse.lh.$id")
    got = ds.apply_parameters([it, *src], [rule], target())
    assert got["items"][0].files["a.py"] == b"<id of Lakehouse lh after deploy>"
    [f] = got["findings"]
    assert f["text"] == "Lakehouse lh isn't in kf_test yet, so its id is set when it's deployed."


@pytest.mark.parametrize(("path", "expected"), [
    ("$.a[-1]", [1, 2, "z"]), ("$.a[-3]", ["z", 2, 3]), ("$.a[2]", [1, 2, "z"]), ("$.a[3]", [1, 2, 3]),
    ("$.a[-4]", [1, 2, 3])])
def test_indexes_from_the_end_and_out_of_range(tmp_path, path, expected):
    it = ds.SourceItem("DataPipeline", "p", "", "p.DataPipeline", {"p.json": b'{"a": [1, 2, 3]}'})
    got = ds.apply_parameters([it], [ds.Rule("key_value_replace", 0, path, "z")], target())
    assert json.loads(got["items"][0].files["p.json"]) == {"a": expected}


def test_yaml_files_in_scope_name_five(tmp_path):
    it = ds.SourceItem("Environment", "e", "", "e.Environment", {f"f{n}.yml": b"a: [" for n in range(6)})
    [f, _] = ds.apply_parameters([it], [ds.Rule("key_value_replace", 0, "$.a", "z")], target())["findings"]
    assert f["id"] == "param.yaml-files"
    assert f["where"] == ", ".join(f"e.Environment/f{n}.yml" for n in range(5))


def test_one_skipped_regex_rule_is_singular(monkeypatch):
    monkeypatch.setattr(ds, "REGEX_TOTAL_SECONDS", 0.0)
    it = ds.SourceItem("Notebook", "nb", "", "nb.Notebook", {"a.py": b"v"})
    [f] = ds.apply_parameters([it], [ds.Rule("find_replace", 0, "(v)", "1", is_regex=True)], target())["findings"]
    assert f["text"].startswith("1 regex rule wasn't applied")


def test_json_values_are_written_as_utf8_not_escapes():
    it = ds.SourceItem("DataPipeline", "p", "", "p.DataPipeline", {"p.json": b'{"a": 1}'})
    got = ds.apply_parameters([it], [ds.Rule("key_value_replace", 0, "$.a", "café")], target())
    assert got["items"][0].files["p.json"] == '{\n  "a": "café"\n}\n'.encode()


def test_a_thousand_files_then_a_subfolder_is_one_too_many(tmp_path):
    files = {f"f{n:04}.txt": "x" for n in range(1000)}
    files["sub/more.txt"] = "y"
    item(tmp_path, "nb", "Notebook", files)
    got = ds.read_source(tmp_path)
    assert ids(got["findings"]) == ["source.item-files"]
    assert "sub/more.txt" not in got["items"][0].files and len(got["items"][0].files) == 1000
