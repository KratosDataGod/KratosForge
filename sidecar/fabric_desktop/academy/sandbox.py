"""The Academy learner process (ACD-005): a learner's Python exercise run apart from the engine.

What it is, in the words the app uses (docs/academy/grading-sandbox.md): it runs as you on this
PC, without your sign-in, with time and memory limits. It is not called a sandbox, and nothing is
claimed about the network, until the Windows AppContainer layer (ACD-005b) exists.

Layers:

- **A process of its own** (``python -I -c <_bootstrap.py>``), working folder the exercise
  workspace, stdin closed, an environment built from scratch (no proxies, no FABRIC_/AZURE_ or other
  variables, TEMP and HOME inside the workspace). It has no channel back to the engine: no token
  callback, no lakehouse, no RPC. Its output is stdout and stderr, capped. The process holds no
  tokens and gets none from the app; it runs as the same Windows user, so the person's own
  sign-in cache on disk is theirs to read, as it is from any program they run.
- **Limits.** Windows: the process is created suspended, put in a Job Object (one process only,
  memory, CPU time, killed when the job closes, no breakaway) and only then resumed; the bootstrap
  refuses to run if it isn't in a job. Linux and macOS (CI): its own session, data-size, CPU,
  file-size and open-file limits, and the whole group is killed when it ends. Everywhere: a wall
  clock limit.
- **Guards inside** (_bootstrap.py): the engine's package and sign-in libraries can't be imported,
  an audit hook refuses sockets, child processes, ctypes and writes outside the workspace, and
  reads of the app's package (``grading/`` included) and data folders; Polars, DuckDB, delta-rs,
  pyarrow and pandas readers and writers refuse URLs and paths outside the workspace.

``run`` returns only after the process and everything in its job or group has ended, so a
validator never reads a workspace something is still writing (Security read, must 5).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import sysconfig
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from . import appcontainer
from . import workspace as ws

TIME_LIMIT = 60.0              # seconds of wall clock for one run
CPU_LIMIT = 120                # seconds of CPU time (all threads)
MEMORY_LIMIT = 1024 ** 3       # bytes for the whole job
OUTPUT_LIMIT = 1024 * 1024     # bytes of stdout and of stderr each kept
FILE_LIMIT = 512 * 1024 ** 2   # largest file the process may write (POSIX)
KILL_WAIT = 15.0               # seconds an ended process may take to be gone
BOOTSTRAP = Path(__file__).with_name("_bootstrap.py")
RUNS_AS = "you on this PC, without your sign-in, with time and memory limits"
# Windows: run in an AppContainer (ACD-005b) by default (Chris, 2026-11-05, once Security's five gates
# were met); KRATOSFORGE_ACADEMY_APPCONTAINER=0 turns it off. Delta and PySpark exercises always use
# the v1 process (appcontainer_ok), and a setup that fails falls back to it.
USE_APPCONTAINER = os.environ.get("KRATOSFORGE_ACADEMY_APPCONTAINER", "1") != "0"
PACKAGE_DIR = Path(__file__).resolve().parent.parent       # fabric_desktop, grading/ included
# Packages that hold or reach the person's sign-in, and the engine itself. Then cffi, which calls
# any native library's functions (C's own file functions among them) from Python, and the standard
# library's database modules, which open their files in native code (exercises use DuckDB).
BLOCKED_MODULES = ("fabric_desktop", "msal", "msal_extensions", "pymsalruntime", "azure", "keyring",
                   "win32cred", "mssql_python", "mcp", "cffi", "_cffi_backend", "sqlite3", "_sqlite3", "_gdbm",
                   "_dbm")
# Only these come from the engine's environment; all else is set here. Matched without case on Windows.
_ENV_KEEP = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "PROCESSOR_ARCHITECTURE",
             "NUMBER_OF_PROCESSORS", "LANG", "LC_ALL", "TZ")


def environment(work: Path, parent: dict[str, str] | None = None) -> dict[str, str]:
    """The learner process's environment: a few system variables, and its temp and home folders
    inside the workspace. Nothing else from the engine reaches it."""
    src = os.environ if parent is None else parent
    keep = {k.upper() for k in _ENV_KEEP}
    env = {k: v for k, v in src.items() if k.upper() in keep}
    tmp = str(work / ".tmp")
    env.update({"TEMP": tmp, "TMP": tmp, "TMPDIR": tmp, "HOME": tmp, "USERPROFILE": tmp, "APPDATA": tmp,
                "LOCALAPPDATA": tmp, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1",
                "OPENBLAS_NUM_THREADS": "2", "POLARS_MAX_THREADS": "4", "RAYON_NUM_THREADS": "4"})
    if sys.platform != "win32":
        # The memory limit here (RLIMIT_DATA) counts address space a process reserves, not only what it
        # uses. pyarrow's default pool (mimalloc) reserves 1 GiB the first time it allocates, which left
        # delta-rs and Polars too little room under the 1 GiB limit: one of their allocations failed and
        # Rust aborted the learner's script (SIGABRT). The system pool reserves nothing up front.
        env["ARROW_DEFAULT_MEMORY_POOL"] = "system"
        # Each thread's stack counts too. delta-rs's tokio runtime started a worker per CPU besides its
        # blocking threads, and Polars's jemalloc 9 background threads of 8 MiB each: Academy exercise E80
        # reserved 830-860 MiB, and aborted the same way once in a while when a busy PC pushed it past
        # 1 GiB (WR-1002). With 2 tokio workers and no jemalloc background threads it reserves about 650.
        env["TOKIO_WORKER_THREADS"] = "2"
        env["_RJEM_MALLOC_CONF"] = "background_thread:false"
    return env


def read_roots() -> list[str]:
    """Folders the learner's Python may read besides its workspace: the Python install."""
    roots = {sys.base_prefix, sys.prefix, *(sysconfig.get_paths().get(k, "") for k in ("stdlib", "platstdlib", "purelib", "platlib"))}
    roots.update(p for p in sys.path if p and os.path.isdir(p) and "site-packages" in p)
    return sorted(r for r in roots if r)


