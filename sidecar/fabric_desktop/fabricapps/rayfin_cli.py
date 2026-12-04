"""The Rayfin CLI driver, read-only commands (WR-773): tool versions, sign-in status and the deploy dry run.

Microsoft's Rayfin CLI does the real work for a Fabric App; KratosForge runs it and reads its JSON. This
module runs only commands that change nothing in Fabric: ``--version``, ``login status --json`` and
``up --dry-run --json --workspace-id <id>``. Deploying is WR-782.

How it runs (Security QC's conditions, 2026-12-04):

- **The project is trusted first.** The CLI ships inside the project (``node_modules/@microsoft/rayfin-cli``),
  so running it runs the project's code. Nothing runs until the person has trusted the folder
  (``TrustStore``). The CLI's entry is read from its package.json ``bin`` and must resolve, links and
  all, inside the project's ``node_modules``.
- **No shell.** ``node`` comes from ``trusted_cli`` (absolute PATH folders, ``.exe`` only on Windows) and
  runs the entry file directly, so no ``.cmd`` shim and no cmd.exe parse anything. Every argument is
  fixed here; the only value from outside is a workspace id, checked to be a GUID and passed as its own
  argument. npm and npx are never run. Git runs only as ``git --version``: other git commands in an
  untrusted folder can run code through its config.
- **A clean environment.** An allowlist (system folders, temp, home, locale, proxy without credentials);
  so NODE_OPTIONS, NODE_PATH, NODE_EXTRA_CA_CERTS, ELECTRON_RUN_AS_NODE, npm_config_* and every token
  variable stay behind. ``CI`` isn't set, and stdin is empty so nothing can prompt.
- **Bounded.** stdout and stderr are read in chunks; past 2 MB the process tree is ended. Every run has a
  time limit, one run per project at a time, and ``end_all`` ends what is still running when the app exits.
- **Output is data.** A reply must be the JSON the command documents; anything else is an error whose text
  is redacted and cut to 4 KB. From ``login status`` only the signed-in flag and the identity type are
  kept (never the account, tenant or endpoint); the raw reply is never logged or returned. Usage data
  to Microsoft is turned off (RAYFIN_TELEMETRY_OPTOUT).
- **What the dry run does** (CLI 2.1.0, read from its source): it reads rayfin.yml, parses the functions'
  TypeScript without running it, resolves the workspace from Fabric, and writes only a diagnostic log
  under the project's ``.rayfin/logs``. It runs no build or npm script.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .. import redact
from ..engines.runtimes import trusted_cli
from ..jsonfile import write_bytes
from ..kernel_proc import _without_credentials
from ..shell import end

MAX_OUTPUT = 2 * 1024 * 1024
MAX_ERROR_TEXT = 4000
STATUS_SECONDS = 60
DRY_RUN_SECONDS = 300
VERSION_SECONDS = 30
CLI_PACKAGE = Path("node_modules") / "@microsoft" / "rayfin-cli"
_GUID = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}")
_VERSION = re.compile(r"v?(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?)")
ENV_ALLOW = (
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "USERPROFILE", "HOME",
    "APPDATA", "LOCALAPPDATA",  # where the CLI keeps its sign-in on Windows
    "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "LANG", "LANGUAGE", "LC_ALL",
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
)
_PROXY = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"}

Runner = Callable[[list[str], Path, dict[str, str], float], tuple[int, bytes, bytes]]


class CliError(RuntimeError):
    """The CLI couldn't be run, or its reply wasn't what the command documents. Nothing changed in Fabric."""


def environment(parent: dict[str, str] | None = None) -> dict[str, str]:
    """The child's environment: only ENV_ALLOW and LC_* from ``parent``, proxies without credentials."""
    parent = dict(os.environ if parent is None else parent)
    allow = set(ENV_ALLOW)
    env = {k: v for k, v in parent.items() if k.upper() in allow or k.upper().startswith("LC_")}
    for name in [k for k in env if k.upper() in _PROXY]:
        env[name] = _without_credentials(env[name])
    env["NO_UPDATE_NOTIFIER"] = "1"
    env["RAYFIN_TELEMETRY_OPTOUT"] = "1"  # KratosForge sends no usage data unless the person opts in
    return env


# ---------------------------------------------------------------- trust


