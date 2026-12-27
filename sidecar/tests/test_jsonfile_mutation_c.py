"""``jsonfile.rename`` (#3906, WR-696) from a targeted mutation run (docs/quality/mutation/batch-834.md):
a rename Windows still refuses after the waits raises the plain error that names the file, with the
first error as its cause, rather than returning as if the rename had happened; a failure that is not
a refusal but has plain words is raised at once, in those words."""

from __future__ import annotations

from pathlib import Path

import pytest

from fabric_desktop import file_locks, jsonfile
from tests.module_time import own_time


def _refused(monkeypatch, exc: OSError) -> list[int]:
    calls: list[int] = []

    def refuse(self, target):
        calls.append(1)
        raise exc

    monkeypatch.setattr(Path, "rename", refuse)
    return calls


def test_rename_still_refused_raises_the_plain_error_naming_the_file(tmp_path, monkeypatch):
    src = tmp_path / "Report.ipynb"
    src.write_text("{}")
    waits: list[float] = []
    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", waits.append)
    seen = []
    plain = PermissionError("Report.ipynb couldn't be saved because it is open in Defender.")

    def explained(exc, path, doing="saved"):
        seen.append((type(exc), path))
        return plain

    monkeypatch.setattr(file_locks, "locked_error", explained)
    calls = _refused(monkeypatch, PermissionError(13, "being used by another process"))
    with pytest.raises(PermissionError) as info:
        jsonfile.rename(src, tmp_path / "Sales.ipynb")
    assert info.value is plain
    assert isinstance(info.value.__cause__, PermissionError) and info.value.__cause__.errno == 13
    assert len(calls) == jsonfile.REPLACE_ATTEMPTS and len(waits) == jsonfile.REPLACE_ATTEMPTS - 1
    assert seen == [(PermissionError, src)], "only the last refusal is explained"


def test_rename_failure_with_plain_words_is_raised_at_once_in_them(tmp_path, monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", waits.append)
    plain = OSError("Report.ipynb couldn't be saved because OneDrive can't reach it.")
    monkeypatch.setattr(file_locks, "locked_error", lambda exc, path, doing="saved": plain)
    calls = _refused(monkeypatch, OSError(5, "I/O error"))
    with pytest.raises(OSError) as info:
        jsonfile.rename(tmp_path / "Report.ipynb", tmp_path / "Sales.ipynb")
    assert info.value is plain and info.value.__cause__.errno == 5
    assert len(calls) == 1 and waits == []
