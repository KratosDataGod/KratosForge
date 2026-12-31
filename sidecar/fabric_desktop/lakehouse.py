"""The attached lakehouse, as notebooks see it.

    import polars as pl
    from fabric_desktop import lakehouse

    sales = lakehouse.read_csv("Files/raw/sales.csv")
    lakehouse.write_table(sales, "dbo.sales")

Paths that start with ``Files/`` are read from the attached lakehouse through
OneLake; any other path is a file on this machine. Tables are named
``schema.table`` (``dbo`` when the schema is left out). All compute runs
locally; only the input file download and the Delta write touch OneLake.
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading
import time
import weakref
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, cast

import polars as pl
import pyarrow as pa
from deltalake import DeltaTable
from deltalake.exceptions import TableNotFoundError

from . import pending_writes, runlog
from .onelake import FileStore, TableRef, lakehouse_table_ref, storage_options
from .publish import CommitOutcomeUnknown  # noqa: F401 - lakehouse.CommitOutcomeUnknown, as before
from .publish import WriteTokenExpired, commit_outcome_unknown, data_upload_failed, publish, refuse_conversions, resolve_schema_mode, stage_locally
from .redact import describe
from .retrying import (data_upload_dropped, held_file_message, local_commit, log_commit_dropped, lost_commit,
                       windows_file_held, windows_log_race)
from . import delta_history

_log = logging.getLogger(__name__)

MODES = ("overwrite", "append")
# The write history names a notebook's table write "Notebook write to <lakehouse>"; costs.py tells it from a job run by this.
WRITE_JOB_PREFIX = "Notebook write to "


@dataclass(frozen=True)
class Attached:
    workspace_id: str
    lakehouse_id: str
    name: str
    storage_token: Callable[[], str]
    work_dir: Path
    history_file: Path | None = None
    workspace_name: str = ""
    # False for a lakehouse created without schemas (tables live directly under Tables/).
    schemas_enabled: Callable[[], bool] = lambda: True


@dataclass(frozen=True)
class WriteResult:
    table: str
    rows: int
    delta_version: int
    uri: str
    skipped: bool = False  # the table already held exactly these rows, so nothing was uploaded
    # The write committed but its lease lapsed while it wrote (publish's lease_warning, EA-006).
    warning: str | None = None

    def __repr__(self) -> str:
        if self.skipped:
            return (f"{self.table} unchanged: it already holds these {self.rows} rows at Delta version "
                    f"{self.delta_version}, so nothing was uploaded")
        text = f"Wrote {self.rows} rows to {self.table} (Delta version {self.delta_version})"
        if self.delta_version == 0:
            # Fabric lists a table written from outside under Unidentified until the lakehouse is refreshed.
            text += ". New table: refresh the lakehouse in Fabric if it shows under Unidentified"
        if self.warning:
            text += f"\nWarning: {self.warning}"
        return text


class PendingWrite:
    """write_table's answer while the write uploads in the background: anything that needs the
    committed version (``delta_version``, ``skipped``, printing it) waits for the upload."""

    def __init__(self, table: str, rows: int, uri: str, future: Any):
        self.table, self.rows, self.uri = table, rows, uri
        self._future = future

    def result(self) -> WriteResult:
        return self._future.result()

    @property
    def delta_version(self) -> int:
        return self.result().delta_version

    @property
    def skipped(self) -> bool:
        return self.result().skipped

    def __repr__(self) -> str:
        if self._future.cancelled() or self._future.exception() is not None:
            return f"{self.table}: not written (the cell's error says why)"  # the kernel reports it once, at the cell's end
        return repr(self.result())


_attached: Attached | None = None

# Set while a proof runs on this PC (proof_runtime.ProofRuntime): tables are read at their pinned
# versions and written to the proof's sandbox instead of the lakehouse's shared tables.
proof: Any = None
# The thread that answers the app's other requests (the RPC loop) while a proof runs: the Explorer's
# previews and lookups read the real lakehouse, not the proof's view of it. Every other thread (the
# notebook's cells and any threads they start) goes through the proof.
proof_exempt_thread: threading.Thread | None = threading.main_thread()


# What the notebook's cells have read since the kernel started, for replay bundles (replay.py):
# each table's Delta version when the notebook first read it (or the version before its first
# write), and each Files/ file's local copy, hashed only when a bundle is saved. Reads from the
# exempt thread (the Explorer) and during a proof (which keeps its own log) aren't the cells' own.
reads: dict[str, dict[str, dict[str, Any]]] = {"tables": {}, "files": {}}


def reads_reset() -> None:
    reads["tables"].clear()
    reads["files"].clear()


def _record(kind: str, key: str, entry: Callable[[], dict[str, Any]]) -> None:
    if proof is not None or threading.current_thread() is proof_exempt_thread or key in reads[kind]:
        return
    try:
        reads[kind][key] = entry()
    except Exception as exc:  # noqa: BLE001 - a replay record never fails the cell's own read
        _log.info("Couldn't record a read for replay: %s", describe(exc))


def _record_table(ref: TableRef, version: int | None, first: str, lh: Attached | None = None) -> None:
    lh = lh or _current()  # a background write passes the lakehouse it was made in
    _record("tables", f"{ref.lakehouse_id}/{ref.schema}.{ref.table}".lower(), lambda: {
        "table": f"{ref.schema}.{ref.table}", "version": version, "first": first,
        "workspace_id": ref.workspace_id, "lakehouse_id": ref.lakehouse_id, "lakehouse": lh.name})


def _proof() -> Any:
    if proof is None or threading.current_thread() is proof_exempt_thread:
        return None
    return proof

# Set by the service when a metadata project is open: returns why a table may not be
# written from a notebook (it is managed by the framework), or None.
write_guard: Callable[[str, str, str], str | None] | None = None

# Checks for the writes of one cell, by the thread the engine's own kernel runs it on: a cell a
# paired VS Code window started asks in the app before each write (editor_service.py). A process
# kernel asks the engine through its write_guard call instead (kernel_proc.ProcessKernel.write_check).
cell_write_checks: "weakref.WeakKeyDictionary[threading.Thread, Callable[[str, str, str], str | None]]" = \
    weakref.WeakKeyDictionary()


# Set by the app (and passed to a process kernel): why OPTIMIZE, VACUUM or RESTORE from notebook code may not
# run on this table, as (operation, workspace id, "schema.table") -> reason, or None when it may. Unset, they
# are refused (fail closed): only the app knows which workspaces are Test's or Prod's.
maintenance_guard: Callable[[str, str, str], str | None] | None = None
MAINTENANCE_NEEDS_APP = ("OPTIMIZE, VACUUM and RESTORE from notebook code run on this PC only inside KratosForge, "
                         "which checks the workspace first. Nothing was changed.")


# Set by the app (and passed to a process kernel): why a cell may not change a table in a workspace marked Prod
# without the person typing the workspace's name first, as (operation, workspace id, workspace name,
# "schema.table", notebook) -> reason, or None when it may. Marked Prod means named as Prod by the open
# metadata project or by any project opened on this PC before (prod_writes_service.py). Unset (outside the
# app) no workspace is known to be Prod, so nothing is asked.
prod_guard: Callable[[str, str, str, str, str], str | None] | None = None
# For the engine's own kernel: the notebook a cell runs for and the workspaces the person typed the name of
# for that one run, by the cell's thread (notebook.Kernel). A process kernel answers the engine's call itself.
cell_prod_context: "weakref.WeakKeyDictionary[threading.Thread, tuple[str, frozenset[str]]]" = weakref.WeakKeyDictionary()
# Threads a cell's code started (by the cell's thread, a widget handler's, or one of these in turn, at any depth,
# a thread pool's workers included): their writes are a cell's code but not a running cell's own, so they are asked
# under NO_CELL for as long as they live. Filled as each thread starts (tag_cell_threads), so only a thread whose
# parent is a cell's or one of these is tagged: the app's own threads started meanwhile aren't. Limits: work a cell
# hands to a pool that was already running (the app's or an engine module's) runs on that pool's existing, untagged
# worker; a pool's worker that a cell's call starts first stays tagged, so the app's later Prod writes on it are
# refused (fail-closed); threads from _thread or native code don't pass through Thread.start.
cell_started_threads: "weakref.WeakSet[threading.Thread]" = weakref.WeakSet()
_untagged_start: Callable[[threading.Thread], None] | None = None


def tag_cell_threads() -> None:
    """Have every thread that a cell's thread, or a thread one started, starts join cell_started_threads. Once per
    process (the engine's, or a notebook's own), from notebook.Kernel."""
    global _untagged_start
    if _untagged_start is not None:
        return
    _untagged_start = original = threading.Thread.start

    def start(self: threading.Thread) -> None:
        parent = threading.current_thread()
        if parent in cell_prod_context or parent in cell_started_threads:
            cell_started_threads.add(self)
        original(self)

    threading.Thread.start = start  # type: ignore[method-assign]
# The notebook a write with no cell of its own is asked under: no notebook is named this, so nothing confirms it.
NO_CELL = "\x00no cell"
# The operations that ask: they delete or replace rows or files (OPTIMIZE rewrites files but keeps the rows).
# "overwrite" is write_table's mode, which df.write.saveAsTable(mode="overwrite") and INSERT OVERWRITE use too.
PROD_CONFIRMED_OPS = ("merge", "update", "delete", "vacuum", "restore", "overwrite")
# True in a notebook's own process (kernel_host), where every write is a cell's.
in_kernel_process = False


class ProdConfirmNeeded(PermissionError):
    """A change to a Prod-marked workspace that waits for the person to type the workspace's name. The app
    shows the typed-name confirm for it (its name is what the cell's error says)."""


def prod_refusal(operation: str, lh: "Attached", table: str, cells_only: bool = False) -> str | None:
    """Why ``operation`` on ``table`` waits for a typed name, or None when it may run. ``cells_only``: only a
    notebook cell's write asks (the app's own pages, such as the SQL page's Save as table, confirm their own way)."""
    guard = prod_guard
    if guard is None or operation not in PROD_CONFIRMED_OPS:
        return None
    current = threading.current_thread()
    context = cell_prod_context.get(current)
    if context is None and current in cell_started_threads:
        context = (NO_CELL, frozenset())  # outlived its cell: a cell's code, asked with no cell's allowance
    if context is None:
        # A thread with no context of its own while any cell runs (one a cell started, a pool, a callback, another
        # notebook's or the app's own writer) is asked as a cell would be, and fails closed: it borrows no cell's
        # allowance and no notebook's name, so its refusal can't be confirmed into any notebook's next run.
        if any(t.is_alive() for t in list(cell_prod_context)):
            context = (NO_CELL, frozenset())
    if cells_only and context is None and not in_kernel_process:
        return None
    notebook, allowed = context or ("", frozenset())
    if lh.workspace_id.lower() in allowed:
        return None
    return guard(operation, lh.workspace_id, lh.workspace_name, table, notebook)


def write_refusal(name: str, schema: str, table: str) -> str | None:
    """Why this write may not happen (the open metadata project, or the cell's own check), or None."""
    reason = write_guard(name, schema, table) if write_guard else None
    if reason:
        return reason
    check = cell_write_checks.get(threading.current_thread())
    return check(name, schema, table) if check else None


def attach(context: Attached | None) -> None:
    """Set the lakehouse that notebook code reads from and writes to."""
    global _attached
    _attached = context


def _current() -> Attached:
    if _attached is None:
        raise RuntimeError("No lakehouse is attached. Use Add data items to attach one.")
    return _attached


def name() -> str | None:
    return _attached.name if _attached else None


def has_schemas() -> bool:
    """False when the attached lakehouse was created without schemas (tables are just ``table``)."""
    return _current().schemas_enabled()


def name_parts(table: str) -> list[str]:
    """``table`` split at its dots, as Spark reads a multi-part name: a part in backticks is one name
    (`` `dbo`.`sales` `` is dbo and sales; `` `dbo.sales` `` is one name with a dot in it), and two
    backticks inside one stand for a backtick."""
    parts, part, quoted, i = [], [], False, 0
    while i < len(table):
        c = table[i]
        if c == "`" and quoted and table[i + 1:i + 2] == "`":
            part.append("`")
            i += 2
            continue
        if c == "`":
            quoted = not quoted
        elif c == "." and not quoted:
            parts.append("".join(part))
            part = []
        else:
            part.append(c)
        i += 1
    if quoted:
        raise ValueError(f"{table!r} isn't a table name: a backtick isn't closed.")
    return [*parts, "".join(part)]


def table_ref(table: str, lh: Attached | None = None) -> TableRef:
    """``table``, ``schema.table``, or either with the lakehouse name in front, as Spark in Fabric allows.
    Parts may be in backticks. Another catalog (a Unity Catalog name such as main.sales.orders) is refused.
    Names a table in ``lh``, or in the attached lakehouse."""
    lh = lh or _current()
    parts = name_parts(table)
    if any("." in p for p in parts):
        dotted = next(p for p in parts if "." in p)
        raise ValueError(f"{table}: `{dotted}` is one name with a dot in it, and Spark looks for a table called "
                         f"exactly that, so nothing was read or written. Put backticks around each part "
                         f"(`{'`.`'.join(dotted.split('.'))}`) or leave them out.")
    # lakehouse.schema.table, or lakehouse.table when the lakehouse has no schemas.
    if parts[0].lower() == lh.name.lower() and (len(parts) == 3 or len(parts) == 2 and not lh.schemas_enabled()):
        parts = parts[1:]
    # A name is one folder under Tables/: a part that is empty or holds a path separator would
    # point somewhere else (Tables/a/../b), so it's refused for every read and write.
    if not all(parts) or any(c in p for p in parts for c in "/\\"):
        raise ValueError(f"{table!r} isn't a table name: a schema or table name can't be empty or hold / or \\.")
    if len(parts) > 2:
        raise ValueError(f"{table}: {parts[0]} isn't the attached lakehouse, and a catalog (such as a Unity Catalog "
                         f"catalog) isn't on this PC, so nothing was read or written. Name tables as table or "
                         f"schema.table in the attached lakehouse ({lh.name}), or run the cell where {parts[0]} is.")
    schema, name_ = (parts[0], parts[1]) if len(parts) == 2 else ("", parts[0])
    return lakehouse_table_ref(lh.workspace_id, lh.lakehouse_id, lh.name, lh.schemas_enabled(), schema, name_)


MOUNT = "/lakehouse/default/"


def relative_path(path: str) -> str | None:
    """``Files/...`` or ``Tables/...`` when ``path`` names something in the attached lakehouse.

    Accepts the forms Fabric notebooks use: ``Files/x.csv``, ``/lakehouse/default/Files/x.csv``
    and ``abfss://<workspace>@onelake.dfs.fabric.microsoft.com/<lakehouse>/Files/x.csv``."""
    p = str(path).replace("\\", "/")
    if p.startswith(MOUNT):
        p = p[len(MOUNT):]
    elif p.startswith("abfss://") and "onelake." in p:
        workspace, _, rest = p[len("abfss://"):].partition("@")
        _host, _, rest = rest.partition("/")
        item, _, p = rest.partition("/")
        lh = _current()
        if workspace not in (lh.workspace_id, lh.workspace_name) or \
                item.removesuffix(".Lakehouse") not in (lh.lakehouse_id, lh.name):
            raise ValueError(f"{path} is in another lakehouse. On this PC, notebooks read the attached "
                             f"lakehouse ({lh.name}); attach that one with Add data items.")
    p = p.lstrip("/")
    return p if p in ("Files", "Tables") or p.startswith(("Files/", "Tables/")) else None


def local_path(path: str) -> Path:
    """A local path for ``path``, downloading it first when it is in the lakehouse's ``Files/``."""
    rel = relative_path(path)
    if rel is None:
        return Path(path)
    if not rel.startswith("Files/"):
        raise ValueError(f"{path} is not a file under Files/. Read tables with read_table.")
    lh = _current()
    dest = lh.work_dir / "files" / lh.lakehouse_id / rel
    got = FileStore(lh.storage_token).download(lh.workspace_id, lh.lakehouse_id, rel, dest)
    if (p := _proof()) is not None:
        p.file_read(rel, got)

    def entry() -> dict[str, Any]:
        st = got.stat()
        return {"path": rel, "local": str(got), "bytes": st.st_size, "mtime_ns": st.st_mtime_ns,
                "workspace_id": lh.workspace_id, "lakehouse_id": lh.lakehouse_id, "lakehouse": lh.name}
    _record("files", f"{lh.lakehouse_id}/{rel}".lower(), entry)
    return got


def read_csv(path: str, **kwargs: Any) -> pl.DataFrame:
    return pl.read_csv(local_path(path), **kwargs)


def read_parquet(path: str, **kwargs: Any) -> pl.DataFrame:
    return pl.read_parquet(local_path(path), **kwargs)


def read_json(path: str, **kwargs: Any) -> pl.DataFrame:
    return pl.read_json(local_path(path), **kwargs)


def as_of(version: Any = None, timestamp: Any = None) -> int | datetime | None:
    """A Delta time travel point, as Spark's versionAsOf / timestampAsOf give it: a version
    number, or a time (an ISO date or date and time; without a zone it is UTC, like Fabric's
    Spark sessions). None for the latest version."""
    if version is not None and timestamp is not None:
        raise ValueError("Give a version or a timestamp to read, not both.")
    if version is not None:
        try:
            n = int(str(version).strip().lstrip("vV"))
        except ValueError:
            raise ValueError(f"versionAsOf must be a whole number, not {version!r}.") from None
        if n < 0:
            raise ValueError("versionAsOf can't be negative.")
        return n
    if timestamp is None:
        return None
    if isinstance(timestamp, datetime):
        when = timestamp
    else:
        try:
            when = datetime.fromisoformat(str(timestamp).strip().replace("Z", "+00:00"))
        except ValueError:
            raise ValueError(f"timestampAsOf must be a date or a date and time like 2026-10-20 13:00:00, "
                             f"not {timestamp!r}.") from None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def open_table(table: str, version: Any = None, timestamp: Any = None) -> DeltaTable:
    """The table's Delta log, at its latest version or, with ``version`` or ``timestamp``, as it
    was then (Delta time travel; only reads)."""
    point = as_of(version, timestamp)
    opened = _open_table(table, record=point is None)
    if point is not None:
        try:
            opened.load_as_version(point)
        except Exception as exc:  # noqa: BLE001 - any read failure at a version becomes the same plain message
            what = f"version {point}" if isinstance(point, int) else f"{point.isoformat()}"
            raise ValueError(f"{table} has no {what} to read: {exc}. DESCRIBE HISTORY {table} lists its versions; "
                             "versions removed by VACUUM can't be read.") from None
        _record_table(table_ref(table), opened.version(), "read")  # the version it read, for a replay
    return opened


def table_history(table: str, limit: int | None = None) -> pl.DataFrame:
    """DESCRIBE HISTORY: the table's versions, newest first, from its Delta log (only reads)."""
    rows = delta_history.history(_open_table(table), limit)
    cols = ("version", "timestamp", "operation", "operationParameters", "operationMetrics", "userName",
            "engineInfo", "isBlindAppend", "readVersion")
    out = {c: [r.get(c) for r in rows] for c in cols}
    # In UTC without a zone, as Fabric's Spark sessions show it (a zoned time needs pytz in DuckDB).
    out["timestamp"] = [datetime.fromtimestamp(t / 1000, timezone.utc).replace(tzinfo=None) if t else None
                        for t in out["timestamp"]]
    for c in ("operationParameters", "operationMetrics"):
        out[c] = [json.dumps(v, default=str) if v is not None else None for v in out[c]]
    return pl.DataFrame(out, schema={"version": pl.Int64, "timestamp": pl.Datetime("us"), "operation": pl.Utf8,
                                     "operationParameters": pl.Utf8, "operationMetrics": pl.Utf8, "userName": pl.Utf8,
                                     "engineInfo": pl.Utf8, "isBlindAppend": pl.Boolean, "readVersion": pl.Int64})


def table_version(table: str, lh: Attached) -> int:
    """The latest Delta version of ``table`` in ``lh``, read from its log. Not a read a replay keeps,
    and it doesn't wait on a cell's writes: the notebook screen asks it to mark stale cells (deps.js)."""
    ref = table_ref(table, lh)
    return int(DeltaTable(ref.uri, storage_options=storage_options(lh.storage_token(), ref.uri)).version())


def _open_table(table: str, record: bool = True) -> DeltaTable:
    ref = table_ref(table)
    _see_own_writes()
    if (p := _proof()) is not None:
        from .proof_runtime import ProofTableMissing
        try:
            return p.open(ref.schema, ref.table,
                          lambda uri, version: DeltaTable(uri, version=version, storage_options=p.options()))
        except ProofTableMissing as e:
            raise TableNotFoundError(str(e)) from None
    opts = storage_options(_current().storage_token(), ref.uri, "read a table in a notebook on this PC")
    try:
        opened = DeltaTable(ref.uri, storage_options=opts)
        if record:
            _record_table(ref, opened.version(), "read")
        return opened
    except TableNotFoundError as e:
        lh, folder = _current().name, ref.uri.split("/Tables/", 1)[1]
        shown = ref.table if ref.flat else f"{ref.schema}.{ref.table}"
        # Nothing there (delta-rs says "No files in log segment" for an empty or missing folder in
        # OneLake, and 1.7 on "No table version found."): say so plainly. Anything else keeps delta-rs's words.
        detail = "" if any(m in str(e) for m in _MISSING) else f" ({e})"
        raise TableNotFoundError(f"{shown} isn't in {lh}: there's no Delta table at Tables/{folder}{detail}. "
                                 f"Check the name in the Explorer, or run the notebook that creates it "
                                 f"with {lh} attached first.") from None


# delta-rs's words for a table folder with no Delta log in it.
_MISSING = ("No files in log segment", "No table version found", "does not exist")  # WR-183: 1.7's words


def table_exists(table: str) -> bool:
    """Whether the attached lakehouse has this table. Only "not found" means no: any other
    failure (sign-in, throttling, network) is raised, so it can't turn into an overwrite."""
    try:
        open_table(table)
    except TableNotFoundError:
        return False
    return True


def read_table(table: str, version: int | None = None, timestamp: Any = None) -> pl.DataFrame:
    """The table as a data frame; ``version`` or ``timestamp`` read it as it was then."""
    return cast(pl.DataFrame, pl.from_arrow(table_arrow(open_table(table, version, timestamp))))  # a Table gives a DataFrame


def table_arrow(opened: DeltaTable) -> Any:
    """Every row of an opened table, with its deletion vectors and column mapping applied."""
    from . import delta_read
    return delta_read.arrow(opened)


def table_dataset(opened: DeltaTable) -> Any:
    """An opened table as a pyarrow dataset, with its deletion vectors and column mapping applied."""
    from . import delta_read
    return delta_read.dataset(opened)


def sql(query: str) -> pl.DataFrame:
    """Run Spark SQL over the attached lakehouse's tables on this PC, e.g. ``sql("SELECT * FROM sales")``."""
    from . import sql as engine
    _see_own_writes()
    return cast(pl.DataFrame, pl.from_arrow(engine.run(query)))  # a Table gives a DataFrame


def files(directory: str = "Files") -> list[str]:
    lh = _current()
    return [e["path"] for e in FileStore(lh.storage_token).list(lh.workspace_id, lh.lakehouse_id, directory)]


def _delta_safe(schema: pa.Schema, table: str, mode: str) -> pa.Schema:
    """``schema`` with each column delta-rs can't write in the type Fabric reads, or a plain error
    (localdata.delta.delta_safe). An all-NULL column appended to a table that has it takes the
    table's type."""
    from .localdata import delta as local_delta

    def existing() -> dict[str, pa.DataType]:
        try:
            return {f.name.lower(): f.type for f in pa.schema(open_table(table).schema().to_arrow())}
        except TableNotFoundError:
            return {}
    if naive := local_delta.naive_timestamps(schema):
        listed = ", ".join(naive)
        raise ValueError(f"Column{'s' if len(naive) > 1 else ''} {listed} hold{'' if len(naive) > 1 else 's'} timestamps "
                         "without a time zone, which Delta stores in a form Fabric can't read (timestampNtz). Nothing was "
                         "written. Give them a time zone first: in Polars .dt.replace_time_zone(\"UTC\"), in pandas "
                         ".dt.tz_localize(\"UTC\"), in Spark SQL CAST(x AS TIMESTAMP), or with "
                         "to_utc_timestamp(x, 'your zone').")
    return local_delta.delta_safe(schema, existing if mode == "append" else None)


def _to_arrow(data: Any) -> pa.Table:
    if isinstance(data, pa.Table):
        return data
    if isinstance(data, pl.LazyFrame):
        data = data.collect()
    if isinstance(data, pl.DataFrame):
        return data.to_arrow()
    if type(data).__module__.startswith("duckdb"):
        return (getattr(data, "to_arrow_table", None) or data.arrow)()
    if type(data).__module__.startswith("pandas"):
        return pa.Table.from_pandas(data, preserve_index=False)
    return pa.table(data)


UPLOADS = ("local_first", "direct")


def _queue() -> Any:
    """The write queue of the cell running on this thread (write_queue.cell_writes)."""
    from .write_queue import cell_writes
    return getattr(cell_writes, "queue", None)


def _see_own_writes() -> None:
    """A read waits for the cell's own writes still uploading, so it sees them."""
    if (q := _queue()) is not None:
        from . import write_queue
        stats = write_queue.stats()
        with stats.waiting() if stats is not None else contextlib.nullcontext():
            q.wait()


def _setting(key: str, default: Any) -> Any:
    from . import app_settings
    try:
        return app_settings.value(key)
    except Exception as exc:  # noqa: BLE001 - a broken settings file keeps the default
        _log.info("Couldn't read the %s setting, using %r: %s", key, default, describe(exc))
        return default


def _stream(data: Any) -> tuple[pa.Schema, Iterator[pa.Table]] | None:
    """A stream of batches (a RecordBatchReader, DuckDB's reader, or any iterable of tables, batches
    or data frames) as its schema and its parts; None for data that is one table."""
    if isinstance(data, (pa.Table, pl.DataFrame, pl.LazyFrame, pa.RecordBatch)) or \
            type(data).__module__.startswith(("duckdb", "pandas")) and not isinstance(data, pa.RecordBatchReader):
        if not (type(data).__module__.startswith("duckdb") and hasattr(data, "read_next_batch")):
            return None
    if isinstance(data, pa.RecordBatchReader) or hasattr(data, "read_next_batch"):
        reader = data if isinstance(data, pa.RecordBatchReader) else pa.RecordBatchReader.from_stream(data)
        return reader.schema, (pa.Table.from_batches([b]) for b in reader)
    if isinstance(data, (dict, list, tuple)) or not hasattr(data, "__iter__"):
        return None
    parts = (_to_arrow(p) if not isinstance(p, pa.RecordBatch) else pa.Table.from_batches([p]) for p in iter(data))
    first = next(parts, None)
    if first is None:
        raise ValueError("write_table was given an empty stream: there's no schema to write. Pass a table instead.")

    def chain() -> Iterator[pa.Table]:
        yield first
        yield from parts
    return first.schema, chain()


# A table write whose data file upload was dropped (retrying.data_upload_dropped) is written again,
# whole: nothing of it was committed. On top of object_store's own retries of each part.
UPLOAD_ATTEMPTS = 3
UPLOAD_RETRY_WAIT = 15.0  # seconds, then twice that


def write_table(data: Any, table: str, mode: str = "overwrite", schema_mode: str | None = "auto",
                upload: str | None = None, skip_unchanged: bool | None = None,
                predicate: str | None = None) -> WriteResult | PendingWrite:
    """Write ``data`` to the attached lakehouse as the Delta table ``schema.table``.

    ``data`` is a table (polars, pandas, Arrow, DuckDB) or a stream of batches (a RecordBatchReader,
    DuckDB's ``fetch_record_batch``, or any iterable of tables): a stream is written as one commit,
    spilled to this PC's disk on the way so it never has to fit in memory.

    ``schema_mode``: "auto" (the default) replaces the schema on overwrite; None refuses a
    different schema, as Spark does; "merge" adds new columns; "overwrite" replaces it.

    ``upload``: "direct" writes to OneLake before returning. Otherwise (None or "local_first"), in a
    notebook set to write local first (its OneLake writes choice, or the app's onelake_writes), the
    write is kept on this PC and uploads in the background while the cell goes on; the cell ends
    when its writes are in. Elsewhere (scripts, Fabric) every write is direct.

    ``skip_unchanged``: an overwrite of exactly the rows this app last wrote to the table uploads
    nothing; None follows the onelake_skip_unchanged setting.

    ``predicate``: an overwrite replaces only the rows that match it (Delta SQL), in one commit, and
    every written row must match it (a dynamic partition overwrite names the partitions written)."""
    from . import write_queue
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
    if upload not in (None, *UPLOADS):
        raise ValueError(f"upload must be one of {UPLOADS}, got {upload!r}")
    if predicate is not None and mode != "overwrite":
        raise ValueError("predicate goes with mode='overwrite'")
    resolve_schema_mode(mode, schema_mode)
    started = time.monotonic()
    lh = _current()
    ref = table_ref(table)
    reason = write_refusal(lh.name, ref.schema, ref.table)
    if reason:
        raise PermissionError(reason)
    if mode == "overwrite" and _proof() is None and \
            (reason := prod_refusal("overwrite", lh, f"{ref.schema}.{ref.table}", cells_only=True)):  # a proof writes its own copy
        raise ProdConfirmNeeded(reason)
    streamed = _stream(data)
    arrow, spill = None, None
    if streamed is None:
        arrow = _to_arrow(data)
        schema = _delta_safe(arrow.schema, table, mode)
        if schema != arrow.schema:
            arrow = arrow.cast(schema)
    else:
        schema = _delta_safe(streamed[0], table, mode)
        if schema != streamed[0]:
            streamed = (schema, (part.cast(schema) for part in streamed[1]))
    stage_locally(schema.empty_table(), lh.work_dir / "staging", lh.lakehouse_id, ref.schema, ref.table)
    if (p := _proof()) is not None:
        if arrow is None:
            arrow = pa.concat_tables(list(streamed[1]), promote_options="none") if streamed else schema.empty_table()
        return _write_proof(p, arrow, ref, mode, schema_mode, predicate)
    if skip_unchanged is None:
        skip_unchanged = bool(_setting("onelake_skip_unchanged", True))
    if predicate is not None:
        skip_unchanged = False  # the fingerprint is of the whole table; this write replaces part of it
    parts: list[tuple[int, int, int]] = []
    if arrow is not None:
        rows = arrow.num_rows
        if mode == "overwrite":
            parts.append(write_queue.fingerprint_part(arrow))
    else:
        spill = write_queue.Spill(lh.work_dir / "staging" / "_writes", schema)
        try:
            for part in cast(tuple[Any, Iterator[Any]], streamed)[1]:  # streamed when arrow is None
                if part.schema != schema:
                    part = part.cast(schema)
                if mode == "overwrite":
                    parts.append(write_queue.fingerprint_part(part))
                for batch in part.to_batches():
                    spill.add(batch)
        except BaseException:
            spill.close()
            spill.remove()
            raise
        spill.close()
        rows = spill.rows
    fingerprint = write_queue.fingerprint(schema, write_queue.combine(parts)) \
        if mode == "overwrite" and predicate is None else None
    name_ = f"{ref.schema}.{ref.table}"
    stats = write_queue.stats()  # the cell's, for its timing; a background write runs on another thread

    def commit() -> WriteResult:
        uploading = time.monotonic()
        try:
            for attempt in range(UPLOAD_ATTEMPTS):
                try:
                    # The token function, not one token: the write lease is renewed with it (HD-034).
                    delta = publish(arrow if arrow is not None else cast(write_queue.Spill, spill).reader(), ref, mode, lh.storage_token,
                                    schema_mode=schema_mode, rows=fingerprint, skip_unchanged=skip_unchanged,
                                    **({"predicate": predicate} if predicate is not None else {}))
                    break
                except WriteTokenExpired as exc:  # nothing was committed: again at once, with a fresh token
                    if attempt == UPLOAD_ATTEMPTS - 1:
                        raise
                    _log.warning("Writing %s again with a fresh token: %s", name_, describe(exc))
                except Exception as exc:  # noqa: BLE001 - only a dropped data file upload is tried again
                    if log_commit_dropped(exc):
                        raise commit_outcome_unknown(name_) from exc
                    if not data_upload_dropped(exc):
                        raise
                    if attempt == UPLOAD_ATTEMPTS - 1:  # object_store's words name a URL and its retries
                        raise data_upload_failed(name_) from exc
                    wait = UPLOAD_RETRY_WAIT * (attempt + 1)
                    _log.warning("Writing %s again in %.0f s: a data file's upload was dropped (%s)", name_, wait, describe(exc))
                    time.sleep(wait)
        finally:
            if spill is not None:
                spill.remove()
        skipped = bool(getattr(delta, "skipped", False))
        result = WriteResult(name_, rows, delta.version(), ref.uri, skipped, getattr(delta, "lease_warning", None))
        if stats is not None:
            stats.wrote(uploading, 0 if skipped else rows, getattr(delta, "written_bytes", None), skipped)
        # A table the notebook writes before reading starts, for a replay, at the version before that write.
        _record_table(ref, result.delta_version if skipped else
                      result.delta_version - 1 if result.delta_version > 0 else None, "write", lh)
        if lh.history_file:
            record = {"job": f"{WRITE_JOB_PREFIX}{lh.name}", "table_uri": ref.uri, "mode": mode,
                      "rows": result.rows, "delta_version": result.delta_version,
                      "seconds": round(time.monotonic() - started, 2),
                      "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            if skipped:
                record["skipped"] = "unchanged"
            runlog.append(lh.history_file, record)
        return result

    queue = _queue()  # set for this cell when its notebook writes local first (notebook.py)
    if queue is None or upload == "direct":
        with stats.waiting() if stats is not None else contextlib.nullcontext():
            if queue is not None:
                queue.wait()  # in order with the cell's writes still uploading
            done = commit()
        if done.warning:
            print(f"Warning: {done.warning}")  # in the cell's output, as well as its log
        return done
    # A note on disk while it waits: if the app ends first, the next start says so (pending_writes).
    # Writing it is this PC's own work, like staging, so it isn't time the cell waited on OneLake: a
    # slow disk sync on a busy PC counted as wait before.
    waiting = pending_writes.note(lh.work_dir, getattr(write_queue.cell_writes, "notebook", "") or "",
                                  f"{lh.name}.{name_}" if lh.name else name_, mode, rows)
    with stats.waiting() if stats is not None else contextlib.nullcontext():
        try:
            # Returns at once, unless the writes already waiting hold too much of this PC's memory.
            future = queue.submit(ref.uri, name_, arrow.nbytes if arrow is not None else 0, commit)
        except BaseException:
            pending_writes.done(waiting)  # never queued: the cell's error says so
            raise
    # Committed, failed or cancelled: the cell's flush reports which, so the note goes.
    future.add_done_callback(lambda _f: pending_writes.done(waiting))
    if spill is not None:  # a write cancelled before it started never runs commit(), which removes it
        future.add_done_callback(lambda f: spill.remove() if f.cancelled() else None)
    return PendingWrite(name_, rows, ref.uri, future)


@dataclass
class ChangeResult:
    """What a MERGE (PB-015) changed in a lakehouse table, in one Delta commit."""
    table: str
    operation: str
    delta_version: int
    rows_inserted: int = 0
    rows_updated: int = 0
    rows_deleted: int = 0

    def __repr__(self) -> str:
        return (f"{self.operation.upper()} into {self.table}: {self.rows_inserted} inserted, {self.rows_updated} "
                f"updated, {self.rows_deleted} deleted (Delta version {self.delta_version})")


def change_table(change: Any, source: pa.Table | None = None) -> ChangeResult:
    """Run ``change`` (a delta_dml.Change on a table of the attached lakehouse) with delta-rs, in one
    commit, after the cell's own writes still uploading. ``source`` is a MERGE's rows. During a proof
    the change is made to this run's sandbox copy (the pinned version, copied in first), never the
    shared table. The table must pass the Fabric Delta profile check before the change; afterwards a
    table the change took outside the profile is only noted in the log, since the rows are committed."""
    from deltalake import CommitProperties, write_deltalake

    from . import delta_dml, delta_profile, maintenance
    lh = _current()
    ref = table_ref(change.name)
    reason = write_refusal(lh.name, ref.schema, ref.table)
    if reason:
        raise PermissionError(reason)
    name_ = f"{ref.schema}.{ref.table}"
    if _proof() is None and (reason := prod_refusal(change.kind, lh, name_)):  # a proof changes its own copy
        raise ProdConfirmNeeded(reason)
    if (p := _proof()) is not None:
        opts = p.options()

        def seed(uri: str, data: pa.Table) -> DeltaTable:
            write_deltalake(uri, data, mode="overwrite", storage_options=opts)
            return DeltaTable(uri, storage_options=opts)
        try:
            p.read_location(ref.schema, ref.table)  # a table the proof can't read can't be changed in it
        except Exception as exc:  # noqa: BLE001 - the reader's own error types vary; all mean the table isn't there
            raise TableNotFoundError(str(exc)) from None
        uri = p.write_location(ref.schema, ref.table, "append", seed)  # "append": the pinned version comes first
    else:
        opts = storage_options(lh.storage_token(), ref.uri, "write a table from a notebook on this PC")
        uri = ref.uri
        if (queue := _queue()) is not None:
            queue.wait()  # in order with the cell's writes still uploading
    table = _open_for_change(uri, opts, name_)
    try:
        delta_profile.check_table(table)
    except delta_profile.ProfileViolation as exc:
        text = str(exc)  # the reader refusal is whole sentences already, with its own next step
        tail = "" if text.endswith(".") else ". Writing to it could make it unreadable in Fabric."
        raise ValueError(f"{name_} isn't changed on this PC: {text}{tail}") from None
    before = table.version()
    names = source.schema.names if source is not None else None
    out = delta_dml.apply(change, table, source, names,
                          CommitProperties(custom_metadata={"fabric_desktop.operation": change.kind}),
                          post_commithook_properties=maintenance.WRITE_HOOKS)
    after = DeltaTable(uri, storage_options=opts)
    maintenance.after_write(uri, before, after, opts)  # the log cleanup its checkpoint left
    delta_profile.note_after_write(after)
    result = ChangeResult(name_, change.kind, after.version(), out["rows_inserted"], out["rows_updated"],
                          out["rows_deleted"])
    if p is None:
        _record_table(ref, before, "write", lh)  # a replay starts the table at the version before the change
        if lh.history_file:
            record = {"job": f"Notebook {change.kind.upper()} in {lh.name}", "table_uri": ref.uri, "mode": change.kind,
                      "rows": out["rows_inserted"] + out["rows_updated"] + out["rows_deleted"],
                      "delta_version": result.delta_version,
                      "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            runlog.append(lh.history_file, record)
    return result


@dataclass(frozen=True)
class MaintenanceResult:
    table: str
    operation: str  # optimize, vacuum or restore
    delta_version: int
    metrics: dict[str, Any]
    files: list[str]  # VACUUM: the files it deleted (or, in a dry run, would delete)
    note: str = ""


MAINTENANCE_OPS = ("optimize", "vacuum", "restore")


def maintain_table(table: str, operation: str, *, where: list[tuple[str, str, Any]] | None = None,
                   zorder: list[str] | None = None, retain_hours: float | None = None, dry_run: bool = False,
                   version: int | None = None, timestamp: datetime | None = None) -> MaintenanceResult:
    """OPTIMIZE, VACUUM or RESTORE on a table of the attached lakehouse, from notebook code, with delta-rs on
    this PC (Preview). The same guards as a notebook's other table changes (write_refusal, the Fabric Delta
    profile, the cell's uploads first) plus the app's maintenance_guard (Test and Prod workspaces refused;
    refused when unset). VACUUM keeps at least maintenance.MIN_RETENTION_DAYS of history, as the app's own
    Vacuum does. In a proof, OPTIMIZE and VACUUM change no rows, so they do nothing and say so; RESTORE is
    refused there, since the proof's copy doesn't have the shared table's versions."""
    from deltalake import CommitProperties

    from . import delta_profile, maintenance
    if operation not in MAINTENANCE_OPS:
        raise ValueError(f"operation is one of {MAINTENANCE_OPS}, not {operation!r}")
    if operation == "vacuum" and retain_hours is not None:
        maintenance.check_retain_hours(retain_hours)  # before the guard, which records the run as started
    lh = _current()
    ref = table_ref(table)
    name_ = f"{ref.schema}.{ref.table}"
    reason = write_refusal(lh.name, ref.schema, ref.table)
    if reason:
        raise PermissionError(reason)
    guard = maintenance_guard
    asked = "zorder" if operation == "optimize" and zorder else operation  # the audit tells a Z-Order apart
    reason = guard(asked, lh.workspace_id, name_) if guard is not None else MAINTENANCE_NEEDS_APP
    if reason:
        raise PermissionError(reason)
    if _proof() is None and (reason := prod_refusal(operation, lh, name_)):  # a proof changes nothing here
        raise ProdConfirmNeeded(reason)
    if _proof() is not None:
        if operation == "restore":
            raise ValueError("RESTORE isn't run in a proof: the proof's copy of the table doesn't have the shared "
                             "table's versions. Prove the notebook without it, or restore in the app first.")
        return MaintenanceResult(name_, operation, -1, {}, [], note=f"{operation.upper()} changes no rows, so in a "
                                 "proof it does nothing here and the proof's copy is left as it is.")
    opts = storage_options(lh.storage_token(), ref.uri, f"run {operation.upper()} from a notebook on this PC")
    if (queue := _queue()) is not None:
        queue.wait()  # after the cell's own writes still uploading
    # One OPTIMIZE, VACUUM or RESTORE of a table at a time on this PC: two OPTIMIZEs at once duplicate rows
    # (maintenance.compaction_lock), and the Maintain page's Optimize takes the same lock.
    with maintenance.compaction_lock(ref.uri, name_):
        t = _open_for_change(ref.uri, opts, name_)
        try:
            delta_profile.check_table(t)
        except delta_profile.ProfileViolation as exc:
            raise ValueError(f"{name_} isn't changed on this PC: {exc}. Changing it could make it unreadable in "
                             "Fabric.") from None
        before = t.version()
        commit = CommitProperties(custom_metadata={"fabric_desktop.operation": operation})
        files: list[str] = []
        note = ""
        if operation == "optimize":
            parts = list(t.metadata().partition_columns)
            bad = [c for c, _op, _v in (where or []) if c not in parts]
            if bad:
                raise ValueError(f"OPTIMIZE ... WHERE filters only on partition columns ({', '.join(parts) or 'none'}), "
                                 f"not {', '.join(bad)}. Nothing was changed.")
            filters = [(c, op, v) for c, op, v in where] if where else None
            # On Windows a writer committing the same next version at the same moment, or holding a log file, makes
            # this commit fail to open a log file (retrying.windows_log_race). Usually that is the staged commit and
            # nothing went in; it can also be a later log file read after the commit went in. Either way it runs again
            # on the table's latest version, and a second compaction or Z-Order there changes no rows. One that still
            # loses after its tries fails as delta-rs's CommitFailedError (retrying.local_commit).
            attempts = [0]

            def once() -> dict[str, Any]:
                if attempts[0]:
                    t.update_incremental()
                attempts[0] += 1
                if zorder:
                    return t.optimize.z_order(zorder, partition_filters=filters, commit_properties=commit)
                return t.optimize.compact(partition_filters=filters, commit_properties=commit)
            if zorder:
                missing = [c for c in zorder if c not in t.schema().to_arrow().names]
                if missing:
                    raise ValueError(f"ZORDER BY names columns {name_} hasn't got: {', '.join(missing)}. Nothing was changed.")
            kept = maintenance.kept_days(t.metadata().configuration)
            if maintenance.keep_log(ref.uri, maintenance.retention_hours(max(kept or 0, maintenance.MIN_RETENTION_DAYS)),
                                    opts):
                t.update_incremental()
            metrics = local_commit(once, f"{name_}'s next version")
            note = "Compacted on this PC without V-Order; Fabric's table maintenance adds V-Order."
        elif operation == "vacuum":
            kept = maintenance.kept_days(t.metadata().configuration)
            days = max(kept or maintenance.MIN_RETENTION_DAYS, maintenance.MIN_RETENTION_DAYS)
            if retain_hours is not None and retain_hours < days * 24:
                raise ValueError(f"{name_} keeps {days} days ({days * 24} hours) of deleted files "
                                 f"(delta.deletedFileRetentionDuration), so VACUUM can't RETAIN {retain_hours:g} hours: "
                                 "Fabric's Spark refuses it too. Nothing was changed.")
            hours = retain_hours if retain_hours is not None else maintenance.retention_hours(days)
            if not dry_run and maintenance.keep_log(ref.uri, hours, opts):  # VACUUM's commits can clean the log
                t.update_incremental()
            keep, _oldest = maintenance.skewed_versions(t, int(hours))  # a clock out of step deletes nothing still read
            tries = [0]

            def vacuum() -> list[str]:
                # VACUUM commits its start and end, so on Windows it can lose the same race; deleting again what
                # is already gone does nothing, so it runs again on the table's latest version.
                if tries[0]:
                    t.update_incremental()
                tries[0] += 1
                return t.vacuum(retention_hours=int(hours), dry_run=dry_run, enforce_retention_duration=False,
                                commit_properties=commit, **maintenance.vacuum_keep(keep))
            local = "://" not in ref.uri  # a table on this PC: what VACUUM actually deleted can be checked
            present = maintenance.table_files(ref.uri) if local else None
            # A file VACUUM deletes may also be open for a moment in a virus scanner or the indexer (os error 32 or 33
            # on Windows); what it already deleted no version kept reads, so it runs again. Still held, a plain message.
            try:
                files = local_commit(vacuum, f"{name_}'s next version",
                                     when=lambda e: windows_file_held(e) or windows_log_race(e))
            except OSError as exc:
                if not windows_file_held(exc):
                    raise
                raise OSError(held_file_message(f"VACUUM of {name_}")) from exc
            deleted = len(files)
            if present is not None:
                # delta-rs lists a removed file already gone (until a checkpoint drops it), and lists it relative to
                # the table while the ones it deletes come back whole: count only what this VACUUM deleted, and
                # list every file relative to the table.
                files = [maintenance.relative_to_table(ref.uri, f) for f in files]
                deleted = sum(1 for f in files if maintenance.path_key(f) in present and not (Path(ref.uri) / f).exists())
            metrics = {"numDeletedFiles": 0 if dry_run else deleted, "retentionHours": int(hours), "dryRun": dry_run}
        else:
            target: int | datetime
            if version is not None:
                if version < 0 or version >= before:
                    raise ValueError(f"{name_} has versions 0 to {before}; RESTORE goes to an earlier one, not {version}. "
                                     "Nothing was changed.")
                target = version
            elif timestamp is not None:
                target = timestamp
            else:
                raise ValueError("RESTORE needs TO VERSION AS OF n or TO TIMESTAMP AS OF '...'.")
            try:
                metrics = t.restore(target, commit_properties=commit, post_commithook_properties=maintenance.KEEP_LOG)
            except OSError as exc:  # not repeated: a writer's commit meanwhile would be undone by a second RESTORE
                if (conflict := lost_commit(exc, f"{name_}'s next version")) is not None:
                    raise conflict from exc
                raise ValueError(f"{name_} can't be restored to {target}: {describe(exc)}. Nothing was changed.") from None
            except Exception as exc:  # noqa: BLE001 - delta-rs reports a vacuumed version in its own words
                raise ValueError(f"{name_} can't be restored to {target}: {describe(exc)}. Nothing was changed.") from None
        after = DeltaTable(ref.uri, storage_options=opts)
        delta_profile.note_after_write(after)
        if after.version() > before:
            _record_table(ref, before, "write", lh)
            if lh.history_file:
                runlog.append(lh.history_file, {"job": f"Notebook {operation.upper()} in {lh.name}", "table_uri": ref.uri,
                                                "mode": operation, "rows": 0, "delta_version": after.version(),
                                                "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        return MaintenanceResult(name_, operation, after.version(), dict(metrics or {}), list(files), note)


def _open_for_change(uri: str, opts: dict[str, str] | None, name: str) -> DeltaTable:
    try:
        return DeltaTable(uri, storage_options=opts)
    except TableNotFoundError:
        raise TableNotFoundError(f"{name} isn't in {_current().name}, so there's nothing to change. Create it first "
                                 "(df.write.saveAsTable or CREATE TABLE ... AS SELECT).") from None


def _write_proof(proof: Any, arrow: pa.Table, ref: TableRef, mode: str, schema_mode: str | None = "auto",
                 predicate: str | None = None) -> WriteResult:
    """A write during a proof: to this run's sandbox, never the shared table."""
    from deltalake import write_deltalake

    from . import delta_profile

    def write(uri: str, data: pa.Table, how: str = "overwrite", schema: str | None = "auto",
              where: str | None = None, partition_by: list[str] | None = None) -> DeltaTable:
        target = delta_profile.open_target(uri, proof.options())
        if target is not None and resolve_schema_mode(how, schema) != "overwrite":
            refuse_conversions(data.schema, target, f"{ref.schema}.{ref.table}")
        extra: dict[str, Any] = {"predicate": where} if where is not None and target is not None else {}
        if partition_by and target is None:
            extra["partition_by"] = partition_by
        write_deltalake(uri, data, mode=how, storage_options=proof.options(),  # type: ignore[call-overload]  # how is a checked str
                        schema_mode=resolve_schema_mode(how, schema), **extra)
        table = DeltaTable(uri, storage_options=proof.options())
        delta_profile.note_after_write(table)
        return table

    # A dynamic partition overwrite starts from the pinned table, partitioned as it is, so the copy keeps the
    # partitions it doesn't write and a later dynamic overwrite in the same proof still finds them.
    parts: list[str] = []
    if predicate is not None:
        try:
            parts = list(_open_table(f"{ref.schema}.{ref.table}", record=False).metadata().partition_columns)
        except TableNotFoundError:
            parts = []

    def seed(uri: str, data: pa.Table) -> DeltaTable:
        return write(uri, data, partition_by=parts)
    uri = proof.write_location(ref.schema, ref.table, mode, seed, **({"keeps_rows": True} if predicate is not None else {}))
    table = write(uri, arrow, mode, schema_mode, predicate)
    return WriteResult(f"{ref.schema}.{ref.table}", arrow.num_rows, table.version(), uri)
