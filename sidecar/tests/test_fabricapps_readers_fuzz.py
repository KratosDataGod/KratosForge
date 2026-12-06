"""Seeded checks on App Studio's readers: each input is read, or refused by name, never a crash."""

from __future__ import annotations

import json
import random
import time
from pathlib import Path

import pytest

from fabric_desktop.fabricapps import manifest as mf
from fabric_desktop.fabricapps import preflight as pf
from fabric_desktop.fabricapps import rayfin_project as rp


def _project(tmp_path: Path, yml: str, files: dict[str, str] | None = None) -> Path:
    (tmp_path / "rayfin").mkdir()
    (tmp_path / "rayfin" / "rayfin.yml").write_text(yml, encoding="utf-8")
    for rel, text in (files or {}).items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("yml", [
    "released: 2024-02-30\n",
    "2024-13-01: x\n",
    "a: !!int x\n",
    "a: !!float x\n",
    "a: !!timestamp soon\n",
    "a: !!map x\n",
])
def test_a_value_yaml_cannot_build_is_refused_by_name(tmp_path: Path, yml: str) -> None:
    with pytest.raises(rp.ProjectError, match="rayfin.yml has a value App Studio can't read"):
        rp.read_project(_project(tmp_path, yml))


def test_a_template_file_with_a_date_that_does_not_exist_is_refused_by_name(tmp_path: Path) -> None:
    root = _project(tmp_path, "name: Demo\n", {"rayfin-template.yml": "metadata: {name: x, made: 2023-02-29}\n"})
    with pytest.raises(rp.ProjectError, match="rayfin-template.yml has a value"):
        rp.read_project(root)


def test_a_site_folder_holding_a_nul_is_left_out_and_preflight_still_runs(tmp_path: Path) -> None:
    root = _project(tmp_path, 'services:\n  staticHosting: {enabled: true, path: "web\\0x", folder: dist}\n')
    read = rp.read_project(root)
    assert read["static_folder"] is None
    pf.check(read["manifest"], root, read["static_folder"])
    pf.check(read["manifest"], root, "web\0x")  # a caller passing one directly is not a crash either


def test_a_file_of_unclosed_text_fields_is_checked_quickly(tmp_path: Path) -> None:
    root = _project(tmp_path, "name: Demo\n", {"src/model.ts": "@text({ max: 1 " * 30_000})
    manifest = rp.read_project(root)["manifest"]
    start = time.process_time()
    pf.check(manifest, root)
    assert time.process_time() - start < 2.0


def test_a_text_field_without_a_max_is_still_found(tmp_path: Path) -> None:
    root = _project(tmp_path, "name: Demo\n", {"src/model.ts": "a = @text()\nb = @text({ min: 1 })\nc = @text({ max: 9 })\n"})
    found = pf.check(rp.read_project(root)["manifest"], root)["findings"]
    assert sorted(f["where"] for f in found if f["id"] == "data.text-no-max") == ["src/model.ts:1", "src/model.ts:2"]


def test_a_manifest_version_of_true_is_refused() -> None:
    with pytest.raises(mf.ManifestError, match="version True"):
        mf.loads(json.dumps({**mf.new("Demo", "demo"), "manifest": True}))


def test_text_that_cannot_be_saved_as_utf8_is_refused_on_load_not_on_save() -> None:
    good = mf.new("Demo", "demo")
    escaped = json.dumps(good).replace('"description": ""', '"description": "a\\ud800b"')
    with pytest.raises(mf.ManifestError, match="identity.description holds text that can't be saved as UTF-8"):
        mf.loads(escaped)
    with pytest.raises(mf.ManifestError):  # raw text holding one is refused, not a UnicodeEncodeError
        mf.loads(json.dumps(good)[:-1] + ', "x": "\ud800"}')


def test_random_edits_of_a_manifest_are_read_or_refused_by_name() -> None:
    text = mf.dumps(mf.new("Demo", "demo"))
    rng = random.Random(771)
    tokens = ["{", "}", "[", "]", ",", ":", '"', "true", "1", "1e999", "NaN", "null", "\\ud800", "﻿", "[" * 3000]
    for _ in range(3000):
        s = list(text)
        for _ in range(rng.randint(1, 4)):
            p = rng.randrange(len(s) + 1)
            if rng.random() < 0.5:
                s[p:p] = list(rng.choice(tokens))
            else:
                del s[p:p + rng.randint(1, 6)]
        try:
            loaded = mf.loads("".join(s))
        except mf.ManifestError:
            continue
        assert mf.loads(mf.dumps(loaded)) == loaded
        mf.dumps(loaded).encode("utf-8")
