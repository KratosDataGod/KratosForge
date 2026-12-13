"""DAX practice through Power BI Desktop: the ``dax_lab`` engine (WR-890, ACP-30).

KratosForge has no DAX engine of its own, and a SQL translation of DAX is never DAX. A ``dax_lab``
exercise therefore runs the learner's DAX query on the engine Power BI Desktop starts for the lab's
own ``.pbip`` project, read-only, on this PC. Design and the Security conditions it follows:
docs/academy/dp-600/dax-bridge-design.md.

What happens for one query (``run_query``):

1. ``check_query`` refuses anything that isn't a DAX query: after comments are removed, the text must
   start with ``DEFINE`` or ``EVALUATE``, and XMLA/TMSL envelope markers are refused. Size is capped.
2. The Power BI Desktop window that has the lab's ``.pbip`` open is found through Microsoft's Desktop
   Bridge (named pipe ``pbi-desktop-bridge-{pid}``, JSON-RPC 2.0). The pipe's server process must be
   that ``PBIDesktop.exe`` (``GetNamedPipeServerProcessId``), signed by Microsoft. Only
   ``bridge.manifest``, ``application.state.get/v1`` and ``file.reload/v1`` are ever called; replies are
   size-capped and type-checked. ``HostNotReady`` is retried a few times within a short budget, then
   the learner is told to fix or reopen the file.
3. The engine is the ``msmdsrv.exe`` whose parent is that process, listening on loopback only. Its
   identity is checked again before every query.
4. A helper (Windows PowerShell, started by full path without a shell) loads Power BI Desktop's own
   ADOMD.NET client from Desktop's protected install folder after an Authenticode check, connects to
   the exact loopback address the engine listens on (``127.0.0.1:<port>`` or ``[::1]:<port>``, never
   ``localhost``, which could resolve to a same-user listener on the other family) with a GUID catalog name, runs the query with a timeout and returns capped rows
   as JSON. Nothing is redistributed.
5. ``grade`` compares the rows with the exercise's expected rows. A pass is EXTERNAL VERIFIED and names
   the engine: "Power BI Desktop (Analysis Services) <version>".

Logs hold counts and timings only, never DAX text or result rows.

This module is the engine; wiring it into ``exercises.py`` (adapter list, EXTERNAL VERIFIED label,
ACP-08) belongs to the Academy program. The Windows parts are behind the ``Host`` interface so the
rules above are tested on every platform with a fake host.
"""

from __future__ import annotations

import ctypes
import json
import logging
import math
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, Callable, Protocol

ADAPTER = "dax_lab"
CHECKS = ("result_matches",)
ENGINE_LABEL = "Power BI Desktop (Analysis Services)"

MAX_QUERY_CHARS = 64 * 1024
MAX_ROWS = 10_000
MAX_CELLS = 200_000
MAX_CELL_TEXT = 4_000
QUERY_TIMEOUT_S = 30.0
MAX_HELPER_OUTPUT = 16 * 1024 * 1024
# Total characters of text cells the helper returns before it stops reading (truncated). With JSON
# escaping (at most 6 bytes a character) and numeric cells this keeps a reply well under MAX_HELPER_OUTPUT.
MAX_TEXT_TOTAL = 1_000_000
# Bridge replies: a header line and a JSON body, both small.
MAX_HEADER_BYTES = 1024
MAX_BODY_BYTES = 1024 * 1024
BRIDGE_CALL_TIMEOUT_S = 5.0
NOT_READY_TRIES = 5
NOT_READY_BUDGET_S = 10.0

ALLOWED_METHODS = frozenset({"bridge.manifest", "application.state.get/v1", "file.reload/v1"})
NOT_READY = "HostNotReady"
NOT_READY_MESSAGE = "Power BI Desktop reports the file isn't ready (a broken report?). Fix or reopen it in Desktop."

_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
# RLS practice (E10): a model role name and an optional test user. No ';', ',', '=', quotes or control
# characters, so neither can add a connection-string property or a second role. Kept in step with dax_query.ps1.
_ROLE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 _.-]{0,98}[A-Za-z0-9_.-])?")   # no leading or trailing space
_USER = re.compile(r"[A-Za-z0-9._+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63}){1,8}")
MAX_ROLE_FILES = 200
MAX_ROLE_FILE_BYTES = 256 * 1024
# XMLA / TMSL envelope markers. DAX itself uses "<" only as an operator, never before these words.
_ENVELOPE = ("<?xml", "<envelope", "<execute", "<statement", "<discover", "<batch", "<alter", "<create",
             "<delete", "<process", "<refresh", "<command", "<soap", "<!doctype", "<![cdata[")

