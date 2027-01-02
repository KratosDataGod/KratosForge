"""The "Ready to work" checklist on Home (FD-136): can this PC do real work yet, and if not, what to do.

``checks`` only reads. ``write_test`` is the one check that writes: one small file in a folder of
its own in a lakehouse's Files area, read back and deleted, only when the person asks, and never
in a workspace whose name says it is production.
"""

from __future__ import annotations

import platform
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Callable

from . import win_paths

CHECK_FOLDER = "Files/_fabric_desktop_check"
CHECK_FILE = f"{CHECK_FOLDER}/write-test.txt"
_PROD = re.compile(r"(?i)(?<![a-z])(prod|prd|production)(?![a-z])")


def _check(key: str, title: str, status: str, text: str, fix: str = "", doc: str = "") -> dict[str, Any]:
    """status: ok, fail, warn (works but worth knowing), or wait (needs an earlier check first)."""
    return {"key": key, "title": title, "status": status, "text": text, "fix": fix, "doc": doc}


# How far this PC's clock may be from a server's before the list says so. Microsoft sign-in and
# Kerberos allow 5 minutes; past that, sign-in, certificates and schedules can go wrong.
CLOCK_SLACK_SECONDS = 5 * 60

# Free space below which the data folder's row warns: about what a new engine build needs to unpack
# beside the old one (disk_space.rs in the shell), with room for notebooks and local tables.
LOW_SPACE_BYTES = 2 * 1024 ** 3
_DRIVE_REMOTE = 4  # GetDriveTypeW: a mapped network drive


def checks(user: str | None, list_workspaces: Callable[[], list[dict[str, Any]]],
           list_capacities: Callable[[], list[dict[str, Any]]], settings: dict[str, Any],
           clock: Callable[[], dict[str, Any] | None] = lambda: None,
           folder: Path | None = None, local_folders: dict[str, str] | None = None) -> list[dict[str, Any]]:
    out = [_check("engine", "Local engine", "ok", f"Starts on this PC. Python {platform.python_version()}.")]
    if not user:
        out.append(_check("sign_in", "Signed in", "fail", "Not signed in, so Fabric can't be reached yet.",
                          "sign_in", "install.md#download-and-start"))
        out += [_check("fabric", "Fabric answers", "wait", "Checked once you sign in."),
                _check("capacity", "A workspace on a capacity", "wait", "Checked once you sign in.")]
    else:
        out.append(_check("sign_in", "Signed in", "ok", f"As {user}."))
        try:
            spaces = list_workspaces()
        except Exception as exc:  # noqa: BLE001 - said in the row, with the fix
            out.append(_check("fabric", "Fabric answers", "fail", f"Fabric didn't answer: {exc}",
                              "retry", "troubleshooting.md"))
            spaces = None
        if spaces is not None:
            n = len(spaces)
            out.append(_check("fabric", "Fabric answers", "ok" if n else "warn",
                              f"You can see {n} workspace{'s' if n != 1 else ''}." if n else
                              "You can't see any workspaces yet. Ask to be added to one, or create one.",
                              "" if n else "workspaces", "" if n else "user-guide.md#workspaces"))
            out.append(_capacity_check(spaces, list_capacities))
    out.append(_policy_check(settings))
    row = clock_check(clock())
    if row:
        out.append(row)
    if folder is not None:
        out.append(data_folder_check(folder))
    if local_folders is not None:
        out.append(onedrive_check(local_folders))
    return out


def onedrive_check(folders: dict[str, str]) -> dict[str, Any]:
    """Whether any folder the app keeps files in (``{what it holds: path}``) is in OneDrive, where OneDrive
    would upload the same files the app reads, writes and publishes to Fabric. Reads only."""
    from . import known_folders
    title = "Files kept out of OneDrive"
    found = [f"{what} ({path})" for what, path in folders.items() if path and known_folders.in_onedrive(path)]
    if not found:
        return _check("onedrive", title, "ok", "None of the folders KratosForge keeps files in are in OneDrive.")
    listed = found[0] if len(found) == 1 else f"{', '.join(found[:-1])} and {found[-1]}"
    return _check("onedrive", title, "warn",
                  f"These folders are in OneDrive: {listed}. OneDrive uploads the same files KratosForge reads and "
                  f"writes, and its sync can lock them. Move each to a folder on this PC outside OneDrive, such as "
                  f"{known_folders.local_folder()}, then open it from there.", "", "troubleshooting.md#files-in-onedrive")


