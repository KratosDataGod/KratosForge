"""JSON log lines for the headless agent: one object per line on stdout and in a rotating file.

Every line carries the time, level, logger, message and the worker name; job and run lines add
``job_id``, ``env``, ``attempt`` and the like through ``extra={"fields": {...}}``. journald, the
Windows event collector or any log shipper (Azure Monitor agent, Fluent Bit) can read them as is.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import faulthandler
import json
import logging
import logging.handlers
import os
import socket
import sys
import threading
import time
from pathlib import Path
from typing import IO, Any

from .redact import walk


class JsonFormatter(logging.Formatter):
    def __init__(self, worker: str):
        super().__init__()
        self.worker, self.host = worker, socket.gethostname()

    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "at": dt.datetime.fromtimestamp(record.created, dt.timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname, "logger": record.name, "message": record.getMessage(),
            "worker": self.worker, "host": self.host}
        line |= getattr(record, "fields", None) or {}
        if record.exc_info:
            line["exception"] = self.formatException(record.exc_info)
        # Nothing credential-shaped reaches a log file or a log shipper. Redacted value by value,
        # before JSON escapes the quotes the patterns look for.
        return json.dumps(_redacted(line), default=str)


def _redacted(value: Any) -> Any:
    return walk(value, stringify=True)  # an object becomes what default=str would write


def setup(worker: str, log_dir: Path | None, level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger("fabric_desktop.agent")
    logger.handlers.clear()
    logger.setLevel(level)
    logger.propagate = False
    fmt = JsonFormatter(worker)
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(fmt)
    logger.addHandler(stream)
    if log_dir:
        log_dir.mkdir(parents=True, exist_ok=True)
        rotating = logging.handlers.RotatingFileHandler(log_dir / "agent.log", maxBytes=20 << 20, backupCount=10,
                                                        encoding="utf-8")
        rotating.setFormatter(fmt)
        logger.addHandler(rotating)
    return logger


def fields(**values: Any) -> dict[str, Any]:
    """``log.info("...", extra=fields(job_id=...))``"""
    return {"fields": values}


CRASH_LOG = "agent-crash.log"
START_LINE = "agent started,"
ENGINE_CRASH_LOG = "engine-crash.log"  # the desktop engine's, in its data folder (server.py)
CRASH_LOG_BYTES = 1 << 20  # past this at a start, the file becomes agent-crash.prev.log
# While it runs, past CRASH_LOG_BYTES only the newest CRASH_LOG_KEEP is kept (trim_crash_log).
CRASH_LOG_KEEP = 256 << 10
CRASH_LOG_TRIMMED = "(earlier fault reports in this file were dropped, because the process ran on after them)"
_crash_file: IO[str] | None = None  # kept open for as long as the agent runs


def report_native_crashes(log_dir: Path, name: str = CRASH_LOG, who: str = "agent") -> bool:
    """A crash in native code (DuckDB, Polars, delta-rs: an access violation, say) ends the agent
    without a Python traceback or a log line. ``faulthandler`` writes one to ``agent-crash.log`` first,
    for every thread: file names, function names and line numbers only, never a value. Nothing is sent
    anywhere; the support bundle includes the file, redacted. False when no report can be kept, or
    when faulthandler is already on (``PYTHONFAULTHANDLER`` or ``-X faulthandler``): that choice stands.
    The desktop engine keeps its own the same way, as ``engine-crash.log`` (``name``), its start lines
    naming it (``who``). Either is kept under CRASH_LOG_BYTES while the process runs (watch_crash_log)."""
    global _crash_file
    if faulthandler.is_enabled():
        return False
    path = log_dir / name
    crash_file = None
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        if path.is_file() and path.stat().st_size > CRASH_LOG_BYTES:
            path.replace(path.with_suffix(".prev.log"))
        crash_file = path.open("a", encoding="utf-8")
        # A trace a start line follows was a crash; one the agent ran on after was a fault native code
        # handled itself (faulthandler also sees those on Windows).
        crash_file.write(f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%dT%H:%M:%SZ} {who} started, pid {os.getpid()}\n")
        crash_file.flush()
        faulthandler.enable(file=crash_file, all_threads=True)
    except (AttributeError, OSError, ValueError) as exc:  # no report then; the agent still runs
        logging.getLogger("fabric_desktop.agent").warning("native crashes won't be reported: %s", exc)
        if crash_file is not None:
            with contextlib.suppress(OSError):  # a failed close mustn't stop the agent starting
                crash_file.close()  # opened but not handed to faulthandler: nothing would write to it
        return False
    if _crash_file is not None:
        _crash_file.close()
    _crash_file = crash_file
    watch_crash_log(path)  # kept under CRASH_LOG_BYTES while the process runs, the agent's too (WR-920)
    return True


def trim_crash_log(path: Path, cap: int = CRASH_LOG_BYTES, keep: int = CRASH_LOG_KEEP) -> bool:
    """Past ``cap``, cuts the file down to its newest ``keep`` bytes, from a line start, under
    CRASH_LOG_TRIMMED. Returns whether it cut. On Windows faulthandler also reports faults that native
    code handles itself (opening a Delta table on OneLake raises thousands), and the process runs on, so
    without this the file grows for as long as it runs. Written in one append, as faulthandler's own
    handle writes, so its writes land at the end after a cut.

    The file can't be cut by writing a new one and renaming it over: faulthandler's handle stays open on
    it, and Windows refuses to replace a file open without delete sharing. So the cut keeps what it read,
    empties the file and writes that back. A report faulthandler writes while the tail is read is read
    too (the second read below), so only one written in the instant between the last read and the
    truncate is lost: a crash in that instant, once every 30 s and only past ``cap`` (WR-920)."""
    with path.open("r+b") as f:
        size = f.seek(0, os.SEEK_END)
        if size <= cap:
            return False
        f.seek(size - keep)
        tail = f.read()
        while more := f.read():  # written by faulthandler while the tail was read: kept too
            tail += more
        f.truncate(0)
    start = tail.find(b"\n") + 1  # 0 when there's no line end: nothing whole is left
    with path.open("ab") as out:
        out.write(CRASH_LOG_TRIMMED.encode() + b"\n" + (tail[start:] if start else b""))
    return True


def watch_crash_log(path: Path, every: float = 30.0) -> threading.Thread:
    """Keeps ``path`` under CRASH_LOG_BYTES while the process runs (trim_crash_log), every ``every`` s."""
    def watch() -> None:
        while True:
            time.sleep(every)
            try:
                trim_crash_log(path)
            except OSError as exc:  # gone or locked: try again next time, the process runs on
                logging.getLogger("fabric_desktop").debug("could not shorten %s: %s", path.name, exc)
    thread = threading.Thread(target=watch, name="crash-log", daemon=True)
    thread.start()
    return thread