_log = logging.getLogger(__name__)


class DaxLabError(Exception):
    """A refusal or failure the learner can read. Never carries DAX text, rows, paths, ports or PIDs."""


# ----------------------------------------------------------------- query filter (condition 3)

def strip_comments(text: str) -> str:
    """The query with ``//``, ``--`` and ``/* */`` comments replaced by a space.

    One linear pass. String literals ("..." with "" escapes), quoted table names ('...' with '' escapes)
    and bracketed names ([...] with ]] escapes) are kept as they are, so comment markers inside them
    aren't comments. An unterminated block comment runs to the end; an unterminated literal is kept."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "\"'[":
            close = "]" if c == "[" else c
            j = i + 1
            while j < n:
                if text[j] == close:
                    if j + 1 < n and text[j + 1] == close:   # doubled: an escaped quote or bracket
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            out.append(text[i:j])
            i = j
        elif text.startswith("//", i) or text.startswith("--", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _outside_literals(text: str) -> str:
    """``text`` with the inside of string literals, quoted names and bracketed names blanked out (linear)."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "\"'[":
            close = "]" if c == "[" else c
            j = i + 1
            while j < n:
                if text[j] == close:
                    if j + 1 < n and text[j + 1] == close:
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            out.append(c + " " * max(0, j - i - 2) + (close if j - i >= 2 else ""))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def check_query(text: Any) -> str:
    """The DAX query to send, or ``DaxLabError``. Only DEFINE/EVALUATE queries pass (read-only)."""
    if not isinstance(text, str):
        raise DaxLabError("The query must be text.")
    if len(text) > MAX_QUERY_CHARS:
        raise DaxLabError(f"The query is longer than {MAX_QUERY_CHARS // 1024} KB.")
    if "\x00" in text:
        raise DaxLabError("The query contains a NUL character.")
    body = strip_comments(text).strip()
    if not body:
        raise DaxLabError("The query is empty.")
    bare = _outside_literals(body).lower()
    if any(m in bare for m in _ENVELOPE):
        raise DaxLabError("Only DAX queries can run here; XMLA and TMSL commands are refused.")
    first = re.match(r"[A-Za-z]+", body)
    if not first or first.group(0).upper() not in ("DEFINE", "EVALUATE"):
        raise DaxLabError("A DAX query starts with DEFINE or EVALUATE. Other commands are refused.")
    if "evaluate" not in re.findall(r"[a-z]+", bare):
        raise DaxLabError("A DAX query needs at least one EVALUATE.")
    return body


# ----------------------------------------------------------------- connection string (condition 2)

def is_guid(value: Any) -> bool:
    return isinstance(value, str) and _GUID.fullmatch(value) is not None


def connection_string(address: Any, port: Any, database: Any | None = None, role: Any | None = None,
                      user: Any | None = None) -> str:
    """The exact loopback address the engine listens on, an integer port and (when given) a GUID catalog
    name. Nothing else is accepted. Never ``localhost``: it can resolve to the other address family,
    where a same-user process could listen on the same port."""
    if address not in _LOOPBACK:
        raise DaxLabError("The engine's address isn't on this PC.")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise DaxLabError("The engine's port isn't valid.")
    host = "[::1]" if address == "::1" else "127.0.0.1"
    text = f"Data Source={host}:{port}"
    if database is not None:
        if not is_guid(database):
            raise DaxLabError("The engine's database name isn't the one Power BI Desktop creates.")
        text += f";Initial Catalog={database}"
    if role is not None or user is not None:
        if database is None or not isinstance(role, str) or _ROLE.fullmatch(role) is None:
            raise DaxLabError("That role name can't be used in a lab.")
        text += f";Roles={role}"
        if user is not None:
            if not isinstance(user, str) or _USER.fullmatch(user) is None:
                raise DaxLabError("That test user name can't be used in a lab.")
            text += f";EffectiveUserName={user}"
    return text


