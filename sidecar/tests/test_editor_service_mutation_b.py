"""Mutation batch 564: editor_service.py, re-scored with --kinds all. A folder that is only slashes and
backslashes, such as /\\, is a whole drive, on Windows and elsewhere: its path holds no folder name. A drive
letter has to be an ASCII letter, and a long path of only a drive letter and colon isn't on a drive."""

from __future__ import annotations

import ntpath
import posixpath

import pytest

from fabric_desktop import editor_service as es

WHOLE_DRIVE = ("Pair from a folder with notebooks in it, not a whole drive or no folder: "
               "open the notebooks folder or repository in VS Code first.")


@pytest.mark.parametrize("flavour", [posixpath, ntpath], ids=["posix", "windows"])
@pytest.mark.parametrize("folder", ["/\\", "/\\\\", "/"])
def test_a_folder_of_only_slashes_is_a_whole_drive(monkeypatch, flavour, folder):
    monkeypatch.setattr(es, "_path", flavour)
    assert es._is_root(folder) is True
    assert es._folder_problem(folder) == WHOLE_DRIVE


def _not_on_a_drive(folder):
    return (f"{folder} isn't a folder on a drive letter of this PC. Open the notebooks folder or repository in VS Code "
            "from its drive letter, such as C:, then pair again.")


@pytest.mark.parametrize("flavour", [posixpath, ntpath], ids=["posix", "windows"])
def test_a_drive_letter_has_to_be_an_ascii_letter(monkeypatch, flavour):
    monkeypatch.setattr(es, "_path", flavour)
    assert es._folder_problem("\u00c9:\\nb") == _not_on_a_drive("\u00c9:\\nb")
    assert es._folder_problem("C:\\nb") is None


def test_a_long_path_of_only_a_drive_letter_and_colon_is_not_on_a_drive(monkeypatch):
    """\\\\?\\C: is C: once its long-path prefix is taken off: two characters, no folder. Elsewhere than Windows
    it isn't seen as a root first, so the drive-letter check answers, and must not read past its end."""
    monkeypatch.setattr(es, "_path", posixpath)
    assert es._folder_problem("\\\\?\\C:") == _not_on_a_drive("\\\\?\\C:")