class TrustStore:
    """Project folders the person has trusted to run their own Rayfin CLI, by real path, in one JSON file."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def _read(self) -> list[str]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return []
        return [p for p in data.get("folders", []) if isinstance(p, str)] if isinstance(data, dict) else []

    @staticmethod
    def _key(folder: str | Path) -> str:
        return os.path.normcase(str(Path(folder).resolve()))

    def trusted(self, folder: str | Path) -> bool:
        return self._key(folder) in self._read()

    def trust(self, folder: str | Path) -> None:
        root = Path(folder)
        if not root.is_absolute() or not root.is_dir():
            raise CliError("Pick the folder that holds the app.")
        with self._lock:
            folders = self._read()
            key = self._key(root)
            if key not in folders:
                folders.append(key)
                write_bytes(self.path, json.dumps({"folders": folders}, indent=1).encode("utf-8"))

    def forget(self, folder: str | Path) -> None:
        with self._lock:
            folders = [f for f in self._read() if f != self._key(folder)]
            write_bytes(self.path, json.dumps({"folders": folders}, indent=1).encode("utf-8"))


# ---------------------------------------------------------------- running


_RUNNING: dict[str, subprocess.Popen[bytes]] = {}
_RUNNING_LOCK = threading.Lock()


def _read_bounded(stream: Any, sink: list[bytes], total: list[int], over: threading.Event, lock: threading.Lock) -> None:
    while chunk := stream.read1(65536):
        with lock:
            total[0] += len(chunk)
            if total[0] > MAX_OUTPUT:
                over.set()
                return
        sink.append(chunk)


def run_process(argv: list[str], cwd: Path, env: dict[str, str], seconds: float, key: str = "") -> tuple[int, bytes, bytes]:
    """Run ``argv`` (no shell) and give (exit code, stdout, stderr), reading both in bounded chunks. Ends the
    process tree when the output passes MAX_OUTPUT or the time runs out. ``key`` allows one run per key."""
    flags: dict[str, Any] = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}  # type: ignore[attr-defined]  # Windows-only
                             if os.name == "nt" else {"start_new_session": True})
    with _RUNNING_LOCK:
        if key and key in _RUNNING:
            raise CliError("The Rayfin CLI is already running for this app. Wait for it to finish.")
        proc = subprocess.Popen(argv, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,  # noqa: S603 - fixed argv, no shell
                                stderr=subprocess.PIPE, **flags)
        if key:
            _RUNNING[key] = proc
    out: list[bytes] = []
    err: list[bytes] = []
    total = [0]
    over = threading.Event()
    lock = threading.Lock()
    readers = [threading.Thread(target=_read_bounded, args=(proc.stdout, out, total, over, lock), daemon=True),
               threading.Thread(target=_read_bounded, args=(proc.stderr, err, total, over, lock), daemon=True)]
    for t in readers:
        t.start()
    deadline = time.monotonic() + seconds
    try:
        while proc.poll() is None:
            if over.is_set():
                end(proc)
                raise CliError(f"The Rayfin CLI wrote more than {MAX_OUTPUT // (1024 * 1024)} MB, so it was stopped.")
            if time.monotonic() > deadline:
                end(proc)
                raise CliError(f"The Rayfin CLI didn't finish in {int(seconds)} seconds, so it was stopped.")
            time.sleep(0.05)
        for t in readers:
            t.join(timeout=5)
        if over.is_set():
            raise CliError(f"The Rayfin CLI wrote more than {MAX_OUTPUT // (1024 * 1024)} MB, so its reply wasn't read.")
        return proc.returncode, b"".join(out), b"".join(err)
    except BaseException:
        end(proc)
        raise
    finally:
        with _RUNNING_LOCK:
            if key and _RUNNING.get(key) is proc:
                del _RUNNING[key]


def end_all() -> None:
    """End every CLI run still going (the app is closing)."""
    with _RUNNING_LOCK:
        procs = list(_RUNNING.values())
    for proc in procs:
        end(proc)  # type: ignore[arg-type]


def _error_text(out: bytes, err: bytes) -> str:
    text = (err or out).decode("utf-8", errors="replace")
    return redact.secrets(text)[:MAX_ERROR_TEXT].strip()


def _json(out: bytes, what: str) -> Any:
    try:
        return json.loads(out.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise CliError(f"The Rayfin CLI's {what} reply wasn't the JSON it documents, so it wasn't used.") from None


# ---------------------------------------------------------------- the driver


class RayfinCli:
    """The project's own Rayfin CLI, run with node. Make one per project folder."""

    def __init__(self, folder: str | Path, trust: TrustStore, run: Runner | None = None,
                 environ: dict[str, str] | None = None):
        self.root = Path(folder)
        if not self.root.is_absolute() or not self.root.is_dir():
            raise CliError("Pick the folder that holds the app.")
        self._trust = trust
        self._env = environment(environ)
        self._environ = environ
        self._run = run or (lambda argv, cwd, env, seconds: run_process(argv, cwd, env, seconds, str(self.root.resolve())))

    def _node(self) -> str:
        node = trusted_cli("node", self._environ)
        if node is None:
            raise CliError("Node.js isn't installed (or isn't on PATH). Install Node.js 20 or later, then try again.")
        return node

    def entry(self) -> Path:
        """The CLI's entry file, from its package.json ``bin``, resolved inside the project's node_modules."""
        modules = (self.root / "node_modules").resolve()
        package = self.root / CLI_PACKAGE / "package.json"
        if not package.is_file():
            raise CliError("The project's Rayfin CLI isn't installed. Run npm install in the project, then try again.")
        if not package.resolve().is_relative_to(modules):
            raise CliError("The project's Rayfin CLI is linked from outside its node_modules folder, so it won't be run.")
        try:
            data = json.loads(package.read_bytes()[:200_000].decode("utf-8-sig"))
        except (ValueError, RecursionError, UnicodeDecodeError):
            raise CliError("The Rayfin CLI's package.json can't be read.") from None
        bins = data.get("bin") if isinstance(data, dict) else None
        rel = bins.get("rayfin") if isinstance(bins, dict) else bins if isinstance(bins, str) else None
        if not isinstance(rel, str) or not rel or os.path.isabs(rel):
            raise CliError("The Rayfin CLI's package.json doesn't name its program.")
        entry = (package.parent / rel).resolve()
        if not entry.is_relative_to(modules) or not entry.is_file():
            raise CliError("The Rayfin CLI's program isn't inside the project's node_modules folder, so it won't be run.")
        return entry

    def _cli(self, args: list[str], seconds: float) -> tuple[int, bytes, bytes]:
        if not self._trust.trusted(self.root):
            raise CliError("Trust this project before App Studio runs its Rayfin CLI: the CLI comes with the project.")
        return self._run([self._node(), str(self.entry()), *args], self.root, self._env, seconds)

    def versions(self) -> dict[str, str | None]:
        """Node, Git and (for a trusted project) the Rayfin CLI's versions; None where it isn't installed."""
        out: dict[str, str | None] = {"node": None, "git": None, "rayfin": None}
        node = trusted_cli("node", self._environ)
        git = trusted_cli("git", self._environ)
        for name, argv in (("node", [node, "--version"] if node else None), ("git", [git, "--version"] if git else None)):
            if argv:
                with contextlib.suppress(CliError, OSError):
                    code, stdout, _ = self._run(argv, self.root, self._env, VERSION_SECONDS)
                    if code == 0:
                        out[name] = _version(stdout)
        if self._trust.trusted(self.root):
            with contextlib.suppress(CliError, OSError):
                code, stdout, _ = self._cli(["--version"], VERSION_SECONDS)
                if code == 0:
                    out["rayfin"] = _version(stdout)
        return out

    def login_status(self) -> dict[str, Any]:
        """``{signed_in, identity}`` from ``rayfin login status --json``. Nothing else from the reply is kept:
        it names the account and tenant. A failure's text is redacted."""
        code, out, err = self._cli(["login", "status", "--json"], STATUS_SECONDS)
        data = _envelope(code, out, err, "sign-in status")
        if data["status"] == "not-signed-in":
            return {"signed_in": False, "identity": None}
        if data["status"] != "ok":
            raise CliError("The Rayfin CLI's sign-in status reply wasn't the JSON it documents, so it wasn't used.")
        identity = data.get("identityType")
        return {"signed_in": True,
                "identity": identity if identity in ("user", "service_principal", "external") else "user"}

    def dry_run(self, workspace_id: str) -> dict[str, Any]:
        """``rayfin up --dry-run --json`` for one workspace: what a deploy would do, with nothing deployed.
        Reads the project's files and the workspace from Fabric; writes nothing."""
        if not isinstance(workspace_id, str) or not _GUID.fullmatch(workspace_id):
            raise CliError("Pick a workspace: its id must be a Fabric id (a GUID).")
        code, out, err = self._cli(["up", "--dry-run", "--json", "--workspace-id", workspace_id], DRY_RUN_SECONDS)
        if code == 2:
            raise CliError("The dry run was cancelled.")
        data = _envelope(code, out, err, "dry run")
        data.pop("diagnosticLog", None)  # a path on this PC; the log stays in the project's .rayfin folder
        return {"plan": redact.walk(data)}


def _envelope(code: int, out: bytes, err: bytes, what: str) -> dict[str, Any]:
    """The CLI's JSON reply ``{status, ...}``. ``status: error`` (exit code 1) becomes a CliError with the
    CLI's own message, redacted; a reply that isn't that shape is an error too."""
    if not out.strip():
        raise CliError(f"The Rayfin CLI's {what} gave no reply: " + (_error_text(out, err) or f"exit code {code}"))
    data = _json(out, what)
    if not isinstance(data, dict) or not isinstance(data.get("status"), str):
        raise CliError(f"The Rayfin CLI's {what} reply wasn't the JSON it documents, so it wasn't used.")
    if data["status"] == "error":
        given = data.get("error")
        message = given if isinstance(given, str) else "no reason given"
        raise CliError(f"The Rayfin CLI's {what} failed: " + redact.secrets(message)[:MAX_ERROR_TEXT])
    if code not in (0, 1, 3):
        raise CliError(f"The Rayfin CLI's {what} ended with exit code {code}.")
    return data


def _version(out: bytes) -> str | None:
    match = _VERSION.search(out.decode("utf-8", errors="replace")[:200])
    return match.group(1) if match else None
