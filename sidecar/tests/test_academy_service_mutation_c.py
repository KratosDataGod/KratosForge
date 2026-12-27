"""Mutation batch 758: a re-score of academy_service.py (docs/quality/mutation/batch-758.md): the readiness
report's export tries 999 file names in Downloads and then refuses by name; it never writes over one."""

from __future__ import annotations

import datetime as real_dt
import types
from pathlib import Path

import pytest

from fabric_desktop import academy_service, known_folders
from fabric_desktop.academy_service import AcademyMixin

PACK = "dp-700"


class _Svc(AcademyMixin):
    def __init__(self, root):
        self.root = root

    def _profile_path(self):
        return self.root / "profile.json"


@pytest.fixture
def downloads(tmp_path, monkeypatch):
    folder = tmp_path / "Downloads"
    folder.mkdir()
    monkeypatch.setattr(known_folders, "export_folder", lambda: folder)
    day = types.SimpleNamespace(today=lambda: real_dt.date(2026, 12, 6))
    monkeypatch.setattr(academy_service, "dt", types.SimpleNamespace(date=day))
    return folder


def _taken(folder, upto):
    base = "DP-700 readiness 2026-12-06"
    for n in range(1, upto + 1):
        name = f"{base}.md" if n == 1 else f"{base} ({n}).md"
        (folder / name).write_bytes(b"kept\n")


def test_the_999th_name_is_the_last_one_tried(downloads, tmp_path):
    _taken(downloads, 998)
    out = _Svc(tmp_path).academy_readiness_export(PACK)
    assert out["path"].endswith("DP-700 readiness 2026-12-06 (999).md")


def test_with_999_names_taken_the_export_is_refused_and_nothing_is_replaced(downloads, tmp_path):
    _taken(downloads, 999)
    with pytest.raises(ValueError, match="Couldn't find a free file name in Downloads for the report"):
        _Svc(tmp_path).academy_readiness_export(PACK)
    assert len(list(downloads.iterdir())) == 999
    assert (downloads / "DP-700 readiness 2026-12-06.md").read_bytes() == b"kept\n"


def test_the_report_is_titled_with_the_certification_and_written_into_a_new_folder(tmp_path, monkeypatch):
    folder = tmp_path / "home" / "Downloads"
    monkeypatch.setattr(known_folders, "export_folder", lambda: folder)
    out = _Svc(tmp_path).academy_readiness_export(PACK)
    assert out["path"].startswith(str(folder / "DP-700 readiness ")) and folder.is_dir()
    text = Path(out["path"]).read_text(encoding="utf-8")
    assert text.startswith("# Implementing Data Engineering Solutions Using Microsoft Fabric: ")
