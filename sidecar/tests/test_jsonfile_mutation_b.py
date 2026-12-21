"""Shared JSON file paths (jsonfile.py) that the batch 657 re-score (docs/quality/mutation/batch-657.md)
showed no test checked: a damaged file's error is marked as one, and a path past Windows' limit on a PC
with long paths turned off is refused in words, by ``path_too_long`` and ``long_path_named``; and
``read_bytes`` gives the file (or its first bytes), waits out a file held for a moment with the same
backoff as ``replace``, and still refused names the file, or raises the error itself."""

from __future__ import annotations

import pytest

from fabric_desktop import file_locks, jsonfile, support_bundle
from tests.module_time import own_time

LONG = "C:/" + "a" * 300 + "/settings.json"


def _too_long() -> OSError:
    return OSError(36, "File name too long")  # ENAMETOOLONG, as win_paths checks it


@pytest.fixture
def long_paths_off(monkeypatch):
    monkeypatch.setattr(support_bundle, "long_paths_enabled", lambda: False)


def test_a_damaged_file_error_is_marked_as_one():
    exc = jsonfile.damaged("settings.json is cut off")
    assert type(exc) is ValueError
    assert str(exc) == "settings.json is cut off"
    assert exc.damaged_file is True


def test_a_path_past_the_limit_is_named_in_words(long_paths_off):
    exc = _too_long()
    refused = jsonfile.path_too_long(exc, LONG)
    assert isinstance(refused, OSError)
    assert refused.errno == 36
    assert "settings.json couldn't be saved" in str(refused)
    assert "past the 260" in str(refused)


def test_a_failure_that_is_not_an_os_error_is_not_a_long_path(long_paths_off):
    assert jsonfile.path_too_long(ValueError("nope"), LONG) is None


def test_long_path_named_raises_the_words_in_place_of_the_os_error(long_paths_off):
    exc = _too_long()
    with pytest.raises(OSError, match="couldn't be read, because its path is") as info:
        with jsonfile.long_path_named(LONG, "read"):
            raise exc
    assert info.value is not exc
    assert info.value.__cause__ is exc


def test_long_path_named_lets_another_os_error_through(long_paths_off):
    exc = PermissionError(13, "Access is denied")
    with pytest.raises(PermissionError) as info:
        with jsonfile.long_path_named(LONG):
            raise exc
    assert info.value is exc


# ---- read_bytes: the file's bytes, waiting out a file held for a moment


def test_read_bytes_gives_the_whole_file_or_its_first_bytes(tmp_path):
    f = tmp_path / "pic.png"
    f.write_bytes(b"\x89PNG\r\n\x00rest")
    assert jsonfile.read_bytes(f) == b"\x89PNG\r\n\x00rest"
    assert jsonfile.read_bytes(str(f), 4) == b"\x89PNG"
    assert jsonfile.read_bytes(f, 0) == b""


def _held_open(monkeypatch, refusals: int):
    """``open`` as jsonfile sees it: refused ``refusals`` times, then the real file."""
    real = open
    calls = []

    def fake(path, mode="r", *a, **k):
        calls.append(mode)
        if len(calls) <= refusals:
            raise PermissionError(13, "The process cannot access the file")
        return real(path, mode, *a, **k)

    monkeypatch.setattr(jsonfile, "open", fake, raising=False)
    waits: list[float] = []
    monkeypatch.setattr(own_time(monkeypatch, jsonfile), "sleep", waits.append)
    return calls, waits


def test_read_bytes_waits_out_a_file_held_for_a_moment(tmp_path, monkeypatch):
    f = tmp_path / "pic.png"
    f.write_bytes(b"data")
    calls, waits = _held_open(monkeypatch, 5)
    assert jsonfile.read_bytes(f) == b"data"
    assert calls == ["rb"] * 6
    assert waits == pytest.approx([0.05, 0.1, 0.2, 0.4, 0.8])


def test_read_bytes_still_refused_names_the_file(tmp_path, monkeypatch):
    f = tmp_path / "pic.png"
    f.write_bytes(b"data")
    calls, waits = _held_open(monkeypatch, 99)
    seen = []

    def explained(exc, path, doing="saved"):
        seen.append((type(exc), path, doing))
        return PermissionError("pic.png is open in another program")

    monkeypatch.setattr(file_locks, "locked_error", explained)
    with pytest.raises(PermissionError, match="^pic.png is open in another program$") as info:
        jsonfile.read_bytes(f)
    assert isinstance(info.value.__cause__, PermissionError)
    assert seen == [(PermissionError, f, "read")]
    assert len(calls) == 6 and len(waits) == 5


def test_read_bytes_still_refused_without_words_raises_the_error(tmp_path, monkeypatch):
    f = tmp_path / "pic.png"
    f.write_bytes(b"data")
    _held_open(monkeypatch, 99)
    monkeypatch.setattr(file_locks, "locked_error", lambda exc, path, doing="saved": None)
    with pytest.raises(PermissionError, match="cannot access the file"):
        jsonfile.read_bytes(f)
