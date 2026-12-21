"""Whether a folder is on a drive inside this PC (readiness.folder_on_this_pc, WR-449), for the warning
under Settings > SQL > Temp folder. Windows' drive type is a stand-in, so this runs on every OS."""

from __future__ import annotations

import pytest

from fabric_desktop import audit, readiness, server
from fabric_desktop.service import Service

FIXED, REMOVABLE, REMOTE, CDROM, RAMDISK, UNKNOWN, NO_ROOT = 3, 2, 4, 5, 6, 0, 1


def kinds(**by_letter):
    asked = []

    def drive_type(root):
        asked.append(root)
        return by_letter.get(root[0].upper(), FIXED)
    return drive_type, asked


@pytest.mark.parametrize("path", [r"\\files\team\spill", "//files/team/spill", r"\\?\UNC\files\team\spill",
                                  r"\\?\GLOBALROOT\Device\Mup\files\team\spill", "//?/globalroot/Device/Mup/files/x",
                                  r"\\.\GLOBALROOT\Device\Mup\files\team\spill", "//./GlobalRoot/Device/Mup/files/x",
                                  r"\??\GLOBALROOT\Device\Mup\files\team\spill"])
def test_a_share_in_any_form_is_away_without_asking_windows(path):
    drive_type, asked = kinds()
    assert readiness.folder_on_this_pc(path, drive_type) is False and asked == []


@pytest.mark.parametrize(("kind", "local"), [(FIXED, True), (REMOVABLE, False), (REMOTE, False), (CDROM, False),
                                              (RAMDISK, False), (UNKNOWN, None), (NO_ROOT, None)])
def test_a_drive_letter_goes_by_what_windows_says_it_is(kind, local):
    drive_type, asked = kinds(Z=kind)
    assert readiness.folder_on_this_pc(r"Z:\spill\runs", drive_type) is local
    assert asked == ["Z:\\"]


@pytest.mark.parametrize(("kind", "local"), [(REMOVABLE, False), (REMOTE, False), (FIXED, True)])
def test_a_drive_mounted_into_a_folder_goes_by_the_mounted_drive(kind, local):
    asked = []

    def drive_type(root):
        asked.append(root)
        return kind if root == "C:\\mnt\\usb\\" else FIXED
    assert readiness.folder_on_this_pc(r"C:\mnt\usb\spill", drive_type, lambda p: "C:\\mnt\\usb\\") is local
    assert asked == ["C:\\mnt\\usb\\"]
    assert readiness.folder_on_this_pc(r"C:\mnt\usb\spill", drive_type, lambda p: "C:\\mnt\\usb") is local


@pytest.mark.parametrize("found", ["\\\\files\\team\\", "\\\\?\\UNC\\files\\team\\", "\\\\?\\GLOBALROOT\\Device\\Mup\\x\\"])
def test_a_volume_root_on_a_share_is_away(found):
    drive_type, asked = kinds()
    assert readiness.folder_on_this_pc(r"C:\links\spill", drive_type, lambda p: found) is False and asked == []


@pytest.mark.parametrize("answer", [None, "", OSError("no"), ValueError("embedded null")])
def test_no_volume_root_falls_back_to_the_drive_letter(answer):
    drive_type, asked = kinds(D=REMOVABLE)

    def volume_root(path):
        if isinstance(answer, Exception):
            raise answer
        return answer
    assert readiness.folder_on_this_pc(r"D:\spill", drive_type, volume_root) is False and asked == ["D:\\"]


def test_the_long_path_form_of_a_local_folder_is_on_this_pc():
    drive_type, asked = kinds()
    assert readiness.folder_on_this_pc(r"\\?\D:\very\long\spill", drive_type) is True and asked == ["D:\\"]


@pytest.mark.parametrize("path", ["", "   ", "spill", r"spill\runs", "C:", "C:spill", "1:\\x", None])
def test_an_empty_relative_or_odd_path_warns_of_nothing(path):
    drive_type, asked = kinds()
    assert readiness.folder_on_this_pc(path, drive_type) is None and asked == []


def test_windows_failing_to_answer_warns_of_nothing():
    def broken(root):
        raise OSError("no")
    assert readiness.folder_on_this_pc(r"E:\x", broken) is None


def test_off_windows_a_drive_letter_is_not_judged(monkeypatch):
    monkeypatch.setattr(readiness.sys, "platform", "linux")
    assert readiness.folder_on_this_pc(r"Z:\spill") is None
    assert readiness.folder_on_this_pc(r"\\files\team") is False


def test_the_engine_call_answers_and_only_reads(monkeypatch):
    monkeypatch.setattr(readiness, "folder_on_this_pc", lambda text: text == r"C:\Temp")
    assert Service.folder_on_this_pc(None, r"C:\Temp") == {"local": True}
    assert Service.folder_on_this_pc(None, None) == {"local": False}
    assert "folder_on_this_pc" in server.METHODS
    assert "folder_on_this_pc" in audit.READ_ONLY
