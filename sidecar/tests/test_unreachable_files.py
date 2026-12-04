"""A file Windows can't reach says why in plain words, naming the file: a OneDrive cloud-only file that
couldn't be downloaded, a network folder that stopped answering, or a drive that was unplugged.

OneDrive Files On-Demand leaves cloud-only placeholders; reading one makes OneDrive download it, and
offline (or with OneDrive not running) Windows refuses with an ERROR_CLOUD_FILE_* code (362...404).
A \\\\server\\share or mapped drive that drops gives 53, 59, 64, 67, 121 or 1231; a USB drive pulled out
gives 21, 433, 1006 or 1117. Before, each showed as a raw "[WinError 362] ...". These simulate
Windows' errors with ``winerror`` set; real OneDrive, shares and USB drives on a pilot PC are UNVERIFIED.
"""

from __future__ import annotations

import builtins
import json
import os

import pytest

from fabric_desktop import file_locks, jsonfile, server
from tests.module_time import own_module

CLOUD = (362, 363, 364, 366, 367, 369, 370, 375, 379, 380, 382, 383, 389, 390, 391, 392, 393, 395, 396, 399, 404)
NETWORK = (51, 53, 54, 59, 64, 67, 121, 1222, 1231, 1232, 1236)
REMOVED = (21, 433, 483, 1006, 1117, 1167)


def _winerror(code: int, text: str = "Windows refused", filename: str | None = None,
              kind: type[OSError] = OSError) -> OSError:
    exc = kind(22, text, filename) if filename else kind(22, text)
    exc.winerror = code  # type: ignore[attr-defined]  # what Python sets on Windows
    return exc


CLOUD_SALES = ("sales.csv couldn't be read because it is only in OneDrive and couldn't be downloaded. Check "
               "you're connected and OneDrive is running, or right-click it in File Explorer and choose Always "
               "keep on this device, then try again.")


@pytest.mark.parametrize("code", CLOUD)
def test_a_cloud_only_file_says_onedrive_couldnt_download_it(code):
    path = "C:\\Users\\a\\OneDrive - Contoso\\data\\sales.csv"
    assert file_locks.unavailable(_winerror(code), path) == CLOUD_SALES
    assert file_locks.unavailable(_winerror(code, filename=path)) == CLOUD_SALES  # the file the error names


def test_duckdb_and_delta_rs_wording_counts_too():
    duck = RuntimeError('IO Error: Cannot open file "C:\\x\\sales.csv": The cloud file provider is not running.')
    rust = OSError("Generic LocalFileSystem error: Unable to open file C:\\x\\part-0.parquet (os error 362)")
    for exc in (duck, rust):
        text = file_locks.unavailable(exc, doing="opened") or ""
        assert text.startswith("A file couldn't be opened because it is only in OneDrive"), text


@pytest.mark.parametrize("code", NETWORK)
def test_a_network_folder_that_stopped_answering_names_the_share(code):
    path = "\\\\fileserver\\finance\\q3\\sales.csv"
    assert file_locks.unavailable(_winerror(code), path, "saved") == (
        "sales.csv couldn't be saved because the network folder it is in (\\\\fileserver\\finance) stopped "
        "answering. Check you're connected to your organization's network (or VPN), then try again.")
    assert "(Z:)" in (file_locks.unavailable(_winerror(code, filename="Z:\\q3\\sales.csv")) or "")


def test_a_dropped_connection_that_names_no_file_isnt_called_a_network_folder():
    # A socket says 64 or 121 too (asyncio on Windows): that is not a file, so it isn't explained here.
    assert file_locks.unavailable(_winerror(64, "The specified network name is no longer available")) is None


@pytest.mark.parametrize("code", REMOVED)
def test_an_unplugged_drive_names_the_drive(code):
    assert file_locks.unavailable(_winerror(code), "E:\\exports\\sales.csv", "saved") == (
        "sales.csv couldn't be saved because the drive it is on (E:) isn't available; it may have been "
        "unplugged. Plug it back in, then try again.")


def test_other_failures_and_messages_already_given_arent_explained():
    for code in (2, 3, 5, 32, 112, 225):
        assert file_locks.unavailable(_winerror(code), "C:\\x\\sales.csv") is None
    assert file_locks.unavailable(OSError(28, "No space left on device"), "C:\\x\\sales.csv") is None
    assert file_locks.unavailable(OSError(CLOUD_SALES), "C:\\x\\sales.csv") is None
    # The reason is found in the error a wrapper was raised from too.
    try:
        try:
            raise _winerror(1231, filename="\\\\srv\\share\\a.json")
        except OSError as inner:
            raise RuntimeError("load failed") from inner
    except RuntimeError as outer:
        assert "(\\\\srv\\share) stopped answering" in (file_locks.unavailable(outer) or "")


