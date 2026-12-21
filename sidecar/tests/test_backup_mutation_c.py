"""Mutation batch 754, a re-score of backup.py (batches 4, 151 and 514): this PC's keys folder and a file
that only shares its name, a backup whose files would be written over each other's staging names or folders,
an error while planning a restore that isn't one restore can name, the audit entry count when it isn't
known, and a restore that couldn't put a file back. See docs/quality/mutation/batch-754.md."""

from __future__ import annotations

import errno
import hashlib
import json
import zipfile
from pathlib import Path, PurePosixPath

import pytest

from fabric_desktop import backup


def _entry(name: str, data: bytes) -> dict:
    return {"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _crafted(path: Path, names: list[str]) -> Path:
    members = {name: name.encode("utf-8") for name in names}
    manifest = {"schema": backup.SCHEMA, "created": "2026-12-06T12:00:00+00:00",
                "files": [_entry(n, d) for n, d in members.items()], "cleaned": [], "not_included": [],
                "not_restored": []}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
        z.writestr(backup.MANIFEST, json.dumps(manifest))
    return path


# ---- keys


def test_the_keys_folder_is_never_backed_up_but_a_file_named_keys_is():
    assert backup._skipped(PurePosixPath("keys/pc.key")) == backup.KEYS_REASON
    assert backup._skipped(PurePosixPath("keys")) is None


# ---- staging names


def _clash(problems: list[str], name: str) -> bool:
    return any(p.startswith(f"{name} can't be restored, because another file in this backup") for p in problems)


def test_a_file_named_as_another_ones_staging_name_is_refused(tmp_path):
    _, problems = backup.validate(_crafted(tmp_path / "b.zip", ["app/a.txt", "app/a.txt.restoring"]))
    assert _clash(problems, "app/a.txt")


def test_a_file_where_another_ones_folder_goes_is_refused(tmp_path):
    _, problems = backup.validate(_crafted(tmp_path / "b.zip", ["app/a", "app/a/b.txt"]))
    assert _clash(problems, "app/a/b.txt")


def test_files_in_their_own_places_are_not_refused(tmp_path):
    _, problems = backup.validate(_crafted(tmp_path / "b.zip", ["app/a.txt", "app/b/c.txt"]))
    assert problems == []


# ---- planning a restore


def test_an_error_while_planning_that_the_restore_cant_name_is_raised_as_it_is(tmp_path, monkeypatch):
    zip_path = _crafted(tmp_path / "b.zip", ["app/a.txt"])
    calls = []

    def too_long(path):
        calls.append(path)
        if len(calls) == 1:
            raise PermissionError(errno.EACCES, "Access is denied", str(path))
        return False

    monkeypatch.setattr(backup, "_too_long", too_long)
    with pytest.raises(PermissionError, match="Access is denied"):
        backup.restore(zip_path, tmp_path / "data")


# ---- describe


def test_the_audit_entry_count_is_zero_when_it_isnt_known():
    text = backup.describe({"files": [], "applied": True, "created": "2026-12-06T12:00:00+00:00", "cleaned": [],
                            "not_restored": [{"path": "app/audit/2026.jsonl", "reason": backup.AUDIT_REASON}]})
    assert "the backup's app/audit/ (0 audit entries) aren't restored" in text


# ---- putting files back


def test_a_restore_that_couldnt_put_a_file_back_says_so(tmp_path):
    dest = tmp_path / "a.txt"
    dest.write_bytes(b"from the backup")
    missing = tmp_path / "restore-safety" / "a.txt"  # its copy is gone, so it can't be put back
    assert backup._put_back([(dest, missing, [])], []) is False
    assert dest.read_bytes() == b"from the backup"


def test_a_restore_that_put_every_file_back_says_so(tmp_path):
    dest, keep = tmp_path / "a.txt", tmp_path / "keep.txt"
    dest.write_bytes(b"from the backup")
    keep.write_bytes(b"as it was")
    assert backup._put_back([(dest, keep, [])], []) is True
    assert dest.read_bytes() == b"as it was"