def lab_roles(lab_pbip: Path) -> set[str]:
    """Role names the lab model defines in TMDL (``<name>.SemanticModel/definition/roles/*.tmdl``,
    first line ``role Name`` or ``role 'Name'``). Read-only, bounded, no symlinks."""
    model = lab_pbip.with_name(lab_pbip.stem + ".SemanticModel") / "definition" / "roles"
    names: set[str] = set()
    if not model.is_dir() or any(p.is_symlink() for p in (model, model.parent, model.parent.parent)):
        return names
    for n, f in enumerate(sorted(model.glob("*.tmdl"))):
        if n >= MAX_ROLE_FILES:
            break
        if f.is_symlink() or not f.is_file() or f.stat().st_size > MAX_ROLE_FILE_BYTES:
            continue
        first = f.read_text(encoding="utf-8-sig", errors="replace").lstrip().split("\n", 1)[0].strip()
        m = re.fullmatch(r"role\s+(?:'((?:[^']|'')+)'|(\S+))", first)
        if m:
            names.add((m.group(1) or m.group(2)).replace("''", "'"))
    return names


# ----------------------------------------------------------------- bridge framing (condition 1)

def frame(method: str, args: dict[str, Any] | None, request_id: int) -> bytes:
    """One JSON-RPC 2.0 request with a Content-Length header. Only allowed methods are framed."""
    if method not in ALLOWED_METHODS:
        raise DaxLabError("That Power BI Desktop bridge call isn't allowed.")
    body = json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method,
                       "params": {"args": dict(args or {})}}, separators=(",", ":")).encode("utf-8")
    return b"Content-Length: " + str(len(body)).encode("ascii") + b"\r\n\r\n" + body


def read_reply(read: Callable[[int], bytes], request_id: int) -> dict[str, Any]:
    """Read one framed reply with ``read(n)`` (returns up to n bytes, b"" at end) and type-check it.

    Returns the ``result`` object. A JSON-RPC error raises ``BridgeError`` with its code or message."""
    header = b""
    while b"\r\n\r\n" not in header:
        if len(header) > MAX_HEADER_BYTES:
            raise DaxLabError("Power BI Desktop's bridge sent an unexpected reply.")
        chunk = read(1)
        if not chunk:
            raise DaxLabError("Power BI Desktop's bridge closed the connection.")
        header += chunk
    length = None
    for line in header.split(b"\r\n"):
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"content-length":
            value = value.strip()
            if not value.isdigit() or len(value) > 9:
                raise DaxLabError("Power BI Desktop's bridge sent an unexpected reply.")
            length = int(value)
    if length is None or length > MAX_BODY_BYTES:
        raise DaxLabError("Power BI Desktop's bridge sent an unexpected reply.")
    body = b""
    while len(body) < length:
        chunk = read(length - len(body))
        if not chunk:
            raise DaxLabError("Power BI Desktop's bridge closed the connection.")
        body += chunk
    try:
        doc = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        raise DaxLabError("Power BI Desktop's bridge sent an unexpected reply.") from None
    if not isinstance(doc, dict) or doc.get("jsonrpc") != "2.0" or doc.get("id") != request_id:
        raise DaxLabError("Power BI Desktop's bridge sent an unexpected reply.")
    if "error" in doc:
        err = doc["error"]
        code = err.get("code") if isinstance(err, dict) else None
        message = err.get("message") if isinstance(err, dict) else None
        data = err.get("data") if isinstance(err, dict) else None
        err_name = next((v for v in (data if isinstance(data, str) else None, message) if isinstance(v, str)), "")
        raise BridgeError(code if isinstance(code, int) and not isinstance(code, bool) else None, err_name[:200])
    result = doc.get("result")
    if not isinstance(result, dict):
        raise DaxLabError("Power BI Desktop's bridge sent an unexpected reply.")
    return result


class BridgeError(DaxLabError):
    def __init__(self, code: int | None, name: str) -> None:
        super().__init__("Power BI Desktop's bridge refused the request.")
        self.code = code
        self.name = name

    @property
    def not_ready(self) -> bool:
        return NOT_READY.lower() in self.name.lower()


def app_state(result: dict[str, Any]) -> dict[str, Any]:
    """Type-check ``application.state.get/v1``: the open file's path (or None) and the unsaved flag."""
    path = result.get("currentFilePath")
    unsaved = result.get("hasUnsavedChanges", False)
    if path is not None and (not isinstance(path, str) or len(path) > 4096 or "\x00" in path):
        raise DaxLabError("Power BI Desktop's bridge sent an unexpected reply.")
    if not isinstance(unsaved, bool):
        raise DaxLabError("Power BI Desktop's bridge sent an unexpected reply.")
    return {"currentFilePath": path, "hasUnsavedChanges": unsaved}


