"""How much memory this PC has free now, and how much of it a local query may take.

DuckDB, left to itself, takes 80% of the PC's memory, and the SQL page asked for a share of the
total too. On a laptop where other apps already hold most of it, that limit is more than is free:
the query grows past what the PC can give and is ended by the OS (or, on Windows, pages the whole
PC) instead of spilling to disk. A query therefore gets a budget: the smaller of its share of the
total and most of what is free when it starts.

DuckDB's memory_limit doesn't cover everything its process holds. A lakehouse table is read
through an Arrow dataset, whose Parquet reads (row groups read ahead and decoded) sit outside
DuckDB's buffers: at TPC-H scale 5 that was about 2 GB more than the limit. So DuckDB is given
half the budget, and spills what doesn't fit, and the process as a whole is held to the budget
by its own watch (sql_worker.py), which stops it with a clear message instead of letting the OS
end it or page the PC.
"""

from __future__ import annotations

import itertools
import logging
import os
import re
import shutil
from pathlib import Path
from typing import Any

# Of the memory free when a query starts, the share its limit may take. DuckDB's process uses
# somewhat more than its memory_limit (the limit covers its buffers, not Python or the result
# being written), so the limit leaves a quarter for that and for other apps.
FREE_SHARE = 0.75
MIN_MB = 256