def denied_roots(data_root: Path) -> list[str]:
    """Never readable, even inside a read root: the engine package (grading/ is in it), the
    packages BLOCKED_MODULES name, and the app's data folder (the workspace is allowed first only
    for writes; reads under data_root outside the workspace are refused)."""
    out = [str(PACKAGE_DIR), str(Path(data_root).resolve())]
    for name in BLOCKED_MODULES[1:]:
        for root in read_roots():
            cand = Path(root) / name
            if cand.is_dir():
                out.append(str(cand))
    return out


def _check_lib_root(root: Path, work: Path, data_root: Path) -> str:
    """A folder of learner libraries (such as a generated PySpark shim) the process may read and
    import from: a plain folder that holds neither the engine package, the workspace nor the app's
    data folder, and isn't inside the engine package (grading/ is there)."""
    if Path(root).is_symlink() or not Path(root).is_dir():
        raise ws.Refused("A learner library folder must be a plain folder.")
    lib = Path(root).resolve()
    for other in (PACKAGE_DIR, work, Path(data_root).resolve()):
        if lib == other or other.is_relative_to(lib) or (other == PACKAGE_DIR and lib.is_relative_to(other)):
            raise ws.Refused("A learner library folder can't hold or sit in the app's own folders.")
    return str(lib)


