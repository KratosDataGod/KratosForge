"""Fuzz the pipeline definition reader (orchestration/definition.py) with damaged input in each of its
three formats: pipeline-content.json text, an item definition with base64 parts, and a Git folder.

Each case is a seeded mutation of a valid definition (tests/settings_fuzz.py plus changes deep inside
the activities): torn, not UTF-8, a BOM, NUL bytes, the wrong types, NaN, huge numbers, deep nesting,
duplicate keys, lone surrogates, a damaged .platform part. Every case must be read or refused with
DefinitionError; one that is read must describe itself (schema) and export to every format as UTF-8
text that reads back as the same pipeline, so nothing is lost on the way out."""

from __future__ import annotations

import base64
import json
import random
import tempfile
from pathlib import Path
from typing import Any

import pytest

from fabric_desktop.orchestration import definition as d

from tests.settings_fuzz import ODD_VALUES, mutations

CASES = 120


def _content() -> dict[str, Any]:
    wait = {"name": "Wait1", "type": "Wait", "dependsOn": [], "typeProperties": {"waitTimeInSeconds": 1}}
    each = {"name": "Each", "type": "ForEach", "dependsOn": [{"activity": "Wait1", "dependencyConditions": ["Succeeded"]}],
            "typeProperties": {"items": {"value": "@pipeline().parameters.list", "type": "Expression"},
                               "activities": [{"name": "Inner", "type": "SetVariable",
                                               "typeProperties": {"variableName": "v", "value": "@item()"}}]}}
    switch = {"name": "Pick", "type": "Switch", "typeProperties": {
        "on": "@variables('v')", "cases": [{"value": "a", "activities": [{"name": "A", "type": "Wait"}]}],
        "defaultActivities": [{"name": "Other", "type": "Wait"}]}}
    return {"name": "Fuzz", "properties": {"activities": [wait, each, switch],
                                           "parameters": {"list": {"type": "array", "defaultValue": [1, 2]}},
                                           "variables": {"v": {"type": "String"}}, "annotations": []}}


def _platform() -> dict[str, Any]:
    return {"$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
            "metadata": {"type": "DataPipeline", "displayName": "Fuzz"},
            "config": {"version": "2.0", "logicalId": "00000000-0000-0000-0000-000000000000"}}


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _wrapper(content: bytes, platform: bytes) -> bytes:
    parts = [{"path": d.CONTENT_PART, "payload": _b64(content), "payloadType": "InlineBase64"},
             {"path": d.PLATFORM_PART, "payload": _b64(platform), "payloadType": "InlineBase64"}]
    return json.dumps({"definition": {"parts": parts}}).encode()


def _deep(valid: dict[str, Any], seed: int, n: int) -> list[tuple[str, bytes]]:
    """Changes anywhere in the document, not only at the top: a random value replaced, removed, wrapped
    in a list or nested a few hundred deep."""
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        doc = json.loads(json.dumps(valid))
        holder: Any = doc
        for _ in range(rnd.randint(1, 8)):
            keys = list(holder) if isinstance(holder, dict) else list(range(len(holder)))
            if not keys:
                break
            k = rnd.choice(keys)
            if not isinstance(holder[k], (dict, list)) or rnd.random() < 0.25:
                break
            holder = holder[k]
        keys = list(holder) if isinstance(holder, dict) else list(range(len(holder)))
        if not keys:
            continue
        k = rnd.choice(keys)
        kind = rnd.choice(("swap", "drop", "wrap", "nest", "dup"))
        if kind == "swap":
            holder[k] = rnd.choice(ODD_VALUES + ["\ud800", "@", "@{", "nul", "con.json"])
        elif kind == "drop":
            holder.pop(k) if isinstance(holder, dict) else holder.pop(k)
        elif kind == "wrap":
            holder[k] = [holder[k]]
        elif kind == "nest":
            depth = rnd.choice((50, 400, 900, 100_000))
            holder[k] = json.loads("[" * min(depth, 900) + "]" * min(depth, 900)) if depth <= 900 else None
            if depth > 900:
                text = json.dumps(doc, allow_nan=True).replace("null", "[" * depth + "]" * depth, 1)
                out.append((f"{i} nest {depth}", text.encode("utf-8", "surrogatepass")))
                continue
        else:
            text = json.dumps(doc, allow_nan=True)
            out.append((f"{i} dup", text.replace("{", '{"name": "first", ', 1).encode("utf-8", "surrogatepass")))
            continue
        out.append((f"{i} {kind}", json.dumps(doc, allow_nan=True).encode("utf-8", "surrogatepass")))
    return out