def call_with_retry(call: Callable[[], dict[str, Any]], recheck: Callable[[], object],
                    tries: int = NOT_READY_TRIES, budget_s: float = NOT_READY_BUDGET_S,
                    clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                    ) -> dict[str, Any]:
    """Call the bridge; on ``HostNotReady`` wait and try again, at most ``tries`` times within ``budget_s``.

    ``recheck`` repeats the pipe and process identity checks before every new attempt. No retry
    happens in the background: when the budget runs out the learner gets one plain message."""
    start = clock()
    for attempt in range(tries):
        if attempt:
            recheck()
        try:
            return call()
        except BridgeError as e:
            if not e.not_ready:
                raise
        left = budget_s - (clock() - start)
        if attempt == tries - 1 or left <= 0:
            break
        sleep(min(left, budget_s / tries))
    raise DaxLabError(NOT_READY_MESSAGE)


# ----------------------------------------------------------------- the host (Windows, or a fake)

@dataclass(frozen=True)
class Proc:
    pid: int
    parent: int
    name: str


class Host(Protocol):
    """What ``run_query`` needs from the operating system. ``WindowsHost`` is the real one."""

    def processes(self) -> list[Proc]: ...
    def image_path(self, pid: int) -> Path | None: ...
    def microsoft_signed(self, path: Path) -> bool: ...
    def install_root_ok(self, path: Path) -> bool: ...
    def bridge_call(self, pid: int, method: str, args: dict[str, Any] | None) -> dict[str, Any]: ...
    def listening_ports(self, pid: int) -> list[tuple[str, int]]: ...
    def helper(self, request: dict[str, Any], timeout_s: float) -> dict[str, Any]: ...


@dataclass
class Engine:
    desktop_pid: int
    engine_pid: int
    address: str
    port: int
    client_dll: Path


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]
    engine_version: str
    truncated: bool = False
    millis: int = 0
    notes: list[str] = field(default_factory=list)


_LOOPBACK = ("127.0.0.1", "::1")
# Signer check: the subject's O= RDN must be exactly Microsoft Corporation. Shared with dax_query.ps1.
SIGNER_PATTERN = "(^|, )O=Microsoft Corporation(,|$)"
SIGNED_CHECK_SCRIPT = ("$s = Get-AuthenticodeSignature -LiteralPath $env:KF_DAXLAB_SIGNED_PATH; "
                       "if ($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -cmatch "
                       f"'{SIGNER_PATTERN}') {{ 'ok' }} else {{ 'no' }}")


def _same_file(a: str, b: Path) -> bool:
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(str(b)))
    except (OSError, ValueError):
        return False


def _desktop_ok(host: Host, pid: int) -> Path:
    """The signed ``PBIDesktop.exe`` image for ``pid``, in a protected install folder, or a refusal."""
    image = host.image_path(pid)
    if image is None or image.name.lower() != "pbidesktop.exe":
        raise DaxLabError("Power BI Desktop's window couldn't be confirmed.")
    if not host.install_root_ok(image) or not host.microsoft_signed(image):
        raise DaxLabError("Power BI Desktop isn't a Microsoft-signed install in a protected folder.")
    return image


def find_desktop(host: Host, lab_pbip: Path) -> tuple[int, Path]:
    """The Power BI Desktop process that has the lab's own ``.pbip`` open, and its install folder.

    Every candidate's pipe identity is checked by ``host.bridge_call`` (``GetNamedPipeServerProcessId``)
    before its reply is trusted. Other windows are only asked which file they have open; they are never
    reloaded or queried."""
    seen_bridge = False
    for p in host.processes():
        if p.name.lower() != "pbidesktop.exe":
            continue
        try:
            image = _desktop_ok(host, p.pid)
            state = app_state(call_with_retry(partial(host.bridge_call, p.pid, "application.state.get/v1", None),
                                              recheck=partial(_desktop_ok, host, p.pid)))
        except DaxLabError as e:
            if str(e) == NOT_READY_MESSAGE:
                raise
            continue
        seen_bridge = True
        path = state["currentFilePath"]
        if path and _same_file(path, lab_pbip):
            return p.pid, image.parent
    if seen_bridge:
        raise DaxLabError("Open the lab's project in Power BI Desktop first: no Power BI Desktop window has it open.")
    raise DaxLabError("Power BI Desktop isn't running with this lab open, or its bridge is turned off.")