def run(work: Path, script: str, data_root: Path, time_limit: float = TIME_LIMIT,
        memory_limit: int = MEMORY_LIMIT, cpu_limit: int = CPU_LIMIT,
        lib_roots: list[Path] | None = None, appcontainer_ok: bool = True) -> dict[str, Any]:
    """Run ``script`` (a file in the workspace) in a learner process. Returns ``{status, exit_code,
    stdout, stderr, seconds, limits, runs_as}``; ``status`` is ok, error, time_limit, memory_limit or
    refused. ``lib_roots``: folders put first on the process's ``sys.path`` and readable, never writable.
    ``appcontainer_ok=False``: this exercise can't run in an AppContainer (Delta exercises: delta-rs
    can't open a table inside one), so it runs in the v1 learner process and ``runs_as`` says so."""
    ws.inside(work, ".")   # the workspace as given is a plain folder, not a link
    # Resolved before the script is looked up, so both carry the same long form of the path:
    # a Windows 8.3 short temp path (RUNNER~1) would otherwise not compare as inside the workspace.
    work = Path(work).resolve()
    path = ws.inside(work, script)
    if not path.is_file() or path.suffix != ".py":
        raise ws.Refused(f"{script} isn't a Python file in the exercise.")
    ws.inside(work, ".tmp", must_exist=False).mkdir(exist_ok=True)   # refused if .tmp is a link
    libs = [_check_lib_root(r, work, data_root) for r in lib_roots or []]
    box = _box(work, libs, Path(data_root)) if appcontainer_ok else None
    if box is not None:
        try:
            return _run(work, path, data_root, libs, time_limit, memory_limit, cpu_limit, box)
        except appcontainer.SetupFailed as exc:   # nothing of the learner's ran: run it the v1 way
            appcontainer._fail(str(exc))
        finally:
            box.close()                               # deletes the profile and its folder
    return _run(work, path, data_root, libs, time_limit, memory_limit, cpu_limit, None)


def _as_workspace(text: str, copy: Path, work: Path) -> str:
    """``text`` with the AppContainer's copy of the workspace (``copy``) written as ``work``, however
    the process spelled it (either slash, any case, its short or long form)."""
    for form in sorted({str(copy), str(Path(copy).resolve())}, key=len, reverse=True):
        pattern = r"[\\/]".join(re.escape(part) for part in re.split(r"[\\/]", form))
        text = re.sub(pattern + r"(?=[\\/'\"\s:)]|$)", lambda _m: str(work), text, flags=re.IGNORECASE)
    return text


def _box(work: Path, libs: list[str], data_root: Path) -> appcontainer.Box | None:
    """This run's AppContainer, or None for the v1 learner process (not Windows, turned off, or
    Windows refused a step; status() then says why)."""
    if sys.platform != "win32" or not USE_APPCONTAINER or not appcontainer.status()["available"]:
        return None
    try:
        return appcontainer.Box(work, BOOTSTRAP, libs, data_root)
    except appcontainer.SetupFailed as exc:
        appcontainer._fail(str(exc))
        return None


