"""Which program has a file open, when Windows refuses to replace it, and saying so plainly.

A save or export swaps a finished file into place (jsonfile.replace), which waits out a brief hold by a
virus scanner, the indexer or OneDrive. When a program keeps the file open (a CSV open in Excel), Windows
still refuses after the wait, with "The process cannot access the file because it is being used by
another process" (WinError 32) or "Access is denied" (5), and neither says which program. Windows'
Restart Manager does: ``holders`` asks it for the programs that have the file open, by name, and
``explain`` turns the refusal into a message that names them and the file.

It only reads: a Restart Manager session lists programs and is ended at once; nothing is closed or
restarted. Off Windows, or when Restart Manager can't say, there are no names and the message says
"another program". A leaf module: it imports nothing from the package.
"""

from __future__ import annotations

import ctypes
import logging
import os
import stat
import sys
from pathlib import Path, PureWindowsPath

_log = logging.getLogger(__name__)

# ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
_LOCKED_WINERRORS = frozenset({5, 32, 33})
_ERROR_MORE_DATA = 234
_CCH_RM_SESSION_KEY = 32
_CCH_RM_MAX_APP_NAME = 255
_CCH_RM_MAX_SVC_NAME = 63
_MAX_NAMED = 3
_ERROR_ACCESS_DENIED = 5
# ERROR_VIRUS_INFECTED, ERROR_VIRUS_DELETED: Windows Security (Defender) stopped the file as unsafe.
_BLOCKED_WINERRORS = frozenset({225, 226})
_LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x00000800  # load the DLL from System32 only, never the app folder
# ERROR_CLOUD_FILE_*: a OneDrive Files On-Demand placeholder (cloud-only file) that OneDrive couldn't
# fetch: OneDrive isn't running (362), the PC is offline, or the download was cut off or refused.
_CLOUD_WINERRORS = frozenset({362, 363, 364, 366, 367, 369, 370, 375, 379, 380, 382, 383, 389, 390, 391, 392,
                              393, 395, 396, 399, 404})
# Windows' own words (DuckDB passes these on without the code) and Rust's form of the code (delta-rs).
_CLOUD_TEXTS = ("cloud file provider", "the cloud operation", "cloud file metadata",
                *(f"(os error {code})" for code in sorted(_CLOUD_WINERRORS)))
# A network folder (\\server\share, or a mapped drive) that stopped answering: ERROR_REM_NOT_LIST,
# ERROR_BAD_NETPATH, ERROR_NETWORK_BUSY, ERROR_UNEXP_NET_ERR, ERROR_NETNAME_DELETED, ERROR_BAD_NET_NAME,
# ERROR_SEM_TIMEOUT, ERROR_NO_NETWORK, ERROR_NETWORK_UNREACHABLE, ERROR_HOST_UNREACHABLE,
# ERROR_CONNECTION_ABORTED. Counted only for an error that names a file: a socket can say 64 or 121 too.
_NETWORK_WINERRORS = frozenset({51, 53, 54, 59, 64, 67, 121, 1222, 1231, 1232, 1236})
# A drive that went away (a USB drive unplugged): ERROR_NOT_READY, ERROR_NO_SUCH_DEVICE,
# ERROR_DEVICE_HARDWARE_ERROR, ERROR_FILE_INVALID, ERROR_IO_DEVICE, ERROR_DEVICE_NOT_CONNECTED.
_REMOVED_WINERRORS = frozenset({21, 433, 483, 1006, 1117, 1167})
_CLOUD_ADVICE = "right-click it in File Explorer and choose Always keep on this device"
# How a message already given (by ``unavailable``) is recognized, so it isn't said twice.
_UNAVAILABLE_SAID = ("only in OneDrive and couldn't be downloaded", "because the network folder it's in",
                     "because the drive it's on")


def holders(path: str | os.PathLike[str]) -> list[str]:
    """The names of the programs that have ``path`` open, as Windows shows them (Excel's is "Microsoft
    Excel"), each once; empty off Windows or when Windows can't say."""
    if sys.platform != "win32":
        return []
    try:
        return _restart_manager_list(str(path))
    except (OSError, AttributeError, ValueError) as exc:
        _log.info("Couldn't ask Windows which program has %s open: %s", path, exc)
        return []