def find_engine(host: Host, desktop_pid: int, install: Path) -> Engine:
    """The engine Desktop started for this window: its signed ``msmdsrv.exe`` child on a loopback port."""
    children = [p for p in host.processes() if p.parent == desktop_pid and p.name.lower() == "msmdsrv.exe"]
    if len(children) != 1:
        raise DaxLabError("Power BI Desktop's engine for this window wasn't found. Wait for the model to load.")
    engine = children[0]
    image = host.image_path(engine.pid)
    if image is None or not host.install_root_ok(image) or not host.microsoft_signed(image):
        raise DaxLabError("Power BI Desktop's engine isn't a Microsoft-signed install in a protected folder.")
    ports = host.listening_ports(engine.pid)
    if not ports:
        raise DaxLabError("Power BI Desktop's engine isn't ready yet. Try again in a moment.")
    if any(addr not in _LOOPBACK for addr, _ in ports):
        raise DaxLabError("Power BI Desktop's engine listens beyond this PC, so it isn't used.")
    numbers = {port for _, port in ports}
    if len(numbers) != 1:
        raise DaxLabError("Power BI Desktop's engine has more than one port, so it isn't used.")
    port = numbers.pop()
    addresses = {addr for addr, _ in ports}
    address = "127.0.0.1" if "127.0.0.1" in addresses else "::1"
    dll = install / "Microsoft.PowerBI.AdomdClient.dll"
    if not host.install_root_ok(dll) or not host.microsoft_signed(dll):
        raise DaxLabError("Power BI Desktop's own DAX client library wasn't found or isn't signed by Microsoft.")
    return Engine(desktop_pid, engine.pid, address, port, dll)


def _still_same(host: Host, eng: Engine) -> None:
    """Condition 2, before every query: same parent, same signed image, loopback only, same port."""
    now = next((p for p in host.processes() if p.pid == eng.engine_pid), None)
    if now is None or now.parent != eng.desktop_pid or now.name.lower() != "msmdsrv.exe":
        raise DaxLabError("Power BI Desktop's engine changed. Run the query again.")
    ports = host.listening_ports(eng.engine_pid)
    if not ports or any(addr not in _LOOPBACK for addr, _ in ports) or {p for _, p in ports} != {eng.port} \
            or (eng.address, eng.port) not in ports:
        raise DaxLabError("Power BI Desktop's engine changed. Run the query again.")