def _run(work: Path, path: Path, data_root: Path, libs: list[str], time_limit: float, memory_limit: int,
         cpu_limit: int, box: appcontainer.Box | None) -> dict[str, Any]:
    # The data root is denied for reads, but the workspace lives under it: the hook checks
    # "inside the workspace" first, so the learner reads its own folder and nothing else of the app's.
    here = box.work if box else work   # in an AppContainer, the copy in the profile's folder
    job_name = f"Local\\KratosForgeAcademy-{uuid.uuid4().hex}"   # random, per run
    cfg: dict[str, Any] = {"workspace": str(here), "script": path.relative_to(work).as_posix(),
                           "read_roots": read_roots(), "denied_roots": denied_roots(data_root),
                           "blocked_modules": list(BLOCKED_MODULES), "lib_roots": libs, "job_name": job_name}
    job = _WinJob(memory_limit, cpu_limit, job_name) if sys.platform == "win32" else None
    try:
        if box is not None:
            # The bootstrap checks the job through an inherited QUERY handle (an AppContainer has its
            # own object namespace) and checks its own token is an AppContainer's.
            cfg.update({"job_handle": box.share(job.job if job else None), "appcontainer": True})
        # The bootstrap is read from the install folder (before its hook denies that folder), or from
        # the profile's copy, not passed whole on the command line: Windows caps a command line at
        # 32,767 characters.
        boot = box.bootstrap if box else BOOTSTRAP
        launch = f"P = {str(boot)!r}; exec(compile(open(P, 'rb').read(), P, 'exec'))"
        argv = [sys.executable, "-I", "-X", "utf8", *(["-B"] if box else []), "-c", launch, json.dumps(cfg)]
        started = time.monotonic()
        proc, limiter = _start(argv, here, memory_limit, cpu_limit, job, box)
    except BaseException:
        if job is not None:
            job.close()
        raise
    out: dict[str, bytes] = {}
    readers = [threading.Thread(target=_drain, args=(proc.stdout, out, "stdout"), daemon=True),
               threading.Thread(target=_drain, args=(proc.stderr, out, "stderr"), daemon=True)]
    for t in readers:
        t.start()
    timed_out = False
    try:
        proc.wait(timeout=time_limit)
    except subprocess.TimeoutExpired:
        timed_out = True
    finally:
        limiter.close()          # ends anything left in the job or group, then waits for it
        proc.wait(timeout=KILL_WAIT)
        for t in readers:
            t.join(timeout=5)
        if box is not None:
            proc.close()
    stuck = box is not None and not getattr(limiter, "emptied", False)
    if box is not None and not stuck:
        appcontainer.mirror_back(here, work)   # only from an empty job, links refused
    seconds = round(time.monotonic() - started, 3)
    code = proc.returncode
    stderr = out.get("stderr", b"").decode("utf-8", "replace")
    if stuck:   # something may still be writing in the profile's folder: nothing is copied home
        status = "error"
        stderr += "\nThe app couldn't confirm the exercise's process had ended, so its files weren't copied back."
    elif timed_out:
        status = "time_limit"
    elif limiter.memory_hit() or "MemoryError" in stderr[-2000:]:
        status = "memory_limit"
    elif code == 3 and ("isn't in its job" in stderr or "isn't in its AppContainer" in stderr):
        status = "refused"
    else:
        status = "ok" if code == 0 else "error"
    stdout = out.get("stdout", b"").decode("utf-8", "replace")
    if box is not None:   # the learner's files are named where the person keeps them, not in the profile's copy
        stdout, stderr = _as_workspace(stdout, box.work, work), _as_workspace(stderr, box.work, work)
    return {"status": status, "exit_code": code, "stdout": stdout,
            "stderr": stderr, "seconds": seconds,
            "limits": {"seconds": time_limit, "memory_bytes": memory_limit, "cpu_seconds": cpu_limit},
            "runs_as": appcontainer.RUNS_AS if box else RUNS_AS}


def _drain(stream: Any, out: dict[str, bytes], key: str) -> None:
    kept = bytearray()
    while True:
        chunk = stream.read(65536)
        if not chunk:
            break
        if len(kept) < OUTPUT_LIMIT:
            kept += chunk[: OUTPUT_LIMIT - len(kept)]
    if len(kept) >= OUTPUT_LIMIT:
        kept += b"\n[output cut at 1 MB]"
    out[key] = bytes(kept)