def _cases(seed: int) -> list[tuple[str, bytes]]:
    valid = _content()
    return list(mutations(valid, seed, CASES)) + _deep(valid, seed, CASES)


def _same(a: d.ImportedPipeline, b: d.ImportedPipeline) -> bool:
    return d._dump(a.pipeline.content) == d._dump(b.pipeline.content)


def _check_read(imp: d.ImportedPipeline, tmp: Path, label: str) -> None:
    """A definition that was read describes itself and exports to every format without loss."""
    imp.schema()
    json.dumps([p.to_json() for p in imp.pipeline.problems])
    for changed in (False, True):
        if changed:
            imp.pipeline.content["fuzz_changed"] = 1
        for fmt in d.FORMATS:
            out = d.export(imp, fmt)
            if isinstance(out, str):
                out.encode("utf-8")  # the export can be written or sent as UTF-8 text
                again = d.loads(out)
            else:
                folder = Path(tempfile.mkdtemp(dir=tmp)) / "Out.DataPipeline"
                folder.mkdir()
                for name, text in out.items():
                    (folder / name).write_bytes(text.encode("utf-8", "surrogateescape"))
                again = d.load(folder)
            assert _same(imp, again), f"{label}: {fmt} export (changed={changed}) didn't read back the same"


def _read_or_refused(read, tmp: Path, label: str) -> None:
    try:
        imp = read()
    except d.DefinitionError as exc:
        assert str(exc) and exc.code, label
        return
    _check_read(imp, tmp, label)


@pytest.mark.parametrize("seed", [1, 2])
def test_any_pipeline_content_text_is_read_or_refused(tmp_path, seed):
    for n, (label, raw) in enumerate(_cases(seed)):
        tmp = tmp_path / str(n)
        tmp.mkdir()
        _read_or_refused(lambda raw=raw: d.loads(raw.decode("utf-8", "surrogateescape")), tmp, label)
        path = tmp / "pipeline.json"
        path.write_bytes(raw)
        _read_or_refused(lambda path=path: d.load(path), tmp, f"{label} (file)")


@pytest.mark.parametrize("seed", [3])
def test_any_item_definition_is_read_or_refused(tmp_path, seed):
    platform = json.dumps(_platform()).encode()
    content = json.dumps(_content()).encode()
    cases = [(f"content {label}", _wrapper(raw, platform)) for label, raw in _cases(seed)]
    cases += [(f"platform {label}", _wrapper(content, raw)) for label, raw in mutations(_platform(), seed, 60)]
    cases += [(f"wrapper {label}", raw) for label, raw in _deep(json.loads(_wrapper(content, platform)), seed, 80)]
    for n, (label, raw) in enumerate(cases):
        tmp = tmp_path / str(n)
        tmp.mkdir()
        _read_or_refused(lambda raw=raw: d.loads(raw.decode("utf-8", "surrogateescape")), tmp, label)


@pytest.mark.parametrize("seed", [4])
def test_any_git_folder_is_read_or_refused(tmp_path, seed):
    platform = json.dumps(_platform()).encode()
    content = json.dumps(_content()).encode()
    cases = [(f"content {label}", raw, platform) for label, raw in _cases(seed)[::2]]
    cases += [(f"platform {label}", content, raw) for label, raw in mutations(_platform(), seed, 60)]
    for n, (label, raw, plat) in enumerate(cases):
        folder = tmp_path / str(n) / "Fuzz.DataPipeline"
        folder.mkdir(parents=True)
        (folder / d.CONTENT_PART).write_bytes(raw)
        (folder / d.PLATFORM_PART).write_bytes(plat)
        _read_or_refused(lambda folder=folder: d.load(folder), tmp_path / str(n), label)