def _cap_rows(reply: dict[str, Any]) -> tuple[list[str], list[list[Any]], bool]:
    columns = reply.get("columns")
    rows = reply.get("rows")
    if not isinstance(columns, list) or not all(isinstance(c, str) and len(c) <= 512 for c in columns):
        raise DaxLabError("The DAX client returned an unexpected result.")
    if not isinstance(rows, list) or len(columns) == 0 or len(columns) > 1000:
        raise DaxLabError("The DAX client returned an unexpected result.")
    max_rows = min(MAX_ROWS, MAX_CELLS // len(columns))
    truncated = bool(reply.get("truncated")) or len(rows) > max_rows
    out: list[list[Any]] = []
    for row in rows[:max_rows]:
        if not isinstance(row, list) or len(row) != len(columns):
            raise DaxLabError("The DAX client returned an unexpected result.")
        cells: list[Any] = []
        for v in row:
            if v is None or isinstance(v, (bool, int, float)):
                cells.append(v)
            elif isinstance(v, str):
                cells.append(v[:MAX_CELL_TEXT])
            else:
                raise DaxLabError("The DAX client returned an unexpected result.")
        out.append(cells)
    return list(columns), out, truncated


def run_query(host: Host, lab_pbip: Path, text: Any, timeout_s: float = QUERY_TIMEOUT_S,
              role: str | None = None, user: str | None = None) -> QueryResult:
    """Run one learner DAX query on Power BI Desktop's engine for the lab's project. Read-only."""
    query = check_query(text)
    if role is not None and role not in lab_roles(lab_pbip):
        raise DaxLabError("The lab model has no role with that name.")
    if user is not None and role is None:
        raise DaxLabError("A test user needs a role.")
    started = time.monotonic()
    desktop_pid, install = find_desktop(host, lab_pbip)
    eng = find_engine(host, desktop_pid, install)
    catalogs = host.helper({"mode": "catalogs", "dll": str(eng.client_dll),
                            "connection": connection_string(eng.address, eng.port)}, timeout_s)
    names = catalogs.get("catalogs")
    if not isinstance(names, list) or len(names) != 1 or not is_guid(names[0]):
        raise DaxLabError("Power BI Desktop's engine doesn't hold exactly one model for this window.")
    _still_same(host, eng)
    reply = host.helper({"mode": "query", "dll": str(eng.client_dll),
                         "connection": connection_string(eng.address, eng.port, names[0], role, user), "query": query,
                         "timeout": int(math.ceil(timeout_s)), "max_rows": MAX_ROWS,
                         "max_cells": MAX_CELLS, "max_cell_text": MAX_CELL_TEXT,
                         "max_text_total": MAX_TEXT_TOTAL}, timeout_s + 5)
    if reply.get("error"):
        raise DaxLabError(_engine_message(reply.get("error")))
    columns, rows, truncated = _cap_rows(reply)
    version = reply.get("server_version")
    version = version if isinstance(version, str) and re.fullmatch(r"[0-9][0-9.]{0,30}", version) else "unknown"
    millis = int((time.monotonic() - started) * 1000)
    _log.info("dax_lab query: %d columns, %d rows%s, %d ms", len(columns), len(rows),
              " (truncated)" if truncated else "", millis)
    return QueryResult(columns, rows, version, truncated, millis)


def _engine_message(error: Any) -> str:
    """The engine's own error text for the learner (their query, their model), cut short."""
    text = error if isinstance(error, str) else "The query failed."
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)
    return "Power BI Desktop's engine reported: " + text[:500]


def reload_lab(host: Host, lab_pbip: Path) -> None:
    """Ask the confirmed lab window to reload its project from disk (after TMDL edits in Academy)."""
    pid, _ = find_desktop(host, lab_pbip)
    call_with_retry(lambda: host.bridge_call(pid, "file.reload/v1", {"filePath": str(lab_pbip)}),
                    recheck=lambda: _desktop_ok(host, pid))


# ----------------------------------------------------------------- grading

def _norm_column(name: str) -> str:
    """Result column names as the engine returns them (``Table[Column]``, ``[Measure]``), with table
    quotes, brackets, spaces and case squashed, so 'Sales'[Amount] and Sales[Amount] compare equal."""
    out = name.strip()
    if "[" in out and out.endswith("]"):
        table, _, col = out[:-1].partition("[")
        table = table.strip()
        if len(table) >= 2 and table[0] == table[-1] == "'":
            table = table[1:-1].replace("''", "'")
        out = f"{table}[{col}]"
    return re.sub(r"\s+", "", out).lower()


def _close(a: Any, b: Any, tolerance: float) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=tolerance, abs_tol=tolerance)
    return a == b


def grade(result: QueryResult, expected: dict[str, Any]) -> dict[str, Any]:
    """``result_matches``: same columns (by name, any order unless ``ordered_columns``), same rows
    (any order unless ``ordered``), numbers within ``tolerance`` (default 1e-9). Says what differs,
    not what the right rows are."""
    want_cols = [str(c) for c in expected.get("columns", [])]
    want_rows = [list(r) for r in expected.get("rows", [])]
    tolerance = float(expected.get("tolerance", 1e-9))
    if result.truncated:
        return {"kind": "result_matches", "passed": False,
                "detail": "The result has more rows than a lab returns. Filter or summarise it."}
    got = [_norm_column(c) for c in result.columns]
    want = [_norm_column(c) for c in want_cols]
    if expected.get("ordered_columns") and got != want or sorted(got) != sorted(want):
        return {"kind": "result_matches", "passed": False,
                "detail": f"The columns differ: expected {len(want)} named {', '.join(want_cols)}."}
    pick = [got.index(c) for c in want]
    rows = [[r[i] for i in pick] for r in result.rows]
    if len(rows) != len(want_rows):
        return {"kind": "result_matches", "passed": False,
                "detail": f"Expected {len(want_rows)} rows, got {len(rows)}."}
    if expected.get("ordered"):
        bad = sum(1 for a, b in zip(rows, want_rows, strict=True) if not all(_close(x, y, tolerance) for x, y in zip(a, b, strict=True)))
    else:
        left = list(want_rows)
        bad = 0
        for r in rows:
            hit = next((i for i, w in enumerate(left) if all(_close(x, y, tolerance) for x, y in zip(r, w, strict=True))), None)
            if hit is None:
                bad += 1
            else:
                left.pop(hit)
    if bad:
        return {"kind": "result_matches", "passed": False, "detail": f"{bad} of {len(want_rows)} rows differ."}
    return {"kind": "result_matches", "passed": True, "detail": f"All {len(want_rows)} rows match."}


