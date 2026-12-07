"""Mutation batch 605: file_locks' Windows Security and protected-folder errors.

A re-score of batch 96 found three new survivors in the code added since: a new file in a folder that
Windows Security stops is named as blocked, both of Defender's codes (225 and 226) count as blocked,
and only a PermissionError with "Access is denied" (5) is named as a protected folder. No Windows needed:
the errors carry ``winerror`` as Windows' do.
"""

from __future__ import annotations

import pytest

from fabric_desktop import file_locks


def _error(kind: type[OSError], winerror: int) -> OSError:
    exc = kind(13 if kind is PermissionError else 22, "refused")  # OSError(13, ...) is a PermissionError
    exc.winerror = winerror  # type: ignore[attr-defined]
    return exc


def test_a_new_file_windows_security_stops_is_named_as_blocked(tmp_path):
    target = tmp_path / "Documents" / "sales.csv"
    err = file_locks.folder_error(_error(OSError, 225), target)
    assert err is not None and type(err) is OSError
    assert str(err) == ("sales.csv couldn't be saved because Windows Security blocked it. Check Protection "
                        "history in Windows Security, then try again.")
    assert err.winerror == 225 and err.path == str(target)


@pytest.mark.parametrize("winerror, blocked", [(224, False), (225, True), (226, True), (227, False)])
def test_both_defender_codes_and_no_other_are_blocked(winerror, blocked):
    assert file_locks.is_blocked(_error(OSError, winerror)) is blocked


def test_only_access_denied_as_a_permission_error_is_a_protected_folder(tmp_path):
    target = tmp_path / "Documents" / "sales.csv"
    assert file_locks.folder_error(_error(OSError, 5), target) is None          # not a PermissionError
    assert file_locks.folder_error(_error(PermissionError, 32), target) is None  # held, not denied
    err = file_locks.folder_error(_error(PermissionError, 5), target)
    assert err is not None and str(err).startswith("sales.csv couldn't be saved because Windows won't let "
                                                   "KratosForge write in Documents.")