def _on_network(folder: Path) -> bool:
    """Whether ``folder`` is on a share: a ``\\\\server\\share`` path, or a drive letter Windows maps to one."""
    text = win_paths.plain(str(folder))  # the long-path form of a folder on this PC is not a share
    if win_paths.is_share(text):
        return True
    if sys.platform != "win32" or len(text) < 2 or text[1] != ":":
        return False
    import ctypes
    try:
        return int(ctypes.windll.kernel32.GetDriveTypeW(f"{text[:2]}\\")) == _DRIVE_REMOTE
    except (OSError, AttributeError):
        return False


_DRIVE_FIXED = 3  # GetDriveTypeW: a drive inside this PC (2 removable, 4 network, 5 CD, 6 RAM disk)


def _drive_type(root: str) -> int:
    import ctypes
    return int(ctypes.windll.kernel32.GetDriveTypeW(root))  # type: ignore[attr-defined]  # Windows-only


# A GLOBALROOT device path in each of Windows' prefixes (\\?\, \\.\, and the NT form \??\): any of them may
# name \Device\Mup\server\share, a network share, so none is taken as a drive inside this PC.
_GLOBALROOT = ("\\\\?\\GLOBALROOT\\", "\\\\.\\GLOBALROOT\\", "\\??\\GLOBALROOT\\")


def _volume_root(path: str) -> str | None:
    """The root of the volume that holds ``path`` (GetVolumePathNameW): ``C:\\`` for most folders, but the
    mount folder itself (``C:\\mnt\\usb\\``) for a folder on a drive mounted into a folder. None if Windows
    can't say. The path needn't exist: Windows walks up to the part that does."""
    import ctypes
    from ctypes import wintypes
    get_root = ctypes.WinDLL("kernel32").GetVolumePathNameW  # type: ignore[attr-defined]  # its own handle, so these types are ours alone
    get_root.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    get_root.restype = wintypes.BOOL
    buf = ctypes.create_unicode_buffer(32768)
    if not get_root(path, buf, len(buf)):
        return None
    return buf.value or None


def folder_on_this_pc(text: str, drive_type: Callable[[str], int] | None = None,
                      volume_root: Callable[[str], str | None] | None = None) -> bool | None:
    """Whether the folder ``text`` names is on a drive inside this PC (WR-449): False for a share, in any
    form, or a drive letter Windows reports as removable, a network drive, a CD or a RAM disk; True for a
    fixed drive; None when it can't tell (an empty or relative path, a drive with no root, or not
    Windows), which warns of nothing. A drive mounted into a folder of a fixed drive (C:\\mnt\\usb) goes by
    what that mounted drive is, not C:. Reads only; the folder needn't exist."""
    raw = str(text or "").strip()
    if raw.replace("/", "\\").upper().startswith(_GLOBALROOT):
        return False  # a device path (\\?\GLOBALROOT\Device\Mup\server\share) may reach a share too
    text = win_paths.plain(raw)
    if not text:
        return None
    if win_paths.is_share(text):
        return False
    if len(text) < 3 or text[1] != ":" or text[2] not in "\\/" or not text[0].isalpha():
        return None
    if drive_type is None:
        if sys.platform != "win32":
            return None
        drive_type = _drive_type
        # Windows is asked for the mount folder only alongside its own drive types, so a caller (or test)
        # that passes drive_type gets the same answer on every PC.
        volume_root = volume_root or _volume_root
    root = f"{text[:2]}\\"
    try:
        found = volume_root(text) if volume_root is not None else None
    except (OSError, AttributeError, ValueError):
        found = None
    if found:
        if win_paths.is_share(found) or found.replace("/", "\\").upper().startswith(_GLOBALROOT):
            return False
        root = found if found.endswith(("\\", "/")) else found + "\\"
    try:
        kind = drive_type(root)
    except (OSError, AttributeError):
        return None
    if kind in (0, 1):  # unknown, or no such root
        return None
    return kind == _DRIVE_FIXED


def data_folder_check(folder: Path, free: Callable[[Path], int] = lambda p: shutil.disk_usage(p).free,
                      network: Callable[[Path], bool] = _on_network) -> dict[str, Any]:
    """The data folder row: where the app keeps notebooks, settings, the engine and local tables, and
    whether it has room and is on this PC. Reads only."""
    title = "Your data folder"
    where = str(folder)
    if network(folder):
        return _check("data_folder", title, "warn",
                      f"{where} is on a network share. Notebooks, local tables and the app's own stores are slower "
                      "there, and their file locks can fail. Ask IT to keep %LOCALAPPDATA% on this PC (an FSLogix "
                      "profile container counts as on this PC).", "", "enterprise-install.md#virtual-desktops-and-shared-pcs")
    try:
        left = free(folder)
    except OSError:
        return _check("data_folder", title, "ok", f"{where}.")
    gb = left / 1024 ** 3
    if left < LOW_SPACE_BYTES:
        return _check("data_folder", title, "warn",
                      f"Only {gb:.1f} GB is free on the drive that holds {where}. A new engine build needs about "
                      "1.5 GB, and notebooks and local tables need room too. Free some space; on a shared or "
                      "virtual desktop, ask IT to make your profile disk bigger.",
                      "", "enterprise-install.md#virtual-desktops-and-shared-pcs")
    return _check("data_folder", title, "ok", f"{where}, with {gb:.0f} GB free.")


