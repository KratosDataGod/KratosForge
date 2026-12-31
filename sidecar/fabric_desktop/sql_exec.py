"""Managed SQL query page runs (SQL-003): a queue, Stop, time limits, paging and export.

Each run gets an id and moves through these states:

    queued -> running -> completed | failed | timed_out
                      -> cancelling -> cancelled        (Stop)
    queued -> cancelled                                 (Stop before it started)

A run is a Python process of its own (sql_worker.py) with a DuckDB memory limit, a temp folder and
external access locked off. Stop and the time limit end that process and nothing else: no
notebook kernel, no other run. At most ``sql_max_concurrent`` run at once; the rest wait queued.

The worker streams the last statement's result into an Arrow IPC file, the run's snapshot. Pages
are read from it by batch (memory mapped), so a 10 million row result is never held in memory and
never counted with COUNT(*): the row count is what the worker wrote. Exports stream the snapshot
to CSV or Parquet in the Downloads folder: written to a ``.partial`` file, never over an existing
file, and removed again when stopped or failed. A snapshot that was cleaned up can't be exported;
the page asks before running the query again.

Snapshots live under ``sql_temp_dir`` (default ``<data>/sql-runs``) and are deleted after
``sql_result_retention_hours``, when more than MAX_KEPT runs are kept, and at start-up for runs
from an earlier session that are past retention. A result the person pinned (``pin``, editor parity
S27: the page's result history) is kept past both until it is unpinned, up to MAX_PINNED at once,
for this session.

A run's target is a lakehouse (above) or, with ``target="local"``, a local data project
(KF-DE-027). A local run doesn't get a process of its own: it runs in the project's own DuckDB
database through LocalEngine.execute_reader, on a thread here. The project's database is a file
only one process can open for writing, and the engine already holds it, so a worker process
couldn't open it; the engine also already stops a query cleanly with con.interrupt() for Stop and
for the time limit. The run otherwise has the same states, queue, snapshot, paging and export.
Its statements are classified for the local target first (sql_policy.py): writes to the project's
own tables run, DROP, TRUNCATE and DELETE or UPDATE without WHERE run only when started again with
``confirm``, and COPY, ATTACH, INSTALL and the like never run.

A run with ``target="warehouse"`` (SQL-004, Preview) runs one T-SQL query that only reads on a Fabric
Data warehouse or a lakehouse's SQL analytics endpoint, in Fabric, so it uses capacity. It has a
process of its own like a lakehouse run (Stop and the time limit end it, which closes the
connection), and asks the engine for an Azure SQL token. warehouse.py says what it checks first.

A warehouse **change** (WH-10) is a warehouse run with ``allow=["warehouse_write"]``, ``confirm``
and ``confirm_name``: the page showed what the script changes and the person confirmed it, naming
the warehouse. The engine checks that name against the one Fabric gives for the item before it
connects, so a change never reaches a warehouse the person didn't name, and refuses every change
while the ``sql_warehouse_writes`` setting is off (Settings › SQL, or the organization's policy).
Its batches run in one transaction (warehouse.py). Its status adds ``affected`` (rows changed) and
``committed``.

A **platform** run (``start_platform``, WR-1091, Preview) runs on a Databricks SQL warehouse or a
Snowflake warehouse, from the SQL page's Runs on picker. Its caller (platform_sql_service.py) holds the
authorization and hands over a runner that opens a read-only session there, so only statements that
read are ever sent (engines/databricks_read_only.py, engines/snowflake_warehouse.py). It runs in a
thread of its own, Stop and the time limit cancel the statement on the warehouse, and its whole result
(up to the runner's row limit) becomes the snapshot, read with ``page`` and ``export`` as any other.

``dry_run`` classifies the statements and says what would run, and what needs confirming, without
running anything, for every target.

A run started with ``statements`` (editor parity S14, Preview) is a script the page split into
statements: the list of their texts. They run one after the other in the run's one session (one DuckDB
connection, or one warehouse connection and its transaction), so a temp view or a variable made by one
is there for the next. Each statement's result is a **part** with a snapshot of its own
(``result-<n>.arrow``), read with ``page`` and ``export`` by its ``part`` number; a statement that
returns no rows says what it did instead (rows changed, on a warehouse). The run stops at the first
statement that fails: the parts before it are kept and can still be paged, the statements after it
never start. Every statement is checked before the first one runs, as a whole script is.

A run started with ``params`` (editor parity S17, Preview) binds its ``:name`` and ``{{name}}``
parameters to typed values (sql_params.py). The values never become SQL text, are never kept after the
run, and never reach the audit trail or the status.

Each finished run adds one ``sql_execution`` line to the audit trail: its id, dialect, lakehouse,
state, permission class, rows and seconds (and target and project for a local run, or the
warehouse for a warehouse run). Never the SQL, the error text, the token or any data.
"""

from __future__ import annotations

import base64
import bisect
import datetime as dt
import decimal
import itertools
import logging
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import pyarrow as pa
from sqlglot import exp

from . import app_settings, csv_cells, free_memory, jsonfile, redact, sql, sql_grid_edit, sql_params, sql_policy, sql_view, warehouse
from .awake_timer import AwakeTimer
from .filenames import file_stem
from .frames import EXCEL_MAX_COLUMNS, EXCEL_MAX_ROWS, ExportNotes, csv_ready_batch, csv_ready_schema, write_xlsx_batches
from . import known_folders

_log = logging.getLogger(__name__)

STATES = ("queued", "running", "cancelling", "completed", "failed", "cancelled", "timed_out")
FINISHED = ("completed", "failed", "cancelled", "timed_out")
MAX_KEPT = 20  # finished runs whose snapshots are kept, newest first
MAX_STATEMENTS = 200  # statements one run may hold (S14)
MAX_EXPORTS_KEPT = 50  # finished exports whose status can still be asked for, newest first; running ones always
MAX_PINNED = 10  # results kept past MAX_KEPT and retention because the person pinned them (S27)
EXPORT_FORMATS = ("csv", "parquet", "xlsx", "json")
EXPORT_BATCH_ROWS = 65_536
LOCAL_BATCH_ROWS = 65_536
# What each target may ever allow. A local run allows all of its classes unless the caller narrows it.
TARGET_ALLOWS = {"lakehouse": ("read_only", "local_mutation"),
                 "local": ("read_only", "local_mutation", "local_project_write"),
                 "warehouse": ("read_only", "warehouse_write")}
LOCAL_DIALECTS = ("duckdb", "spark", "tsql")
PLATFORM_DIALECTS = ("databricks", "snowflake")


class PlatformStopped(Exception):
    """A platform run was stopped (Stop or the time limit) before its rows were kept."""


# How long closing the app waits, in all, for the runs it stopped to end and write their audit lines.
# The processes are killed first (TerminateProcess on Windows), so they end almost at once; this only
# bounds a PC too busy to schedule them.
SHUTDOWN_WAIT_SECONDS = 10.0


def memory_budget(percent: int) -> dict[str, Any]:
    """A run's memory (free_memory.budget): ``percent`` of this PC's memory (8 GB assumed when it
    can't be read), held to most of what is free when the run starts, so a busy PC's run spills to
    disk or stops with a clear message instead of running the PC out of memory."""
    from .side_by_side import _memory_gb
    total = _memory_gb()
    return free_memory.budget(int((total or 8) * 1024 * percent / 100), free_memory.available())


def memory_mb(percent: int) -> int:
    """A run's DuckDB memory limit in MB (memory_budget's ``duckdb_mb``)."""
    return int(memory_budget(percent)["duckdb_mb"])