def available() -> int | None:
    """Bytes of memory free for a new allocation on this machine, or None when it can't be told.
    On Linux, a memory limit on this process's control group (a container) counts too."""
    try:
        if os.name == "nt":
            import ctypes

            class _Status(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = _Status()
            status.dwLength = ctypes.sizeof(_Status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined]
                return None
            return int(status.ullAvailPhys)
        free = None
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    free = int(line.split()[1]) * 1024
                    break
        group = _group_free()
        if group is not None:
            free = group if free is None else min(free, group)
        return free
    except (OSError, ValueError, AttributeError):
        return None


def _group_free() -> int | None:
    """What this process's memory control group still allows (limit less use), or None without a limit.
    Use leaves out the inactive file cache the kernel takes back under pressure, as Docker and the
    kubelet count it: on a busy machine that cache can fill the group, and free would read as none."""
    try:
        with open("/proc/self/cgroup", encoding="ascii") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    for line in lines:
        _, controllers, path = line.split(":", 2)
        if controllers == "":  # cgroup v2
            base = f"/sys/fs/cgroup{path}"
            limit, used = _read(f"{base}/memory.max"), _read(f"{base}/memory.current")
            cache = _stat(f"{base}/memory.stat", "inactive_file")
        elif "memory" in controllers.split(","):  # cgroup v1
            base = f"/sys/fs/cgroup/memory{path}"
            limit, used = _read(f"{base}/memory.limit_in_bytes"), _read(f"{base}/memory.usage_in_bytes")
            cache = _stat(f"{base}/memory.stat", "total_inactive_file")
        else:
            continue
        if limit is not None and used is not None and limit < 1 << 60:  # v1 writes a huge number for none
            return max(0, limit - (used - min(cache or 0, used)))
    return None


def _stat(path: str, key: str) -> int | None:
    """One counter from a control group's memory.stat ("key value" lines), or None when it isn't there."""
    try:
        with open(path, encoding="ascii") as f:
            for line in f:
                name, _, value = line.partition(" ")
                if name == key and value.strip().isdigit():
                    return int(value)
    except OSError:
        return None
    return None


def _read(path: str) -> int | None:
    try:
        with open(path, encoding="ascii") as f:
            text = f.read().strip()
    except OSError:
        return None
    return int(text) if text.isdigit() else None


def budget(share_mb: int, free: int | None) -> dict[str, int | str]:
    """A query's memory, in MB: ``cap_mb`` for its whole process, ``share_mb`` (its share of the
    PC's memory) held to FREE_SHARE of the ``free`` bytes when that is known; ``duckdb_mb``, half
    of that, for DuckDB's memory_limit; ``bound``, "free" when what was free set the cap, else
    "share"; and ``free_mb``, what was free (0 when unknown)."""
    cap, bound = share_mb, "share"
    if free is not None and int(free * FREE_SHARE / (1 << 20)) < share_mb:
        cap, bound = int(free * FREE_SHARE / (1 << 20)), "free"
    cap = max(2 * MIN_MB, cap)
    return {"cap_mb": cap, "duckdb_mb": max(MIN_MB, cap // 2), "bound": bound,
            "free_mb": int(free / (1 << 20)) if free is not None else 0}


# DuckDB's own default share of the PC's memory, the share a local connection starts from.
LOCAL_SHARE_PERCENT = 80


def local_duckdb_mb(free: int | None) -> int:
    """DuckDB's memory_limit, in MB, for a connection the engine opens for a local run (a local data
    project, the notebook's Spark session, a metadata check): budget's ``duckdb_mb`` for DuckDB's own
    default share of the PC's memory (8 GB assumed when it can't be read), held to what is ``free``.
    That is half of the smaller of 80% of the PC's memory and FREE_SHARE of what is free."""
    from .side_by_side import _memory_gb
    total = _memory_gb()
    return int(budget(int((total or 8) * 1024 * LOCAL_SHARE_PERCENT / 100), free)["duckdb_mb"])


def bound(con: Any, temp_dir: Path, memory_limit: str = "") -> str:
    """Hold the DuckDB connection ``con`` to ``memory_limit`` (or, when empty, local_duckdb_mb of what
    is free now) and have it spill to ``temp_dir`` instead of DuckDB's default, ``.tmp`` in the current
    folder, which may be in OneDrive. DuckDB makes only the last folder of ``temp_dir``, so its parent is
    made here. Returns the limit set."""
    limit = memory_limit or f"{local_duckdb_mb(available())}MB"
    if not _LIMIT.fullmatch(limit):
        raise ValueError(f"not a memory limit: {limit!r}")
    temp_dir.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET memory_limit = '{limit}'")
    con.execute("SET temp_directory = '" + str(temp_dir).replace("'", "''") + "'")
    return limit


log = logging.getLogger(__name__)
_spill_folders = itertools.count()
_SPILL_NAME = re.compile(r"(\d{1,10})-\d+")
_MAX_PID = 2**32 - 1
_LIMIT = re.compile(r"\d+(\.\d+)?\s*(B|KB|MB|GB|TB|KiB|MiB|GiB|TiB|%)", re.I)


def new_spill_folder(kind: str) -> Path:
    """A new DuckDB connection's spill folder, ``<kind>-<pid>-<n>`` under known_folders.spill_folder
    (outside OneDrive): one per connection, because two DuckDB databases spilling to one folder can
    name their temp files alike. DuckDB makes the folder and removes it when the connection closes; a
    process that was killed (by a notebook's memory limit, say) leaves its folder and what it spilled,
    so the ``kind`` folders of processes no longer running are removed here first."""
    from . import known_folders
    from .local_writes_service import pid_running
    base = known_folders.spill_folder()
    try:
        leftovers = [p for p in base.glob(f"{kind}-*-*")
                     if p.is_dir() and not p.is_symlink() and not p.is_junction()]
    except OSError:
        leftovers = []
    for folder in leftovers:
        # A name that isn't <kind>-<pid>-<n> with a pid a process can have is left alone, and one folder
        # that can't be checked or removed never stops the connection that is being opened.
        m = _SPILL_NAME.fullmatch(folder.name[len(kind) + 1:])
        if not m or int(m[1]) > _MAX_PID:
            continue
        try:
            if not pid_running(int(m[1])):
                shutil.rmtree(folder, ignore_errors=True)
        except Exception as exc:  # noqa: BLE001 - a leftover is only tidied up; the new folder doesn't depend on it
            # OverflowError too: on Linux a pid at or above 2**31 doesn't fit os.kill's pid_t.
            log.debug("left spill folder %s as it is: %s", folder, exc)
    return base / f"{kind}-{os.getpid()}-{next(_spill_folders)}"