# ---- the cases the runs above found, each failing on main before its fix

def test_a_number_with_thousands_of_digits_is_refused_by_name():
    with pytest.raises(d.DefinitionError, match="number too long"):
        d.loads('{"properties": {"activities": [], "x": ' + "9" * 5000 + "}}")


@pytest.mark.parametrize("platform", ["[" * 100_000, '{"a": ' + "9" * 5000 + "}"])
def test_a_platform_part_that_cant_be_read_is_skipped(tmp_path, platform):
    content = json.dumps(_content()).encode()
    imp = d.loads(_wrapper(content, platform.encode()).decode())
    assert imp.platform is None and imp.schema()["platform_schema"] is None
    folder = tmp_path / "P.DataPipeline"
    folder.mkdir()
    (folder / d.CONTENT_PART).write_bytes(content)
    (folder / d.PLATFORM_PART).write_text(platform)
    assert d.load(folder).platform is None


def test_a_deeply_nested_wrapper_key_exports():
    wrapper = json.loads(_wrapper(json.dumps(_content()).encode(), b"{}"))
    # within the reader's MAX_NESTING, and deeper than copy.deepcopy can go
    text = json.dumps(wrapper)[:-1] + ', "extra": ' + "[" * 450 + "]" * 450 + "}"
    imp = d.loads(text)
    imp.pipeline.content["changed"] = True
    again = d.loads(d.export(imp))  # type: ignore[arg-type]
    assert _same(imp, again)


def test_a_lone_surrogate_escape_exports_as_an_escape():
    imp = d.loads('{"properties": {"activities": [{"name": "\\ud800", "type": "Wait"}]}}')
    imp.pipeline.content["changed"] = True
    for fmt in ("pipeline_content", "item_definition"):
        out = d.export(imp, fmt)
        out.encode("utf-8")  # type: ignore[union-attr]
        assert d.loads(out).pipeline.activities[0].name == "\ud800"  # type: ignore[arg-type]
    wrapper = json.loads(_wrapper(json.dumps(_content()).encode(), b"{}"))
    imp = d.loads(json.dumps(wrapper)[:-1] + ', "\\ud800": 1}')
    imp.pipeline.content["changed"] = True
    d.export(imp).encode("utf-8")  # type: ignore[union-attr]


def test_a_definition_file_that_isnt_utf8_is_refused_by_name(tmp_path):
    path = tmp_path / "p.json"
    path.write_bytes(b'{"properties": {"activities": [{"name": "\xff", "type": "Wait"}]}}')
    with pytest.raises(d.DefinitionError, match="isn't UTF-8 text") as got:
        d.load(path)
    assert got.value.code == "invalid_encoding"
    folder = tmp_path / "P.DataPipeline"
    folder.mkdir()
    (folder / d.CONTENT_PART).write_bytes(path.read_bytes())
    with pytest.raises(d.DefinitionError, match="isn't UTF-8 text"):
        d.load(folder)


def test_a_git_folder_saved_with_a_bom_is_read_and_exported_as_it_was(tmp_path):
    folder = tmp_path / "P.DataPipeline"
    folder.mkdir()
    raw = b"\xef\xbb\xbf" + json.dumps(_content()).encode()
    (folder / d.CONTENT_PART).write_bytes(raw)
    imp = d.load(folder)
    assert imp.pipeline.name == "Fuzz"
    assert d.export(imp)[d.CONTENT_PART].encode() == raw  # type: ignore[index]


def test_a_platform_file_that_isnt_utf8_is_refused_on_import(tmp_path):
    folder = tmp_path / "P.DataPipeline"
    folder.mkdir()
    (folder / d.CONTENT_PART).write_text(json.dumps(_content()), encoding="utf-8")
    (folder / d.PLATFORM_PART).write_bytes(b'{"x": "\xff"}')
    with pytest.raises(d.DefinitionError, match="isn't UTF-8 text"):
        d.load(folder)