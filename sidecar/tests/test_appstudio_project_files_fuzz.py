"""Fuzz the files of an App Studio project folder (appstudio/project.py) and the .zip it imports.

Each project file (kfapp.json, app.json, history.jsonl, a saved version) is replaced in turn by a seeded
mutation of its valid content (tests/settings_fuzz.py): torn, not UTF-8, a BOM, NUL bytes, the wrong
types, NaN, huge numbers, deep nesting, duplicate keys. Every project operation must then work or be
refused with ProjectError or SpecError, never raise anything else. An exported zip with damaged bytes,
odd member names (Windows device names, paths that leave the folder) or damaged files must be imported
or refused the same way, and never write outside the folder it was given."""

from __future__ import annotations

import io
import json
import random
import re
import zipfile
from pathlib import Path

import pytest

from fabric_desktop.appstudio import project as pj
from fabric_desktop.appstudio.spec import SpecError

from tests.settings_fuzz import mutations

REFUSED = (pj.ProjectError, SpecError)
CASES = 40


def _project(parent: Path) -> Path:
    folder = pj.create(parent, "Fuzz")
    spec = pj.open_project(folder)["spec"]
    pj.change(folder, [{"op": "set", "id": spec["id"], "field": "purpose", "value": "first"}])
    pj.save_version(folder, "one")
    pj.record_publish(folder, "done", "ws", "rep", "Fuzz")
    return folder


def _every_operation(folder: Path, out: Path, label: str) -> None:
    def attempt(fn):
        try:
            fn()
        except REFUSED as exc:
            assert str(exc), label

    attempt(lambda: pj.open_project(folder))
    attempt(lambda: pj.history(folder))
    attempt(lambda: pj.publish_history(folder))
    attempt(lambda: pj.versions(folder))
    attempt(lambda: pj.undo(folder))
    attempt(lambda: pj.redo(folder))
    attempt(lambda: pj.change(folder, [{"op": "set", "id": "app", "field": "purpose", "value": "second"}]))
    attempt(lambda: pj.save_version(folder))
    attempt(lambda: pj.restore_version(folder, 1))
    attempt(lambda: pj.save_as(folder, out / "copy", "Fuzz copy"))
    attempt(lambda: pj.save_as(folder, out / "clone", "Fuzz clone", clone=True))
    try:
        data = pj.export(folder)
    except REFUSED:
        return
    attempt(lambda: pj.import_(data, out / "imported"))


@pytest.mark.parametrize("name", [pj.META, pj.SPEC, pj.HISTORY, f"{pj.VERSIONS}/0001.json"])
def test_any_project_file_is_used_or_refused(tmp_path, name):
    good = _project(tmp_path / "base")
    raw = (good / name).read_bytes()
    lines = raw.splitlines()
    valid = json.loads(lines[0] if name == pj.HISTORY else raw)
    cases = list(mutations(valid, sum(map(ord, name)), CASES))
    if name == pj.HISTORY:  # the damaged entry between good ones, as an edit or a torn write leaves it
        cases = [(label, lines[0] + b"\n" + case + b"\n" + b"\n".join(lines[1:]) + b"\n") for label, case in cases]
    for n, (label, case) in enumerate(cases):
        work = tmp_path / str(n)
        folder = pj.create(work, "Fuzz")
        for f in good.rglob("*"):
            if f.is_file():
                (folder / f.relative_to(good)).parent.mkdir(parents=True, exist_ok=True)
                (folder / f.relative_to(good)).write_bytes(f.read_bytes())
        (folder / name).write_bytes(case)
        _every_operation(folder, work, f"{name} {label}")
        assert not (tmp_path.parent / "Fuzz.KFApp").exists()


def _zip(files: dict[str, bytes]) -> bytes:
    """The same bytes on every run: fixed member times."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(zipfile.ZipInfo(k, (2024, 1, 1, 0, 0, 0)), v, zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def _exported(tmp: Path) -> dict[str, bytes]:
    """An exported project's files, with its id and times fixed so every run fuzzes the same bytes."""
    with zipfile.ZipFile(io.BytesIO(pj.export(_project(tmp)))) as z:
        files = {i.filename: z.read(i) for i in z.infolist()}
    fixed = {}
    for name, raw in files.items():
        raw = re.sub(rb"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", b"0" * 8 + b"-0000" * 3 + b"-" + b"0" * 12, raw)
        fixed[name] = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", b"2024-01-01T00:00:00Z", raw)
    return fixed


