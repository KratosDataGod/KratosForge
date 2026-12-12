"""WR-694: parameter.yml from a repository is read by Deployment preview (PB-041). Whatever the file holds, reading
it ends in rules and findings, never in an error that stops the preview: an extend name with a NUL in it raised
ValueError, one too long for the file system raised OSError, a regex find_value with a repeat count
re.compile can't hold raised OverflowError, and a value holding a lone surrogate (YAML "\\uD800") raised
UnicodeEncodeError when the preview wrote it (bug-810, found by mutation).

Seeded fuzzing (stdlib random): random YAML documents built from parameter.yml's own keys and odd values, and
random byte damage to a valid file. Each must come back as {file, rules, findings} with known finding levels."""

from __future__ import annotations

import random

import pytest
import yaml

from fabric_desktop import deploy_source as ds

LEVELS = {"error", "warning", "info"}
VALID = """find_replace:
- find_value: "abc"
  replace_value: {TEST: "def", PROD: "ghi"}
  item_type: Notebook
- find_value: 'id = "([0-9a-f-]+)"'
  is_regex: true
  replace_value: {_ALL_: "$workspace.id"}
key_value_replace:
- find_key: "$.properties.x[0]['y z']"
  replace_value: {TEST: 1}
extend: [more.yml]
"""


def _write(root, name, data):
    (root / name).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8", "surrogatepass"))


def _check(root):
    got = ds.load_parameters(root, "TEST")
    assert set(got) == {"file", "rules", "findings"}
    assert all(f["level"] in LEVELS and f["id"].startswith("param.") and f["text"] for f in got["findings"])
    for rule in got["rules"]:
        assert isinstance(rule.find, str) and rule.find and isinstance(rule.replace, str)
    return got


def test_an_extend_name_with_a_nul_or_too_long_for_the_file_system_is_a_finding(tmp_path):
    _write(tmp_path, "parameter.yml", f'extend: ["x\\0", "more\\0.yml", "{"x" * 600}.yml"]\n')
    _write(tmp_path, "more.yml", "find_replace: []\n")
    got = _check(tmp_path)
    assert [f["id"] for f in got["findings"]] == ["param.extend"] * 3
    assert not got["rules"]


@pytest.mark.parametrize("pattern", ["(a{4294967296})", "(a){1,4294967296}", "(b{99999999999999999999})"])
def test_a_regex_repeat_count_too_large_is_a_finding(tmp_path, pattern):
    _write(tmp_path, "parameter.yml", f"find_replace:\n- find_value: '{pattern}'\n  is_regex: true\n"
                                      "  replace_value: {TEST: x}\n")
    got = _check(tmp_path)
    assert [f["id"] for f in got["findings"]] == ["param.rule"] and not got["rules"]
    assert "repeat count in the pattern is too large" in got["findings"][0]["text"]


@pytest.mark.parametrize("rule", [
    'find_value: dev-id, replace_value: {TEST: "\\ud800"}',
    'find_value: "dev-(id)", is_regex: true, replace_value: {TEST: "x\\udfff"}',
    'find_value: "dev-\\ud800", replace_value: {_ALL_: x}',
])
def test_a_lone_surrogate_in_a_rule_is_a_finding_and_the_preview_still_runs(tmp_path, rule):
    nb = tmp_path / "nb.Notebook"
    nb.mkdir()
    (nb / ".platform").write_bytes(b'{"metadata": {"type": "Notebook", "displayName": "nb"}}')
    (nb / "a.py").write_bytes(b"dev-id\n")
    _write(tmp_path, "parameter.yml", f"find_replace:\n  - {{{rule}}}\n")
    got = _check(tmp_path)
    assert [f["id"] for f in got["findings"]] == ["param.rule"] and not got["rules"]
    assert "lone surrogate" in got["findings"][0]["text"]
    out = ds.prepare(tmp_path, "", "TEST", ds.Target("w", "ws", []))
    assert "param.rule" in [f["id"] for f in out["findings"]] and not out["replacements"]


ODD = [None, True, 0, -1, 1.5, float("inf"), "", "TEST", "_ALL_", "$workspace.id", "..", "../x.yml", "/abs.yml",
       "a\0b", "\ud800", "x" * 600, "(a+)+", "(a{4294967296})", "([a-z]+)", "(", "\\", "con", "more.yml", [], {},
       ["a", 1], {"TEST": "v"}, {"_ALL_": "v", "TEST": "w"}, {"TEST": [1]}, {1: "v"}]
KEYS = ["find_value", "find_key", "replace_value", "is_regex", "ignore_case", "item_type", "item_name", "file_path"]
SECTIONS = ["find_replace", "key_value_replace", "extend", "spark_pool", "semantic_model_binding", "other"]


def _value(rng, depth=0):
    if depth > 2 or rng.random() < .6:
        return rng.choice(ODD)
    if rng.random() < .5:
        return [_value(rng, depth + 1) for _ in range(rng.randint(0, 3))]
    return {rng.choice(KEYS + ["TEST", "_ALL_", 7]): _value(rng, depth + 1) for _ in range(rng.randint(0, 4))}


def _document(rng):
    doc = {}
    for section in rng.sample(SECTIONS, rng.randint(0, len(SECTIONS))):
        if section in ("find_replace", "key_value_replace") and rng.random() < .8:
            doc[section] = [{k: _value(rng) for k in rng.sample(KEYS, rng.randint(0, len(KEYS)))}
                            for _ in range(rng.randint(0, 4))]
        else:
            doc[section] = _value(rng)
    return doc if rng.random() < .9 else _value(rng)


@pytest.mark.parametrize("seed", range(6))
def test_random_parameter_documents_end_in_rules_and_findings(tmp_path, seed):
    rng = random.Random(seed)
    _write(tmp_path, "more.yml", VALID)
    for _ in range(150):
        text = yaml.safe_dump(_document(rng), allow_unicode=True) if rng.random() < .97 else "a: " + "[" * 3000
        _write(tmp_path, "parameter.yml", text)
        _check(tmp_path)


@pytest.mark.parametrize("seed", range(6))
def test_damaged_parameter_files_end_in_rules_and_findings(tmp_path, seed):
    rng = random.Random(1000 + seed)
    _write(tmp_path, "more.yml", VALID)
    base = VALID.encode("utf-8")
    noise = [b"\0", b"\xff", b"\xef\xbb\xbf", b"\t", b"\r", b"*", b"&a ", b"!!python/name:os.system ", b"? ", b"{",
             b"[", b"'", b'"', b"\\", b"-", b":", b"\n  ", b"{4294967296}", b"(a+)+", b"\xed\xa0\x80"]
    for _ in range(200):
        data = bytearray(base)
        for _ in range(rng.randint(1, 6)):
            at = rng.randrange(len(data) + 1)
            if rng.random() < .3 and len(data) > 1:
                del data[at:at + rng.randint(1, 8)]
            else:
                data[at:at] = rng.choice(noise)
        _write(tmp_path, "parameter.yml", bytes(data))
        _check(tmp_path)
