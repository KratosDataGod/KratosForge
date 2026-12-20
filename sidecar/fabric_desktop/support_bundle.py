"""A support bundle (FD-138): what someone helping you needs, with nothing they shouldn't see.

``fabric-desktop support-bundle`` writes ``fabric-desktop-support-<time>.zip`` holding:

    about.json      app and engine build, Python, operating system, where each setting comes from,
                    and the policy file's state (the setting names it sets, never their values), its
                    SHA-256 and when this PC last saw it change
    sidecar.log     the last lines of the engine's log
    sidecar.prev.log  the last lines of the run before, when there was one (a crash's log survives the restart)
    app-crash.log   the app's own crashes (a panic: when, which build, where), when there were any
    agent.log       the last lines of the headless agent's log, on a server with an agent
    agent-crash.log the agent's native crashes (where each happened, by file and function) and its starts,
                    when it has a crash
    engine-crash.log  the same for the desktop engine (and engine-crash.prev.log, set aside past 1 MB).
                    In these, only each start's last fault report is in full; faults the process ran
                    on after are counted
    CONTENTS.txt    what is in the zip and what was taken out

Every file passes through :func:`redact.for_support` (no tokens, keys, passwords, email
addresses, the tenant's onmicrosoft.com and SharePoint names, the organization on OneDrive folders, user names in paths or ids). No table data, notebook contents or token cache is read.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__, app_settings, jsonfile, policy_watch, secret_redaction, win_paths
from .redact import for_support, secret_key

log = logging.getLogger(__name__)

LOG_LINES = 2000

# What a bundle keeps on purpose, and where it should go. Settings shows the same sentence (BUNDLE_KEPT in
# app/ui/settings.js); test_support_bundle_save.py keeps the two in step.
KEPT = ("Workspace, lakehouse, warehouse, table and notebook names, and the SQL that ran. "
        "Send the bundle to your IT or support contact, not to a public forum or GitHub issue.")


def _wrap(text: str) -> list[str]:
    import textwrap
    return textwrap.wrap(text, 100)


def _data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "FabricDesktop"


TAIL_BYTES = 4 * 1024 * 1024  # LOG_LINES of even long lines; a log of any size costs no more to read


def _tail(path: Path, lines: int = LOG_LINES, max_bytes: int = TAIL_BYTES) -> str | None:
    """The last ``lines`` lines, reading only the file's last ``max_bytes``. A UTF-16 file (one with its
    byte order mark) is read as UTF-16, and any NUL left over is dropped: redaction matches text, and a
    token with NULs between its characters would pass it."""
    try:
        with path.open("rb") as f:
            encoding = _UTF16.get(f.read(2), "utf-8")
            size = f.seek(0, os.SEEK_END)
            start = max(0, size - max_bytes)
            if encoding != "utf-8":
                start += start % 2  # a whole UTF-16 code unit
            f.seek(start)
            data = f.read()
    except OSError:
        return None
    text = data.decode(encoding, errors="replace").lstrip("\ufeff").replace("\x00", "")
    if start:
        text = text[text.find("\n") + 1:] if "\n" in text else ""  # drop the line cut in half
    text = text.replace("\r\n", "\n").replace("\r", "\n")  # as text mode reads it
    return _without_cut_key("".join(text.splitlines(keepends=True)[-lines:]))


_UTF16 = {b"\xff\xfe": "utf-16-le", b"\xfe\xff": "utf-16-be"}


_KEY_END = re.compile(r"-----END (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----[^\n]*\n?")
_KEY_BEGIN = re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----")


def _without_cut_key(text: str) -> str:
    """``text`` without the start of a private key whose BEGIN line the tail cut off. Redaction finds a
    key by its BEGIN line, so a body left on its own would pass as plain text; the lines up to and
    including its END line are the oldest kept, so they are dropped."""
    end = _KEY_END.search(text)
    if end and not _KEY_BEGIN.search(text, 0, end.start()):
        return "[a private key cut off by the start of this log was removed]\n" + text[end.end():]
    return text


def about(data_dir: Path | None = None) -> dict[str, Any]:
    """Versions and settings sources; values that identify an organization are summarized."""
    settings = app_settings.load()
    summary = {}
    for key, entry in settings.items():
        value = entry["value"]
        if key == "client_id":
            value = "Microsoft's Fabric sign-in" if value == app_settings.MICROSOFT_CLIENT_ID else "own app registration"
        elif key == "platform":
            value = sorted(value) if isinstance(value, dict) else []
        elif key in ("support_url", "dbconnect_index_url", "snowpark_index_url") or secret_key(key):  # a connection string is a secret whatever it looks like
            value = "set" if value else ""  # an internal help desk or package mirror names the organization by its host
        elif key in ("sql_temp_dir", "notebook_package_folder") and isinstance(value, str) and win_paths.is_share(value):
            value = "a network folder"  # a share's server name is the organization's
        summary[key] = {"value": value, "source": entry["source"]}
    engine = app_settings._read_engine_info()
    return {
        "engine_version": __version__,
        "engine_build": engine.get("commit", ""),
        "python": sys.version.split()[0],
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "policy_file": app_settings.policy_path().exists(),
        "paths": path_facts(data_dir or _data_dir()),
        "policy": policy_state(settings),
        "policy_record": policy_record(data_dir or _data_dir()),
        "settings": summary,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def long_paths_enabled() -> bool | None:
    """Windows' LongPathsEnabled (a registry value, or the Group Policy that sets it); None off Windows
    or when it can't be read. Without it, a path past 260 characters fails in most programs."""
    if sys.platform != "win32":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
            value, kind = winreg.QueryValueEx(key, "LongPathsEnabled")
    except OSError:
        return False  # not set: off
    # Windows reads only a DWORD; any other type (a REG_SZ "0" or "1" left by a script) is off to it.
    return kind == winreg.REG_DWORD and value != 0