def _restart_manager_list(path: str) -> list[str]:
    if sys.platform != "win32":  # holders checks too; this lets mypy (on Linux) skip what follows
        return []
    from ctypes import wintypes

    class RM_UNIQUE_PROCESS(ctypes.Structure):  # noqa: N801 - Windows' name
        _fields_ = [("dwProcessId", wintypes.DWORD), ("ProcessStartTime", wintypes.FILETIME)]

    class RM_PROCESS_INFO(ctypes.Structure):  # noqa: N801 - Windows' name
        _fields_ = [("Process", RM_UNIQUE_PROCESS),
                    ("strAppName", ctypes.c_wchar * (_CCH_RM_MAX_APP_NAME + 1)),
                    ("strServiceShortName", ctypes.c_wchar * (_CCH_RM_MAX_SVC_NAME + 1)),
                    ("ApplicationType", ctypes.c_int),
                    ("AppStatus", wintypes.ULONG),
                    ("TSSessionId", wintypes.DWORD),
                    ("bRestartable", wintypes.BOOL)]

    rm = ctypes.WinDLL("rstrtmgr.dll", winmode=_LOAD_LIBRARY_SEARCH_SYSTEM32)
    session = wintypes.DWORD()
    key = ctypes.create_unicode_buffer(_CCH_RM_SESSION_KEY + 1)
    err = rm.RmStartSession(ctypes.byref(session), 0, key)
    if err:
        raise OSError(err, "RmStartSession failed")
    try:
        files = (wintypes.LPCWSTR * 1)(path)
        err = rm.RmRegisterResources(session, 1, files, 0, None, 0, None)
        if err:
            raise OSError(err, "RmRegisterResources failed")
        needed, count, reasons = wintypes.UINT(0), wintypes.UINT(0), wintypes.DWORD()
        infos = (RM_PROCESS_INFO * 1)()
        for _ in range(3):  # the list can grow between asking for its size and reading it
            count = wintypes.UINT(len(infos))
            err = rm.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), infos, ctypes.byref(reasons))
            if err != _ERROR_MORE_DATA:
                break
            infos = (RM_PROCESS_INFO * max(needed.value, 1))()
        if err:
            raise OSError(err, "RmGetList failed")
        names: list[str] = []
        for info in infos[:count.value]:
            name = info.strAppName.strip() or f"process {info.Process.dwProcessId}"
            if name not in names:
                names.append(name)
        return names
    finally:
        rm.RmEndSession(session)


def is_locked(exc: BaseException) -> bool:
    """Whether ``exc`` is Windows refusing a file because a program has it open."""
    return isinstance(exc, PermissionError) and getattr(exc, "winerror", None) in _LOCKED_WINERRORS


def is_blocked(exc: BaseException) -> bool:
    """Whether ``exc`` is Windows Security stopping the file (WinError 225 or 226)."""
    return isinstance(exc, OSError) and getattr(exc, "winerror", None) in _BLOCKED_WINERRORS


def _chain(exc: BaseException) -> list[BaseException]:
    seen: list[BaseException] = []
    cur: BaseException | None = exc
    while cur is not None and cur not in seen and len(seen) < 20:
        seen.append(cur)
        cur = cur.__cause__ or cur.__context__
    return seen


def unavailable(exc: BaseException, path: str | os.PathLike[str] | None = None, doing: str = "read",
                then: str = "then try again") -> str | None:
    """A plain message for a file Windows couldn't reach, naming it (``path``, or the file the error
    names): a OneDrive cloud-only file that couldn't be downloaded, a network folder that stopped
    answering, or a drive that was unplugged. ``then`` ends its next step ("then restart KratosForge" at
    start). None for any other failure, and for an error whose text already says so."""
    chain = _chain(exc)
    if any(said in str(e) for e in chain for said in _UNAVAILABLE_SAID):
        return None  # already said, in these words
    for e in chain:
        code = getattr(e, "winerror", None) if isinstance(e, OSError) else None
        target = path if path is not None else getattr(e, "filename", None)
        named = isinstance(target, (str, os.PathLike)) and bool(os.fspath(target))
        win = PureWindowsPath(os.fspath(target)) if named else None  # type: ignore[arg-type]
        name = (win.name or str(win)) if win is not None else "A file"
        if code in _CLOUD_WINERRORS or any(t in str(e).lower() for t in _CLOUD_TEXTS):
            return (f"{name} couldn't be {doing} because it's only in OneDrive and couldn't be downloaded. "
                    f"Check you're connected and OneDrive is running, or {_CLOUD_ADVICE}, {then}.")
        if win is None:
            continue
        where = win.anchor.rstrip("\\") or str(win.parent)
        if code in _NETWORK_WINERRORS:
            return (f"{name} couldn't be {doing} because the network folder it's in ({where}) stopped answering. "
                    f"Check you're connected to your organization's network (or VPN), {then}.")
        if code in _REMOVED_WINERRORS:
            return (f"{name} couldn't be {doing} because the drive it's on ({where}) isn't available. It "
                    f"may have been unplugged. Plug it back in, {then}.")
    return None


