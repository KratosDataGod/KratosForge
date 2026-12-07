"""companion/netprofile.py paths its first mutation run (batch 731, docs/quality/mutation/batch-731.md) found
untested: how Windows is asked (with a stand-in for subprocess.run, so nothing runs), that only Windows is
asked, a public category refused for any address, and malformed profile and address rows."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace
from typing import Any

import pytest

from fabric_desktop.companion import netprofile as np


def answer(profiles: Any, addresses: Any) -> str:
    return json.dumps({"profiles": profiles, "addresses": addresses})


WIFI = {"InterfaceIndex": 7, "InterfaceAlias": "Wi-Fi", "NetworkCategory": 1}
GOOD = {"InterfaceIndex": 7, "IPAddress": "192.168.1.20"}


def stand_in(monkeypatch: pytest.MonkeyPatch, returncode: int = 0, stdout: str = "") -> list:
    calls: list = []

    def run(args, **kw):
        calls.append((args, kw))
        return SimpleNamespace(returncode=returncode, stdout=stdout)

    monkeypatch.setattr(np.subprocess, "run", run)
    return calls


def test_windows_powershell_is_asked_quietly_with_a_time_limit(monkeypatch):
    calls = stand_in(monkeypatch, stdout="the answer")
    assert np._ask_windows() == "the answer"
    (args, kw), = calls
    assert args[0].endswith("powershell.exe") and args[1:] == [
        "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", np.SCRIPT]
    assert kw == {"capture_output": True, "text": True, "errors": "replace", "timeout": 15,
                  "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0), "check": False}


@pytest.mark.parametrize("code", [1, -1, 2])
def test_a_failed_powershell_run_gives_nothing(monkeypatch, code):
    stand_in(monkeypatch, returncode=code, stdout=answer([WIFI], [GOOD]))
    assert np._ask_windows() == ""


def test_on_windows_the_answer_is_read(monkeypatch):
    stand_in(monkeypatch, stdout=answer([WIFI], [GOOD]))
    monkeypatch.setattr(np.sys, "platform", "win32")
    assert [a.ip for a in np.snapshot()] == ["192.168.1.20"]


def test_off_windows_powershell_isnt_asked(monkeypatch):
    def run(*a, **k):
        raise AssertionError("asked Windows off Windows")

    monkeypatch.setattr(np.subprocess, "run", run)
    monkeypatch.setattr(np.sys, "platform", "linux")
    assert np.snapshot() == []


def test_a_category_that_isnt_allowed_refuses_a_private_address():
    assert np.qualifies("192.168.1.20", "Public", "Wi-Fi") is False
    assert np.qualifies("192.168.1.20", "Weird", "Wi-Fi") is False


def test_an_unknown_category_is_public_and_wins_on_a_shared_interface():
    assert np._category("Weird") == "Public" and np._category(None) == "Public"
    raw = answer([WIFI, {**WIFI, "NetworkCategory": "Weird"}], [GOOD])
    assert np.snapshot(ask=lambda: raw) == []


def test_profile_rows_that_arent_rows_with_a_whole_number_index_are_skipped():
    raw = answer(["junk", {"InterfaceIndex": "8", "InterfaceAlias": "Eth", "NetworkCategory": 1}, WIFI],
                 [GOOD, {"InterfaceIndex": "8", "IPAddress": "10.0.0.8"}])
    assert [a.ip for a in np.snapshot(ask=lambda: raw)] == ["192.168.1.20"]


def test_address_rows_that_arent_rows_with_text_are_skipped():
    raw = answer([WIFI], ["junk", {"InterfaceIndex": 7, "IPAddress": 5}, GOOD])
    assert [a.ip for a in np.snapshot(ask=lambda: raw)] == ["192.168.1.20"]