def run_threads(limits: dict[str, Any]) -> int:
    """DuckDB threads for one run: this PC's cores shared by the runs allowed at once."""
    return max(1, (os.cpu_count() or 2) // max(1, int(limits["sql_max_concurrent"])))


def time_limit_message(source: str, seconds: float) -> str:
    """The message for a run its time limit stopped, by where the limit came from ("" if unknown).

    Local and lakehouse/warehouse runs share it so the wording can't drift between them."""
    minutes = f"{seconds / 60:g} minutes"
    return {"sql": f"Stopped after the time limit ({minutes}, Settings › SQL).",
            "policy": f"Stopped after your organization's time limit ({minutes}).",
            "project": f"Stopped after the project's time limit ({minutes}, in the project's settings)."}.get(source, "")


def _change_kept(change: bool, committing: bool) -> str:
    """What a stopped warehouse change kept: nothing before its commit was sent, and maybe all of it after."""
    if not change:
        return ""
    if committing:
        return (" The change was being committed, so it may or may not have been kept. Check the tables it changes "
                "before running it again.")
    return " The change was rolled back, so nothing was kept."


class RerunNeeded(Exception):
    """The run's snapshot is gone; the query has to run again."""


def _whole(path: Path, rows: int) -> pa.Table:
    """Every row of a snapshot, or RerunNeeded when it holds fewer than the run wrote (WR-225): a sort, a
    filter, a column's statistics or Compare never works on part of a result without saying so."""
    with pa.memory_map(str(path)) as source:
        table = pa.ipc.open_file(source).read_all()
    if table.num_rows != rows:
        raise RerunNeeded(f"This result's file on this PC holds {table.num_rows:,} of the {rows:,} rows the "
                          "query returned. Run the query again to see them.")
    return table


@dataclass
class Execution:
    id: str
    query: str = field(repr=False)
    dialect: str
    lakehouse: dict[str, Any]
    allow: tuple[str, ...]
    folder: Path
    created: float = field(default_factory=time.time)
    started: float | None = None
    ended: float | None = None
    state: str = "queued"
    rows: int = 0
    batches: list[int] = field(default_factory=list)
    offsets: list[int] = field(default_factory=list)  # first row of each batch
    columns: list[dict[str, str]] = field(default_factory=list)
    permission: str = ""
    error: str = ""
    error_kind: str = ""
    refused: dict[str, Any] | None = None
    notes: list[str] = field(default_factory=list)  # local T-SQL: where this PC's answer can differ from a warehouse's
    proc: subprocess.Popen[str] | None = field(default=None, repr=False)
    timer: AwakeTimer | None = field(default=None, repr=False)
    reader: threading.Thread | None = field(default=None, repr=False)  # follows the run; writes the audit line
    stop_reason: str = ""  # "cancel" or "timeout" once the engine ended the process
    cancel_sent: bool = False  # a platform run's session took the Stop (platform_sql_service watches for one it missed)
    time_limit_s: float = 0.0
    time_limit_from: str = ""  # "sql" (Settings › SQL), "policy" (the organization's); local also "caller" or "project"
    target: str = "lakehouse"  # or "local": a local data project's database
    project: str = ""  # local target: the project's id
    project_name: str = ""
    confirm: bool = False  # local target: DROP, TRUNCATE, DELETE/UPDATE without WHERE may run
    timeout_s: float | None = None  # local target: a caller's own time limit, in seconds
    warehouse: dict[str, Any] = field(default_factory=dict)  # warehouse target: the item, its server and database
    confirm_name: str = ""  # warehouse change: the warehouse the person confirmed, checked against Fabric's name
    affected: int = 0  # warehouse change: rows its statements changed
    plan: bool = False  # warehouse or lakehouse target: the estimated plan, not the rows (WH-09, S39)
    profile: bool = False  # lakehouse target: the query run under DuckDB's profiler, its steps not its rows (S40)
    precondition: dict[str, Any] | None = None  # a deploy change: the object as its preview saw it (#947)
    expect_one: bool = False  # S35 grid edit: each statement must change exactly one row, or nothing is kept
    committed: bool = False
    committing: bool = False  # warehouse change: the commit was sent, so a Stop may come after it was kept
    failed_batch: int = 0  # warehouse run: the batch that was running when it failed (1-based), 0 if none
    units: list[str] = field(default_factory=list, repr=False)  # S14: the script's statements, each a part
    params: list[dict[str, Any]] = field(default_factory=list, repr=False)  # S17: the values, until the run starts
    parts: list[dict[str, Any]] = field(default_factory=list)  # S14: each finished statement's result
    current: int = 0  # S14: the statement running now (1-based), 0 before the first
    failed_statement: int = 0  # S14: the statement that failed (1-based), 0 if none
    pinned: bool = False  # kept past MAX_KEPT and the retention time until unpinned (S27)
    versions: dict[str, int] = field(default_factory=dict)  # lakehouse target: each table's Delta version read
    # platform target (WR-1091): where it runs, as the page names it ({engine, platform, connection, label,
    # warehouse, account, role}), the runner that opens a read-only session there, and that session (for Stop).
    platform: dict[str, Any] = field(default_factory=dict)
    runner: Callable[[Execution], pa.Table | None] | None = field(default=None, repr=False)
    session: Any = field(default=None, repr=False)

    def __setattr__(self, name: str, value: Any) -> None:
        # started, ended and created stay the wall-clock times the page shows; each is also stamped on the
        # monotonic clock, so a run's seconds stay right when the PC's clock is changed mid-run (by hand or
        # by a time sync). DST doesn't move time.time, but a manual change does.
        if name in ("created", "started", "ended") and value is not None:
            object.__setattr__(self, f"_mono_{name}", time.monotonic())
        object.__setattr__(self, name, value)

    def seconds(self) -> float:
        """How long the run has taken (or took), from the monotonic clock: never negative, and not moved by a
        change to the PC's clock. Counted from the start, or from creation for a run that never started."""
        begin = getattr(self, "_mono_started", None) if self.started else getattr(self, "_mono_created", None)
        if begin is None:
            return 0.0
        end = getattr(self, "_mono_ended", None) if self.ended else None
        return max(0.0, (end if end is not None else time.monotonic()) - begin)

    @property
    def snapshot(self) -> Path:
        if self.units and self.parts:  # S14: the run's own result is its last statement's
            return self.part_file(self.parts[-1]["statement"])
        return self.folder / "result.arrow"

    def status(self) -> dict[str, Any]:
        """What the page shows: never the SQL or the token."""
        return {"id": self.id, "state": self.state, "target": self.target, "dialect": self.dialect,
                "lakehouse": self.lakehouse.get("name", ""), "project": self.project_name,
                "warehouse": self.warehouse.get("database", ""),
                "created": self.created, "started": self.started, "ended": self.ended,
                "seconds": round(self.seconds(), 2) if self.started else 0.0,
                "rows": self.rows, "columns": self.columns, "permission": self.permission,
                "error": self.error, "error_kind": self.error_kind, "refused": self.refused,
                "time_limit_minutes": round(self.time_limit_s / 60, 2),
                **({"time_limit_from": self.time_limit_from, "notes": self.notes} if self.target == "local" else {}),
                **({"change": True, "affected": self.affected, "committed": self.committed}
                   if "warehouse_write" in self.allow else {}),
                **({"failed_batch": self.failed_batch} if self.failed_batch else {}),
                **({"plan": True} if self.plan else {}),
                **({"profile": True} if self.profile else {}),
                **({"statements": len(self.units), "statement": self.current, "failed_statement": self.failed_statement,
                    "parts": [_part_status(p) for p in self.parts]} if self.units else {}),
                **({"pinned": True} if self.pinned else {}),
                **({"versions": dict(self.versions)} if self.versions else {}),
                **({"platform": dict(self.platform)} if self.target == "platform" else {}),
                "snapshot": self.state == "completed" and self.snapshot.exists()}

    def part_file(self, n: int) -> Path:
        return self.folder / f"result-{int(n)}.arrow"


def _part_status(part: dict[str, Any]) -> dict[str, Any]:
    """A part as the page sees it: never its batch sizes, which only paging uses."""
    return {k: v for k, v in part.items() if k not in ("batches", "offsets")}


@dataclass
class Export:
    id: str
    execution: str
    format: str
    path: Path
    state: str = "running"  # running, completed, failed, cancelled
    rows: int = 0
    total: int = 0
    error: str = ""
    cancel: threading.Event = field(default_factory=threading.Event)
    notes: list[str] = field(default_factory=list)  # what the file couldn't keep exactly (WR-221), once it's done
    raw: bool = False  # CSV: Keep raw values, so no cell is protected (WR-228)
    protected: int = 0  # CSV: text cells that got an apostrophe so a spreadsheet doesn't run them (WR-228)

    def status(self) -> dict[str, Any]:
        return {"id": self.id, "execution": self.execution, "format": self.format, "path": str(self.path),
                "state": self.state, "rows": self.rows, "total": self.total, "error": self.error,
                "notes": list(self.notes), "raw": self.raw, "protected": self.protected}


class SqlExecutions:
    """The SQL page's runs on this PC. One per engine (Service.sql_runs)."""

    def __init__(self, root: Path, token: Callable[[], str], audit: Callable[..., None] | None = None,
                 limits: Callable[[], dict[str, Any]] = app_settings.sql_limits,
                 command: list[str] | None = None, downloads: Callable[[], Path] | None = None,
                 schemas_enabled: Callable[[dict[str, Any]], bool] = lambda _ref: True, test_lake: Path | None = None,
                 local_engine: Callable[[str], Any] | None = None,
                 warehouse_token: Callable[[], str] | None = None,
                 resolve_warehouse: Callable[[dict[str, Any]], warehouse.Endpoint] | None = None):
        self.root = Path(root)
        self._warehouse_token = warehouse_token
        self._resolve_warehouse = resolve_warehouse  # a warehouse ref -> its server and database, from Fabric
        self._local_engine = local_engine  # project id or name -> its LocalEngine (localdata/)
        self._token = token
        self._schemas_enabled = schemas_enabled
        self._audit = audit
        self._limits = limits
        self.command = command or [sys.executable, "-m", "fabric_desktop.sql_worker"]
        self._downloads = downloads or known_folders.export_folder
        self._lock = threading.RLock()
        self._runs: dict[str, Execution] = {}
        self._exports: dict[str, Export] = {}
        self._order = itertools.count()
        self._cleaned_at_start = False
        # Tests only, never set by a call: read the lakehouse's tables from local Delta folders here.
        self.test_lake = test_lake

    # ---- folders and limits

    def base(self) -> Path:
        configured = str(self._limits().get("sql_temp_dir") or "")
        if configured and known_folders.in_onedrive(configured):  # set before OneDrive was refused, or by policy
            _log.warning("The SQL temp folder %s is in OneDrive, so the app's own folder is used instead.", configured)
            configured = ""
        return Path(configured) if configured else self.root / "sql-runs"

    def _memory_budget(self, percent: int) -> dict[str, Any]:
        return memory_budget(percent)

    # ---- starting and stopping

    def start(self, query: str, lakehouse_ref: dict[str, Any] | None = None, dialect: str = "spark",
              allow: list[str] | None = None, target: str = "lakehouse", project: str = "",
              confirm: bool = False, dry_run: bool = False, timeout: float | None = None,
              warehouse_ref: dict[str, Any] | None = None, confirm_name: str = "",
              estimated_plan: bool = False, precondition: dict[str, Any] | None = None,
              profile: bool = False, statements: list[str] | None = None,
              params: list[dict[str, Any]] | None = None, expect_one: bool = False) -> dict[str, Any]:
        """Queue a run. ``target="local"`` runs it in local data project ``project`` instead of
        against ``lakehouse_ref``; ``confirm`` lets its DROP, TRUNCATE and DELETE or UPDATE without
        WHERE run; ``timeout`` (seconds, local only) replaces the SQL page's time limit, except that a
        limit set by the organization's policy can only be shortened by it.

        ``target="warehouse"`` runs one T-SQL query that reads on ``warehouse_ref``
        (``workspace_id``, ``item_id``, ``kind`` "warehouse" or "endpoint"), in Fabric. With
        ``allow=["warehouse_write"]`` it is a change: it runs only with ``confirm`` and
        ``confirm_name``, the warehouse's name as the person confirmed it. With ``estimated_plan``
        (WH-09) a query that reads isn't run: Fabric returns how it would run it, as showplan XML. A change
        with ``precondition`` (warehouse.precondition_problem) runs only if that object is still as a
        deploy's preview saw it; otherwise nothing is sent (#947).

        On a lakehouse (editor parity S39, S40), ``estimated_plan`` returns how DuckDB would run one
        query that reads, without running it (EXPLAIN), and ``profile`` runs it under DuckDB's profiler
        (EXPLAIN ANALYZE) and returns each step's rows and time instead of the rows. Both answer with one
        row of JSON, read with ``page`` as any result.

        ``statements`` (S14) runs the script as these statements, each with a result of its own (a part);
        ``query`` is then ignored. Not with a plan, a profile or a local data project.

        ``params`` (S17) are the query's parameters, [{name, type, value}], bound as typed values.

        ``expect_one`` (S35, a warehouse change of ``statements``) requires each statement to change exactly
        one row; one that changes none or several fails the run, and nothing is kept."""
        if params is not None:
            sql_params.typed(params)  # a value that doesn't fit its type fails here, before anything is queued
            if target == "local" or estimated_plan or profile:
                raise ValueError("Query parameters are for a lakehouse or a warehouse query.")
            tsql = target == "warehouse"
            backslash = not tsql and dialect == "spark"  # only Spark strings take \' (sql_params.py)
            dollar = not tsql and dialect == "duckdb"  # sqlglot reads DuckDB's SELECT :a as an alias
            query = sql_params.as_colons(query, tsql, backslash, dollar) if isinstance(query, str) else query
            if isinstance(statements, list):
                statements = [sql_params.as_colons(t, tsql, backslash, dollar) if isinstance(t, str) else t
                              for t in statements]
        units: list[str] = []
        if statements is not None:
            if (not isinstance(statements, list) or not statements or len(statements) > MAX_STATEMENTS
                    or not all(isinstance(t, str) and t.strip() for t in statements)):
                raise ValueError(f"statements must be 1 to {MAX_STATEMENTS} statements, none of them empty.")
            if target == "local" or estimated_plan or profile:
                raise ValueError("Several statements, each with its result, run on a lakehouse or a warehouse.")
            units = warehouse.change_units(statements) if target == "warehouse" and "warehouse_write" in (allow or []) \
                else list(statements)
            query = warehouse.join_units(units) if target == "warehouse" else ";\n".join(t.rstrip().rstrip(";") for t in units)
        if not isinstance(query, str) or not query.strip():
            raise ValueError("The query is empty.")
        if target not in TARGET_ALLOWS:
            raise ValueError(f"target must be one of {tuple(TARGET_ALLOWS)}, got {target!r}")
        engine = None
        if target == "warehouse":
            if dialect != "tsql":
                raise ValueError("A warehouse runs T-SQL: pick T-SQL as the dialect.")
            if not isinstance(warehouse_ref, dict) or warehouse_ref.get("kind") not in warehouse.KINDS or not all(
                    isinstance(warehouse_ref.get(k), str) and warehouse_ref[k] for k in ("workspace_id", "item_id")):
                raise ValueError("Pick a warehouse or SQL analytics endpoint to run the query on.")
        elif target == "lakehouse":
            if not isinstance(lakehouse_ref, dict) or not all(isinstance(lakehouse_ref.get(k), str) and lakehouse_ref[k]
                                                              for k in ("workspace_id", "lakehouse_id", "name")):
                raise ValueError("Pick a lakehouse to run the query against.")
        else:
            if not isinstance(project, str) or not project:
                raise ValueError("Pick a local data project to run the query in.")
            if dialect not in LOCAL_DIALECTS:
                raise ValueError(f"A local data project runs {' or '.join(LOCAL_DIALECTS)} SQL, not {dialect!r}.")
            if self._local_engine is None:
                raise ValueError("Local data projects aren't available here.")
            engine = self._local_engine(project)  # KeyError for a project that doesn't exist
        permitted = TARGET_ALLOWS[target]
        allowed = tuple(dict.fromkeys(["read_only", *(permitted[1:] if allow is None and target == "local" else allow or [])]))
        if any(a not in permitted for a in allowed):
            # OneLake writes and Fabric changes are never allowed from the SQL page, whoever asks.
            if target == "local":
                raise PermissionError("A local data project run can read and change the project's own tables, "
                                      "never files elsewhere on this PC, extensions or Fabric.")
            if target == "warehouse":
                raise PermissionError("A warehouse run reads, or changes the warehouse after you confirm it; "
                                      "nothing else is allowed.")
            raise PermissionError("The SQL page can only read tables and change a run's own session on this PC.")
        change = target == "warehouse" and "warehouse_write" in allowed
        if estimated_plan and (target == "local" or change):
            raise ValueError("An estimated plan is for a lakehouse or warehouse query that reads.")
        if profile and (target != "lakehouse" or estimated_plan):
            raise ValueError("A query profile is for a lakehouse query, and isn't an estimated plan.")
        if (estimated_plan or profile) and target == "lakehouse" and tuple(allowed) != ("read_only",):
            raise ValueError("A plan or profile is for a query that only reads.")
        if precondition is not None:
            if not change:
                raise ValueError("A precondition is for a warehouse change.")
            problem = warehouse.precondition_problem(precondition)
            if problem:
                raise ValueError(f"The change wasn't sent: {problem}.")
        if expect_one and not (change and units):
            raise ValueError("expect_one is for a warehouse change of several statements.")
        writes_setting = app_settings.load()["sql_warehouse_writes"] if change else {}
        if change and not writes_setting["value"]:
            raise PermissionError("Warehouse changes are turned off in Settings › SQL"
                                  + (" by your organization." if writes_setting["source"] == "policy" else "."))
        if change and not dry_run and not (confirm and isinstance(confirm_name, str) and confirm_name.strip()):
            raise PermissionError("A warehouse change runs only after you confirm it, naming the warehouse.")
        if dry_run:
            return self._plan(query, dialect, target, allowed, confirm, units)
        if not self._cleaned_at_start:
            self._cleaned_at_start = True
            self.cleanup(earlier_sessions=True)
        run_id = uuid.uuid4().hex[:12]
        folder = self.base() / run_id
        run = Execution(id=run_id, query=query, dialect=dialect, lakehouse=dict(lakehouse_ref or {}), allow=allowed,
                        folder=folder, target=target, confirm=bool(confirm),
                        timeout_s=None if timeout is None else float(timeout), units=units, params=list(params or []))
        if target == "warehouse":
            assert warehouse_ref is not None
            run.warehouse = {k: warehouse_ref[k] for k in ("workspace_id", "item_id", "kind")}
            run.confirm_name = confirm_name.strip() if change else ""
            run.plan = bool(estimated_plan)
            run.expect_one = bool(expect_one)
            run.precondition = ({k: precondition[k] for k in warehouse.PRECONDITION_KEYS if k in precondition}
                                if precondition is not None else None)
            stop = sql_policy.refused(warehouse.unit_verdicts(units, writes=change) if units
                                      else warehouse.verdicts(query, writes=change), allowed)  # before Fabric is asked anything
            if stop is not None:
                return self._refuse(run, stop)
            if self._resolve_warehouse is None:
                raise ValueError("Warehouse queries aren't available here.")
        if target == "lakehouse":
            run.plan, run.profile = bool(estimated_plan), bool(profile)
        if engine is not None:
            run.project, run.project_name = engine.project.id, engine.project.name
        with self._lock:
            self._runs[run_id] = run
        if target == "warehouse":
            # Finding the server asks Fabric, so it happens off this call (sql_start answers at once);
            # the run waits queued until it's known.
            threading.Thread(target=self._find_warehouse, args=(run,), daemon=True, name=f"sql-find-{run_id}").start()
            return run.status()
        self._pump()
        return run.status()

    def start_platform(self, query: str, dialect: str, platform: dict[str, Any],
                       runner: Callable[[Execution], pa.Table | None]) -> dict[str, Any]:
        """Queue a read-only run on a platform warehouse (WR-1091, Preview): Databricks SQL or Snowflake.
        ``runner`` opens a read-only session there under the authorization its caller already holds,
        runs the query, and returns the whole result (or None for a statement with no rows); it may set
        ``run.session`` so Stop can cancel the statement on the warehouse. The rows land in the run's
        snapshot as any other run's, so paging, sorting, Chart, Export and Compare work the same."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("The query is empty.")
        if dialect not in PLATFORM_DIALECTS:
            raise ValueError(f"A platform warehouse runs {' or '.join(PLATFORM_DIALECTS)} SQL, not {dialect!r}.")
        if not callable(runner):
            raise ValueError("Platform queries aren't available here.")
        if not self._cleaned_at_start:
            self._cleaned_at_start = True
            self.cleanup(earlier_sessions=True)
        run_id = uuid.uuid4().hex[:12]
        run = Execution(id=run_id, query=query, dialect=dialect, lakehouse={}, allow=("read_only",),
                        folder=self.base() / run_id, target="platform", platform=dict(platform), runner=runner)
        with self._lock:
            self._runs[run_id] = run
        self._pump()
        return run.status()

    def _launch_platform(self, run: Execution, limits: dict[str, Any]) -> None:
        minutes = float(limits["sql_time_limit_minutes"] or 0)
        if minutes:
            run.time_limit_s, run.time_limit_from = minutes * 60, "policy" if limits.get("sql_time_limit_by_policy") else "sql"
            # Kept on the run, as a Fabric run's is, and cancelled when the run ends (_run_platform).
            run.timer = AwakeTimer(run.time_limit_s, self._platform_time_up, args=(run,))
            run.timer.start()
        run.state, run.started = "running", time.time()
        run.reader = threading.Thread(target=self._run_platform, args=(run,), daemon=True, name=f"sql-run-{run.id}")
        run.reader.start()

    def _platform_time_up(self, run: Execution) -> None:
        with self._lock:
            if run.state != "running":
                return
            run.state, run.stop_reason = "cancelling", "timeout"
        self._cancel_platform(run)

    @staticmethod
    def _cancel_platform(run: Execution) -> None:
        """Stop the statement on the warehouse, so it stops using credits or DBUs. A run whose session
        isn't open yet stops as it opens (_run_platform checks stop_reason)."""
        session = run.session
        if session is not None:
            try:
                run.cancel_sent = bool(session.cancel())
            except Exception as exc:  # noqa: BLE001 - the run reports how it ended either way
                run.cancel_sent = True  # the warehouse answered; asking again won't help
                print(f"sql: couldn't cancel on the warehouse: {type(exc).__name__}", file=sys.stderr)

    def _run_platform(self, run: Execution) -> None:
        from .engines.contract import Unsupported
        state, kind, error = "completed", "", ""
        rows, batches, columns = 0, [], []
        try:
            assert run.runner is not None
            table = run.runner(run)
            if run.stop_reason:
                raise PlatformStopped()
            if table is None:
                table = pa.table({})
            with pa.ipc.new_file(str(run.snapshot), table.schema) as writer:
                for batch in table.to_batches(max_chunksize=LOCAL_BATCH_ROWS):
                    if batch.num_rows:
                        writer.write_batch(batch)
                        rows += batch.num_rows
                        batches.append(batch.num_rows)
            columns = [{"name": f.name, "type": str(f.type)} for f in table.schema]
        except PlatformStopped:
            state, error = "cancelled", "Stopped."
        except Unsupported as exc:  # refused before anything was sent (read-only check, or the engine's own)
            state, kind, error = "failed", "permission", str(exc)
        except Exception as exc:  # noqa: BLE001 - the warehouse's own error, shown in place of the rows
            state, kind, error = "failed", "platform", redact.secrets(str(exc))[:4000]
        if run.stop_reason and state != "completed":
            state = "timed_out" if run.stop_reason == "timeout" else "cancelled"
            if state == "timed_out":
                kind, error = "timeout", time_limit_message(run.time_limit_from, run.time_limit_s) or error
        with self._lock:
            if run.timer is not None:
                run.timer.cancel()
            run.ended = time.time()
            run.session = None
            run.runner = None
            run.state, run.error_kind, run.error = state, kind, error
            if kind == "permission":
                run.permission = "refused"
            if state == "completed":
                run.rows, run.batches, run.columns = rows, batches, columns
                run.offsets = list(itertools.accumulate([0, *batches[:-1]])) if batches else []
            else:
                shutil.rmtree(run.folder, ignore_errors=True)
            self._finished(run)
        self._pump()

    def _find_warehouse(self, run: Execution) -> None:
        assert self._resolve_warehouse is not None
        try:
            endpoint = self._resolve_warehouse(run.warehouse)
        except Exception as exc:  # noqa: BLE001 - signed out, no access or not found: the run fails with why
            with self._lock:
                if run.state == "queued":
                    run.state, run.ended, run.error_kind = "failed", time.time(), "fabric"
                    run.error = f"Couldn't find the warehouse's SQL connection in Fabric: {exc}"
                    self._finished(run)
            return
        with self._lock:
            if run.confirm_name and run.confirm_name != endpoint.database:
                if run.state == "queued":
                    run.state, run.ended, run.error_kind = "failed", time.time(), "permission"
                    run.permission = "warehouse_write"
                    run.error = (f"You confirmed a change to {run.confirm_name}, but Fabric names this warehouse "
                                 f"{endpoint.database}, so nothing was sent. Check which warehouse the page is on.")
                    self._finished(run)
                return
            run.warehouse.update(server=endpoint.server, database=endpoint.database)
        self._pump()

    def _plan(self, query: str, dialect: str, target: str, allowed: tuple[str, ...], confirm: bool,
              units: list[str] | None = None) -> dict[str, Any]:
        """A dry run: what each statement is and whether the run would be refused or need
        confirming. Nothing runs and no run is kept."""
        writes = "warehouse_write" in allowed
        verdicts = ((warehouse.unit_verdicts(units, writes=writes) if units else warehouse.verdicts(query, writes=writes))
                    if target == "warehouse" else sql_policy.classify(_policy_statements(query, dialect), target))
        stop = sql_policy.refused(verdicts, allowed, bool(confirm))
        return {"dry_run": True, "target": target, "dialect": dialect,
                "permission": sql_policy.strongest(verdicts),
                "statements": [{"statement": v.statement, "permission": v.kind, "reason": v.reason,
                                "confirm": v.confirm} for v in verdicts],
                "confirm_required": bool(stop is not None and stop.kind in allowed and stop.confirm),
                "refused": None if stop is None else _refusal(stop)}

    def _refuse(self, run: Execution, stop: sql_policy.Verdict) -> dict[str, Any]:
        """A run refused before anything was sent: kept as failed, with why, like a worker's refusal."""
        run.state, run.error_kind, run.permission = "failed", "permission", stop.kind
        run.started = run.ended = time.time()
        run.error = (f"Statement {stop.statement} was refused ({stop.reason}), so nothing was sent. "
                     + ("A warehouse change can't do this." if "warehouse_write" in run.allow
                        else "A warehouse run only reads."))
        run.refused = {"permission": stop.kind, "statement": stop.statement, "label": sql_policy.LABELS.get(stop.kind, "")}
        with self._lock:
            self._runs[run.id] = run
            self._finished(run)
        return run.status()

    def cancel(self, run_id: str) -> dict[str, Any]:
        """Stop: a queued run never starts; a running one has its own process ended."""
        run = self._get(run_id)
        with self._lock:
            if run.state == "queued":
                run.state, run.ended = "cancelled", time.time()
                self._finished(run)
            elif run.state == "running":
                run.state, run.stop_reason = "cancelling", "cancel"
                self._end_process(run)
        return run.status()

    def status(self, run_id: str) -> dict[str, Any]:
        return self._get(run_id).status()

    def pin(self, run_id: str, pinned: bool = True) -> dict[str, Any]:
        """Keep a finished run's result past MAX_KEPT and the retention time (S27), or let it go again.
        At most MAX_PINNED at once. Pinning runs nothing; unpinning may clean the result up at once."""
        run = self._get(run_id)
        with self._lock:
            if pinned and not run.pinned:
                if run.state != "completed" and not run.parts:
                    raise ValueError("Only a query's result can be pinned, and this run has none.")
                if not run.folder.is_dir():
                    raise RerunNeeded("This result was cleaned up, so it can't be pinned. Run the query again.")
                if sum(r.pinned for r in self._runs.values()) >= MAX_PINNED:
                    raise ValueError(f"Up to {MAX_PINNED} results can be pinned at once. Unpin one first.")
            run.pinned = bool(pinned)
        if not pinned:
            self.cleanup()
        return run.status()

    def recent(self) -> list[dict[str, Any]]:
        with self._lock:
            runs = sorted(self._runs.values(), key=lambda r: r.created, reverse=True)
        return [r.status() for r in runs]

    def shutdown(self) -> None:
        """The app is closing: end every run's process, then wait (briefly) for each run's reader to record
        how it ended. The readers are daemon threads, so without the wait the engine could exit first and a
        run stopped by the app closing, a warehouse change that committed just before among them, would
        have no audit line."""
        with self._lock:
            procs, readers = [], []
            for run in self._runs.values():
                if run.state in ("running", "cancelling"):
                    run.stop_reason = run.stop_reason or "cancel"
                    self._end_process(run)
                    if run.proc is not None:
                        procs.append(run.proc)
                    if run.reader is not None:
                        readers.append(run.reader)
            for export in self._exports.values():
                export.cancel.set()
        # Every process was told to end above, so they all stop at once; waiting for each against one
        # shared deadline (not 10 s apiece) keeps the close to about the slowest run, however many are open.
        # min(): when the clock hasn't moved, deadline - now can round to a hair over the wait itself.
        deadline = time.monotonic() + SHUTDOWN_WAIT_SECONDS

        def left() -> float:
            return max(0.0, min(SHUTDOWN_WAIT_SECONDS, deadline - time.monotonic()))
        for proc in procs:
            try:
                proc.wait(left())
            except subprocess.TimeoutExpired:
                pass
        for reader in readers:
            reader.join(left())

    def _get(self, run_id: str) -> Execution:
        with self._lock:
            run = self._runs.get(run_id)
        if run is None:
            raise KeyError(f"No SQL run {run_id!r} on this PC. It may have been cleaned up; run the query again.")
        return run

    def _pump(self) -> None:
        """Start queued runs while fewer than sql_max_concurrent are running."""
        limits = self._limits()
        with self._lock:
            active = sum(r.state in ("running", "cancelling") for r in self._runs.values())
            waiting = sorted((r for r in self._runs.values() if r.state == "queued"
                              and (r.target != "warehouse" or "server" in r.warehouse)), key=lambda r: r.created)
            for run in waiting[:max(0, int(limits["sql_max_concurrent"]) - active)]:
                self._launch(run, limits)

    def _launch(self, run: Execution, limits: dict[str, Any]) -> None:
        run.folder.mkdir(parents=True, exist_ok=True)
        if run.target == "local":
            self._launch_local(run, limits)
            return
        if run.target == "platform":
            self._launch_platform(run, limits)
            return
        lh = run.lakehouse
        minutes = float(limits["sql_time_limit_minutes"] or 0)
        if run.target == "warehouse":
            job: dict[str, Any] = {"target": "warehouse", "query": run.query, "out": str(run.snapshot),
                                   "warehouse": {k: run.warehouse[k] for k in ("server", "database")},
                                   "time_limit_s": minutes * 60, "writes": "warehouse_write" in run.allow,
                                   "plan": run.plan}
            if run.units:
                job.update(statements=run.units, parts_dir=str(run.folder))
            if run.params:
                job["params"] = run.params
            if run.precondition:
                job["precondition"] = run.precondition
            if run.expect_one:
                job["expect_one"] = True
        else:
            job = {"query": run.query, "dialect": run.dialect, "allow": list(run.allow),
                   "lakehouse": {k: lh[k] for k in ("workspace_id", "lakehouse_id", "name", "workspace_name") if k in lh},
                   "work_dir": str(self.root), "out": str(run.snapshot), "temp_dir": str(run.folder / "spill"),
                   "threads": run_threads(limits)}
            if run.plan or run.profile:
                job["explain"] = "plan" if run.plan else "profile"
            if run.units:
                job.update(statements=run.units, parts_dir=str(run.folder))
            if run.params:
                job["params"] = run.params
            memory = self._memory_budget(int(limits["sql_memory_limit_percent"]))
            job.update(memory_mb=memory["duckdb_mb"], memory_cap_mb=memory["cap_mb"],
                       memory_bound=memory["bound"], free_mb=memory["free_mb"])
        if self.test_lake and run.target == "lakehouse":  # tests only: local Delta folders instead of OneLake
            job["lakehouse"]["schemas_enabled"] = False
            job["local_root"] = str(self.test_lake)
        run.state, run.started = "running", time.time()
        run.params = []  # the values go to the worker only; nothing keeps them
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    text=True, encoding="utf-8", bufsize=1, creationflags=flags,
                                    env=dict(os.environ, PYTHONUNBUFFERED="1"))
        except Exception as exc:  # noqa: BLE001 - signed out, or Python couldn't start
            run.state, run.ended, run.error_kind = "failed", time.time(), "engine"
            run.error = str(exc) or type(exc).__name__
            self._finished(run)
            return
        run.proc = proc
        assert proc.stdin is not None
        try:
            # stdin stays open: the worker ends itself when it closes, so a run never outlives the engine.
            proc.stdin.write(json.dumps(job) + "\n")
            proc.stdin.flush()
        except OSError:
            pass  # the reader sees the process end and reports it
        run.time_limit_s = minutes * 60
        run.time_limit_from = ("policy" if limits.get("sql_time_limit_by_policy") else "sql") if minutes > 0 else ""
        if minutes > 0:
            # Awake time only: a run going when the PC slept isn't stopped on waking for time it didn't run.
            run.timer = AwakeTimer(minutes * 60, self._time_up, args=(run,))
            run.timer.start()
        run.reader = threading.Thread(target=self._read, args=(run, proc), daemon=True, name=f"sql-run-{run.id}")
        run.reader.start()

    def _answer(self, run: Execution, proc: subprocess.Popen[str], name: str) -> None:
        """The worker is about to read a lakehouse table and needs a storage token, or the
        lakehouse's layout: answer over its stdin."""
        try:
            if name == "token":
                reply: dict[str, Any] = {"value": self._token()}
            elif name == "warehouse_token" and run.target == "warehouse" and self._warehouse_token is not None:
                reply = {"value": self._warehouse_token()}
            elif name == "schemas_enabled":
                reply = {"value": self._schemas_enabled(run.lakehouse)}
            else:
                reply = {"error": f"Unknown question {name!r}"}
        except Exception as exc:  # noqa: BLE001 - signed out or sign-in cancelled: the run fails with why
            what = "query the warehouse" if run.target == "warehouse" else "read lakehouse tables"
            reply = {"error": f"Sign in to {what} ({type(exc).__name__}: {exc})"}
        try:
            assert proc.stdin is not None
            proc.stdin.write(json.dumps(reply) + "\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass  # the run already ended

    def _time_up(self, run: Execution) -> None:
        with self._lock:
            if run.state == "running":
                run.stop_reason = "timeout"
                self._end_process(run)

    def _end_process(self, run: Execution) -> None:
        """End this run's own process: the Popen this manager started for it, nothing else. A local
        run has no process: its query is interrupted in the project's database (con.interrupt())."""
        if run.target == "platform":
            self._cancel_platform(run)
            return
        if run.target == "local":
            if self._local_engine is not None:
                # not_started: the run's thread may not have reached the engine yet; it stops as it starts.
                self._local_engine(run.project).cancel(run.id, not_started=True)
            return
        proc = run.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    def _read(self, run: Execution, proc: subprocess.Popen[str]) -> None:
        assert proc.stdout is not None
        outcome: dict[str, Any] = {}
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get("event")
            if kind == "call":
                threading.Thread(target=self._answer, args=(run, proc, str(event.get("name"))), daemon=True,
                                 name="sql-call").start()
                continue
            with self._lock:
                if kind == "started":
                    run.permission = str(event.get("permission") or "")
                elif kind == "committing":
                    run.committing = True
                elif kind == "progress":
                    run.rows = int(event.get("rows") or 0)
                elif kind == "statement" and run.units:
                    run.current, run.rows = int(event.get("statement") or 0), 0
                elif kind == "part" and run.units:
                    run.parts.append(_part(event))
                elif kind in ("done", "error"):
                    outcome = event
        code = proc.wait()
        try:
            assert proc.stdin is not None
            proc.stdin.close()
        except (OSError, ValueError):
            pass
        with self._lock:
            if run.timer is not None:
                run.timer.cancel()
            run.ended = time.time()
            run.proc = None
            change = "warehouse_write" in run.allow
            if outcome.get("event") == "done":  # finished before a Stop could end it: a change was kept
                run.state = "completed"
                run.rows = int(outcome.get("rows") or 0)
                run.batches = [int(n) for n in outcome.get("batches") or []]
                run.offsets = list(itertools.accumulate([0, *run.batches[:-1]])) if run.batches else []
                run.columns = list(outcome.get("columns") or [])
                run.affected, run.committed = int(outcome.get("affected") or 0), bool(outcome.get("committed"))
                run.versions = {str(k): int(v) for k, v in (outcome.get("versions") or {}).items()}
                if run.units and run.parts:  # the run's own result is its last statement's
                    last = run.parts[-1]
                    run.rows, run.batches, run.offsets, run.columns = last["rows"], last["batches"], last["offsets"], last["columns"]
            elif run.stop_reason == "timeout" or outcome.get("kind") == "timeout":
                run.state, run.error_kind = "timed_out", "timeout"
                if run.time_limit_s:
                    run.error = (time_limit_message(run.time_limit_from, run.time_limit_s)
                                 or time_limit_message("sql", run.time_limit_s)) + _change_kept(change, run.committing)
                else:  # no limit of the app's: the warehouse's own timeout, in the worker's words
                    run.error = str(outcome.get("message") or "The warehouse stopped the run at its time limit.")
                run.failed_batch = int(outcome.get("batch") or 0)
            elif run.stop_reason == "cancel":
                run.state, run.error = "cancelled", "Stopped." + _change_kept(change, run.committing)
            elif outcome.get("event") == "error":
                run.state, run.error_kind = "failed", str(outcome.get("kind") or "sql")
                run.error = str(outcome.get("message") or "The query failed.")
                run.failed_batch = int(outcome.get("batch") or 0)
                if run.error_kind == "permission":
                    run.permission = str(outcome.get("permission") or "")
                    run.refused = {"permission": run.permission, "statement": outcome.get("statement"),
                                   "label": sql_policy.LABELS.get(run.permission, "")}
            else:
                run.state, run.error_kind = "failed", "engine"
                run.error = (f"The query's process stopped unexpectedly (exit code {code}). It may have run out of "
                             "memory: close other apps and run it again, or narrow the query (a filter, fewer "
                             "columns), or raise the memory share in Settings › SQL.")
            if run.units and run.state != "completed":
                run.failed_statement = int(outcome.get("statement") or run.current or 0) if run.state == "failed" else 0
            if run.state != "completed":
                run.rows = 0  # rows read before it failed aren't a result: none are kept
                if run.parts:
                    # S14: the statements before the one that failed finished; their results stay. A worker says
                    # a part only once its snapshot is written whole, so every part listed can be read.
                    keep = {run.part_file(p["statement"]).name for p in run.parts}
                    for f in run.folder.glob("*") if run.folder.is_dir() else []:
                        if f.name not in keep:
                            shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
                else:
                    run.parts = []
                    shutil.rmtree(run.folder, ignore_errors=True)
            self._finished(run)
        self._pump()

    # ---- local data project runs (target="local")

    def _launch_local(self, run: Execution, limits: dict[str, Any]) -> None:
        minutes = float(limits["sql_time_limit_minutes"] or 0)
        ceiling = minutes * 60 if minutes and limits.get("sql_time_limit_by_policy") else 0.0
        if run.timeout_s is not None and not (ceiling and not 0 < run.timeout_s <= ceiling):
            run.time_limit_s, run.time_limit_from = run.timeout_s, "caller"
        elif ceiling:  # the organization's limit: a caller can shorten it, not lengthen or remove it
            run.time_limit_s, run.time_limit_from = ceiling, "policy"
        elif minutes:
            run.time_limit_s, run.time_limit_from = minutes * 60, "sql"
        else:  # the engine applies the project's own limit; say so in the status
            try:
                seconds = float(self._local_engine(run.project).project.settings.timeout_seconds or 0)  # type: ignore[misc]
            except KeyError:  # the project went away; _run_local reports it
                seconds = 0.0
            run.time_limit_s, run.time_limit_from = seconds, "project" if seconds else ""
        run.state, run.started = "running", time.time()
        # Kept as the run's reader, as for a worker process: shutdown() waits for it to write the audit line.
        run.reader = threading.Thread(target=self._run_local, args=(run,), daemon=True, name=f"sql-run-{run.id}")
        run.reader.start()

    def _run_local(self, run: Execution) -> None:
        """Run in the project's own database, streaming the last statement's result to the
        snapshot as the worker does. The engine's own timer and cancel stop it with con.interrupt()."""
        from .localdata import EngineBusy, QueryCancelled
        state, kind, error, refused = "completed", "", "", None
        rows, batches, columns = 0, [], []
        notes: list[str] = []
        engine = None
        try:
            verdicts = sql_policy.classify(_policy_statements(run.query, run.dialect), "local")
            stop = sql_policy.refused(verdicts, run.allow, run.confirm)
            if stop is not None:
                refused = _refusal(stop)
                state, kind = "failed", "permission"
                error = local_refusal_message(stop, run.allow)
            else:
                with self._lock:
                    run.permission = sql_policy.strongest(verdicts)
                engine = self._local_engine(run.project)  # type: ignore[misc]
                with engine.execute_reader(run.query, dialect=run.dialect, timeout=run.time_limit_s or None,
                                           query_id=run.id, batch_size=LOCAL_BATCH_ROWS) as stream:
                    with pa.ipc.new_file(str(run.snapshot), stream.schema) as writer:
                        for batch in stream:
                            if not batch.num_rows:
                                continue
                            writer.write_batch(batch)
                            rows += batch.num_rows
                            batches.append(batch.num_rows)
                            run.rows = rows
                    columns = [{"name": f.name, "type": str(f.type)} for f in stream.schema]
                    notes = list(getattr(stream, "notes", None) or [])  # an engine without translation notes
        except QueryCancelled:
            state, error = "cancelled", "Stopped."
        except TimeoutError as exc:
            state, kind = "timed_out", "timeout"
            error = time_limit_message(run.time_limit_from, run.time_limit_s) or str(exc)
        except EngineBusy as exc:
            state, kind, error = "failed", "engine", str(exc)
        except Exception as exc:  # noqa: BLE001 - the SQL's own error, shown in place of the rows
            kind, error = local_error(exc, getattr(engine, "project", None), run.snapshot)
            state, error = "failed", error[:4000]
        with self._lock:
            run.ended = time.time()
            run.state, run.error_kind, run.error, run.refused = state, kind, error, refused
            if refused is not None:
                run.permission = refused["permission"]
            if state == "completed":
                run.rows, run.batches, run.columns, run.notes = rows, batches, columns, notes
                run.offsets = list(itertools.accumulate([0, *batches[:-1]])) if batches else []
            else:
                shutil.rmtree(run.folder, ignore_errors=True)
            self._finished(run)
        self._pump()

    def _finished(self, run: Execution) -> None:
        if self._audit is not None:
            lh = run.lakehouse
            try:
                self._audit("sql_execution", "ok" if run.state == "completed" else "error",
                            run.seconds(),
                            {"execution": run.id, "state": run.state, "dialect": run.dialect,
                             "permission": run.permission or "", "rows": run.rows, "target": run.target,
                             "workspace_id": lh.get("workspace_id", ""), "lakehouse_id": lh.get("lakehouse_id", ""),
                             "lakehouse": lh.get("name", ""), "project": run.project_name,
                             **({"plan": True} if run.plan and run.target == "lakehouse" else {}),
                             **({"profile": True} if run.profile else {}),
                             **({"workspace_id": run.warehouse.get("workspace_id", ""),
                                 "warehouse_id": run.warehouse.get("item_id", ""),
                                 "warehouse": run.warehouse.get("database", ""),
                                 **({"plan": True} if run.plan else {}),
                                 **({"affected": run.affected, "committed": run.committed}
                                    if "warehouse_write" in run.allow else {}),
                                 **({"failed_batch": run.failed_batch, "error_kind": run.error_kind}
                                    if run.failed_batch else {})} if run.target == "warehouse" else {}),
                             **({k: run.platform.get(k, "") for k in ("engine", "connection", "warehouse", "account", "role")}
                                if run.target == "platform" else {})})
            except Exception as exc:  # noqa: BLE001 - an audit problem never fails the run
                print(f"audit: could not record sql_execution: {type(exc).__name__}", file=sys.stderr)
        run.query = ""  # the SQL isn't kept once the run is over
        run.params = []
        self.cleanup()

    # ---- paging

    def _result(self, run: Execution, part: int | None, what: str) -> _Result:
        """The result ``page`` and ``export`` read: the run's own, or (S14) statement ``part``'s. A part
        that finished can be read even when a later statement failed or the run was stopped."""
        if part is None:
            if run.state != "completed":
                raise ValueError(f"The query is {run.state.replace('_', ' ')}, so there {what}.")
            return _Result(run.snapshot, run.rows, run.offsets, run.columns, None)
        found = next((p for p in run.parts if p["statement"] == int(part)), None)
        if found is None:
            raise ValueError(f"Statement {int(part)} has no result, so there {what}.")
        return _Result(run.part_file(found["statement"]), found["rows"], found["offsets"], found["columns"], found["statement"])

    def page(self, run_id: str, offset: int = 0, limit: int | None = None, sort: list[dict[str, Any]] | None = None,
             filters: list[dict[str, Any]] | None = None, part: int | None = None) -> dict[str, Any]:
        """Rows ``offset`` to ``offset + limit`` of a completed run's result, read from its snapshot;
        with ``sort`` or ``filters`` ([{column, desc}], [{column, text}]), of every row sorted and
        filtered (sql_view.py); with ``part``, of that statement's result (S14). Nothing runs again."""
        run = self._get(run_id)
        res = self._result(run, part, "are no rows to show")
        if not res.path.exists():
            raise RerunNeeded("This result was cleaned up. Run the query again to see it.")
        limit = int(limit or self._limits()["sql_page_rows"])
        limit = max(1, min(limit, app_settings.SQL_RANGES["sql_page_rows"][1]))
        part_of = {"part": res.part} if res.part is not None else {}
        filters = [f for f in sql_view.entries(filters, "filter") if str(f.get("text") or "").strip()]
        if sort or filters:
            sql_view.check_size(res.rows, "Sorting and filtering")
            ids: list[int] = []
            rows, total = sql_view.view_page(_whole(res.path, res.rows), max(0, int(offset)), limit, sort, filters, ids)
            offset = max(0, int(offset))
            return {"id": run.id, "offset": offset, "limit": limit, "rows": [[_json_value(v) for v in r] for r in rows],
                    "row_ids": ids,
                    "columns": res.columns, "total": total, "all_rows": res.rows, "sort": sort or [], "filters": filters,
                    "has_previous": offset > 0, "has_next": offset + len(rows) < total, **part_of}
        offset = max(0, min(int(offset), max(0, res.rows - 1)))
        rows = []
        if res.rows:
            with pa.memory_map(str(res.path)) as source:
                reader = pa.ipc.open_file(source)
                i = bisect.bisect_right(res.offsets, offset) - 1
                need, skip = limit, offset - res.offsets[i]
                while need > 0 and i < reader.num_record_batches:
                    batch = reader.get_batch(i).slice(skip, need)
                    columns = [c.to_pylist() for c in batch.columns]  # by position: names can repeat
                    rows.extend([list(r) for r in zip(*columns, strict=True)])
                    need -= batch.num_rows
                    skip, i = 0, i + 1
            if len(rows) < min(limit, res.rows - offset):  # WR-225: a snapshot that holds fewer rows than were written
                raise RerunNeeded(f"This result's file on this PC holds fewer rows than the {res.rows:,} the query "
                                  "returned. Run the query again to see them.")
        return {"id": run.id, "offset": offset, "limit": limit, "rows": [[_json_value(v) for v in r] for r in rows],
                "row_ids": list(range(offset, offset + len(rows))),
                "columns": res.columns, "total": res.rows, "all_rows": res.rows, "has_previous": offset > 0,
                "has_next": offset + len(rows) < res.rows, **part_of}

    def column_stats(self, run_id: str, column: int, part: int | None = None) -> dict[str, Any]:
        """One column's statistics over every row of a completed run's result (sql_view.column_stats);
        with ``part``, of that statement's result (S14)."""
        run = self._get(run_id)
        res = self._result(run, part, "are no rows to profile")
        if not res.path.exists():
            raise RerunNeeded("This result was cleaned up. Run the query again to see its statistics.")
        sql_view.check_size(res.rows, "Column statistics")
        stats = sql_view.column_stats(_whole(res.path, res.rows), column)
        return {"id": run.id, **stats, **({"part": res.part} if res.part is not None else {})}

    def grid_edit_check(self, run_id: str) -> dict[str, Any]:
        """S35: whether a finished warehouse run's result can be edited (sql_grid_edit.editable), and its
        columns: which can be keys, which take new values. Runs nothing."""
        run = self._get(run_id)
        why = self._grid_edit_why(run)
        if why:
            return {"id": run.id, "editable": False, "reason": why}
        schema = self._grid_schema(run)
        source, why = sql_grid_edit.editable(run.query, schema.names)
        if source is None:
            return {"id": run.id, "editable": False, "reason": why}
        return {"id": run.id, "editable": True, "table": f"{source.schema}.{source.table}",
                "columns": [{"name": f.name, "key": sql_grid_edit.matchable(f) and b is not None,
                             "edit": sql_grid_edit.editable_type(f) and b is not None}
                            for f, b in zip(schema, source.columns, strict=True)]}

    def grid_edit(self, run_id: str, keys: list[str], changes: list[dict[str, Any]], confirm: bool = False,
                  confirm_name: str = "", dry_run: bool = False) -> dict[str, Any]:
        """S35: save edits to a finished warehouse run's rows. The statements are built here from the run's
        own query and result (sql_grid_edit.build), never taken from the caller, and run as a warehouse
        change: ``dry_run`` answers them with the change's plan and runs nothing; otherwise they run, after
        ``confirm`` naming the warehouse, in one transaction, each changing exactly one row."""
        run = self._get(run_id)
        why = self._grid_edit_why(run)
        if why:
            raise ValueError(why)
        schema = self._grid_schema(run)
        source, why = sql_grid_edit.editable(run.query, schema.names)
        if source is None:
            raise ValueError(why)
        if len(set(schema.names)) != len(schema.names):
            raise ValueError("Edit rows needs each column name once in the result.")
        wanted = sorted({c["row"] for c in changes if isinstance(c, dict) and type(c.get("row")) is int
                         and 0 <= c["row"] < run.rows}) if isinstance(changes, list) else []
        rows: dict[int, dict[str, Any]] = {}
        if wanted:
            table = _whole(run.snapshot, run.rows)
            for at in wanted[:sql_grid_edit.MAX_CHANGES + 1]:
                rows[at] = table.slice(at, 1).to_pylist()[0]
        built = sql_grid_edit.build(source, schema, keys, changes, rows)
        ref = {k: run.warehouse[k] for k in ("workspace_id", "item_id", "kind")}
        started = self.start("", None, "tsql", ["warehouse_write"], target="warehouse", confirm=confirm,
                             dry_run=dry_run, warehouse_ref=ref, confirm_name=confirm_name,
                             statements=built.statements, expect_one=True)
        return {**started, "grid_edit": {"table": f"{source.schema}.{source.table}", "statements": built.statements,
                                         "changes": built.lines, "unmatched": built.unmatched}}

    @staticmethod
    def _grid_edit_why(run: Execution) -> str:
        """Why a run's result can't be edited, or ""."""
        if run.target != "warehouse" or run.warehouse.get("kind") != "warehouse":
            return ("Only a Fabric warehouse's rows can be edited here. A SQL analytics endpoint is read-only, and "
                    "a lakehouse table is changed from a notebook.")
        if run.state != "completed" or run.units or run.plan or "warehouse_write" in run.allow:
            return "Edit rows needs a finished query that read one table."
        if not run.snapshot.exists():
            return "This result was cleaned up. Run the query again to edit its rows."
        return ""

    @staticmethod
    def _grid_schema(run: Execution) -> pa.Schema:
        with pa.memory_map(str(run.snapshot)) as source:
            return pa.ipc.open_file(source).schema

    def query_of(self, run_id: str) -> str:
        """The SQL a run ran, for the engine's own checks (GD-06); never sent to the page."""
        return self._get(run_id).query

    def table(self, run_id: str) -> tuple[dict[str, Any], pa.Table]:
        """A completed run's status and its whole result, from its snapshot (Compare, GD-02). Columns
        with the same name get the export's unique names."""
        run = self._get(run_id)
        if run.state != "completed":
            raise ValueError(f"The query is {run.state.replace('_', ' ')}, so there are no rows to compare.")
        if not run.snapshot.exists():
            raise RerunNeeded("This result was cleaned up. Run the query again to compare it.")
        table = _whole(run.snapshot, run.rows)
        return run.status(), table.rename_columns(_unique_names(table.schema).names)

    # ---- export

    def export(self, run_id: str, fmt: str = "csv", name: str = "", part: int | None = None,
               raw: bool = False) -> dict[str, Any]:
        """Stream a completed run's snapshot (or, with ``part``, one statement's, S14) to a new file in
        Downloads; never replaces a file. A CSV protects text cells that start like a formula unless ``raw``
        (Keep raw values, WR-228)."""
        if fmt not in EXPORT_FORMATS:
            raise ValueError(f"Export as {', '.join(EXPORT_FORMATS[:-1])} or {EXPORT_FORMATS[-1]}.")
        run = self._get(run_id)
        res = self._result(run, part, "is no result to export")
        if fmt == "xlsx" and res.rows > EXCEL_MAX_ROWS:
            raise ValueError(f"Excel holds at most {EXCEL_MAX_ROWS:,} rows and this result has "
                             f"{res.rows:,}. Export it as CSV or Parquet instead.")
        if fmt == "xlsx" and len(res.columns) > EXCEL_MAX_COLUMNS:
            raise ValueError(f"Excel holds at most {EXCEL_MAX_COLUMNS:,} columns and this result has "
                             f"{len(res.columns):,}. Export it as CSV or Parquet instead.")
        if not res.path.exists():
            return {"rerun_needed": True, "message": "This result was cleaned up. Run the query again to export it."}
        folder = self._downloads()
        folder.mkdir(parents=True, exist_ok=True)
        base = f"{file_stem(name or run.lakehouse.get('name') or run.project_name or '')} query {time.strftime('%Y-%m-%d %H%M%S')}"
        path = _reserve(folder, base, "." + fmt)
        export = Export(id=uuid.uuid4().hex[:12], execution=run.id, format=fmt, path=path, total=res.rows,
                        raw=bool(raw) and fmt == "csv")
        with self._lock:
            self._exports[export.id] = export
            self._forget_old_exports()
        threading.Thread(target=self._write, args=(res.path, export), daemon=True, name=f"sql-export-{export.id}").start()
        return export.status()

    def _forget_old_exports(self) -> None:
        """Keep the newest MAX_EXPORTS_KEPT finished exports (the page asks for an export's status only while it
        runs and just after): each export was kept for the engine's life, so a long session's exports added up.
        A running export is always kept. Called with ``_lock`` held."""
        finished = [e.id for e in self._exports.values() if e.state != "running"]  # oldest first: insertion order
        for export_id in finished[:max(0, len(finished) - MAX_EXPORTS_KEPT)]:
            del self._exports[export_id]

    def export_status(self, export_id: str) -> dict[str, Any]:
        return self._get_export(export_id).status()

    def export_cancel(self, export_id: str) -> dict[str, Any]:
        export = self._get_export(export_id)
        export.cancel.set()
        return export.status()

    def _get_export(self, export_id: str) -> Export:
        with self._lock:
            export = self._exports.get(export_id)
        if export is None:
            raise KeyError(f"No export {export_id!r}.")
        return export

    def _write(self, snapshot: Path, export: Export) -> None:
        partial = export.path.with_name(export.path.name + ".partial")
        try:
            with pa.memory_map(str(snapshot)) as source:
                reader = pa.ipc.open_file(source)
                schema = reader.schema
                if export.format in ("parquet", "json"):
                    schema = _unique_names(schema)
                notes = ExportNotes(schema)
                with open(partial, "xb") as sink:
                    if export.format in ("xlsx", "json"):
                        self._write_rows(export, reader, schema, sink, notes)
                    else:
                        self._write_batches(export, reader, schema, sink)
            if export.rows != export.total:  # WR-225: an export never holds fewer rows than the result without saying so
                raise ValueError(f"The export read {export.rows:,} of the result's {export.total:,} rows from its "
                                 "snapshot on this PC, so the file was removed. Run the query again and export it.")
            # After the file is closed: Windows can't rename a file that is still open.
            export.notes = notes.sentences() + ([csv_cells.note(export.protected)] if export.protected else [])
            self._done(export, partial)
        except _Stopped:
            _discard(partial, export.path)  # before the state changes: a finished export leaves no files
            export.state = "cancelled"
        except Exception as exc:  # noqa: BLE001 - shown on the page
            _discard(partial, export.path)
            too_long = jsonfile.path_too_long(exc, export.path, "exported")  # Windows' 260 without long paths
            export.state, export.error = "failed", str(too_long or exc) or type(exc).__name__

    @staticmethod
    def _write_batches(export: Export, reader: Any, schema: pa.Schema, sink: Any) -> None:
        """CSV or Parquet, through Arrow's own writers. CSV gets binary as hex and lists as JSON text (_csv_ready)."""
        csv = export.format == "csv"
        header = schema
        if csv:  # the header row's names are protected as the cells are (WR-228), counted once
            header, export.protected = csv_cells.protect_header(csv_ready_schema(schema), raw=export.raw)
        writer = _writer(export.format, sink, header)
        try:
            for i in range(reader.num_record_batches):
                if export.cancel.is_set():
                    raise _Stopped()
                batch = reader.get_batch(i)
                if export.format == "parquet":
                    batch = pa.RecordBatch.from_arrays(batch.columns, schema=schema)
                if csv:
                    batch, protected = csv_cells.protect_batch(csv_ready_batch(batch), raw=export.raw)
                    export.protected += protected
                writer.write_batch(batch)
                export.rows += batch.num_rows
        finally:
            writer.close()

    @staticmethod
    def _done(export: Export, partial: Path) -> None:
        if export.cancel.is_set():
            raise _Stopped()
        jsonfile.replace(partial, export.path)  # over the empty file that reserved the name
        export.state = "completed"

    @staticmethod
    def _write_rows(export: Export, reader: Any, schema: pa.Schema, sink: Any, notes: ExportNotes | None = None) -> None:
        """Excel (one sheet, as the notebook's download writes it) or JSON (an array of objects, one per
        row, keyed by the column names made unique), a batch at a time with Cancel between batches."""
        def batches() -> Any:
            for i in range(reader.num_record_batches):
                if export.cancel.is_set():
                    raise _Stopped()
                yield reader.get_batch(i)

        def counted(n: int) -> None:
            export.rows += n

        if export.format == "xlsx":
            write_xlsx_batches(reader.schema.names, batches(), sink, counted, notes)
            return
        names = schema.names
        whole = [pa.types.is_integer(f.type) for f in schema]
        sink.write(b"[")
        first = True
        for batch in batches():
            cols = [c.to_pylist() for c in batch.columns]
            if notes is not None:
                for name, col, is_whole in zip(names, cols, whole, strict=True):
                    for v in col if is_whole else ():
                        if v is not None and abs(v) > _JSON_SAFE:
                            notes.add(name, "big")
            for i in range(batch.num_rows):
                row = {name: _json_cell(col[i]) for name, col in zip(names, cols, strict=True)}
                sink.write((b"\n" if first else b",\n") + json.dumps(row, ensure_ascii=False, default=str).encode("utf-8"))
                first = False
            counted(batch.num_rows)
        sink.write(b"\n]\n" if not first else b"]\n")

    # ---- clean-up

    def cleanup(self, earlier_sessions: bool = False) -> None:
        """Delete snapshots past retention, beyond MAX_KEPT, and (at start) left by an earlier session."""
        hours = float(self._limits()["sql_result_retention_hours"])
        now = time.time()
        with self._lock:
            done = sorted((r for r in self._runs.values() if r.state in FINISHED and not r.pinned),
                          key=lambda r: r.ended or 0, reverse=True)
            busy = {e.execution for e in self._exports.values() if e.state == "running"}
            for n, run in enumerate(done):
                old = hours > 0 and now - (run.ended or now) > hours * 3600
                if (old or n >= MAX_KEPT) and run.id not in busy:
                    shutil.rmtree(run.folder, ignore_errors=True)
                    if n >= MAX_KEPT:
                        del self._runs[run.id]
            known = {r.folder.name for r in self._runs.values()}
        if earlier_sessions:
            base = self.base()
            for folder in base.glob("*") if base.is_dir() else []:
                if folder.is_dir() and folder.name not in known and len(folder.name) == 12:
                    # A worker ends with the engine that started it, so an earlier session's spill
                    # files are only left there by a crash (DuckDB never removes them): they go now,
                    # not at the result's retention. Kept: a link (never followed), a spill written in
                    # the last SPILL_QUIET_S (a live run, should sql_temp_dir be shared), and a file
                    # still open (Windows won't delete it).
                    # Its age is read first: removing the spill touches the folder, which would make it new.
                    age = now - folder.stat().st_mtime
                    spill = folder / "spill"
                    if not (_linked(folder) or _linked(spill)) and _quiet(spill, now):
                        shutil.rmtree(spill, ignore_errors=True)
                    if hours <= 0 or age > hours * 3600:
                        shutil.rmtree(folder, ignore_errors=True)


def _linked(path: Path) -> bool:
    from .maintenance import _linked as linked
    return linked(path)


SPILL_QUIET_S = 600  # an earlier session's spill written more recently than this may be a live run's


def _quiet(spill: Path, now: float) -> bool:
    """True when nothing in ``spill`` was written in the last SPILL_QUIET_S seconds."""
    try:
        return all(now - f.stat().st_mtime > SPILL_QUIET_S for f in spill.iterdir())
    except OSError:  # silent-ok: not there, or can't be read; nothing is deleted
        return False


class _Stopped(Exception):
    pass


@dataclass
class _Result:
    """A result to read: the run's own or one statement's (S14)."""
    path: Path
    rows: int
    offsets: list[int]
    columns: list[dict[str, str]]
    part: int | None


def _part(event: dict[str, Any]) -> dict[str, Any]:
    """A worker's ``part`` event as the run keeps it (S14)."""
    batches = [int(n) for n in event.get("batches") or []]
    part: dict[str, Any] = {"statement": int(event.get("statement") or 0), "rows": int(event.get("rows") or 0),
                            "columns": list(event.get("columns") or []), "batches": batches,
                            "offsets": list(itertools.accumulate([0, *batches[:-1]])) if batches else []}
    if event.get("affected") is not None:
        part["affected"] = int(event["affected"])
    if event.get("seconds") is not None:
        part["seconds"] = float(event["seconds"])
    return part


_OUTSIDE_COMMAND = re.compile(r"(EXPORT|IMPORT)\s+DATABASE\b", re.IGNORECASE)
_DOLLAR_TAG = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$")  # opens $$...$$ or $tag$...$tag$


def _escape_string_end(query: str, i: int) -> int:
    """Just past the quote that ends an E'...' string whose text starts at ``i``."""
    n = len(query)
    while i < n:
        if query[i] == "\\":
            i += 2
        elif query[i] == "'":
            return i + 1
        else:
            i += 1
    return n


def _outside_command(query: str) -> str:
    """EXPORT or IMPORT when a statement of ``query`` starts with EXPORT/IMPORT DATABASE (after any
    comments), else ''. One pass over the text that skips strings and comments, so it stays linear."""
    i, n, start = 0, len(query), True
    while i < n:
        if start:  # skip whitespace and comments before the statement's first word
            while i < n:
                if query[i].isspace():
                    i += 1
                elif query.startswith("--", i):
                    i = n if (j := query.find("\n", i)) < 0 else j + 1
                elif query.startswith("/*", i):
                    i = n if (j := query.find("*/", i + 2)) < 0 else j + 2
                else:
                    break
            found = _OUTSIDE_COMMAND.match(query, i)
            if found:
                return found.group(1).upper()
            start = False
            continue
        ch = query[i]
        if ch == "'" and i and query[i - 1] in "eE" and not (i > 1 and (query[i - 2].isalnum() or query[i - 2] == "_")):
            i = _escape_string_end(query, i + 1)  # E'...': a backslash escapes the next character
        elif ch in "'\"":
            i = n if (j := query.find(ch, i + 1)) < 0 else j + 1  # '' inside a string is two strings back to back
        elif ch == "$" and not (i and (query[i - 1].isalnum() or query[i - 1] == "_")) and (tag := _DOLLAR_TAG.match(query, i)):
            i = n if (j := query.find(tag.group(), tag.end())) < 0 else j + len(tag.group())  # quotes inside are text
        elif query.startswith("--", i):
            i = n if (j := query.find("\n", i)) < 0 else j + 1
        elif query.startswith("/*", i):
            i = n if (j := query.find("*/", i + 2)) < 0 else j + 2
        else:
            start = ch == ";"
            i += 1
    return ""


def _policy_statements(query: str, dialect: str) -> list[Any]:
    """The statements the policy classes. T-SQL (local target only) is classed as the DuckDB SQL it
    is translated to, which is what runs."""
    if dialect != "tsql":
        try:
            return sql.parse(query, dialect)
        except ValueError:
            # sqlglot can't read DuckDB's EXPORT/IMPORT DATABASE; class it as the command it is,
            # so it is refused as a write outside the project, not reported as a SQL error.
            word = _outside_command(query)
            if word:
                return [exp.Command(this=word, expression=exp.Literal.string(""))]
            raise
    from .localdata import tsql
    texts, _notes = tsql.translate(query)
    return [st for text in texts for st in sql.parse(text, "duckdb")]


def check_local(query: str, dialect: str, confirm: bool = False) -> tuple[list[sql_policy.Verdict], sql_policy.Verdict | None]:
    """A local data project query's statements, classed, and the first that may not run, or None.
    The same check a managed local run makes (``target="local"``), for callers that run a query
    in the project's engine themselves (``local_query``)."""
    verdicts = sql_policy.classify(_policy_statements(query, dialect), "local")
    return verdicts, sql_policy.refused(verdicts, TARGET_ALLOWS["local"], confirm)


# DuckDB's words when a query needs more memory than its memory_limit (a full temp drive is told apart first).
_OUT_OF_MEMORY = "out of memory error"


def local_error(exc: BaseException, project: Any, snapshot: Path | None) -> tuple[str, str]:
    """The kind and message of a local data project run that failed: DuckDB's own words, except where
    they mislead. DuckDB calls temp files that can't grow running out of memory; that is the project's
    temp file limit when its settings set one, and otherwise the temp folder's drive being full. When it
    does run out of memory, its advice (SET threads or memory_limit) is what a local run refuses, so the
    message names the project's settings instead."""
    from . import disk_full
    message = str(exc).strip() or type(exc).__name__
    settings = getattr(project, "settings", None)
    if disk_full.is_spill_full(message):
        limit = str(getattr(settings, "max_temp_size", "") or "")
        if limit:
            return "disk", (f"Stopped: the query's temp files reached this project's limit ({limit}, in the "
                            "project's settings). The statement that ran out of room didn't finish. Raise the "
                            "limit, or narrow the query, and run it again.")
        where = disk_full.free_space(getattr(project, "temp_dir", None))
        return "disk", (f"Stopped: the query ran out of room for its temp files, as the temp folder's drive is "
                        f"full{f' ({where})' if where else ''}. The statement that ran out of room didn't finish. "
                        "Free some space, or narrow the query, and run it again.")
    if _OUT_OF_MEMORY in message.lower():
        # DuckDB's own advice is to SET threads or memory_limit, which a local run refuses: they are
        # the project's settings.
        limit = str(getattr(settings, "memory_limit", "") or "")
        share, change = ((f"this project's memory limit ({limit})", "raise the memory limit") if limit else
                         ("DuckDB's default share of this PC's memory (80%)", "set a memory limit"))
        return "memory", (f"Stopped: the query needed more memory than {share} allows. That statement didn't "
                          f"finish. Narrow the query (a filter, fewer columns or tables), or {change} or lower "
                          "the threads in the project's settings, and run it again.")
    if disk_full.is_disk_full(exc):
        named = getattr(exc, "filename", None)  # else the project's folder: its database is the usual writer
        path = named if isinstance(named, (str, Path)) and named else getattr(project, "root", None) or snapshot
        return "disk", disk_full.message(path, "The statement that ran out of room didn't finish.")
    return "sql", message


def local_refusal_message(stop: sql_policy.Verdict, allow: tuple[str, ...] = TARGET_ALLOWS["local"]) -> str:
    if stop.kind in allow and stop.confirm:
        return (f"Statement {stop.statement} needs confirming ({stop.reason}), so nothing ran. "
                "Run it again and confirm to let it change the project.")
    return (f"Statement {stop.statement} {sql_policy.LABELS[stop.kind]} ({stop.reason}), so nothing "
            "ran. A local data project run reads and changes the project's own tables only.")


def _refusal(stop: sql_policy.Verdict) -> dict[str, Any]:
    return {"permission": stop.kind, "statement": stop.statement, "label": sql_policy.LABELS.get(stop.kind, ""),
            "reason": stop.reason, "confirm_required": stop.confirm}


_JSON_SAFE = 2 ** 53 - 1  # the largest whole number JavaScript reads exactly


def _json_cell(v: Any) -> Any:
    """A value JSON can hold as it is: NaN and infinity become null, bytes base64, dates and times
    ISO 8601, decimals text (so no digits are lost), lists and objects value by value."""
    if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
        return None
    if isinstance(v, (bytes, bytearray)):
        return base64.b64encode(bytes(v)).decode("ascii")
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return str(v)
    if isinstance(v, dict):
        return {str(k): _json_cell(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        # A map column comes back as (key, value) pairs.
        return [_json_cell(x) for x in v]
    if isinstance(v, dt.timedelta):
        return v.total_seconds()
    return v


def _writer(fmt: str, sink: Any, schema: pa.Schema) -> Any:
    if fmt == "csv":
        import pyarrow.csv as pa_csv
        return pa_csv.CSVWriter(sink, schema)
    import pyarrow.parquet as pq
    return pq.ParquetWriter(sink, schema)


def _unique_names(schema: pa.Schema) -> pa.Schema:
    """Parquet files can't be read back with two columns of one name: the second a becomes a_2."""
    seen: dict[str, int] = {}
    taken = {f.name.lower() for f in schema}
    fields = []
    for f in schema:
        key = f.name.lower()
        seen[key] = seen.get(key, 0) + 1
        name = f.name
        if seen[key] > 1:
            n = seen[key]
            while f"{f.name}_{n}".lower() in taken:
                n += 1
            name = f"{f.name}_{n}"
            taken.add(name.lower())
        fields.append(f.with_name(name))
    return pa.schema(fields, metadata=schema.metadata)


def _reserve(folder: Path, base: str, suffix: str) -> Path:
    """A new file name in ``folder``, reserved by creating it empty, so nothing is overwritten."""
    for n in range(1, 1000):
        path = folder / (f"{base}{suffix}" if n == 1 else f"{base} ({n}){suffix}")
        try:
            with open(path, "x"):
                pass
            return path
        except FileExistsError:
            continue
    raise ValueError("Couldn't find a free file name in Downloads for the export.")


def _discard(partial: Path, reserved: Path) -> None:
    """Remove a stopped or failed export: the partial file, and the name reserved for it if still empty."""
    try:
        partial.unlink()
    except OSError:
        pass
    try:
        if reserved.exists() and reserved.stat().st_size == 0:
            reserved.unlink()
    except OSError:
        pass


def _json_value(value: Any) -> Any:
    from .service import _json_value as convert
    return convert(value)