def is_unavailable(exc: BaseException) -> bool:
    """Whether ``exc``, or an error it was raised from, is a file out of reach (a OneDrive cloud-only file,
    a network folder or a drive gone) by its Windows code: Python reports a share that stopped answering
    (53, 67) as FileNotFoundError, which is not a file that isn't there."""
    codes = _CLOUD_WINERRORS | _NETWORK_WINERRORS | _REMOVED_WINERRORS
    return any(isinstance(e, OSError) and getattr(e, "winerror", None) in codes for e in _chain(exc))


def unavailable_error(exc: OSError, path: str | os.PathLike[str], doing: str = "read") -> OSError | None:
    """``unavailable``'s message as the error to raise in place of ``exc`` (see plain_error); None for
    any other failure."""
    return plain_error(exc, path, unavailable(exc, path, doing))


def _read_only(path: str | os.PathLike[str]) -> bool:
    """Whether ``path`` exists with the read-only attribute (Windows) or no write bit. The mode bits,
    not os.access, which says yes to an administrator or root whatever the attribute."""
    try:
        return not os.stat(path).st_mode & stat.S_IWRITE
    except OSError:
        return False


def explain(exc: BaseException, path: str | os.PathLike[str], doing: str = "saved") -> str | None:
    """A plain message for a file Windows wouldn't let this app replace: a program has it open (naming
    the file and, where Windows says, the program), it is read-only, Windows Security stopped it, or
    it is out of reach (``unavailable``: OneDrive, a network folder, an unplugged drive); None for any
    other failure."""
    name = Path(path).name
    away = unavailable(exc, path, doing)
    if away is not None:
        return away
    if is_blocked(exc):
        return (f"{name} couldn't be {doing} because Windows Security blocked it. Check Protection history "
                "in Windows Security, then try again.")
    if not is_locked(exc):
        return None
    found = holders(path)
    if len(found) == 1:
        return f"{name} couldn't be {doing} because it is open in {found[0]}. Close it there and try again."
    if found:
        named = ", ".join(found[:_MAX_NAMED]) + (f" and {len(found) - _MAX_NAMED} more" if len(found) > _MAX_NAMED
                                                 else "")
        return f"{name} couldn't be {doing} because it is open in {named}. Close it in each of them and try again."
    if getattr(exc, "winerror", None) == _ERROR_ACCESS_DENIED and _read_only(path):
        return f"{name} couldn't be {doing} because it is read-only. Clear Read-only in its Properties, then try again."
    if getattr(exc, "winerror", None) == _ERROR_ACCESS_DENIED:
        # "Access is denied" also comes from a read-only file or a folder this account can't change.
        return (f"{name} couldn't be {doing}. Another program may have it open, or this account can't change it. "
                "Close the file if it is open, check that it isn't read-only, and try again.")
    return (f"{name} couldn't be {doing} because another program has it open, such as Excel. Close the file "
            "there, or wait a moment, and try again.")


def locked_error(exc: OSError, path: str | os.PathLike[str], doing: str = "saved") -> OSError | None:
    """``explain``'s message as the error to raise, of the same kind as ``exc`` (PermissionError for a
    held or read-only file): its text is only the message (no "[WinError 32]" and no path after it), and
    it keeps ``errno`` and ``winerror`` for code that checks them, and the path as ``path``. None for any
    other failure."""
    return plain_error(exc, path, explain(exc, path, doing))


def folder_error(exc: OSError, path: str | os.PathLike[str], doing: str = "saved") -> OSError | None:
    """The error to raise when Windows refuses even a new file in ``path``'s folder (Access is denied):
    the folder is one this account or Controlled folder access won't let the app write in, or Windows
    Security stopped the new file. None for any other failure."""
    if is_blocked(exc):
        return locked_error(exc, path, doing)
    if not (isinstance(exc, PermissionError) and getattr(exc, "winerror", None) == _ERROR_ACCESS_DENIED):
        return None
    p = Path(path)
    return plain_error(exc, path, (
        f"{p.name} couldn't be {doing} because Windows won't let KratosForge write in {p.parent.name or p.parent}. "
        "If Controlled folder access is on in Windows Security, allow KratosForge there, or use another folder."))


def plain_error(exc: OSError, path: str | os.PathLike[str], plain: str | None) -> OSError | None:
    """``plain`` as the error to raise in place of ``exc``: of the same kind, its text only ``plain``,
    keeping ``errno`` and ``winerror`` and the path as ``path``. None when ``plain`` is None."""
    if plain is None:
        return None
    err = type(exc)(plain)
    err.errno = exc.errno
    err.winerror = getattr(exc, "winerror", None)  # type: ignore[attr-defined]  # set on Windows' errors only
    err.path = os.fspath(path)  # type: ignore[attr-defined]  # the file, for logs; not in the text
    return err
