"""fabricapps/preflight.py paths its first mutation run (batch 722, docs/quality/mutation/batch-722.md) found
untested: the 5,000-file, 1,000,000-byte and 100 MiB limits by their numbers, a link inside the built
site, the line a finding names, and the order of errors, warnings and notes."""

from __future__ import annotations

import json
import os
import sys

import pytest

from fabric_desktop.fabricapps import manifest as mf
from fabric_desktop.fabricapps import preflight as pf

WS = "11111111-2222-3333-4444-555555555555"
ITEM = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
MIB_100 = 100 * 1024 * 1024


def base():
    m = mf.new("Ops app", "ops-app")
    m["workspace_kind"] = "capacity"
    m["auth"]["redirect_uris"] = ["http://localhost:5173"]
    m["database"] = {"kind": "app-database", "dialect": "mssql"}
    return m


def ids(result):
    return [f["id"] for f in result["findings"]]


def test_errors_come_before_warnings_and_warnings_before_notes():
    m = base()
    m["workspace_kind"] = "unknown"  # info, found first
    m["auth"]["redirect_uris"] = []  # warning, found next
    m["sources"].append({"name": "model", "type": "fabric-semanticmodel", "workspace_id": WS, "item_id": ITEM,
                         "identity": "application", "operations": ["executeQuery"]})  # error, found last
    assert ids(pf.check(m)) == ["source.model-identity", "auth.no-local-redirect", "workspace.unknown"]


def test_a_text_field_on_the_first_line_is_line_1(tmp_path):
    (tmp_path / "A.ts").write_bytes(b"@text() a!: string;\n@text() b!: string;\n")
    got = pf.check(base(), tmp_path)["findings"]
    assert [f["where"] for f in got] == ["A.ts:1", "A.ts:2"]


def test_only_the_first_5000_source_files_are_read(tmp_path):
    for i in range(5001):
        (tmp_path / f"f{i:04d}.ts").write_bytes(b"export const x = 1;\n")
    (tmp_path / "f4999.ts").write_bytes(b"@anonymous() export class A {}\n")  # the 5,000th: read
    (tmp_path / "f5000.ts").write_bytes(b"@manyToMany() x!: string;\n")  # the 5,001st: not read
    got = ids(pf.check(base(), tmp_path))
    assert "data.anonymous" in got and "data.many-to-many" not in got


def _source_of(size: int) -> bytes:
    head = b"@manyToMany() x!: string;\n"
    return head + b"/" * (size - len(head))


def test_a_source_file_of_exactly_1000000_bytes_is_read_and_one_byte_more_is_not(tmp_path):
    (tmp_path / "A.ts").write_bytes(_source_of(1_000_000))
    assert ids(pf.check(base(), tmp_path)) == ["data.many-to-many"]
    (tmp_path / "A.ts").write_bytes(_source_of(1_000_001))
    assert ids(pf.check(base(), tmp_path)) == []


def _package_of(size: int) -> bytes:
    text = json.dumps({"devDependencies": {"@microsoft/rayfin-cli": "^1.4.0"}}).encode()
    return text[:-1] + b" " * (size - len(text)) + b"}"


def test_a_package_json_of_exactly_1000000_bytes_is_read_and_one_byte_more_is_not(tmp_path):
    (tmp_path / "package.json").write_bytes(_package_of(1_000_000))
    assert ids(pf.check(base(), tmp_path)) == ["cli.v1"]
    (tmp_path / "package.json").write_bytes(_package_of(1_000_001))
    assert ids(pf.check(base(), tmp_path)) == []


def _site(tmp_path, size: int):
    site = tmp_path / "dist"
    site.mkdir(exist_ok=True)
    (site / "index.html").write_bytes(b"<html></html>")
    with open(site / "big.bin", "wb") as fh:
        fh.truncate(size - len(b"<html></html>"))
    return site


def test_a_site_of_exactly_100_mib_passes_and_one_byte_more_is_flagged(tmp_path):
    site = _site(tmp_path, MIB_100)
    assert pf.check(base(), tmp_path, "dist")["findings"] == []
    with open(site / "big.bin", "r+b") as fh:
        fh.truncate(MIB_100 - len(b"<html></html>") + 1)
    assert ids(pf.check(base(), tmp_path, "dist")) == ["hosting.too-large"]


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
def test_a_linked_folder_inside_the_site_isnt_counted(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    with open(outside / "big.bin", "wb") as fh:
        fh.truncate(MIB_100 + 1)
    root = tmp_path / "app"
    (root / "dist").mkdir(parents=True)
    os.symlink(outside, root / "dist" / "linked", target_is_directory=True)
    assert pf.check(base(), root, "dist")["findings"] == []