def test_any_project_zip_is_imported_or_refused(tmp_path):
    files = _exported(tmp_path / "base")
    data = _zip(files)
    rnd = random.Random(5)
    cases: list[tuple[str, bytes]] = [("empty", b""), ("not a zip", b"PK\x03\x04" + b"\x00" * 64),
                                      ("cut", data[: len(data) // 2]), ("doubled", data + data)]
    for _ in range(80):
        raw = bytearray(data)
        for _ in range(rnd.randint(1, 6)):
            raw[rnd.randrange(len(raw))] = rnd.randrange(256)
        cases.append(("bytes", bytes(raw)))
    for odd in ("nul", "CON", "versions/con.json", "versions/NUL.json", "aux.json", "../app.json", "/app.json",
                "versions\\0002.json", "versions/../../x.json", "app.json\x00", "versions/0002.json/"):
        cases.append((f"member {odd!r}", _zip({**files, odd: b"{}"})))
    for name in (pj.SPEC, pj.HISTORY, "versions/0001.json"):
        valid = json.loads(files[name].splitlines()[0] if name == pj.HISTORY else files[name])
        for label, case in mutations(valid, 9, 40):
            cases.append((f"{name} {label}", _zip({**files, name: case})))
    for label, case in mutations(json.loads(files[pj.SPEC]), 10, 30):
        spec = _zip({**files, pj.SPEC: case})
        cases.append((f"spec {label}", spec))
    for n, (label, raw) in enumerate(cases):
        parent = tmp_path / "in" / str(n)
        try:
            dest = pj.import_(raw, parent)
        except REFUSED as exc:
            assert str(exc), label
            continue
        assert dest.parent == parent, label
        pj.open_project(dest)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["base", "in"]  # nothing was written beside them
    for n in (tmp_path / "in").iterdir():
        assert all(p.name.endswith(pj.SUFFIX) for p in n.iterdir()), n


@pytest.mark.parametrize("name", ["nul", "CON", "com1", "Lpt9", "aux", "prn"])
def test_windows_device_names_are_refused_as_folder_names(tmp_path, name):
    with pytest.raises(pj.ProjectError, match="Windows keeps for a device"):
        pj.create(tmp_path, name)


# ---- the cases the runs above found, each failing on main before its fix

def test_history_with_bytes_that_arent_utf8_or_a_deep_line_reads_the_good_entries(tmp_path):
    folder = _project(tmp_path)
    good = (folder / pj.HISTORY).read_bytes()
    for bad in (b"\xff\xfe{}", b"[" * 100_000):
        (folder / pj.HISTORY).write_bytes(good + bad + b"\n")
        assert len(pj.history(folder)) == 2
        pj.undo(folder)
        pj.redo(folder)
        (folder / pj.HISTORY).write_bytes(good)


def test_export_scans_a_history_that_isnt_utf8(tmp_path):
    folder = _project(tmp_path)
    (folder / pj.HISTORY).write_bytes((folder / pj.HISTORY).read_bytes() + b"\xff\n")
    with zipfile.ZipFile(io.BytesIO(pj.export(folder))) as z:
        assert z.read(pj.HISTORY).endswith(b"\xff\n")


def test_save_as_refuses_a_history_that_isnt_utf8_and_clone_still_works(tmp_path):
    folder = _project(tmp_path)
    (folder / pj.HISTORY).write_bytes((folder / pj.HISTORY).read_bytes() + b"\xff\n")
    with pytest.raises(pj.ProjectError, match="isn't UTF-8 text. Use Clone"):
        pj.save_as(folder, tmp_path / "copy", "Copy")
    assert pj.save_as(folder, tmp_path / "clone", "Clone", clone=True).is_dir()


@pytest.mark.parametrize("undo", [5, "abc", {"a": 1}, None])
def test_undo_lists_that_arent_lists_are_refused(tmp_path, undo):
    folder = _project(tmp_path)
    meta = json.loads((folder / pj.META).read_text())
    meta["undo"] = undo
    (folder / pj.META).write_text(json.dumps(meta))
    with pytest.raises(pj.ProjectError, match="kfapp.json isn't"):
        pj.undo(folder)


def test_a_zip_with_a_damaged_member_is_refused_by_name(tmp_path):
    data = bytearray(_zip(_exported(tmp_path / "base")))
    data[40] ^= 0xFF  # inside the first member's compressed bytes: its CRC no longer matches
    with pytest.raises(pj.ProjectError, match="damaged"):
        pj.import_(bytes(data), tmp_path / "in")


def test_a_zip_needing_a_newer_zip_version_is_refused_by_name(tmp_path):
    data = bytearray(_zip(_exported(tmp_path / "base")))
    data[data.find(b"PK\x01\x02") + 6] = 0x7F  # the central directory's "version needed to extract"
    with pytest.raises(pj.ProjectError, match="isn't an exported App Studio project"):
        pj.import_(bytes(data), tmp_path / "in")


@pytest.mark.parametrize("name", [pj.SPEC, pj.HISTORY, "versions/0001.json"])
def test_a_zip_with_deeply_nested_json_is_imported_or_refused(tmp_path, name):
    files = _exported(tmp_path / "base")
    try:
        pj.import_(_zip({**files, name: b"[" * 100_000}), tmp_path / "in")
    except pj.ProjectError as exc:
        assert name == pj.SPEC and "isn't valid JSON" in str(exc)