def verified_label(result: QueryResult) -> str:
    return f"EXTERNAL VERIFIED: {ENGINE_LABEL} {result.engine_version}"


# ----------------------------------------------------------------- Windows host

HELPER_SCRIPT = Path(__file__).with_name("dax_query.ps1")


def _osfhandle(fd: int) -> int:
    if sys.platform == "win32":
        import msvcrt
        return msvcrt.get_osfhandle(fd)
    raise DaxLabError("DAX practice through Power BI Desktop runs on Windows only.")


def _powershell() -> Path:
    """Windows PowerShell 5.1 by its full system path; never PATH."""
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    return Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"


class WindowsHost:  # pragma: no cover - exercised on Windows (PC test run), the rules above are tested
    """The real host: Win32 calls through ctypes, and the helper through Windows PowerShell."""

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise DaxLabError("DAX practice through Power BI Desktop runs on Windows only.")
        from ctypes import wintypes
        self._c: Any = ctypes
        self._w: Any = wintypes
        self._k32: Any = ctypes.WinDLL("kernel32", use_last_error=True)
        self._iphlp: Any = ctypes.WinDLL("iphlpapi", use_last_error=True)
        self._signed: dict[str, bool] = {}

    # processes ----------------------------------------------------------------
    def processes(self) -> list[Proc]:
        c, w = self._c, self._w

        class ENTRY(ctypes.Structure):
            _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                        ("th32DefaultHeapID", c.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                        ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", c.c_long), ("dwFlags", w.DWORD),
                        ("szExeFile", w.WCHAR * 260)]
        k = self._k32
        k.CreateToolhelp32Snapshot.restype = w.HANDLE
        snap = k.CreateToolhelp32Snapshot(0x2, 0)
        if snap in (None, w.HANDLE(-1).value):
            return []
        out: list[Proc] = []
        try:
            e = ENTRY()
            e.dwSize = c.sizeof(ENTRY)
            ok = k.Process32FirstW(snap, c.byref(e))
            while ok:
                out.append(Proc(int(e.th32ProcessID), int(e.th32ParentProcessID), e.szExeFile))
                ok = k.Process32NextW(snap, c.byref(e))
        finally:
            k.CloseHandle(snap)
        return out

    def image_path(self, pid: int) -> Path | None:
        c, w, k = self._c, self._w, self._k32
        k.OpenProcess.restype = w.HANDLE
        h = k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            buf = c.create_unicode_buffer(32768)
            size = w.DWORD(len(buf))
            if not k.QueryFullProcessImageNameW(h, 0, buf, c.byref(size)):
                return None
            return Path(buf.value)
        finally:
            k.CloseHandle(h)

    def install_root_ok(self, path: Path) -> bool:
        """Inside Program Files (installer edition) or WindowsApps (Store edition), no links on the way."""
        roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432")]
        try:
            real = Path(os.path.realpath(path))
        except (OSError, ValueError):
            return False
        if real != Path(os.path.abspath(path)):
            return False
        for r in filter(None, roots):
            base = Path(os.path.realpath(r))
            if real.is_relative_to(base):
                return real.is_file()
        return False

    def microsoft_signed(self, path: Path) -> bool:
        key = os.path.normcase(str(path))
        if key not in self._signed:
            # The path goes in an environment variable, never in the command text: Windows PowerShell
            # joins everything after -Command into code, so a path argument would be parsed as script.
            env = dict(os.environ)
            env["KF_DAXLAB_SIGNED_PATH"] = str(path)
            try:
                done = subprocess.run([str(_powershell()), "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                                       "Bypass", "-Command", SIGNED_CHECK_SCRIPT],
                                      capture_output=True, text=True, timeout=20, shell=False, env=env,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self._signed[key] = done.returncode == 0 and done.stdout.strip() == "ok"
            except (OSError, subprocess.SubprocessError):
                self._signed[key] = False
        return self._signed[key]

    # bridge -------------------------------------------------------------------
    def bridge_call(self, pid: int, method: str, args: dict[str, Any] | None) -> dict[str, Any]:
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            raise DaxLabError("Power BI Desktop's window couldn't be confirmed.")
        payload = frame(method, args, 1)
        try:
            f = open(rf"\\.\pipe\pbi-desktop-bridge-{pid}", "r+b", buffering=0)  # noqa: SIM115
        except OSError:
            raise DaxLabError("Power BI Desktop's bridge isn't available for this window.") from None
        try:
            server = self._w.ULONG(0)
            handle = _osfhandle(f.fileno())
            if not self._k32.GetNamedPipeServerProcessId(self._w.HANDLE(handle), self._c.byref(server)) \
                    or server.value != pid:
                raise DaxLabError("Power BI Desktop's bridge couldn't be confirmed.")
            f.write(payload)
            box: dict[str, Any] = {}

            def work() -> None:
                try:
                    box["result"] = read_reply(f.read, 1)
                except BaseException as e:  # noqa: BLE001 - handed back to the caller's thread
                    box["error"] = e
            t = threading.Thread(target=work, daemon=True)
            t.start()
            t.join(BRIDGE_CALL_TIMEOUT_S)
            if t.is_alive():
                raise DaxLabError("Power BI Desktop's bridge didn't answer in time.")
            if "error" in box:
                raise box["error"]
            return box["result"]
        finally:
            f.close()

    # engine ports -------------------------------------------------------------
    def listening_ports(self, pid: int) -> list[tuple[str, int]]:
        import ipaddress
        import socket
        import struct
        c, w = self._c, self._w
        out: list[tuple[str, int]] = []
        for family, row_size in ((socket.AF_INET, 24), (socket.AF_INET6, 56)):
            size = w.DWORD(0)
            fn = self._iphlp.GetExtendedTcpTable
            fn(None, c.byref(size), False, family, 3, 0)   # TCP_TABLE_OWNER_PID_LISTENER
            buf = c.create_string_buffer(size.value)
            if fn(buf, c.byref(size), False, family, 3, 0) != 0:
                continue
            raw = buf.raw
            count = struct.unpack_from("<I", raw, 0)[0]
            for i in range(count):
                off = 4 + i * row_size
                if family == socket.AF_INET:
                    _state, addr, port, _ra, _rp, owner = struct.unpack_from("<I4sI4sII", raw, off)
                    ip = str(ipaddress.IPv4Address(addr))
                else:
                    addr = raw[off:off + 16]
                    port, owner = struct.unpack_from("<I", raw, off + 20)[0], struct.unpack_from("<I", raw, off + 52)[0]
                    ip = str(ipaddress.IPv6Address(addr))
                if owner == pid:
                    out.append((ip, socket.ntohs(port & 0xFFFF)))
        return out

    # helper -------------------------------------------------------------------
    def helper(self, request: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        if not HELPER_SCRIPT.is_file():
            raise DaxLabError("KratosForge's DAX helper is missing. Reinstall KratosForge.")
        try:
            proc = subprocess.Popen([str(_powershell()), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                     "-File", str(HELPER_SCRIPT)],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    shell=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            raise DaxLabError("Windows PowerShell couldn't be started for the DAX helper.") from None
        try:
            out, _ = proc.communicate(json.dumps(request).encode("utf-8"), timeout=timeout_s)
        except subprocess.TimeoutExpired:
            proc.kill()   # the helper's own CommandTimeout cancels on the engine first
            proc.communicate()
            raise DaxLabError(f"The query took longer than {int(timeout_s)} seconds and was cancelled.") from None
        if len(out) > MAX_HELPER_OUTPUT:
            raise DaxLabError("The result is too large for a lab.")
        try:
            doc = json.loads(out.decode("utf-8-sig"))
        except (ValueError, RecursionError):
            raise DaxLabError("The DAX helper returned an unexpected result.") from None
        if not isinstance(doc, dict):
            raise DaxLabError("The DAX helper returned an unexpected result.")
        return doc