def path_facts(data_dir: Path) -> dict[str, Any]:
    """What about the app's data folder can trip a program up, without the path itself (it holds the
    user name): its length, whether its name is plain ASCII or has a space, whether it is on a network
    share, and whether Windows allows long paths."""
    text = str(data_dir)
    return {"data_folder_length": len(text), "data_folder_ascii": text.isascii(), "data_folder_spaces": " " in text,
            "data_folder_network": win_paths.is_share(text), "long_paths_enabled": long_paths_enabled()}


def policy_state(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """The policy file's state for support, without a single value from it: whether it applies (or
    the last copy that could be read stands in), why not, the setting names it sets, and which
    settings take their value from it now. Only names of real settings are listed; others are counted."""
    data, reason, from_copy = app_settings._policy_file()
    settings = settings if settings is not None else app_settings.load()
    if not app_settings.policy_path().exists():
        state = "none"
    else:
        state = "last_known_good" if from_copy else "unreadable" if reason else "applied"
    known = [k for k in data if k in app_settings.DEFAULTS]  # an unknown key is free text IT typed: only counted
    return {"state": state, "problem": reason or "", "sets": sorted(known), "unknown_keys": len(data) - len(known),
            "from_policy": sorted(k for k, entry in settings.items() if entry.get("source") == "policy")}


def policy_record(data_dir: Path) -> dict[str, Any]:
    """The policy file's SHA-256 now, for IT to compare with the file they shipped (Get-FileHash), whether
    only administrators can change it, and the last change this PC recorded (policy_watch.py). Read only:
    a bundle never writes policy-seen.json or the audit trail. A part that can't be read is left empty."""
    record: dict[str, Any] = {"sha256": None, "managed": None, "last_change": None}
    try:
        now = app_settings.policy_fingerprint()
        record["sha256"] = now["sha256"]
        record["managed"] = None if now["state"] == "none" else not now["user_can_change"]
    except Exception as exc:  # noqa: BLE001 - a bundle is still made without it
        log.warning("Couldn't read the policy file's hash for the support bundle: %s", exc)
    try:
        seen = json.loads((data_dir / policy_watch.SEEN).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seen = None
    if isinstance(seen, dict):
        record["last_change"] = {k: seen.get(k) for k in ("changed_at", "sha256", "previous", "state", "managed", "first")}
    return record


_STARTED = re.compile(r" (agent|engine) started, pid \d+$")
# faulthandler's first line: a Python-level fatal error, or on Windows any fault it saw ("Windows fatal
# exception: access violation", also for faults the process ran on after).
_FAULT = re.compile(r"^(Fatal Python error|Windows fatal exception)\b")


def _has_trace(text: str) -> bool:
    """Whether faulthandler wrote anything there, beyond the line the process writes at each start."""
    from .logs import CRASH_LOG_TRIMMED
    return any(line.strip() and not _STARTED.search(line) and line != CRASH_LOG_TRIMMED for line in text.splitlines())


def _last_faults(text: str) -> str:
    """A crash log with, for each start, only the last fault report in full: the one a crash would
    have written. On Windows faulthandler also reports faults native code handled itself, the process
    running on after each; those earlier in a start are counted, so thousands don't fill the bundle."""
    out: list[str] = []
    reports: list[list[str]] = []

    def close_start() -> None:
        if len(reports) > 1:
            out.append(f"({len(reports) - 1} earlier fault reports left out, because the process ran on after them)")
        if reports:
            out.extend(reports[-1])
        reports.clear()

    for line in text.splitlines():
        if _STARTED.search(line):
            close_start()
            out.append(line)
        elif _FAULT.match(line):
            reports.append([line])
        elif reports:
            reports[-1].append(line)
        else:
            out.append(line)  # a trim note, or a report whose start was cut off
    close_start()
    return "\n".join(out) + "\n"


def _crash_log(path: Path) -> str | None:
    """A crash log as the bundle holds it (_last_faults), its last LOG_LINES lines; None when it holds
    no fault report. Summed up from all of it that _tail reads, so a start line stays with its reports."""
    text = _tail(path, lines=sys.maxsize)
    if not text or not _has_trace(text):
        return None
    return _without_cut_key("".join(_last_faults(text).splitlines(keepends=True)[-LOG_LINES:]))


def _files(data_dir: Path, agent_home: Path | None) -> dict[str, str]:
    """Each file of the bundle by name, already redacted: what create() writes and preview() shows."""
    # Not escaped as \u00eb: redaction reads the text, and an escaped user name in a path was only half taken out.
    files: dict[str, str] = {"about.json": json.dumps(about(data_dir), indent=2, ensure_ascii=False)}
    logs = {"sidecar.log": data_dir / "sidecar.log"}
    if agent_home:
        logs["agent.log"] = agent_home / "logs" / "agent.log"
    missing = []
    for name, source in logs.items():
        text = _tail(source)
        if text is None:
            missing.append(name)
        else:
            files[name] = text
    previous = _tail(data_dir / "sidecar.prev.log")  # only there once the app has restarted the engine
    if previous is not None:
        files["sidecar.prev.log"] = previous
    crashes = _tail(data_dir / "app-crash.log")  # only there once the app itself has crashed
    if crashes is not None:
        files["app-crash.log"] = crashes
    agent_crashes = _crash_log(agent_home / "logs" / "agent-crash.log") if agent_home else None
    if agent_crashes:  # start lines alone: the agent never crashed
        files["agent-crash.log"] = agent_crashes
    for name in ("engine-crash.prev.log", "engine-crash.log"):  # the engine's native crash reports (server.py)
        engine_crashes = _crash_log(data_dir / name)
        if engine_crashes:
            files[name] = engine_crashes
    contents = ["KratosForge support bundle", "",
                *[f"{name}" for name in files], *[f"{name} (not found on this PC)" for name in missing], "",
                "Taken out of every file: tokens, keys, passwords, email addresses (a guest's too), the tenant's",
                "onmicrosoft.com and SharePoint names, the organization's name on OneDrive folders, user names in paths, and tenant, workspace and item ids.",
                "No table data, notebook contents or sign-in cache is included.",
                "", "Kept, so whoever helps can find the problem:", *_wrap(KEPT), "",
                "Nothing is uploaded: crash reports stay on this PC, and this bundle goes only where you send it.",
                "Settings that hold a secret, such as a connection string, or an internal address show only whether they are set.",
                "The policy file shows only the setting names it sets, never their values; other keys are counted.",
                "about.json has the policy file's SHA-256, to compare with the file IT shipped, and when this PC last saw it change.",
                f"Logs are the last {LOG_LINES} lines."]
    files["CONTENTS.txt"] = "\n".join(contents) + "\n"
    # Values dbutils.secrets read are remembered by the kernel process that read them, which redacts its
    # own output and stderr before sidecar.log gets it (kernel_host.py). This engine remembers what a
    # kernel running inside it read and what a kernel process passed it, so here it is a second pass,
    # not the protection.
    return {name: secret_redaction.redact(for_support(_plain(text))) for name, text in files.items()}


# A value written escaped: JSON's \u00e9 (a pair for one past \uffff; not after an escaped backslash),
# a bytes repr's \xc3\xa9 and a URL's %C3%A9 or %40 (twice over, as %25C3).
_ESCAPED = re.compile(r"(?<!\\)((?:\\\\)*)(\\u[dD][89abAB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2}|\\u[0-9a-fA-F]{4}"
                      r"|(?:\\x[0-9a-fA-F]{2})+)|(?:%[0-9a-fA-F]{2})+")


def _unescaped(m: re.Match[str]) -> str:
    text, escape = m.group(0), m.group(2)
    if escape is None or escape[1] == "x":  # bytes: each character comes out plain or escaped as it was
        data = bytes.fromhex(re.sub(r"%|\\x", "", escape or text)).decode("utf-8", "surrogateescape")
        plain = (m.group(1) or "") + "".join(_byte_char(c, "%" if escape is None else "\\x") for c in data)
        return text if plain.lower() == text.lower() else plain  # nothing to show plainly: as it was
    try:
        plain = escape.encode("ascii").decode("unicode_escape").encode("utf-16", "surrogatepass").decode("utf-16")
    except UnicodeError:  # half a pair
        return text
    return m.group(1) + plain if plain.isprintable() and not plain.isascii() else text


def _byte_char(c: str, escape: str) -> str:
    """One character of escaped bytes as a bundle shows it. A quote, a character that isn't printable or a
    byte that isn't UTF-8 stays escaped, so a JSON string doesn't end early; a URL's backslash reads as /,
    since a lone one starts an escape in JSON. An ASCII byte a bytes repr escaped stays escaped too."""
    if c == "\\" and escape == "%":
        return "/"
    if c.isprintable() and c != '"' and not "\udc80" <= c <= "\udcff" and (escape == "%" or not c.isascii()):
        return c
    return "".join(f"{escape}{b:02X}" for b in c.encode("utf-8", "surrogateescape"))


def _plain(text: str) -> str:
    """``text`` with each value written escaped written plainly, so redaction finds it: an email address,
    a user name or an organization in a URL's query or a JSON log line is taken out like any other."""
    for _ in range(4):  # a URL inside a URL is escaped twice, and each round undoes one
        before, text = text, _ESCAPED.sub(_unescaped, text)
        if text == before:
            break
    return text


def default_agent_home() -> Path | None:
    """The agent's folder when this PC runs the agent and it has written a log; else None. Settings and
    ``support-bundle`` without ``--agent-home`` both use it, so the two bundles hold the same files."""
    from .agent_config import default_home
    home = default_home()
    return home if (home / "logs" / "agent.log").is_file() else None


def preview(data_dir: Path | None = None, agent_home: Path | None = None) -> dict[str, Any]:
    """What a bundle made now would hold, without writing it: each file's name and size, and the
    CONTENTS.txt text that says what was taken out. Settings shows this before saving (PB-062)."""
    files = _files(data_dir or _data_dir(), agent_home)
    expected = ["sidecar.log", *(["agent.log"] if agent_home else [])]
    return {"files": [{"name": name, "bytes": len(text.encode("utf-8"))} for name, text in files.items()],
            "missing": [name for name in expected if name not in files], "contents": files["CONTENTS.txt"]}


def create(out_dir: Path, data_dir: Path | None = None, agent_home: Path | None = None) -> Path:
    files = _files(data_dir or _data_dir(), agent_home)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    with jsonfile.long_path_named(out_dir / f"fabric-desktop-support-{stamp}.zip", "written"):
        out_dir.mkdir(parents=True, exist_ok=True)
    for n in range(1, 100):  # a new file every time: never replaces one, even within the same second
        path = out_dir / f"fabric-desktop-support-{stamp}{'' if n == 1 else f'-{n}'}.zip"
        try:
            with jsonfile.long_path_named(path, "written"):  # a path past Windows' 260 without long paths: named
                handle = path.open("xb")
        except FileExistsError:
            continue
        break
    else:
        raise FileExistsError(f"There are already 99 support bundles from this second in {out_dir}")
    try:
        with handle, zipfile.ZipFile(handle, "w", zipfile.ZIP_DEFLATED) as z:
            for name, text in files.items():
                z.writestr(name, text)
    except BaseException:
        path.unlink(missing_ok=True)  # never leave half a zip behind
        raise
    return path


NAME = re.compile(r"fabric-desktop-support-\d{8}-\d{6}(?:-\d{1,2})?\.zip")