def test_reading_a_cloud_only_file_says_so_plainly(tmp_path, monkeypatch):
    path = tmp_path / "sales.csv"
    path.write_text("a\n", encoding="utf-8")
    real_open = builtins.open

    def offline(file, *a, **k):
        if os.fspath(file) == os.fspath(path):
            raise _winerror(362, "The cloud file provider is not running", os.fspath(path))
        return real_open(file, *a, **k)

    def offline_text(self, *a, **k):
        raise _winerror(362, "The cloud file provider is not running", os.fspath(self))

    monkeypatch.setattr(builtins, "open", offline)
    monkeypatch.setattr(jsonfile.Path, "read_text", offline_text)
    for read in (jsonfile.read_bytes, jsonfile.read_text):
        with pytest.raises(OSError) as raised:
            read(path)
        assert str(raised.value) == CLOUD_SALES
        assert raised.value.winerror == 362  # type: ignore[attr-defined]  # kept for code that checks it
        assert raised.value.path == os.fspath(path)  # type: ignore[attr-defined]


def test_a_share_dropping_mid_save_says_so_and_leaves_the_file_as_it_was(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    jsonfile.write_json(path, {"old": 1})

    def dropped(src, dst):
        raise _winerror(64, "The specified network name is no longer available", os.fspath(src))

    def gone(self, missing_ok=False):  # the temporary file can't be removed either: the share is gone
        raise _winerror(64, "The specified network name is no longer available", os.fspath(self))

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(own_module(patch, jsonfile, "os"), "replace", dropped)
        patch.setattr(jsonfile.Path, "unlink", gone)
        with pytest.raises(OSError) as raised:
            jsonfile.write_json(path, {"new": 2})
    assert str(raised.value).startswith("settings.json couldn't be saved because the network folder it is in (")
    assert str(raised.value).endswith("stopped answering. Check you're connected to your organization's network "
                                      "(or VPN), then try again.")
    assert json.loads(path.read_text(encoding="utf-8")) == {"old": 1}


def test_a_drive_unplugged_while_writing_says_so(tmp_path, monkeypatch):
    path = tmp_path / "out.json"

    def pulled(fd):
        raise _winerror(1117, "The request could not be performed because of an I/O device error")

    monkeypatch.setattr(own_module(monkeypatch, jsonfile, "os"), "fsync", pulled)
    with pytest.raises(OSError) as raised:
        jsonfile.write_text(path, "{}")
    assert str(raised.value).startswith("out.json couldn't be saved because the drive it is on (")
    assert "may have been unplugged. Plug it back in, then try again." in str(raised.value)
    assert not path.exists() and not list(tmp_path.glob("*.tmp"))


def test_an_rpc_call_reading_a_cloud_only_source_file_gets_the_line(monkeypatch, tmp_path):
    source = "C:\\Users\\a\\OneDrive - Contoso\\data\\sales.csv"

    class Offline:
        def environment(self):
            raise _winerror(362, "The cloud file provider is not running", source)

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    reply = server.handle(Offline(), json.dumps({"id": 1, "method": "environment", "params": {}}))  # type: ignore[arg-type]
    assert reply["error"].startswith("sales.csv couldn't be opened because it is only in OneDrive and couldn't be "
                                     "downloaded. Check you're connected and OneDrive is running")
    assert "The cloud file provider is not running" in reply["error"]  # Windows' own words stay, after the line


def test_an_rpc_call_whose_error_already_says_it_isnt_told_twice(monkeypatch, tmp_path):
    class Said:
        def environment(self):
            raise file_locks.unavailable_error(_winerror(362), "C:\\x\\sales.csv")  # type: ignore[misc]

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    reply = server.handle(Said(), json.dumps({"id": 1, "method": "environment", "params": {}}))  # type: ignore[arg-type]
    assert reply["error"] == f"OSError: {CLOUD_SALES}"


def test_a_temporary_file_that_cant_be_removed_doesnt_hide_why_the_write_failed(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"

    def full(fd):
        raise _winerror(112, "There is not enough space on the disk")

    def gone(self, missing_ok=False):
        raise _winerror(59, "An unexpected network error occurred", os.fspath(self))

    monkeypatch.setattr(own_module(monkeypatch, jsonfile, "os"), "fsync", full)
    monkeypatch.setattr(jsonfile.Path, "unlink", gone)
    with pytest.raises(OSError) as raised:
        jsonfile.write_text(path, "{}")
    assert raised.value.winerror == 112  # type: ignore[attr-defined]  # the write's own error, not the cleanup's
