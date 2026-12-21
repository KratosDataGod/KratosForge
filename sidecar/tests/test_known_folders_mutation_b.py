"""Tests that kill the known_folders.py mutants batch 674 found surviving (docs/quality/mutation/batch-674.md):
OneDrive's folders from its variables and the registry, which folder a path is in, and where the app
puts its own folders, spill files and exports. The registry is a fake: winreg is replaced in sys.modules
and the module's own ``sys`` is swapped, so the Windows branch runs on any OS."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from fabric_desktop import known_folders as K
from tests.module_time import own_module

HKCU = object()


class _Key:
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeWinreg:
    """``accounts``: {account name: UserFolder value}; None means no Accounts key. EnumKey refuses to be
    asked more than 20 times, so a loop that never moves on fails instead of filling memory."""

    HKEY_CURRENT_USER = HKCU

    def __init__(self, accounts):
        self.accounts = accounts
        self.asked = 0

    def OpenKey(self, parent, name):
        if parent is HKCU and self.accounts is None:
            raise FileNotFoundError(2, "The system cannot find the file specified")
        return _Key(name)

    def EnumKey(self, key, i):
        self.asked += 1
        if self.asked > 20:
            raise AssertionError("EnumKey asked again and again")
        names = list(self.accounts)
        if i >= len(names):
            raise OSError(259, "No more data is available")
        return names[i]

    def QueryValueEx(self, key, value_name):
        return self.accounts[key.name], 1


@pytest.fixture
def home(monkeypatch, tmp_path):
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    for name in K._ONEDRIVE_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(K, "sys", SimpleNamespace(platform="linux"))
    assert Path.home() == folder
    return folder


@pytest.fixture
def win(monkeypatch, home):
    monkeypatch.setattr(K, "sys", SimpleNamespace(platform="win32"))

    def use(reg):
        monkeypatch.setitem(sys.modules, "winreg", reg)
        return reg

    return use


# ---- the registry


def test_every_account_folder_is_read_from_the_first(win, tmp_path):
    win(FakeWinreg({"Personal": str(tmp_path / "A"), "Business1": str(tmp_path / "B")}))
    assert K._registry_onedrive() == [tmp_path / "A", tmp_path / "B"]


def test_a_relative_or_blank_or_non_text_folder_is_skipped(win, tmp_path):
    win(FakeWinreg({"Rel": "OneDrive", "Blank": "  ", "Num": 5, "Good": str(tmp_path / "G")}))
    assert K._registry_onedrive() == [tmp_path / "G"]


def test_no_accounts_key_is_an_empty_list(win):
    win(FakeWinreg(None))
    assert K._registry_onedrive() == []


def test_without_winreg_the_registry_gives_an_empty_list(win, monkeypatch):
    monkeypatch.setitem(sys.modules, "winreg", None)
    got = K._registry_onedrive()
    assert got == [] and isinstance(got, list)


def test_off_windows_the_registry_isnt_read(home, monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "winreg", FakeWinreg({"Personal": str(tmp_path / "A")}))
    got = K._registry_onedrive()
    assert got == [] and isinstance(got, list)


# ---- onedrive_roots


def test_an_absolute_variable_is_a_root_and_a_relative_one_isnt(home, monkeypatch, tmp_path):
    monkeypatch.setenv("OneDrive", "OneDrive")  # relative: would resolve against the start folder
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path / "Work"))
    assert K.onedrive_roots() == [tmp_path / "Work"]


def test_a_root_named_twice_is_listed_once(home, monkeypatch, tmp_path):
    monkeypatch.setenv("OneDrive", str(tmp_path / "Work"))
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path / "Work"))
    monkeypatch.setenv("OneDriveConsumer", str(tmp_path / "Mine"))
    assert K.onedrive_roots() == [tmp_path / "Work", tmp_path / "Mine"]


def test_roots_from_the_registry_join_the_variables(win, monkeypatch, tmp_path):
    monkeypatch.setenv("OneDrive", str(tmp_path / "Work"))
    win(FakeWinreg({"Personal": str(tmp_path / "Mine")}))
    assert K.onedrive_roots() == [tmp_path / "Work", tmp_path / "Mine"]


# ---- onedrive_root and in_onedrive


def test_a_root_itself_and_a_path_inside_it_are_in_it(home, monkeypatch, tmp_path):
    root = tmp_path / "Work"
    monkeypatch.setenv("OneDrive", str(root))
    assert K.onedrive_root(root) == root
    assert K.onedrive_root(root / "a" / "b.csv") == root
    assert K.in_onedrive(root / "a") is True


def test_a_sibling_whose_name_starts_like_the_root_isnt_in_it(home, monkeypatch, tmp_path):
    monkeypatch.setenv("OneDrive", str(tmp_path / "Work"))
    assert K.onedrive_root(tmp_path / "Workbench" / "x") is None
    assert K.onedrive_root(tmp_path / "Other") is None
    assert K.in_onedrive(tmp_path / "Other") is False


def test_a_profile_folder_named_like_onedrive_counts(home):
    assert K.onedrive_root(home / "OneDrive" / "Documents") == home / "OneDrive"
    assert K.onedrive_root(home / "onedrive") == home / "onedrive"
    assert K.onedrive_root(home / "OneDrive - Contoso" / "Documents") == home / "OneDrive - Contoso"


def test_other_profile_folders_and_the_profile_itself_dont(home):
    assert K.onedrive_root(home / "Documents" / "OneDrive") is None
    assert K.onedrive_root(home / "OneDriveStuff") is None
    assert K.onedrive_root(home / "Documents") is None
    assert K.onedrive_root(home) is None


# ---- where the app's own folders go


def test_local_folder_is_kratosforge_in_the_profile(home):
    assert K.local_folder() == home / "KratosForge"


def test_spill_folder_is_in_temp_unless_temp_is_in_onedrive(home, monkeypatch, tmp_path):
    temp = tmp_path / "temp"
    monkeypatch.setattr(own_module(monkeypatch, K, "tempfile"), "gettempdir", lambda: str(temp))
    assert K.spill_folder("run", "1") == temp / "kratosforge-local" / "run" / "1"
    monkeypatch.setenv("OneDrive", str(temp))
    assert K.spill_folder("run") == home / "KratosForge" / "Temp" / "kratosforge-local" / "run"


def test_exports_go_to_downloads_unless_it_is_in_onedrive(home, monkeypatch):
    assert K.export_folder() == home / "Downloads"
    monkeypatch.setenv("OneDrive", str(home / "Cloud"))
    monkeypatch.setattr(K, "downloads", lambda: home / "Cloud" / "Downloads")
    first = K.export_folder()  # KratosForge doesn't exist yet: made with its parents
    assert first == home / "KratosForge" / "Exports" and first.is_dir()
    assert K.export_folder() == first  # and again, once it does


def test_onedrive_refusal_says_where_and_what(home, monkeypatch, tmp_path):
    root = tmp_path / "Work"
    monkeypatch.setenv("OneDrive", str(root))
    assert K.onedrive_refusal(tmp_path / "Other", "a project") is None
    said = K.onedrive_refusal(root / "p", "a project")
    assert said is not None
    assert said.startswith(f"{root / 'p'} is in OneDrive ({root}), so a project can't be kept there.")
    assert said.endswith(f"such as {home / 'KratosForge'}.")