def _start(argv: list[str], work: Path, memory_limit: int, cpu_limit: int, job: Any,
           box: appcontainer.Box | None = None) -> tuple[Any, Any]:
    env = environment(work)
    if box is not None:
        proc: Any = box.start(argv, env)
        try:
            job.hold(proc)       # assigned while suspended; resumed only once it is in the job
        except BaseException:
            proc.kill()
            proc.close()
            raise
        return proc, job
    common: dict[str, Any] = {"cwd": str(work), "env": env, "stdin": subprocess.DEVNULL,
                              "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
    if job is not None:
        flags = 0x00000004 | getattr(subprocess, "CREATE_NO_WINDOW", 0)   # CREATE_SUSPENDED
        proc = subprocess.Popen(argv, creationflags=flags, **common)
        try:
            job.hold(proc)
        except BaseException:
            proc.kill()
            raise
        return proc, job
    limits = _PosixGroup(memory_limit, cpu_limit)
    proc = subprocess.Popen(argv, start_new_session=True, preexec_fn=limits.apply, **common)  # noqa: PLW1509 - limits only
    limits.proc = proc
    return proc, limits


def contained(argv: list[str], cwd: Path, env: dict[str, str], *, timeout: float, memory_limit: int,
              cpu_limit: int, processes: int) -> dict[str, Any]:
    """Run a trusted program (``argv``) on learner input with the learner process's limits, for an
    adapter that runs a PC program rather than learner Python (git_lab). Windows: created suspended,
    put in an unnamed Job Object (at most ``processes`` processes, memory, CPU time, killed when the
    job closes, no breakaway), then resumed. Linux and macOS: its own session with the same rlimits
    as the learner process, and the whole group killed at the end. Returns only after everything
    it started has ended: ``{"exit_code", "stdout", "stderr", "timed_out", "memory_hit"}``."""
    common: dict[str, Any] = {"cwd": str(cwd), "env": env, "stdin": subprocess.DEVNULL,
                              "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
    limiter: Any
    if sys.platform == "win32":
        limiter = _WinJob(memory_limit, cpu_limit, None, processes)
        try:
            flags = 0x00000004 | getattr(subprocess, "CREATE_NO_WINDOW", 0)   # CREATE_SUSPENDED
            proc = subprocess.Popen(argv, creationflags=flags, **common)
        except BaseException:
            limiter.close()
            raise
        try:
            limiter.hold(proc)
        except BaseException:
            proc.kill()
            limiter.close()
            proc.wait(timeout=KILL_WAIT)
            raise
    else:
        limiter = _PosixGroup(memory_limit, cpu_limit)
        proc = subprocess.Popen(argv, start_new_session=True, preexec_fn=limiter.apply, **common)  # noqa: PLW1509 - limits only
        limiter.proc = proc
    out: dict[str, bytes] = {}
    readers = [threading.Thread(target=_drain, args=(proc.stdout, out, "stdout"), daemon=True),
               threading.Thread(target=_drain, args=(proc.stderr, out, "stderr"), daemon=True)]
    for t in readers:
        t.start()
    timed_out = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
    finally:
        limiter.close()          # ends anything left in the job or group, then waits for it
        proc.wait(timeout=KILL_WAIT)
        for t in readers:
            t.join(timeout=5)
    return {"exit_code": proc.returncode, "stdout": out.get("stdout", b""), "stderr": out.get("stderr", b""),
            "timed_out": timed_out, "memory_hit": limiter.memory_hit()}


class _PosixGroup:
    """Linux and macOS (CI and development): resource limits and the process's own session."""

    def __init__(self, memory_limit: int, cpu_limit: int):
        self.memory_limit, self.cpu_limit = memory_limit, cpu_limit
        self.proc: subprocess.Popen[bytes] | None = None

    def apply(self) -> None:   # runs in the child before Python starts
        import resource
        resource.setrlimit(resource.RLIMIT_DATA, (self.memory_limit, self.memory_limit))
        resource.setrlimit(resource.RLIMIT_CPU, (self.cpu_limit, self.cpu_limit))
        resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_LIMIT, FILE_LIMIT))
        resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    def memory_hit(self) -> bool:
        return False

    def close(self) -> None:
        import signal
        if self.proc is None:
            return
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass   # the group has already ended
        self.proc.wait(timeout=KILL_WAIT)


def _query_only_attributes() -> Any:
    """SECURITY_ATTRIBUTES whose DACL grants only JOB_OBJECT_QUERY, to the owner rights SID."""
    import ctypes
    from ctypes import wintypes

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p),
                    ("bInheritHandle", wintypes.BOOL)]

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)  # type: ignore[attr-defined]
    convert = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    sd = ctypes.c_void_p()
    if not convert("D:P(A;;0x0004;;;OW)", 1, ctypes.byref(sd), None):   # SDDL_REVISION_1
        raise OSError("Windows wouldn't make the exercise job's access rules, so it wasn't run.")
    return SecurityAttributes(ctypes.sizeof(SecurityAttributes), sd.value, False)