def clock_check(offset: dict[str, Any] | None) -> dict[str, Any] | None:
    """The PC clock row, from http_session.clock_offset(); None before any server has answered."""
    if not offset or not isinstance(offset.get("seconds"), (int, float)):
        return None
    seconds, host = offset["seconds"], offset.get("host") or "the server"
    if abs(seconds) <= CLOCK_SLACK_SECONDS:
        return _check("clock", "This PC's clock", "ok", f"Within 5 minutes of {host}'s.")
    minutes = round(abs(seconds) / 60)
    span = f"{minutes} minutes" if minutes < 120 else f"{round(minutes / 60)} hours"
    return _check("clock", "This PC's clock", "warn",
                  f"This PC's clock is {span} {'ahead of' if seconds > 0 else 'behind'} {host}'s. Sign-in, HTTPS "
                  "certificates, schedules and audit times use it, so they can fail or be wrong. Turn on Set time "
                  "automatically (Settings > Time & language > Date & time), or ask IT to check the PC's time source.",
                  "", "troubleshooting.md#this-pcs-clock-is-wrong")


def _capacity_check(spaces: list[dict[str, Any]], list_capacities: Callable[[], list[dict[str, Any]]]) -> dict[str, Any]:
    on_capacity = [w for w in spaces if w.get("capacityId")]
    if not on_capacity:
        return _check("capacity", "A workspace on a capacity", "fail",
                      f"None of your {len(spaces)} workspaces is on a Fabric capacity, so you can't create a lakehouse "
                      "yet. Notebooks and SQL on this PC still work.", "capacity", "azure-setup.md#5-plan-workspaces-and-capacity")
    try:
        active = {c.get("id", "").lower() for c in list_capacities() if c.get("state") == "Active"}
    except Exception:  # noqa: BLE001 - reading capacities needs a scope some tenants don't grant
        return _check("capacity", "A workspace on a capacity", "ok",
                      f"{len(on_capacity)} of your workspaces are on a capacity. Whether it is running isn't visible "
                      "to your sign-in.")
    running = [w for w in on_capacity if str(w["capacityId"]).lower() in active]
    if running:
        return _check("capacity", "A workspace on a capacity", "ok",
                      f"{len(running)} of your workspaces are on a running capacity.")
    return _check("capacity", "A workspace on a capacity", "fail",
                  "Your workspaces' capacities are paused or not running, so Fabric work can't start.",
                  "capacity", "azure-setup.md#5-plan-workspaces-and-capacity")


def _policy_check(settings: dict[str, Any]) -> dict[str, Any]:
    fixed = [k for k, v in settings.items() if isinstance(v, dict) and v.get("source") == "policy"]
    problems = settings.get("policy_problems") or []
    if problems:
        return _check("policy", "Your organization's settings", "warn",
                      f"Check the policy file: {'; '.join(problems)}", "settings", "azure-setup.md#4-push-settings-to-everyone")
    text = (f"Your organization sets {', '.join(sorted(fixed))}." if fixed
            else "No organization policy on this PC; you choose your own settings.")
    return _check("policy", "Your organization's settings", "ok", text)


def write_test_refusal(workspace_name: str) -> str | None:
    if _PROD.search(workspace_name or ""):
        return f"{workspace_name} looks like a production workspace, so the test doesn't write there. Pick a Dev or Test one."
    return None


def write_test(store: Any, workspace_id: str, lakehouse_id: str, workspace_name: str) -> dict[str, Any]:
    """Write one small file, read it back, delete the folder. ``store`` is a ``FileStore``."""
    refusal = write_test_refusal(workspace_name)
    if refusal:
        raise PermissionError(refusal)
    body = f"KratosForge write test {int(time.time())}\n".encode()
    started = time.monotonic()
    try:
        store.upload(workspace_id, lakehouse_id, CHECK_FILE, body)
        back = store.read_bytes(workspace_id, lakehouse_id, CHECK_FILE)
    finally:
        store.delete(workspace_id, lakehouse_id, CHECK_FOLDER)
    if back != body:
        return _check("write", "Writing to OneLake", "fail", "The file written didn't read back the same.",
                      "retry", "troubleshooting.md")
    return _check("write", "Writing to OneLake", "ok",
                  f"Wrote, read and deleted a test file in {time.monotonic() - started:.1f} s.")