class _WinJob:
    """A Job Object: one process (or ``processes``), a memory and CPU limit, ended when closed, no
    breakaway. Named for the learner process, so its bootstrap can check it is in this job; unnamed
    (``name`` None) for a program the engine runs, which nothing else can then open."""

    def __init__(self, memory_limit: int, cpu_limit: int, name: str | None, processes: int = 1):
        import ctypes
        from ctypes import wintypes
        from ..kernel_proc import _kernel32   # typed CreateJobObjectW and friends
        self.k = _kernel32()
        self.ctypes, self.wintypes = ctypes, wintypes
        self.ntdll = ctypes.WinDLL("ntdll")  # type: ignore[attr-defined]
        self.ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
        self.k.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
        # Named, so the bootstrap can check it is in this job. The DACL lets others (the learner
        # included) only query it; this handle from creation keeps full access.
        created = 0
        if name is None:
            self.job = self.k.CreateJobObjectW(None, None)
        else:
            sa = _query_only_attributes()
            try:
                self.job = self.k.CreateJobObjectW(ctypes.addressof(sa), name)
                created = ctypes.get_last_error()  # type: ignore[attr-defined]
            finally:
                ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(sa.lpSecurityDescriptor))  # type: ignore[attr-defined]
        if self.job and created == 183:   # ERROR_ALREADY_EXISTS: not ours
            self.k.CloseHandle(self.job)
            self.job = None
        if not self.job:
            raise OSError("Windows wouldn't make a job for the exercise, so it wasn't run.")
        info = _extended()()
        basic = info.BasicLimitInformation
        # KILL_ON_JOB_CLOSE | ACTIVE_PROCESS | JOB_MEMORY | JOB_TIME | DIE_ON_UNHANDLED_EXCEPTION;
        # BREAKAWAY_OK and SILENT_BREAKAWAY_OK are left off, so nothing can leave the job.
        basic.LimitFlags = 0x2000 | 0x0008 | 0x0200 | 0x0004 | 0x0400
        basic.ActiveProcessLimit = max(1, int(processes))
        basic.PerJobUserTimeLimit = int(cpu_limit) * 10_000_000   # 100 ns units
        info.JobMemoryLimit = int(memory_limit)
        if not self.k.SetInformationJobObject(self.job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            self.k.CloseHandle(self.job)
            raise OSError("Windows wouldn't set the exercise's limits, so it wasn't run.")
        self._info = info
        self.peak = 0
        self.emptied = False

    def hold(self, proc: subprocess.Popen[bytes]) -> None:
        handle = int(proc._handle)  # type: ignore[attr-defined]
        if not self.k.AssignProcessToJobObject(self.job, handle):
            raise OSError("Windows wouldn't put the exercise in its job, so it wasn't run.")
        inside = self.wintypes.BOOL(False)   # ask about this job by handle, never NULL ("any job")
        if not self.k.IsProcessInJob(handle, self.job, self.ctypes.byref(inside)) or not inside.value:
            raise OSError("The exercise's process isn't in its job, so it wasn't run.")
        if self.ntdll.NtResumeProcess(handle) != 0:
            raise OSError("The exercise's process couldn't be started.")

    def _peak(self) -> int:
        """The job's peak memory, read while the job handle is open. (A NULL handle would ask about
        the engine's own job, such as a CI runner's, so it is never queried after close.)"""
        if not self.job:
            return 0
        info = _extended()()
        ok = self.k.QueryInformationJobObject(self.job, 9, self.ctypes.byref(info), self.ctypes.sizeof(info), None)
        return int(info.PeakJobMemoryUsed) if ok else 0

    def memory_hit(self) -> bool:
        return self.peak >= self._info.JobMemoryLimit * 0.98

    def active(self) -> int:
        import ctypes
        from ctypes import wintypes

        class Accounting(ctypes.Structure):  # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
            _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                        ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                        ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                        ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]

        acc = Accounting()
        if not self.k.QueryInformationJobObject(self.job, 1, ctypes.byref(acc), ctypes.sizeof(acc), None):
            return 0
        return int(acc.ActiveProcesses)

    def close(self) -> None:
        """End everything in the job and wait until nothing in it runs, then close it."""
        if not self.job:
            return
        self.peak = self._peak()
        self.k.TerminateJobObject(self.job, 1)
        deadline = time.monotonic() + 10
        while self.active() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.emptied = self.active() == 0   # copy-back from an AppContainer run waits on this
        self.k.CloseHandle(self.job)
        self.job = None


def _extended() -> Any:
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):  # JOBOBJECT_BASIC_LIMIT_INFORMATION
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    return Extended
