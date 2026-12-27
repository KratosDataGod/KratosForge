"""The local SQL engine for one project: DuckDB on this PC, no Fabric sign-in or capacity (FD-LDE-001).

One engine per open project, holding one DuckDB connection. Requests from the app share it one at a
time (DuckDB connections aren't for concurrent use), so temporary tables last for the session;
catalog reads use their own cursor and don't wait for a running query. A query can be cancelled or
given a time limit, and every query returns its columns, rows, row count and timings.

The database file is DuckDB's: another process (a second copy of the app, a notebook) can't open it
for writing while this engine has it, so two writers never corrupt it. That conflict is reported
in words; it isn't retried.

Discovered files become views (``CREATE VIEW dbo.orders AS SELECT * FROM read_parquet([...])``), so
they persist with the database and DuckDB reads only the columns and row groups a query needs. A
Delta table becomes a view over the Parquet files of its current version, read from the Delta log;
a table using a Delta feature that a plain Parquet read would get wrong (deletion vectors, column
mapping) is listed but not made into a view.

The project's own Delta tables (delta.py) are folders under ``<project>/Tables/<schema>/<table>``,
each a view in the same way. SQL that creates or adds to one is run here, between the other
statements: DuckDB runs the query, and delta-rs writes its Arrow stream in one commit. MERGE INTO,
UPDATE and DELETE on one are run by delta-rs too (delta_dml.py), with DuckDB finding a MERGE's
source rows.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
import time
import uuid
from pathlib import Path
from typing import Any, Callable, cast
from urllib.parse import unquote

import duckdb
import pyarrow as pa

from .. import delta_dml, delta_profile, delta_read, durable, free_memory, maintenance, retrying, sql_dialects, win_paths
from ..awake_timer import AwakeTimer
from ..tmdl import _RESERVED as _DEVICE_NAMES  # Windows device names; a read of one waits on the device
from . import delta, tsql, tsql_errors, tsql_merge, tsql_precision, tsql_script
from .discovery import Found, Source, discover
from .projects import Project, ProjectStore
from ..duckdb_rows import arrow_reader, first_row, for_arrow, keep_try_cast, one_row, run_through
from ..jsonfile import damaged as damaged_file
from ..redact import describe, one_line
from ..sql import KfDuckDB, refuse_spark_hashes
from .. import trees
from .. import delta_history

_REFRESH_EVERY = 2.0  # seconds between automatic looks for changed files
# An open DuckDB connection keeps a few hundred bytes of native memory for every query that reads a CSV
# or Parquet file (the project's views do), and frees it only when it closes: about 2.5 MB per 10,000
# queries, growing for as long as the app stays open. So a persistent project's connection is closed
# and opened again after this many queries, between two of them. Every query is counted, a cheap and
# conservative stand-in for "queries that read a file".
RECYCLE_AFTER = 10_000
# Objects that live only on the connection; while any exists, it isn't reopened (they'd be lost).
_SESSION_OBJECTS = (
    "SELECT 1 FROM duckdb_tables() WHERE temporary UNION ALL "
    "SELECT 1 FROM duckdb_views() WHERE temporary AND NOT internal UNION ALL "
    "SELECT 1 FROM duckdb_functions() WHERE database_name = 'temp' AND NOT internal UNION ALL "
    "SELECT 1 FROM duckdb_sequences() WHERE temporary UNION ALL "
    "SELECT 1 FROM duckdb_types() WHERE database_name = 'temp' AND NOT internal LIMIT 1")
DIALECTS = ("duckdb", "spark", "tsql")
OWN = "delta table"            # catalog kind of the project's own Delta tables
OWN_KEY = "<project tables>"   # their entry in project.refreshed
_WRITE_BATCH = 100_000


class EngineBusy(RuntimeError):
    pass


def q(name: str) -> str:
    """A quoted DuckDB identifier."""
    return '"' + name.replace('"', '""') + '"'


def lit(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _paths(paths: list[str]) -> str:
    return "[" + ", ".join(lit(Path(p).as_posix()) for p in paths) + "]"


# Delta features a read of the data files alone would get wrong.
_UNREADABLE = {"deletionVectors": None, "columnMapping": None,  # applied in delta_select
               "typeWidening": "type widening", "v2Checkpoint": None, "timestampNtz": None,
               "invariants": None, "appendOnly": None, "checkConstraints": None, "generatedColumns": None,
               "changeDataFeed": None, "identityColumns": None, "domainMetadata": None, "rowTracking": None,
               "vacuumProtocolCheck": None, "inCommitTimestamp": None, "icebergCompatV1": None,
               "icebergCompatV2": None, "variantType": "variant columns", "variantType-preview": "variant columns"}


# Deleted-row ranges a view holds in its own text. A table past this is refused with the reason, so
# the view never grows to megabytes; compacting the table in Fabric (OPTIMIZE) folds the vectors in.
MAX_DELETED_RANGES = 50_000
_FILE_COL = "__kf_file"
_IN_A_NOTEBOOK = " Read it from a notebook on this PC instead, which reads it in full."
_ROW_COL = "file_row_number"


def delta_select(folder: str, version: int | None = None, timestamp: str | None = None,
                 name: str = "") -> tuple[str, dict[str, Any]]:
    """A SELECT over the Delta table in ``folder`` (its current version, or as of ``version`` or
    ``timestamp``), and facts about it.

    Deletion vectors are applied (each deleted row is left out by its row number in its file), and
    column mapping is applied (each column is read by its physical name and named as the table
    names it)."""
    table = _load(folder, version, timestamp, name)
    protocol = table.protocol()
    features = set(protocol.reader_features or []) | set(protocol.writer_features or [])
    mapping = delta_read.column_mapping(table)
    problems = sorted({label for f in features if (label := _UNREADABLE.get(f, f"the {f} feature"))})
    if protocol.min_reader_version > 3:
        problems.append(f"reader version {protocol.min_reader_version}")
    info = {"version": table.version(), "reader_version": protocol.min_reader_version,
            "writer_version": protocol.min_writer_version, "features": sorted(features),
            "partitions": table.metadata().partition_columns}
    if problems:
        raise ValueError("This Delta table uses " + ", ".join(sorted(set(problems))) +
                         ", which a local read can't apply yet, so it isn't queryable here.")
    schema = _arrow_schema(table)
    physical = _physical_names(schema) if mapping else {f.name: f.name for f in schema}
    files = _data_files(table, folder)
    info.update(files=len(files), bytes=sum(_size(f) for f in files))
    if not files:
        return _empty_select(_plain(schema)), info
    partitions = info["partitions"]
    for part in partitions:
        if not all(f"/{physical[part]}=" in f.replace("\\", "/") for f in files):
            raise ValueError(f"The table's files aren't in {physical[part]}=... folders, so its partition column "
                             f"{part} can't be read locally yet.{_IN_A_NOTEBOOK}")
    options = "union_by_name = true"
    if partitions:
        types = _duckdb_types(pa.schema([pa.field(physical[p], schema.field(p).type) for p in partitions]))
        options += ", hive_partitioning = true, hive_types = {" + \
            ", ".join(f"{lit(physical[p])}: {lit(types[physical[p]])}" for p in partitions) + "}"
    deleted = _deleted_ranges(table, folder, files, name)
    if deleted:
        clash = {_FILE_COL, _ROW_COL} & {n.lower() for n in physical.values()}
        if clash:
            raise ValueError(f"{name or folder} has a column named {sorted(clash)[0]}, which the local read of its "
                             f"deletion vectors needs for itself, so it isn't queryable here.{_IN_A_NOTEBOOK}")
        options += f", filename = {lit(_FILE_COL)}, file_row_number = true"
        info["deleted_rows"] = sum(hi - lo + 1 for ranges in deleted.values() for lo, hi in ranges)
    columns = ", ".join(q(physical[f.name]) + ("" if physical[f.name] == f.name else f" AS {q(f.name)}")
                        for f in schema)
    scan = f"read_parquet({_paths(files)}, {options})"
    if not deleted:
        return f"SELECT {columns} FROM {scan}", info
    rows = ", ".join(f"({lit(Path(path).as_posix())}, {lo}, {hi})"
                     for path, ranges in deleted.items() for lo, hi in ranges)
    return (f"SELECT {columns} FROM {scan} AS kf_rows WHERE NOT EXISTS (SELECT 1 FROM (VALUES {rows}) "
            f"AS kf_deleted(f, lo, hi) WHERE kf_deleted.f = kf_rows.{q(_FILE_COL)} "
            f"AND kf_rows.{q(_ROW_COL)} BETWEEN kf_deleted.lo AND kf_deleted.hi)"), info


def _physical_names(schema: pa.Schema) -> dict[str, str]:
    """Each column's name in the data files, for a table with column mapping. A struct column is
    refused: its fields have physical names too, and a local read names only top-level columns."""
    out = {}
    for field in schema:
        if _has_struct(field.type):
            raise ValueError(f"Column {field.name} is a struct in a table with column mapping, which a local read "
                             f"can't apply to nested fields yet, so the table isn't queryable here.{_IN_A_NOTEBOOK}")
        meta = field.metadata or {}
        physical = meta.get(b"delta.columnMapping.physicalName")
        out[field.name] = physical.decode() if physical else field.name
    return out


def _has_struct(kind: pa.DataType) -> bool:
    if pa.types.is_struct(kind):
        return True
    if pa.types.is_list(kind) or pa.types.is_large_list(kind) or pa.types.is_fixed_size_list(kind):
        return _has_struct(kind.value_type)
    if pa.types.is_map(kind):
        return _has_struct(kind.key_type) or _has_struct(kind.item_type)
    return False


def _plain(schema: pa.Schema) -> pa.Schema:
    return pa.schema([pa.field(f.name, f.type, f.nullable) for f in schema])


def _deleted_ranges(table: Any, folder: str, files: list[str], name: str) -> dict[str, list[tuple[int, int]]]:
    """The deleted rows of each data file, keyed by the file's path as the view reads it."""
    by_uri = delta_read.deleted_positions(table)
    if not by_uri:
        return {}
    ranges = sum(len(r) for r in by_uri.values())
    if ranges > MAX_DELETED_RANGES:
        raise ValueError(f"{name or folder} has {ranges:,} runs of deleted rows in its deletion vectors, more than "
                         f"a local read holds ({MAX_DELETED_RANGES:,}). Compacting the table in Fabric (OPTIMIZE) "
                         "applies them; then it can be read here.")
    known = {os.path.normcase(os.path.normpath(f)): f for f in files}
    out: dict[str, list[tuple[int, int]]] = {}
    for uri, rows in by_uri.items():
        path = unquote(uri)
        path = _local_path(path) if "://" in path else path
        match = known.get(os.path.normcase(os.path.normpath(path)))
        if match is None:
            # A vector for a file the view doesn't read would mean the two lists disagree; never guess.
            raise ValueError(f"{name or folder} has a deletion vector for a file that isn't in its file list, so it "
                             "isn't queryable here. Run OPTIMIZE on it in Fabric, then refresh.")
        out[match] = rows
    return out


def _load(folder: str, version: int | None, timestamp: str | None, name: str) -> Any:
    from deltalake import DeltaTable

    table = DeltaTable(folder)
    if version is None and timestamp is None:
        return table
    latest = table.version()
    if version is not None:
        if version > latest:
            raise ValueError(f"{name or folder} has no version {version}: its latest is {latest}.")
        try:
            table.load_as_version(int(version))
        except Exception as exc:  # noqa: BLE001 - delta-rs's own words
            raise ValueError(f"{name or folder} can't be read at version {version}: {_short(exc)}") from None
        return table
    when = delta.as_of_time(timestamp or "")
    first = min((h.get("timestamp") or 0 for h in delta_history.history(table)), default=0)
    if first and when.timestamp() * 1000 < first:
        start = _utc(first)
        raise ValueError(f"{name or folder} has no version as of {timestamp} (UTC): its first is from {start}.")
    try:
        table.load_as_version(when)
    except Exception as exc:  # noqa: BLE001 - any read failure at that time becomes the same plain message
        raise ValueError(f"{name or folder} has no version as of {timestamp} (UTC): {_short(exc)}") from None
    return table


def _arrow_schema(table: Any) -> pa.Schema:
    raw = table.schema()
    return pa.schema(raw.to_arrow()) if hasattr(raw, "to_arrow") else raw.to_pyarrow()


def _data_files(table: Any, folder: str) -> list[str]:
    """The data files of the loaded version, as paths on disk. From the log's own paths (each one
    percent-encoded once), not file_uris(): delta-rs 1.x percent-encodes the table's folder there but
    leaves a partition folder as it is on disk, so neither decoding nor not decoding it names the files
    when the project is under a folder with a space or a non-ASCII letter (C:\\Users\\Jöhn Smith).

    A path that leaves the table's folder (``..``, a rooted path, a URI elsewhere) is refused, never read:
    a damaged or hostile log would otherwise show the rows of any Parquet file the project can reach."""
    files = []
    for rel in cast(list[str], table.get_add_actions(flatten=True).column("path").to_pylist()):
        path = unquote(rel)
        if "://" in path:
            path = _local_path(path)
        elif not os.path.isabs(path):
            path = os.path.normpath(os.path.join(folder, path))
        # Checked by name before anything resolves the path: on Windows, resolving one turns it into the device
        if any(part.split(".")[0].upper().rstrip(" .") in _DEVICE_NAMES for part in _parts_below(path, folder)):
            raise ValueError(f"The Delta table in {folder} isn't queryable here, because its log names a data file "
                             f"({rel[:200]!r}) that Windows reserves for a device, like CON or NUL. Check where the "
                             "table's _delta_log came from, or write the table again.")
        if not _inside(path, folder):
            raise ValueError(f"The Delta table in {folder} isn't queryable here, because its log names a data file "
                             f"outside the table's folder ({rel[:200]!r}), and only files inside it are read. Check "
                             "where the table's _delta_log came from, or write the table again.")
        files.append(path)
    return files


def _parts_below(path: str, folder: str) -> list[str]:
    """The names in ``path`` below ``folder``, compared as text only (never resolved), split on / and \\."""
    p, r = os.path.normcase(os.path.normpath(path)), os.path.normcase(os.path.normpath(folder))
    below = p[len(r):] if p.startswith(r.rstrip("\\/") + os.path.sep) else p
    return [part for part in below.replace("\\", "/").split("/") if part]


def _inside(path: str, folder: str) -> bool:
    """Whether ``path`` is a file within ``folder``, after ``..``, links (a linked data file or partition
    folder) and case (on Windows) are resolved."""
    p = os.path.normcase(os.path.realpath(path))
    r = os.path.normcase(os.path.realpath(folder))
    try:
        return p != r and os.path.commonpath([p, r]) == r
    except ValueError:  # silent-ok: another drive (Windows) is outside the folder
        return False


def _local_path(uri: str) -> str:
    path = uri.removeprefix("file://")
    if re.match(r"^/[A-Za-z]:", path):  # file:///C:/... on Windows
        path = path[1:]
    return path


def _dml_target(text: str) -> tuple[str | None, str] | None:
    """(schema, table) that an UPDATE, DELETE or MERGE in DuckDB SQL changes; None if it can't be read."""
    import sqlglot
    from sqlglot import exp

    try:
        tree = sqlglot.parse_one(text, read=KfDuckDB)
    except sqlglot.errors.SqlglotError:
        return None
    table = tree.this if isinstance(tree, (exp.Update, exp.Delete, exp.Merge)) else None
    if not isinstance(table, exp.Table) or not table.name or table.catalog:
        return None
    return (table.db or None), table.name


def _updated_once(con: duckdb.DuckDBPyConnection, text: str) -> None:
    """Refuse an ``UPDATE ... FROM`` on a database table in which a row of the table joins more than one row of
    FROM. Which of them sets its new value is undefined: T-SQL takes any one, and DuckDB took one and counted
    the row once for each match. A DELETE removes the row once whatever it joins, so it isn't checked."""
    import sqlglot
    from sqlglot import exp

    tree = sqlglot.parse_one(text, read=KfDuckDB)
    source = tree.args.get("from_")
    if not isinstance(tree, exp.Update) or not isinstance(tree.this, exp.Table) or not isinstance(source, exp.From):
        return
    target = tree.this
    where = tree.args.get("where")
    row = first_row(con.execute(
        f"SELECT 1 FROM {target.sql(dialect=KfDuckDB)}, {source.this.sql(dialect=KfDuckDB)}"
        f"{' ' + where.sql(dialect=KfDuckDB) if where is not None else ''} "
        f"GROUP BY {q(target.alias or target.name)}.rowid HAVING count(*) > 1 LIMIT 1"))
    if row is not None:
        name = f"{target.db}.{target.name}" if target.db else target.name
        raise ValueError(f"The UPDATE would set a row of {name} from more than one row of its FROM, so which one "
                         f"it gets is undefined. Make FROM give at most one row for each row of {name}, for example "
                         "with GROUP BY or ROW_NUMBER(), or use a MERGE.")


# SQL Server's error 8672, word for word: a Fabric Warehouse's MERGE refuses the same.
TSQL_SAME_ROW_TWICE = ("The MERGE statement attempted to UPDATE or DELETE the same row more than once. This happens "
                       "when a target row matches more than one source row. A MERGE statement cannot UPDATE/DELETE "
                       "the same row of the target table multiple times. Refine the ON clause to ensure a target "
                       "row matches at most one source row, or use the GROUP BY clause to group the source rows.")


def _matched_once(con: duckdb.DuckDBPyConnection, c: "delta_dml.Change", target_from: str | None = None,
                  source_from: str | None = None, name: str | None = None) -> None:
    """Refuse a MERGE in which one row of its table would be updated or deleted by more than one source row,
    with SQL Server's error 8672. T-SQL and Spark refuse it, since which source row wins is undefined; DuckDB's
    MERGE let the last one win. A pair counts when a WHEN MATCHED clause would act on it, so a duplicate that
    every WHEN MATCHED condition leaves out doesn't, and an unconditional DELETE does (Delta allows that one).
    ``target_from`` and ``source_from`` are DuckDB relations (a database table and the USING query by default)."""
    from sqlglot import exp

    conditions = [w.condition for w in c.whens if w.match == "matched"]
    acted = "" if any(x is None for x in conditions) else \
        " WHERE " + delta._duckdb(exp.or_(*[cast(exp.Expression, x).copy() for x in conditions]))
    target = target_from or (q(c.schema) + "." + q(c.table) if c.schema else q(c.table))
    source = source_from or f"({c.source_sql(KfDuckDB)})"
    row = first_row(con.execute(
        f"SELECT 1 FROM (SELECT *, row_number() OVER () AS __fd_row FROM {target}) AS {q(c.alias)} "
        f"JOIN {source} AS {q(c.source_alias)} ON {delta._duckdb(cast(exp.Expression, c.on))}"
        f"{acted} GROUP BY __fd_row HAVING count(*) > 1 LIMIT 1"))
    if row is not None:
        raise ValueError(f"{TSQL_SAME_ROW_TWICE} Nothing in {name or c.name} was changed.")


def _column_names(con: duckdb.DuckDBPyConnection, query: str) -> list[str]:
    """The names of the columns ``query`` gives, read without reading any row."""
    return [d[0] for d in con.execute(f"SELECT * FROM ({query}) AS __fd_columns LIMIT 0").description or []]


def _placed(con: duckdb.DuckDBPyConnection, c: "delta_dml.Change") -> None:
    """Place a T-SQL MERGE's unqualified columns on a database table by the columns its table and its source have
    now (WR-257): a temporary table, a table the script made or a table-valued function has them only when the
    MERGE runs. A source known before it runs was placed when it was read (tsql_merge.check), with the same words."""
    target = q(c.schema) + "." + q(c.table) if c.schema else q(c.table)
    tsql_merge.place(tsql_merge.clauses(c), _column_names(con, f"SELECT * FROM {target}"),
                     _column_names(con, c.source_sql(KfDuckDB)))


def _duckdb_types(schema: pa.Schema) -> dict[str, str]:
    if not len(schema):  # DuckDB can't register a table without columns
        return {}
    con = duckdb.connect()
    con.register("__empty", schema.empty_table())
    return {row[0]: row[1] for row in con.execute("DESCRIBE SELECT * FROM __empty").fetchall()}


def _empty_select(schema: pa.Schema) -> str:
    types = _duckdb_types(schema)
    if not types:
        return "SELECT NULL WHERE false"
    return "SELECT " + ", ".join(f"CAST(NULL AS {t}) AS {q(n)}" for n, t in types.items()) + " WHERE false"


def file_select(found: Found) -> str:
    if found.format == "delta":
        return delta_select(cast(str, found.folder))[0]  # discovery gives every Delta table its folder
    if found.format == "excel":
        raise ValueError("Excel workbooks are found but can't be read yet: that needs a package the engine "
                         "doesn't ship. Save the sheet as CSV for now.")
    source = _paths(found.paths)
    hive = ", hive_partitioning = true" if found.hive else ""
    reader = {"parquet": "read_parquet", "csv": "read_csv", "json": "read_json"}[found.format]
    # skip = 0: DuckDB's sniffer otherwise leaves out the first lines of a CSV file when they don't
    # look like the rest (a title, or a first row with fewer columns), and sometimes the header and
    # data rows with them, with no error. A line that doesn't fit now shows as a row, or fails the read.
    skip = ", skip = 0" if found.format == "csv" else ""
    return f"SELECT * FROM {reader}({source}, union_by_name = true{hive}{skip})"


_TYPE_OK = re.compile(r"^[A-Za-z][A-Za-z0-9_ ]*(\(\s*\d+\s*(,\s*\d+\s*)?\))?(\[\])?$")


def with_overrides(select: str, overrides: dict[str, str]) -> str:
    if not overrides:
        return select
    for column, type_ in overrides.items():
        if not _TYPE_OK.fullmatch(type_ or ""):
            raise ValueError(f"{type_!r} is not a column type (for {column}).")
    casts = ", ".join(f"CAST({q(c)} AS {t}) AS {q(c)}" for c, t in overrides.items())
    return f"SELECT * REPLACE ({casts}) FROM ({select})"


_log = logging.getLogger(__name__)


def _lost_to_another_writer(exc: BaseException, folder: Path, before: int) -> bool:
    """True when delta-rs refused the commit (CommitFailedError) and another writer has committed since this
    statement read version ``before``. delta-rs raises CommitFailedError for other refusals too (an append-only
    table, a writer feature it lacks, a store error), and those keep delta-rs's own reason."""
    from deltalake import DeltaTable
    from deltalake.exceptions import CommitFailedError
    if not isinstance(exc, CommitFailedError):
        return False
    try:
        return DeltaTable(str(folder)).version() > before  # called only when this statement committed nothing
    except Exception:  # noqa: BLE001  # silent-ok: an unreadable log isn't shown as a conflict; delta-rs's reason is
        return False


def _conflict(name: str) -> str:
    return (f"Nothing was committed to {name}, because another writer changed it after this statement read it, and "
            "the first to commit wins. A Fabric Warehouse reports this write-write conflict as error 24556. "
            f"{name} now shows that writer's change. Run the statement again to apply yours on top.")


def _remove_leftover_spill(folder: Path) -> None:
    """Delete DuckDB temp files a crashed engine left in the project's tmp folder: DuckDB removes them
    only when the query that wrote them ends, and never on the next open. Called once this process
    holds the project's database, which DuckDB locks, so no other engine is spilling there. A tmp
    folder that is a link or junction is left alone: its files are somewhere else."""
    from ..maintenance import _linked
    if _linked(folder):
        return
    for leftover in folder.glob("duckdb_temp_*"):
        try:
            if leftover.is_file() and not leftover.is_symlink():
                leftover.unlink()
        except OSError as exc:
            _log.info("Couldn't remove %s, left from an earlier run: %s", leftover.name, describe(exc))


def _friendly_open_error(exc: Exception, path: str) -> Exception:
    text = str(exc)
    if "lock" in text.lower():
        return EngineBusy(f"{path} is open in another program (another KratosForge window or a notebook), "
                          f"so this one can't write to it. Close it there and try again. ({text})")
    return exc


class LocalEngine:
    def __init__(self, project: Project, store: ProjectStore):
        self.project = project
        self.store = store
        self._con: duckdb.DuckDBPyConnection | None = None
        # One request at a time on the connection. Not re-entrant: a streamed result holds it until
        # the reader is used up or closed, and may be closed on another thread.
        self._lock = threading.Lock()
        self._meta_lock = threading.Lock()    # project.json and the catalog
        self._allowed: list[str] = []          # the open connection's allowed_directories
        self._running: dict[str, dict[str, Any]] = {}
        # WR-243: when each of the project's Delta tables was last read, by its _delta_log folder's modified time,
        # so a commit from another writer (a notebook, Spark, another tool) is seen by the next statement
        self._own_seen: dict[str, int] = {}
        # Cancelled before they started (a background query whose thread hadn't reached DuckDB yet).
        self._cancel_first: set[str] = set()
        self._last_check = 0.0
        self.opened_at = 0.0
        self.queries_since_open = 0            # toward RECYCLE_AFTER
        self.reopened = 0                      # times the connection was recycled
        self._borrowed = 0                     # cursors tables() took on a connection a query holds
        self._borrow_lock = threading.Lock()

    # Lifecycle

    @property
    def con(self) -> duckdb.DuckDBPyConnection:
        """The connection, opened if needed. Only for use while holding no lock."""
        self.open()
        return self._con  # type: ignore[return-value]

    def open(self) -> None:
        with self._lock:
            self._open_locked()

    def _allowed_directories(self) -> list[str]:
        """What the project's connection may read and write: its own folder (database, Tables, tmp)
        and its source folders. Nothing else on the PC, and nothing on the network."""
        roots = [self.project.root, *(Path(s.path) for s in self.project.sources)]
        return sorted({os.path.join(str(r.resolve()), "") for r in roots})

    def _lock_down(self, con: duckdb.DuckDBPyConnection) -> None:
        """A second line behind the statement checks (sql_exec.check_local): DuckDB itself refuses
        any file outside ``_allowed_directories``, URLs, ATTACH elsewhere and extension installs.
        Once external access is off, DuckDB won't turn it back on or change the folders while the
        connection is open, so a SET in a query can't undo this; a new folder means a new connection."""
        con.execute("SET autoinstall_known_extensions = false")
        con.execute("SET autoload_known_extensions = false")
        con.execute(f"SET allowed_directories = [{', '.join(lit(d) for d in self._allowed)}]")
        con.execute("SET enable_external_access = false")

    def _open_locked(self) -> duckdb.DuckDBPyConnection:
        if self._con is not None and _invalidated(self._con):
            # DuckDB gave up on the database after an internal error (DuckDB 2.0 does that reading some
            # corrupt Parquet files), and every later statement would fail until it is opened again.
            _log.warning("The project database %s stopped after an internal error; opening it again.", self.project.name)
            try:
                self._con.close()
            except duckdb.Error as exc:
                _log.info("Closing the stopped connection: %s", describe(exc))
            self._con = None
        if self._con is not None and self._allowed != self._allowed_directories():
            # A folder was added or removed: the locked connection can't change its folders.
            # Temporary tables don't survive this; the database's own tables and views do.
            self._close_locked()
        if self._con is not None and self.queries_since_open >= RECYCLE_AFTER:
            self._recycle_locked()
        if self._con is None:
            p = self.project
            p.root.mkdir(parents=True, exist_ok=True)
            p.temp_dir.mkdir(parents=True, exist_ok=True)
            try:
                con = duckdb.connect(p.database)
            except duckdb.Error as exc:
                raise _friendly_open_error(exc, p.database) from None
            # UTC, like Fabric. SET, not connect's config: that tries to download ICU, which fails offline.
            con.execute("SET TimeZone = 'UTC'")
            keep_try_cast(con)
            if p.storage != "memory":
                _remove_leftover_spill(p.temp_dir)
            con.execute(f"SET temp_directory = {lit(str(p.temp_dir))}")
            # dbo first, as in Fabric's SQL endpoints and SQL Server: CREATE TABLE t makes dbo.t, and
            # dbo.orders can be written orders.
            con.execute("CREATE SCHEMA IF NOT EXISTS dbo")
            con.execute("SET search_path = 'dbo,main'")
            self._allowed = self._allowed_directories()
            self._lock_down(con)
            self._con = con
            self.apply_settings()
            self.opened_at = time.time()
            self.queries_since_open = 0
            if p.storage == "memory":  # nothing persisted: make the views again
                for source in p.sources:
                    self._refresh_source(source, force=True)
            self._refresh_own()  # its Delta tables may have changed while it was closed
        return self._con

    def apply_settings(self) -> None:
        s = self.project.settings
        con = self._con
        if con is None:
            return
        # Without a limit of the project's own, what is free on this PC when the connection opens sets it
        # (free_memory.local_duckdb_mb), not DuckDB's 80% of all memory: a busy PC's query spills to tmp/
        # instead of growing past what the PC can give.
        limit = s.memory_limit or f"{free_memory.local_duckdb_mb(free_memory.available())}MB"
        con.execute(f"SET memory_limit = {lit(limit)}")
        con.execute(f"SET threads = {int(s.threads)}" if s.threads else "RESET threads")
        con.execute(f"SET max_temp_directory_size = {lit(s.max_temp_size)}" if s.max_temp_size
                    else "RESET max_temp_directory_size")

    def _recycle_locked(self) -> None:
        """Close the connection and let _open_locked open it again, to give back the native memory DuckDB
        keeps per file-reading query (RECYCLE_AFTER). Called holding ``_lock``, so never during a query
        or while a result streams, and holding ``_borrow_lock`` so tables() can't take a cursor on the
        connection as it closes. Everything else the connection holds is made again on open (time zone,
        search path, folders and lock-down, the project's settings, its views); what can't be is kept by
        not recycling: a memory project, whose data would go with the connection (copying it to the new
        one would hold it twice, and a failure halfway would lose it), and a connection with temporary
        tables, views, macros, sequences or types. Those wait; it's tried again after another tenth."""
        con = self._con
        assert con is not None
        with self._borrow_lock:
            keep = self.project.storage != "persistent" or self._borrowed > 0
            if not keep:
                try:
                    keep = first_row(con.execute(_SESSION_OBJECTS)) is not None
                except duckdb.Error as exc:
                    _log.info("Checking for temporary objects before reopening: %s", describe(exc))
                    keep = True
            if keep:
                self.queries_since_open = RECYCLE_AFTER - max(1, RECYCLE_AFTER // 10)
                return
            _log.info("Reopening the project database %s after %d queries, to give back DuckDB's memory.",
                      self.project.name, self.queries_since_open)
            try:
                self._close_locked()
            except duckdb.Error as exc:  # the CHECKPOINT; the WAL is replayed on open, so nothing is lost
                _log.warning("Closing the project database %s to reopen it: %s", self.project.name, describe(exc))
                self._con = None
            self.reopened += 1

    def close(self) -> None:
        with self._lock:
            self._close_locked()

    def _close_locked(self) -> None:
        if self._con is not None:
            try:
                if self.project.storage == "persistent":
                    self._con.execute("CHECKPOINT")  # fold the write-ahead log into the file
            finally:
                self._con.close()
                self._con = None

    @property
    def is_open(self) -> bool:
        return self._con is not None

    # Catalog

    def refresh(self, source_path: str | None = None, force: bool = True) -> dict[str, Any]:
        """Look at the registered folders again; make, change or drop views for what changed."""
        if source_path:
            one = self.project.source(source_path)
            if one is None:
                raise KeyError(f"{source_path} is not a registered folder of {self.project.name}.")
            sources = [one]
        else:
            sources = list(self.project.sources)
        with self._lock:
            self._open_locked()
            changed = [s.path for s in sources if self._refresh_source(s, force=force)]
            if source_path is None and force:
                self._refresh_own()
        self._last_check = time.monotonic()
        return {"changed": changed, "tables": self.tables()}

    def refresh_if_changed(self) -> None:
        if not self.project.settings.auto_refresh or time.monotonic() - self._last_check < _REFRESH_EVERY:
            return
        self.refresh(force=False)

    def _refresh_source(self, source: Source, force: bool) -> bool:
        found = discover(source)
        state = self.project.refreshed.get(source.path, {})
        if not force and state.get("fingerprint") == found.fingerprint:
            return False
        con = self._con
        assert con is not None
        catalog = self.project.catalog
        mine = {k for k, v in catalog.items() if v.get("source") == source.path}
        issues = [{"path": i.path, "problem": i.problem} for i in found.issues]
        others = {k for k, v in catalog.items() if v.get("source") != source.path}
        keep: set[str] = set()
        for table in found.tables:
            key = table.key
            entry: dict[str, Any] = {"schema": table.schema, "table": table.table, "format": table.format, "source": source.path,
                     "paths": table.paths if table.files <= 50 else table.paths[:1], "folder": table.folder,
                     "files": table.files, "bytes": table.size, "status": "ok", "error": "", "columns": []}
            if key in others:
                where = ("is one of this project's Delta tables" if catalog[key].get("kind") == OWN
                         else f"already comes from another folder ({catalog[key]['source']})")
                issues.append({"path": table.folder or table.paths[0],
                               "problem": f"{table.schema}.{table.table} {where}. Set a different name for one of them."})
                continue
            if key not in mine and self._exists(table.schema, table.table):
                issues.append({"path": table.folder or table.paths[0],
                               "problem": f"{table.schema}.{table.table} is already a table or view you made in "
                                          "this project, so the file wasn't put over it. Set a different name."})
                continue
            keep.add(key)
            try:
                if table.format == "delta":
                    select, info = delta_select(cast(str, table.folder))
                    entry["delta"] = info
                else:
                    select = file_select(table)
                select = with_overrides(select, self.project.overrides.get(key, {}))
                con.execute(f"CREATE SCHEMA IF NOT EXISTS {q(table.schema)}")
                con.execute(f"CREATE OR REPLACE VIEW {q(table.schema)}.{q(table.table)} AS {select}")
                entry["columns"] = [{"name": r[0], "type": r[1]} for r in
                                    con.execute(f"DESCRIBE {q(table.schema)}.{q(table.table)}").fetchall()]
                if table.format == "csv" and (above := _lines_above_the_rows(con, table.paths[0])):
                    issues.append({"path": table.paths[0], "problem": _lines_above_problem(above, table)})
            except Exception as exc:  # noqa: BLE001 - one unreadable file never stops the others
                from ..support_bundle import long_paths_enabled
                entry["status"], entry["error"] = "error", (  # past Windows' 260 without long paths: named
                    win_paths.read_too_long(table.paths, long_paths_enabled()) or _short(exc))
                con.execute(f"DROP VIEW IF EXISTS {q(table.schema)}.{q(table.table)}")
            catalog[key] = entry
        for key in mine - keep:
            old = catalog.pop(key)
            con.execute(f"DROP VIEW IF EXISTS {q(old['schema'])}.{q(old['table'])}")
        self.project.refreshed[source.path] = {"fingerprint": found.fingerprint, "issues": issues,
                                               "refreshed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        with self._meta_lock:
            self.store.save(self.project)
        return True

    def _exists(self, schema: str, table: str) -> bool:
        row = one_row(self._con.execute(  # type: ignore[union-attr]
            "SELECT count(*) FROM duckdb_tables() WHERE lower(schema_name) = lower(?) AND lower(table_name) = lower(?) "
            "AND database_name = current_database()", [schema, table]))
        views = one_row(self._con.execute(  # type: ignore[union-attr]
            "SELECT count(*) FROM duckdb_views() WHERE lower(schema_name) = lower(?) AND lower(view_name) = lower(?) "
            "AND NOT internal AND database_name = current_database()", [schema, table]))
        return bool(row[0] or views[0])

    def remove_source(self, path: str) -> None:
        source = self.project.source(path)
        if source is None:
            raise KeyError(f"{path} is not a registered folder of {self.project.name}.")
        with self._lock:
            con = self._open_locked()
            for key in [k for k, v in self.project.catalog.items() if v.get("source") == source.path]:
                old = self.project.catalog.pop(key)
                con.execute(f"DROP VIEW IF EXISTS {q(old['schema'])}.{q(old['table'])}")
            self.project.sources.remove(source)
            self.project.refreshed.pop(source.path, None)
            with self._meta_lock:
                self.store.save(self.project)

    def tables(self) -> list[dict[str, Any]]:
        """Every schema, table, view and column in the project: discovered files and what people made."""
        # The session's own connection sees its temporary tables; while a query holds it, a cursor
        # lists the rest without waiting.
        own = self._lock.acquire(blocking=False)
        con: duckdb.DuckDBPyConnection | None = None
        try:
            if not own:
                with self._borrow_lock:  # the connection isn't recycled while this cursor reads it
                    self._borrowed += 1
                held = self._con  # a running query holds the lock, so the connection is open
                try:
                    con = held.cursor() if held is not None else None
                except duckdb.Error:  # it was closed between the two lines
                    con = None
                if con is None:  # nothing open to share: wait, as opening does
                    with self._borrow_lock:
                        self._borrowed -= 1
                    self._lock.acquire()
                    own = True
            if own:
                con = self._open_locked()
                self._refresh_own_if_moved()  # WR-243: the columns another writer's commit left, not the old ones
            assert con is not None  # opened here, or a cursor on the one a query holds
            discovered = {k: v for k, v in self.project.catalog.items()}
            out: list[dict[str, Any]] = []
            cols: dict[tuple[str, str], list[dict[str, str]]] = {}
            for schema, table, column, type_ in con.execute(
                    "SELECT schema_name, table_name, column_name, data_type FROM duckdb_columns() "
                    "WHERE database_name = current_database() AND NOT internal ORDER BY column_index").fetchall():
                cols.setdefault((schema, table), []).append({"name": column, "type": type_})
            for schema, name, kind, temporary in con.execute(
                    "SELECT schema_name, table_name, 'table', temporary FROM duckdb_tables() "
                    "WHERE NOT internal AND (database_name = current_database() OR temporary) UNION ALL "
                    "SELECT schema_name, view_name, 'view', temporary FROM duckdb_views() "
                    "WHERE NOT internal AND (database_name = current_database() OR temporary)").fetchall():
                key = f"{schema}.{name}".lower()
                entry = discovered.pop(key, None)
                if entry is not None:
                    out.append({**entry, "kind": entry.get("kind", "file"),
                                "columns": cols.get((schema, name), entry["columns"])})
                else:
                    out.append({"schema": schema, "table": name, "kind": "temp table" if temporary else kind,
                                "status": "ok", "columns": cols.get((schema, name), [])})
            out += [{**e, "kind": e.get("kind", "file")} for e in discovered.values()]  # unreadable: no view
            return sorted(out, key=lambda t: (t["schema"].lower(), t["table"].lower()))
        finally:
            if own:
                self._lock.release()
            elif con is not None:
                con.close()
                with self._borrow_lock:
                    self._borrowed -= 1

    def set_override(self, table: str, columns: dict[str, str]) -> dict[str, Any]:
        key = table.lower()
        entry = self.project.catalog.get(key)
        if entry is None:
            raise KeyError(f"{table} is not a discovered file in {self.project.name}.")
        for type_ in columns.values():
            if not _TYPE_OK.fullmatch(type_ or ""):
                raise ValueError(f"{type_!r} is not a column type.")
        if columns:
            self.project.overrides[key] = dict(columns)
        else:
            self.project.overrides.pop(key, None)
        source = self.project.source(entry["source"])
        with self._lock:
            self._open_locked()
            self._refresh_source(source, force=True)  # type: ignore[arg-type]
        return self.project.catalog[key]

    # Queries

    def execute(self, sql: str, dialect: str = "duckdb", limit: int = 1000, timeout: float | None = None,
                query_id: str | None = None, count: bool = True,
                params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run every statement in ``sql``; return the last one's result with timings. ``params`` are
        the values of ``$name`` (Spark SQL: ``:name`` or ``${name}``), bound, never pasted in."""
        asked = int(limit)
        limit = max(0, min(asked, MAX_QUERY_ROWS))
        with self._query(sql, dialect, timeout, query_id, params=params) as (result, run):
            payload = _collect(result, limit, count)
        note = shown_rows_note(len(payload["rows"]), payload["row_count"], payload["truncated"], asked)
        if note:
            payload["note"] = note
        payload.update(seconds=round(time.monotonic() - run["started"], 3), **_about(run, self.project.id))
        return payload

    def explain(self, sql: str, dialect: str = "duckdb", analyze: bool = False, timeout: float | None = None,
                query_id: str | None = None) -> dict[str, Any]:
        """How DuckDB runs one query: its plan, or with ``analyze`` the plan as it ran, with each
        operator's rows and time and the query's memory, spill and rows scanned. Only a query that
        reads can be explained, because ``analyze`` runs it."""
        mode = "analyze" if analyze else "plan"
        with self._query(sql, dialect, timeout, query_id, explain=mode) as (result, run):
            raw = json.loads(result.fetchall()[0][1])
        payload = _explained(raw, mode)
        payload.update(seconds=round(time.monotonic() - run["started"], 3), **_about(run, self.project.id))
        return payload

    def execute_reader(self, sql: str, dialect: str = "duckdb", timeout: float | None = None,
                       query_id: str | None = None, batch_size: int = 10_000) -> "ResultStream":
        """Run every statement in ``sql``; stream the last one's whole result, with no row limit.

        The project's connection stays busy until the stream is read to the end or closed, so do one
        or the other (``with engine.execute_reader(...) as stream:`` closes it). ``cancel(query_id)``
        and the time limit stop it mid-stream: reading then raises QueryCancelled or TimeoutError.
        ``stream.reader`` is a pyarrow RecordBatchReader for code that needs one."""
        query = self._query(sql, dialect, timeout, query_id, lazy=True)
        result, run = query.__enter__()
        state = self._running.get(run["query_id"]) or {}
        try:
            if result is None or not result.description:
                inner = pa.RecordBatchReader.from_batches(pa.schema([]), iter(()))
            else:
                inner = arrow_reader(result, max(1, int(batch_size)))
        except BaseException:
            if not query.__exit__(*sys.exc_info()):
                raise
            raise

        def batches() -> Iterator[pa.RecordBatch]:
            try:
                for batch in inner:
                    if state.get("cancelled") or state.get("timed_out"):  # an interrupt DuckDB missed
                        raise duckdb.InterruptException("cancelled")
                    yield batch
            except BaseException:
                inner.close()  # DuckDB 2.0 keeps the connection busy while a reader is open
                if not query.__exit__(*sys.exc_info()):
                    raise
            else:
                query.__exit__(None, None, None)
        # Start it now, so closing or dropping the reader before the first batch still frees the connection.
        stream = batches()
        notes = list((run.get("translation") or {}).get("notes") or [])
        messages = list(run.get("messages") or [])
        try:
            first = next(stream)
        except StopIteration:
            return ResultStream(inner.schema, iter(()), stream, notes, messages)
        return ResultStream(inner.schema, _chain(first, stream), stream, notes, messages)

    @contextmanager
    def _query(self, sql: str, dialect: str, timeout: float | None, query_id: str | None,
               write: "delta.Write | None" = None, dry_run: bool = False, change: bool = False,
               confirm: bool = False, params: dict[str, Any] | None = None, explain: str | None = None,
               lazy: bool = False
               ) -> Iterator[tuple[Any, dict[str, Any]]]:  # (DuckDB result or relation, run record)
        if dialect not in DIALECTS:
            raise ValueError(f"dialect must be one of {DIALECTS}, got {dialect!r}")
        if not (sql or "").strip():
            raise ValueError("The query is empty.")
        query_id = query_id or uuid.uuid4().hex
        timeout = self.project.settings.timeout_seconds if timeout is None else timeout
        self.refresh_if_changed()
        with self._lock:
            con = self._open_locked()
            self.queries_since_open += 1
            self._refresh_own_if_moved()
            started = time.monotonic()
            state = {"cancelled": False, "timed_out": False, "started": started}
            self._running[query_id] = state
            if query_id in self._cancel_first:
                self._cancel_first.discard(query_id)
                self._running.pop(query_id, None)
                raise QueryCancelled("The query was cancelled.")
            timer = None
            if timeout and timeout > 0:
                def expire() -> None:
                    state["timed_out"] = True
                    con.interrupt()
                timer = AwakeTimer(timeout, expire)  # awake time only, as the SQL page's limit
                timer.start()
            steps: list[dict[str, Any]] = []
            as_of: list[str] = []
            finished = False
            run = {"query_id": query_id, "started": started, "statements": steps, "dialect": dialect}
            try:
                try:
                    statements = self._statements(con, sql, dialect, run)
                except ValueError as exc:
                    if isinstance(exc, tsql.Placed):  # WR-238, WR-256: which statement or batch, and that none ran
                        said: Exception = ValueError(_refused_in_script(_as_warehouse_says(ValueError(str(exc)), {}),
                                                                        exc))
                    else:
                        said = exc if dialect != "tsql" else _as_warehouse_says(exc, {})
                    if said is exc:
                        raise
                    raise said from None
                script = statements[0].get("script") if statements else None
                if script is not None and (write is not None or change or explain is not None):
                    raise ValueError("A T-SQL script with variables or control flow runs only as a whole "
                                     "query (local_query or sql_start), not as a Delta write, a change or a plan.")
                if write is not None:
                    statements = [self._as_write(statements, write, sql)]
                if change and (len(statements) != 1 or statements[0]["change"] is None):
                    raise ValueError("Give one MERGE INTO, UPDATE or DELETE on one of the project's Delta tables, "
                                     "with no other statements.")
                if explain is not None:
                    _one_read(con, statements)
                result: Any = None
                if script is not None:
                    result = self._run_script(con, script, state, query_id, run, as_of, params,
                                              confirm)
                    statements = []
                for i, step in enumerate(statements):
                    # Between statements, or before DuckDB saw the interrupt: DuckDB drops an interrupt
                    # that comes before a statement starts, so a limit that ran out while the query was
                    # being read and checked would otherwise let it run on.
                    if state["cancelled"] or state["timed_out"]:
                        raise duckdb.InterruptException("cancelled")
                    step_started = time.monotonic()
                    try:
                        result = self._run_step(con, step, i == len(statements) - 1, state, query_id, run, as_of,
                                                params, dry_run, confirm, explain, lazy, dialect)
                    except (duckdb.Error, ValueError) as exc:
                        if dialect != "tsql" or isinstance(exc, duckdb.InterruptException):
                            raise
                        said = _as_warehouse_says(exc, step)
                        place, count, kind = _place_in_script(step, i, len(statements))
                        if count < 2:
                            if said is exc:
                                raise
                            raise said from None
                        raise _in_script(said, place, count, kind, step.get("settings_before", False)) from None
                    steps.append({"statement": i + 1, "type": step["kind"],
                                  "seconds": round(time.monotonic() - step_started, 3)})
                try:
                    yield result, run
                except (duckdb.Error, OSError) as exc:
                    # DuckDB 2.0 runs the last query as its result is read, so its error comes from here: as
                    # DuckDB's own error, or now and then as pyarrow's OSError with DuckDB's text (WR-746)
                    if dialect != "tsql" or isinstance(exc, duckdb.InterruptException) or not statements:
                        raise
                    if isinstance(exc, OSError) and (str(exc).startswith("INTERRUPT Error")
                                                     or not _DUCKDB_ERROR.match(str(exc))):
                        raise
                    said = _as_warehouse_says(exc, statements[-1])
                    if said is exc:
                        raise
                    place, count, kind = _place_in_script(statements[-1], len(statements) - 1, len(statements))
                    if count > 1:
                        said = _in_script(said, place, count, kind, statements[-1].get("settings_before", False))
                    raise said from None
                finished = True
            except (duckdb.InterruptException, OSError) as exc:
                # An interrupt while a result streams comes out of pyarrow's reader as OSError.
                if isinstance(exc, OSError) and not str(exc).startswith("INTERRUPT Error"):
                    raise
                if state["timed_out"]:
                    raise TimeoutError(f"The query ran longer than {timeout:g} seconds and was stopped.") from None
                if state["cancelled"]:
                    raise QueryCancelled("The query was cancelled.") from None
                # Nobody stopped it. When one of DuckDB's threads fails, it stops the others, and now and
                # then it reports that stop in place of the failure.
                raise RuntimeError("DuckDB stopped the query part way through without saying why. This "
                                   "usually means part of the query failed: run it again to see the error.") from None
            finally:
                if timer:
                    timer.cancel()
                self._running.pop(query_id, None)  # first, so Stop's interrupts end before _release runs
                if not finished:
                    _release(con)
                for name in as_of:
                    try:
                        con.execute(f"DROP VIEW IF EXISTS temp.{q(name)}")
                    except duckdb.Error:
                        pass

    def _run_step(self, con: duckdb.DuckDBPyConnection, step: dict[str, Any], last: bool, state: dict[str, Any],
                  query_id: str, run: dict[str, Any], as_of: list[str], params: dict[str, Any] | None,
                  dry_run: bool, confirm: bool, explain: str | None, lazy: bool, dialect: str) -> Any:
        """Run one statement of a query; the result of the ``last`` one (a DuckDB result or relation), else None."""
        result: Any = None
        as_of.extend(self._make_as_of(con, step["as_of"]))
        if explain is None and step.get("placed") is not None:
            _placed(con, step["placed"])
        if explain is None and step.get("matched") is not None:
            _matched_once(con, step["matched"])
        if dialect == "tsql" and step["kind"] in ("create", "alter") and step["write"] is None \
                and step["change"] is None:
            _within_column_limit(con, step["sql"])  # WR-235: before anything is made
        if explain is None and step.get("joined") is not None:
            _updated_once(con, step["joined"])
        if step["write"] is not None and step["write"].mode == "table":
            summary = self._make_table(con, step["write"], params)
            run["write"] = summary
            result = for_arrow(con, 'SELECT ?::VARCHAR AS "table", ?::BIGINT AS rows_written',
                               [summary["table"], summary["rows"]])
        elif step["write"] is not None:
            summary = self._write(con, step["write"], state, query_id, dry_run=dry_run, params=params)
            run["write"] = summary
            result = for_arrow(
                con, 'SELECT ?::VARCHAR AS "table", ?::VARCHAR AS mode, ?::BIGINT AS version, '
                '?::BIGINT AS rows_written',
                [summary["table"], summary["mode"], summary["version"], summary["rows"]])
        elif step["change"] is not None:
            summary = self._change(con, step["change"], state, query_id, dry_run=dry_run,
                                   confirm=confirm)
            run["change"] = summary
            result = for_arrow(
                con, 'SELECT ?::VARCHAR AS "table", ?::VARCHAR AS operation, ?::BIGINT AS version, '
                '?::BIGINT AS rows_inserted, ?::BIGINT AS rows_updated, ?::BIGINT AS rows_deleted',
                [summary["table"], summary["operation"], summary["version"], summary["rows_inserted"],
                 summary["rows_updated"], summary["rows_deleted"]])
        elif explain == "analyze":
            result = _analyze(con, step["sql"])
        elif explain == "plan":
            result = con.execute("EXPLAIN (FORMAT JSON) " + step["sql"])
        elif lazy and last and step["kind"] == "select":
            # A relation runs as it's read. DuckDB 2.0's reader over an executed result copies
            # every row before the first batch, so a big result filled memory and Stop
            # couldn't end it (#1340). con.sql runs a statement that isn't a query at once.
            result = con.sql(step["sql"], params=_bound(con, step["sql"], params))
        elif last:
            result = for_arrow(con, step["sql"], _bound(con, step["sql"], params))
        else:
            run_through(con, step["sql"], _bound(con, step["sql"], params))
        return result

    def _run_script(self, con: duckdb.DuckDBPyConnection, script: "tsql_script.Script", state: dict[str, Any],
                    query_id: str, run: dict[str, Any], as_of: list[str], params: dict[str, Any] | None,
                    confirm: bool) -> Any:
        """WR-705: run a T-SQL script with variables and control flow, statement by statement. Each ordinary
        statement runs as any T-SQL statement does here (_duckdb_steps, _run_step), so a write to one of the
        project's Delta tables goes through delta-rs. Returns the last ordinary statement's result, read whole."""
        runner = _ScriptRunner(self, con, state, query_id, run, as_of, params, confirm)
        outcome = tsql_script.run(script, runner)
        run["messages"] = outcome.messages
        translation = run.setdefault("translation", {"from": "tsql", "notes": []})
        translation["notes"] = list(dict.fromkeys(list(translation.get("notes") or []) + outcome.notes))
        run["statements"][:] = [{"statement": place + 1, "type": kind.lower(), "seconds": round(seconds, 3),
                                 "runs": times} for place, (kind, times, seconds) in sorted(outcome.runs.items())]
        return None if outcome.result is None else _Held(outcome.result)

    # Statements, and the project's own Delta tables

    def _statements(self, con: duckdb.DuckDBPyConnection, sql: str, dialect: str,
                    run: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Each statement as DuckDB SQL, or as the Delta write it makes, with any tables it reads
        at a version or time. T-SQL is translated first (tsql.py), and ``run`` gets what may differ."""
        steps: list[dict[str, Any]] = []
        n = 0
        own = self._script_own()
        if dialect == "spark":
            from sqlglot import exp
            from sqlglot.errors import ParseError, TokenError
            try:
                trees = [cast(exp.Expression, t) for t in sql_dialects.parse(sql, read="spark") if t is not None]
            except (ParseError, TokenError) as exc:  # an unclosed quote is a TokenError
                raise ValueError(f"Could not read the query as Spark SQL: {sql_dialects.parse_problem(exc)}") from None
            for tree in trees:
                refuse_spark_hashes(tree)  # DuckDB's hash isn't Spark's (EA-017)
                found = delta.rewrite_tree(tree, n)
                n += len(found)
                change = self._own_change(delta_dml.parse_tree(tree), own)
                if change is not None:
                    steps.append({"sql": "", "write": None, "change": change, "as_of": found,
                                  "kind": f"{change.kind} delta"})
                    continue
                write = delta.parse_tree(tree, own)
                own.made(write)
                text = "" if write else delta._duckdb(tree)
                if write is None and not text.strip():
                    continue
                if write is None:
                    self._refuse_drop(text)
                steps.append({"sql": text, "write": write, "change": None, "as_of": found,
                              "kind": "write delta" if write else _kind(text)})
            return steps
        if dialect == "tsql" and tsql_script.is_script(sql):
            # WR-705: variables and control flow. The whole script is checked here; it runs in _run_script.
            checked = tsql_script.compile_script(sql, self._column_types(con),
                                                 _FunctionNames(lambda: self._function_names(con)))
            if run is not None:
                run["translation"] = {"from": "tsql", "notes": checked.notes, "fabric_check": _fabric_check(sql)}
            return [{"script": checked, "sql": "", "write": None, "change": None, "as_of": [], "kind": "script"}]
        if dialect == "tsql":
            # The function list is read only for a query that calls a function sqlglot doesn't know: building it
            # is most of a short T-SQL query's time (about 15 ms of 21 in examples/benchmark).
            script = tsql.translate_script(sql, self._column_types(con),
                                           _FunctionNames(lambda: self._function_names(con)))
            if run is not None:
                run["translation"] = {"from": "tsql", "notes": script.notes, "fabric_check": _fabric_check(sql)}
            steps = self._duckdb_steps(con, script.texts, n, tsql=True, own=own)
            for step, place, kind in zip(steps, script.places, script.kinds, strict=True):
                step["place"] = (place, script.count, kind)  # WR-256: in the user's count, SET NOCOUNT included
                step["settings_before"] = script.only_settings_before(place)
            return steps
        try:
            texts = [s.query for s in con.extract_statements(sql)]
        except duckdb.Error as exc:
            # DuckDB can't parse CREATE TABLE ... USING DELTA: split the script without it, and let it
            # report anything else that's wrong.
            texts = _split_script(sql)
            if not any(delta.parse(t, own) or delta_dml.looks_like(t) for t in texts):
                raise ValueError(_short(exc)) from None
        return self._duckdb_steps(con, texts, n, own=own)

    def _script_own(self) -> "_ScriptOwn":
        """Which names are the project's Delta tables for a script: those already made, and those an earlier
        statement of the same script makes, so CREATE ... USING DELTA then INSERT OVERWRITE reads as one."""
        return _ScriptOwn(self._is_own, self._own_key)

    def _duckdb_steps(self, con: duckdb.DuckDBPyConnection, texts: list[str], n: int,
                      tsql: bool = False, own: "_ScriptOwn | None" = None) -> list[dict[str, Any]]:
        """Each statement as a step to run. ``tsql``: the statements came from T-SQL, so a MERGE on one of the
        project's Delta tables is checked for T-SQL's error 8672 rather than Delta's multiple-match rule."""
        own = own or self._script_own()
        steps: list[dict[str, Any]] = []
        for text in texts:
            matched: delta_dml.Change | None = None
            placed: delta_dml.Change | None = None
            joined: str | None = None
            if delta_dml.looks_like(text):
                rewritten, found = delta.rewrite_as_of(text, n)
                try:
                    parsed = delta_dml.parse(rewritten, "duckdb")
                except ValueError:
                    # What delta-rs can't run (UPDATE ... FROM, DELETE ... USING) runs in DuckDB on a database table.
                    # A T-SQL MERGE isn't one of those: delta_dml refuses the MERGE shapes a warehouse refuses
                    # (tests/test_tsql_merge_dbtable.py), so it is refused on a database table as well rather than
                    # run as DuckDB takes it (WR-259). A refusal there that a warehouse would run is a delta_dml gap.
                    if not self._database_table(_dml_target(rewritten)) or (tsql and _kind(rewritten) == "merge"):
                        raise
                    parsed = None
                    joined = rewritten  # an UPDATE ... FROM is checked before it runs (_updated_once)
                if parsed is not None:
                    parsed.tsql = tsql
                change = self._own_change(parsed, own)
                if change is None and parsed is not None and parsed.kind == "merge" \
                        and any(w.match == "matched" for w in parsed.whens):
                    matched = parsed  # a MERGE on a database table: checked before it runs (_matched_once)
                if change is None and parsed is not None and parsed.kind == "merge" and tsql:
                    placed = parsed  # WR-257: its columns placed by the source's columns as it runs (_placed)
                if change is not None:
                    n += len(found)
                    steps.append({"sql": "", "write": None, "change": change, "as_of": found,
                                  "kind": f"{change.kind} delta"})
                    continue
            write = delta.parse(text, own)
            own.made(write)
            if write is None and len(texts) > 1:
                try:
                    con.extract_statements(text)
                except duckdb.Error as exc:
                    raise ValueError(_short(exc)) from None
            if write is not None:
                write.query, found = delta.rewrite_as_of(write.query, n)
            else:
                self._refuse_drop(text)
                self._refuse_rename(con, text)
                text, found = delta.rewrite_as_of(text, n)
            n += len(found)
            steps.append({"sql": "" if write else text, "write": write, "change": None, "as_of": found,
                          "kind": "write delta" if write else _kind(text), "matched": matched,
                          "joined": joined, "placed": placed})
        return steps

    def _database_table(self, target: tuple[str | None, str] | None) -> bool:
        """``target`` is a table of the database, not one of the project's Delta tables or registered folders."""
        return target is not None and not self._is_own(*target) and \
            self.project.catalog.get(self._own_key(*target)) is None

    def _own_change(self, change: "delta_dml.Change | None",
                    own: Any = None) -> "delta_dml.Change | None":
        """``change`` when it changes one of the project's Delta tables; None when it is ordinary SQL
        (a table people made in the database). A registered folder's Delta table is never changed."""
        if change is None:
            return None
        if (own or self._is_own)(change.schema, change.table):
            return change
        entry = self.project.catalog.get(self._own_key(change.schema, change.table))
        if entry is not None:
            raise ValueError(f"{change.name} is read from {entry.get('source') or 'a registered folder'}, and "
                             "registered folders are only read. Copy it into the project first: CREATE TABLE "
                             f"{change.table}_copy USING DELTA AS SELECT * FROM {change.name}")
        return None

    def _function_names(self, con: duckdb.DuckDBPyConnection) -> set[str]:
        """The upper-case names of the functions and macros the database has, so T-SQL can refuse others by name."""
        rows = con.execute("SELECT DISTINCT function_name FROM duckdb_functions()").fetchall()
        return {str(name).upper() for (name,) in rows}

    def _column_types(self, con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, dict[str, str]]]:
        """{schema: {table: {column: type}}} for the project's tables and views, temporary ones included,
        so T-SQL divisions and ``+`` can follow the column types."""
        found: dict[str, dict[str, dict[str, str]]] = {}
        rows = con.execute("SELECT schema_name, table_name, column_name, data_type FROM duckdb_columns() "
                           "WHERE NOT internal").fetchall()
        for schema, table, column, kind in rows:
            found.setdefault(schema, {}).setdefault(table, {})[column] = kind
        # WR-717: a VARCHAR(n) or CHAR(n) column keeps its length only in the check CREATE TABLE gives it, so the
        # length is read back from there: ISNULL(column, ...) and LAG(column, 1, ...) are cut to it, as in T-SQL.
        checks = con.execute("SELECT schema_name, table_name, expression FROM duckdb_constraints() "
                             "WHERE constraint_type = 'CHECK'").fetchall()
        for schema, table, text in checks:
            sized = _TEXT_LENGTH.fullmatch(str(text or ""))
            columns = found.get(schema, {}).get(table, {})
            if sized and columns.get(sized.group(2)) == "VARCHAR":
                columns[sized.group(2)] = f"VARCHAR({sized.group(1)})"
            # WR-800: a datetime2(n) or time(n) column DuckDB has no type for keeps its n in its check too
            digits = tsql_precision.recorded(str(text or ""))
            if digits and digits[0] in columns:
                columns[digits[0]] = digits[1]
        # A Delta table's STRING is varchar(8000) in a lakehouse's SQL analytics endpoint (Microsoft Learn, "Data
        # types in Fabric Data Warehouse", autogenerated data types).
        for schema, tables in found.items():
            for table, columns in tables.items():
                if "VARCHAR" in columns.values() and self._is_own(schema, table):
                    for column, kind in columns.items():
                        if kind == "VARCHAR":
                            columns[column] = "VARCHAR(8000)"
        return found

    def _refuse_rename(self, con: duckdb.DuckDBPyConnection, statement: str) -> None:
        """A rename (T-SQL's sp_rename, or ALTER ... RENAME) runs only on a database table, and not where a length
        check names the table or column (WR-224): a Delta table's folder and a registered folder keep their names,
        a view is dropped and made again, and the check's "would be truncated" message would name the old one."""
        if not _RENAME.match(statement):
            return
        from sqlglot import exp, parse_one
        from sqlglot.errors import SqlglotError
        try:
            tree = parse_one(statement, read="duckdb")
        except SqlglotError:
            return  # DuckDB reports what it can't read when the step runs
        actions = (tree.args.get("actions") or []) if isinstance(tree, exp.Alter) else []
        renames = [a for a in actions if isinstance(a, (exp.AlterRename, exp.RenameColumn))]
        if not renames or not isinstance(tree.this, exp.Table):
            return
        schema, table = tree.this.db or "dbo", tree.this.name
        name = f"{schema}.{table}"
        if self._is_own(schema, table):
            raise ValueError(f"Renaming {name} isn't mapped yet: it's one of the project's Delta tables, kept in a "
                             f"folder of its name. Copy it under the new name (CREATE TABLE new_name USING DELTA AS "
                             f"SELECT * FROM {name}) and drop the old one.")
        if self.project.catalog.get(self._own_key(schema, table)) is not None:
            raise ValueError(f"Renaming {name} isn't mapped yet: it's read from a registered folder, which keeps its "
                             "name.")
        views = con.execute("SELECT 1 FROM duckdb_views() WHERE NOT internal AND schema_name = ? AND view_name = ?",
                            [schema, table]).fetchall()
        if views:
            raise ValueError(f"Renaming the view {name} isn't mapped yet. Drop it and create it with the new name, "
                             "as Microsoft recommends for views.")
        column = renames[0].this.name if isinstance(renames[0], exp.RenameColumn) else None
        checks = con.execute("SELECT constraint_column_names, expression LIKE '%would be truncated%' FROM "
                             "duckdb_constraints() WHERE schema_name = ? AND table_name = ? AND constraint_type = "
                             "'CHECK' AND (expression LIKE '%would be truncated%' OR expression LIKE "
                             "'%digits of a second, and a value written%')", [schema, table]).fetchall()
        # WR-800's datetime2(n) checks name the column, not the table
        named = {c for (names, _) in checks for c in names or []}
        held = {c for (names, length) in checks if length for c in names or []}
        if column is not None and column in named:
            raise ValueError(f"Renaming the column {name}.{column} isn't mapped yet: the check that holds it to its "
                             "length or its digits of a second names the column in its message, and would keep the "
                             "old name. Create the table with the new column name, INSERT ... SELECT the rows, and drop "
                             "the old one.")
        if column is None and held:
            raise ValueError(f"Renaming {name} isn't mapped yet: the checks that hold its text and binary columns to "
                             "their length name the table in their \"would be truncated\" message, and would keep "
                             "the old name. Create the table with the new name, INSERT ... SELECT the rows, and drop "
                             "the old one.")

    def _refuse_drop(self, statement: str) -> None:
        m = _DROP.fullmatch(statement)
        if m and self._is_own(*delta.split_name(m["name"])):
            raise ValueError(f"{m['name']} is one of the project's Delta tables. Dropping it deletes its folder "
                             "and every version, so it's done as its own step (local_drop_delta), not in SQL.")
        # WR-243: DDL that DuckDB would refuse in its own words ("Can only modify view with ALTER VIEW")
        m = _ALTER.match(statement)
        if m and self._is_own(*delta.split_name(m["name"])):
            raise ValueError(f"Changing the columns of {m['name']}, one of the project's Delta tables, with ALTER "
                             "TABLE isn't mapped yet. Write it again with the columns you want: CREATE OR REPLACE "
                             f"TABLE {m['name']} USING DELTA AS SELECT ... FROM {m['name']}, which keeps every "
                             "version before it.")
        m = _TRUNCATE.fullmatch(statement)
        if m and self._is_own(*delta.split_name(m["name"])):
            raise ValueError(f"TRUNCATE TABLE on {m['name']}, one of the project's Delta tables, isn't mapped yet. "
                             f"DELETE FROM {m['name']} removes every row the same way, as a new version.")

    def _as_write(self, steps: list[dict[str, Any]], write: "delta.Write", sql: str) -> dict[str, Any]:
        if len(steps) != 1 or steps[0]["write"] is not None or steps[0]["change"] is not None:
            raise ValueError(_one_query(sql))
        write.query = steps[0]["sql"]
        return {"sql": "", "write": write, "change": None, "as_of": steps[0]["as_of"], "kind": "write delta"}

    @property
    def tables_dir(self) -> Path:
        return self.project.root / "Tables"

    def _own_key(self, schema: str | None, table: str) -> str:
        return f"{schema or 'dbo'}.{table}".lower()

    def _is_own(self, schema: str | None, table: str) -> bool:
        entry = self.project.catalog.get(self._own_key(schema, table))
        return bool(entry and entry.get("kind") == OWN)

    def _delta_entry(self, schema: str | None, table: str) -> dict[str, Any]:
        entry = self.project.catalog.get(self._own_key(schema, table))
        name = f"{schema + '.' if schema else ''}{table}"
        if entry is None:
            raise ValueError(f"{name} isn't a Delta table in {self.project.name}, so it has no versions.")
        if not isinstance(entry, dict) or not isinstance(entry.get("folder") or "", str):  # a hand-edited project.json
            raise damaged_file(f"{name}'s entry in {self.project.name}'s saved catalog (project.json) can't be read.")
        if entry.get("format") != "delta" or not entry.get("folder"):
            raise ValueError(f"{name} isn't a Delta table ({entry.get('format')}), so it has no versions.")
        return entry

    def _make_as_of(self, con: duckdb.DuckDBPyConnection, items: list["delta.AsOf"]) -> list[str]:
        made = []
        for item in items:
            entry = self._delta_entry(item.schema, item.table)
            select, _info = delta_select(entry["folder"], item.version, item.timestamp,
                                         name=f"{entry['schema']}.{entry['table']}")
            con.execute(f"CREATE OR REPLACE TEMP VIEW {q(item.placeholder)} AS {select}")
            made.append(item.placeholder)
        return made

    def _refresh_own(self) -> None:
        """Make the views for the Delta tables in the project's Tables folder, and drop the views of
        any that are gone."""
        con = self._con
        assert con is not None
        catalog = self.project.catalog
        issues: list[dict[str, str]] = []
        seen: set[str] = set()
        before = self._own_logs()  # before the tables are read, so a commit landing meanwhile is seen next time
        logs = sorted(self.tables_dir.glob("*/*/_delta_log")) if self.tables_dir.is_dir() else []
        for log in logs:
            folder = log.parent
            schema, table = folder.parent.name, folder.name
            key = self._own_key(schema, table)
            try:
                delta.check_name(schema, table)
            except ValueError as exc:
                issues.append({"path": str(folder), "problem": str(exc)})
                continue
            entry = catalog.get(key)
            if entry is not None and entry.get("kind") != OWN:
                issues.append({"path": str(folder), "problem": f"{schema}.{table} is also a file from "
                               f"{entry.get('source')}, which is read instead. Rename one of them."})
                continue
            if entry is None and self._exists(schema, table):
                issues.append({"path": str(folder), "problem": f"{schema}.{table} is already a table or view you "
                               "made in this project, so the Delta table wasn't put over it."})
                continue
            seen.add(key)
            self._register_own(con, schema, table, folder, save=False)
        for key in [k for k, v in catalog.items() if v.get("kind") == OWN and k not in seen]:
            old = catalog.pop(key)
            con.execute(f"DROP VIEW IF EXISTS {q(old['schema'])}.{q(old['table'])}")
        self._own_seen = before
        self.project.refreshed[OWN_KEY] = {"issues": issues,
                                           "refreshed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        with self._meta_lock:
            self.store.save(self.project)

    def _own_logs(self) -> dict[str, int]:
        """Each Delta table folder in Tables, with its _delta_log folder's modified time. A commit adds a file to
        _delta_log, so the time moves; a table made, dropped or replaced adds or takes away a folder. One stat a table,
        so cheap enough to look before every statement."""
        out: dict[str, int] = {}
        try:
            schemas = [d.path for d in os.scandir(self.tables_dir) if d.is_dir(follow_symlinks=False)]
        except OSError:
            return out
        for schema in schemas:
            try:
                tables = [d.path for d in os.scandir(schema) if d.is_dir(follow_symlinks=False)]
            except OSError:
                continue
            for table in tables:
                with suppress(OSError):
                    out[os.path.normcase(table)] = os.stat(os.path.join(table, "_delta_log")).st_mtime_ns
        return out

    def _refresh_own_if_moved(self) -> None:
        """Read the project's Delta tables again when another writer committed to one, made one or took one away
        since they were last read, so a statement never reads an older version than the table is at. Before
        WR-243 they were read again only when the project opened or was refreshed by hand: a SELECT after a
        notebook's write showed the rows from before it, and after a VACUUM failed on files no longer there."""
        now = self._own_logs()
        own = {os.path.normcase(v["folder"]): v for v in self.project.catalog.values() if v.get("kind") == OWN}
        # A folder's modified time is the cheap sign, but a volume with 2-second times (exFAT, FAT32) or a synced
        # or network folder may not move it for a new file. The next commit's own file is a sure one: one stat more.
        ahead = {f for f, v in own.items() if f in now and _next_commit_exists(f, v)}
        if now == self._own_seen and not ahead:
            return
        con = self._con
        assert con is not None
        if set(now) != set(self._own_seen):
            self._refresh_own()  # a table made or taken away: looked at all together, with their issues
            return
        moved = sorted({f for f, t in now.items() if t != self._own_seen[f]} | ahead)
        if any(f not in own for f in moved):
            self._refresh_own()  # one listed as an issue changed: it may be readable now
            return
        for folder in moved:
            entry = own[folder]
            self._register_own(con, entry["schema"], entry["table"], Path(entry["folder"]))

    def _register_own(self, con: duckdb.DuckDBPyConnection, schema: str, table: str, folder: Path,
                      save: bool = True) -> dict[str, Any]:
        key = self._own_key(schema, table)
        # read the time before the table, so a commit landing during the read is seen next time
        with suppress(OSError):
            self._own_seen[os.path.normcase(str(folder))] = os.stat(folder / "_delta_log").st_mtime_ns
        entry: dict[str, Any] = {"schema": schema, "table": table, "format": "delta", "kind": OWN, "source": "",
                                 "folder": str(folder), "paths": [], "files": 0, "bytes": 0, "status": "ok",
                                 "error": "", "columns": []}
        try:
            select, info = delta_select(str(folder), name=f"{schema}.{table}")
            entry["delta"] = info
            entry["files"], entry["bytes"] = info["files"], info["bytes"]
            con.execute(f"CREATE SCHEMA IF NOT EXISTS {q(schema)}")
            con.execute(f"CREATE OR REPLACE VIEW {q(schema)}.{q(table)} AS {select}")
            entry["columns"] = [{"name": r[0], "type": r[1]} for r in
                                con.execute(f"DESCRIBE {q(schema)}.{q(table)}").fetchall()]
        except Exception as exc:  # noqa: BLE001 - listed with the reason
            entry["status"], entry["error"] = "error", _short(exc)
            con.execute(f"DROP VIEW IF EXISTS {q(schema)}.{q(table)}")
        self.project.catalog[key] = entry
        if save:
            with self._meta_lock:
                self.store.save(self.project)
        return entry

    def write_delta(self, table: str, query: str, mode: str = "create", dialect: str = "duckdb",
                    partition_by: list[str] | None = None, schema_mode: str | None = None,
                    dry_run: bool = False, timeout: float | None = None,
                    query_id: str | None = None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Write ``query``'s rows to the project's Delta table ``table`` ("schema.table" or "table").

        ``mode``: create (it mustn't exist), append or overwrite (either makes it when it doesn't).
        ``schema_mode``: None (the columns must match, widening allowed), merge (new columns are
        added) or overwrite (with mode overwrite: a new schema and partitioning). ``dry_run`` runs
        the query and reports what would be written, and writes nothing."""
        if mode not in ("create", "append", "overwrite"):
            raise ValueError(f"mode must be create, append or overwrite, got {mode!r}")
        if schema_mode not in (None, "merge", "overwrite"):
            raise ValueError(f"schema_mode must be merge or overwrite, got {schema_mode!r}")
        if schema_mode == "overwrite" and mode != "overwrite":
            raise ValueError("A new schema (schema_mode overwrite) goes with mode overwrite.")
        schema, name = delta.split_name(table or "")
        write = delta.Write(schema, name, mode, "", partition_by=list(partition_by or []),
                            replace=schema_mode == "overwrite", schema_mode=schema_mode)
        with self._query(query, dialect, timeout, query_id, write=write, dry_run=dry_run,
                         params=params) as (_result, run):
            summary = run["write"]
        summary.update(seconds=round(time.monotonic() - run["started"], 3), **_about(run, self.project.id))
        return summary

    def make_table(self, table: str, query: str, dialect: str = "duckdb", params: dict[str, Any] | None = None,
                   timeout: float | None = None, query_id: str | None = None) -> dict[str, Any]:
        """Make (or replace) the table ``table`` in the project's database from ``query``'s rows.
        The query must only read; the caller decides whether ``table`` may be replaced."""
        schema, name = delta.split_name(table or "")
        write = delta.Write(schema, name, "table", "")
        with self._query(query, dialect, timeout, query_id, write=write, params=params) as (_result, run):
            summary = run["write"]
        summary.update(seconds=round(time.monotonic() - run["started"], 3), **_about(run, self.project.id))
        return summary

    def _make_table(self, con: duckdb.DuckDBPyConnection, w: "delta.Write",
                    params: dict[str, Any] | None) -> dict[str, Any]:
        schema = w.schema or "dbo"
        delta.check_name(schema, w.table)
        name = f"{schema}.{w.table}"
        entry = self.project.catalog.get(self._own_key(schema, w.table))
        if entry is not None:
            what = "one of the project's Delta tables" if entry.get("kind") == OWN else f"read from {entry.get('source')}"
            raise ValueError(f"{name} is {what}, so it isn't replaced by a table. Pick another name.")
        _only_reads(con, w.query)
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {q(schema)}")
        con.execute(f"CREATE OR REPLACE TABLE {q(schema)}.{q(w.table)} AS {w.query}", _bound(con, w.query, params))
        rows = one_row(con.execute(f"SELECT count(*) FROM {q(schema)}.{q(w.table)}"))[0]
        return {"table": name, "mode": "table", "rows": int(rows), "version": None}

    def _write(self, con: duckdb.DuckDBPyConnection, w: "delta.Write", state: dict[str, Any], query_id: str,
               dry_run: bool = False, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run ``w``'s query and write its rows in one Delta commit. Holds the connection."""
        from deltalake import CommitProperties, DeltaTable, write_deltalake

        schema = w.schema or "dbo"
        delta.check_name(schema, w.table)
        key = self._own_key(schema, w.table)
        name = f"{schema}.{w.table}"
        entry = self.project.catalog.get(key)
        if entry is not None and entry.get("kind") != OWN:
            if entry.get("format") == "delta":
                raise ValueError(f"{name} is a Delta table in a registered folder ({entry.get('source')}), and "
                                 "registered folders are only read. Write a copy into the project instead: "
                                 f"CREATE TABLE new_name USING DELTA AS SELECT * FROM {name}")
            raise ValueError(f"{name} is a file from {entry.get('source')}. Pick another name for the Delta table.")
        if entry is None and self._exists(schema, w.table):
            raise ValueError(f"{name} is already a table or view in this project. Pick another name, or drop it "
                             "first.")
        folder = Path(entry["folder"]) if entry else self.tables_dir / schema / w.table
        exists = entry is not None and (folder / "_delta_log").is_dir()
        out = {"table": name, "mode": w.mode, "folder": str(folder), "created": not exists, "rows": 0,
               "bytes": 0, "version": None, "dry_run": dry_run, "schema_change": []}
        if exists and w.mode == "create":
            if w.if_not_exists:
                out.update(mode="none", created=False, version=DeltaTable(str(folder)).version())
                return out
            raise ValueError(f"{name} already exists. Add rows with INSERT INTO {w.table} SELECT ..., replace them "
                             f"with INSERT OVERWRITE {w.table} SELECT ..., or use CREATE OR REPLACE TABLE.")
        if not exists and folder.exists() and any(folder.iterdir()):
            raise ValueError(f"{folder} already has files that aren't a Delta table, so nothing was written there.")
        current = DeltaTable(str(folder)) if exists else None
        if current is not None:
            try:
                delta_profile.check_table(current)
            except delta_profile.ProfileViolation as exc:
                raise ValueError(f"{name} isn't written here: {exc}. Writing to it could make it unreadable in "
                                 "Fabric.") from None
            out["version"] = current.version()

        _only_reads(con, w.query)  # before anything runs, dry run or not
        result = for_arrow(con, w.query, _bound(con, w.query, params))
        if result is None or not result.description:
            raise ValueError("The query returns no rows to write.")
        reader = arrow_reader(result, _WRITE_BATCH)
        try:
            positional = current is not None and not w.replace and w.by_position
            incoming = delta.fabric_schema(reader.schema, names=not positional)
            target, schema_mode, by_position = incoming, None, False
            partitions = list(w.partition_by)
            if current is not None and not w.replace:
                table_schema = _arrow_schema(current)
                if w.by_position:
                    if len(incoming) != len(table_schema):
                        raise ValueError(f"The query returns {len(incoming)} columns and {name} has {len(table_schema)}"
                                         f" ({', '.join(table_schema.names)}). INSERT matches columns by position; "
                                         "INSERT ... BY NAME matches them by name.")
                    incoming = pa.schema([pa.field(t.name, f.type) for f, t in zip(incoming, table_schema, strict=True)])
                    by_position = True
                problems = delta.fits(incoming, table_schema)
                if problems and w.schema_mode == "merge" and \
                        all(p.endswith((" is new", " is missing")) for p in problems):
                    target = pa.schema([table_schema.field(f.name) if f.name in table_schema.names else f
                                        for f in incoming])
                    schema_mode = "merge"
                    out["schema_change"] = problems
                elif problems:
                    raise ValueError(f"The query's columns don't match {name}: " + "; ".join(problems) + ". "
                                     + ("Use schema_mode merge to add new columns, or " if w.mode == "append" else "")
                                     + "CREATE OR REPLACE TABLE to give it a new schema.")
                else:
                    target = pa.schema([table_schema.field(f.name) for f in incoming]) if by_position else table_schema
                existing_parts = list(current.metadata().partition_columns)
                if partitions and [p.lower() for p in partitions] != [p.lower() for p in existing_parts]:
                    raise ValueError(f"{name} is partitioned by {existing_parts or 'nothing'}. Use CREATE OR REPLACE "
                                     "TABLE to change its partitioning.")
                partitions = existing_parts
            elif current is not None:  # a new schema and partitioning
                schema_mode = "overwrite"
                out["schema_change"] = delta.fits(incoming, _arrow_schema(current))
            missing = [p for p in partitions if p not in target.names]
            if missing:
                raise ValueError(f"Can't partition by {', '.join(missing)}: the query has no such column.")
            if not dry_run:
                _check_path_room(name, folder, partitions)  # before Conform opens the result: DuckDB 2.0 holds it
            conform = delta.Conform(reader, target, by_position=by_position)
            counter = delta.Counter(conform.reader)
            try:
                if dry_run:
                    for _ in counter.reader:
                        pass
                else:
                    folder.mkdir(parents=True, exist_ok=True)
                    options: dict[str, Any] = {
                        "partition_by": partitions or None, "schema_mode": schema_mode,
                        "post_commithook_properties": maintenance.WRITE_HOOKS,
                        "commit_properties": CommitProperties(custom_metadata={
                            "fabric_desktop.project": self.project.id, "fabric_desktop.query": query_id})}
                    if current is not None and w.mode == "overwrite":
                        write_deltalake(str(folder), counter.reader, mode="overwrite", **options)
                    else:
                        write_deltalake(str(folder), counter.reader, mode="error" if current is None else "append",
                                        **options)
            except BaseException as exc:
                if not dry_run and current is None and not (folder / "_delta_log").is_dir():
                    _remove_tree(folder, self.tables_dir)  # nothing committed: leave no half-written folder
                if state["cancelled"] or state["timed_out"]:
                    raise duckdb.InterruptException("cancelled") from None
                if isinstance(exc, (ValueError, duckdb.Error, KeyboardInterrupt)):
                    raise
                # OneDrive or a scanner held one of its files; said only when the log shows this write didn't commit
                if (held := retrying.held_write_message(f"Writing {name}", exc)) and not (
                        (folder / "_delta_log").is_dir()
                        and _committed(folder, -1 if current is None else current.version(), query_id)):
                    raise ValueError(held) from None
                raise ValueError(f"Writing {name} failed, and nothing was committed: "
                                 f"{conform.error or _short(exc).split(' Detail: Python exception')[0]}") from None
        except BaseException:
            # On DuckDB 2.0 a reader that isn't read to its end keeps the connection busy: the next query,
            # and the CHECKPOINT on close, would fail. A refused or failed write leaves nothing open.
            with suppress(Exception):  # a close that fails never hides the error that stopped the write
                reader.close()
            raise
        out.update(rows=counter.rows, bytes=counter.bytes, columns=[{"name": f.name, "type": str(f.type)}
                                                                    for f in target])
        if dry_run:
            out["version"] = None if current is None else current.version() + 1
            out["would_create"] = current is None
            return out
        after = DeltaTable(str(folder))
        # On disk before the write returns, as LocalStore's commits are: a power cut can't take the
        # data of a commit already made (durable.py).
        durable.sync_commits(str(folder), 0 if current is None else current.version() + 1, after.version())
        maintenance.after_write(str(folder), None if current is None else current.version(), after)
        delta_profile.check_table(after, committed=True)
        out["version"] = after.version()
        entry = self._register_own(con, schema, w.table, folder)
        if entry["status"] != "ok":  # committed, so said plainly: a retried write would add its rows twice
            raise ValueError(f"{name} was written (version {after.version()}), but it can't be read here: "
                             f"{entry['error']}")
        return out

    def change_delta(self, sql: str, dialect: str = "duckdb", dry_run: bool = False, confirm: bool = False,
                     timeout: float | None = None, query_id: str | None = None) -> dict[str, Any]:
        """Run one MERGE INTO, UPDATE or DELETE on one of the project's Delta tables, in one commit.

        ``dry_run`` runs it on a copy of the table (its log copied, its data files linked) and says
        how many rows it would insert, update and delete, changing nothing. An UPDATE or DELETE
        without WHERE changes every row, so it runs only with ``confirm``."""
        with self._query(sql, dialect, timeout, query_id, dry_run=dry_run, change=True,
                         confirm=confirm) as (_result, run):
            summary = run["change"]
        summary.update(seconds=round(time.monotonic() - run["started"], 3), **_about(run, self.project.id))
        return summary

    def _change(self, con: duckdb.DuckDBPyConnection, c: "delta_dml.Change", state: dict[str, Any],
                query_id: str, dry_run: bool = False, confirm: bool = False) -> dict[str, Any]:
        """Run a MERGE, UPDATE or DELETE on one of the project's Delta tables. Holds the connection."""
        from deltalake import CommitProperties, DeltaTable

        entry = self.project.catalog[self._own_key(c.schema, c.table)]
        name = f"{entry['schema']}.{entry['table']}"
        folder = Path(entry["folder"])
        if c.whole_table and not confirm:
            if c.kind == "merge":
                raise ValueError(f"MERGE with WHEN NOT MATCHED BY SOURCE and no condition changes every row of "
                                 f"{name} that the source doesn't have (all of them, if the source is empty). Add "
                                 "a condition (WHEN NOT MATCHED BY SOURCE AND ...), or run it on its own with "
                                 "confirm (local_change_delta).")
            raise ValueError(f"{c.kind.upper()} without a WHERE on its columns changes every row of {name}. Add a "
                             "WHERE, or run it on its own with confirm (local_change_delta).")
        current = DeltaTable(str(folder))
        try:
            delta_profile.check_table(current)
        except delta_profile.ProfileViolation as exc:
            raise ValueError(f"{name} isn't changed here: {exc}. Writing to it could make it unreadable in "
                             "Fabric.") from None
        before = current.version()
        out: dict[str, Any] = {"table": name, "operation": c.kind, "folder": str(folder), "version": before,
                               "dry_run": dry_run, "rows_inserted": 0, "rows_updated": 0, "rows_deleted": 0}
        props = CommitProperties(custom_metadata={"fabric_desktop.project": self.project.id,
                                                  "fabric_desktop.query": query_id})
        source_table = f"__fd_merge_{uuid.uuid4().hex}"
        source = names = stream = None
        try:
            if c.kind == "merge":
                source, names, stream = self._merge_source(con, c, current, source_table, name)
            if dry_run:
                with self._shadow(folder) as copy:
                    out.update(delta_dml.apply(c, DeltaTable(str(copy)), source, names, props, one_match_checked=True))
                    out["version"] = DeltaTable(str(copy)).version()  # what a real run would commit
                return out
            out.update(delta_dml.apply(c, current, source, names, props, one_match_checked=True,
                                       post_commithook_properties=maintenance.WRITE_HOOKS))
        except BaseException as exc:
            if state["cancelled"] or state["timed_out"]:
                raise duckdb.InterruptException("cancelled") from None
            if isinstance(exc, (ValueError, duckdb.Error, KeyboardInterrupt)):
                raise
            if not (folder / "_delta_log").is_dir():
                # WR-243: another writer (Explorer, a notebook, another tool) dropped the table while this ran
                self._refresh_own()
                raise ValueError(f"{name} was dropped by another writer while this statement ran, because its "
                                 "folder or _delta_log is gone, so nothing of this statement is kept. A Fabric "
                                 f"Warehouse then says Invalid object name '{name}'. Create {name} again before you "
                                 "run the statement again.") from None
            committed = not dry_run and _committed(folder, before, query_id)
            if not committed and _lost_to_another_writer(exc, folder, before):
                # WR-232: as a warehouse's snapshot isolation does, the first to commit wins. Read the table again,
                # so what runs next sees the winner's change, not the version this statement started from.
                try:
                    self._register_own(con, entry["schema"], entry["table"], folder)
                except Exception:  # noqa: BLE001 - the conflict is the error to show; the next read registers it
                    _log.warning("Couldn't read %s again after a write-write conflict", name, exc_info=True)
                raise ValueError(_conflict(name)) from None
            if not committed and (held := retrying.held_write_message(f"Changing {name}", exc)):
                raise ValueError(held) from None
            raise ValueError(f"Changing {name} failed{'' if committed else ', and nothing was committed'}: "
                             f"{_short(exc).split(' Detail: Python exception')[0]}") from None
        finally:
            if stream is not None:
                stream.close()  # a refused MERGE never read it, and DuckDB 2.0 runs nothing while it's open
            if c.kind == "merge":
                con.execute(f"DROP TABLE IF EXISTS temp.{q(source_table)}")
        after = DeltaTable(str(folder))
        if after.version() > before:
            durable.sync_commits(str(folder), before + 1, after.version())  # on disk before it returns
            maintenance.after_write(str(folder), before, after)
        delta_profile.check_table(after, committed=True)
        out["version"] = after.version()
        registered = self._register_own(con, entry["schema"], entry["table"], folder)
        if registered["status"] != "ok":  # committed, so said plainly, as in _write
            raise ValueError(f"{name} was changed (version {after.version()}), but it can't be read here: "
                             f"{registered['error']}")
        return out

    def _merge_source(self, con: duckdb.DuckDBPyConnection, c: "delta_dml.Change", current: Any,
                      source_table: str, name: str) -> tuple[Any, list[str], Any]:
        """The MERGE's source rows, kept in a temporary table so the check below and the merge read
        the same rows, as a stream of Fabric-safe types with column names in the table's case, and
        DuckDB's stream under it, for the caller to close."""
        query = c.source_sql(KfDuckDB)
        _only_reads(con, query)
        con.execute(f"CREATE TEMP TABLE {q(source_table)} AS {query}")
        if c.tsql:  # WR-257: the source's columns as it has them now, before anything is written
            tsql_merge.place(tsql_merge.clauses(c), [f.name for f in current.schema().fields],
                             _column_names(con, f"SELECT * FROM temp.{q(source_table)}"))
        if c.tsql:  # WR-244: as a warehouse does, whose tables are Delta tables too
            if any(w.match == "matched" for w in c.whens):
                _matched_once(con, c, f"{q(c.schema or 'dbo')}.{q(c.table)}", f"temp.{q(source_table)}", name)
        elif delta_dml.needs_one_match(c) and c.on is not None:
            detail = delta_dml.multiple_match(con, c, f"{q(c.schema or 'dbo')}.{q(c.table)}",
                                              f"temp.{q(source_table)}", delta._duckdb(c.on))
            if detail is not None:
                raise delta_dml.multiple_match_error(name, detail)
        reader = arrow_reader(for_arrow(con, f"SELECT * FROM temp.{q(source_table)}"), _WRITE_BATCH)
        cased = {f.name.lower(): f.name for f in current.schema().fields}
        safe = delta.fabric_schema(reader.schema, names=False)
        names = [cased.get(f.name.lower(), f.name) for f in safe]
        schema = pa.schema([pa.field(n, f.type) for n, f in zip(names, safe, strict=True)])
        return delta.Conform(reader, schema, by_position=True).reader, names, reader

    @contextmanager
    def _shadow(self, folder: Path) -> Iterator[Path]:
        """A copy of the Delta table at ``folder`` to try a change on: its log copied, its data files
        hard-linked (copied where links aren't possible). delta-rs only adds files and log entries,
        so nothing the copy does reaches the table."""
        copy = self.project.temp_dir / "dry-run" / uuid.uuid4().hex
        try:
            for path in sorted(folder.rglob("*")):
                target = copy / path.relative_to(folder)
                if path.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                if "_delta_log" in path.relative_to(folder).parts:
                    shutil.copy2(path, target)
                    continue
                try:
                    os.link(path, target)
                except OSError:
                    shutil.copy2(path, target)
            yield copy
        finally:
            shutil.rmtree(copy, ignore_errors=True)

    def delta_history(self, table: str, limit: int = 50) -> dict[str, Any]:
        """The versions of a Delta table in the project (its own or a registered folder's), newest first."""
        from deltalake import DeltaTable

        entry = self._delta_entry(*delta.split_name(table or ""))
        dt_ = DeltaTable(entry["folder"])
        versions = []
        for item in delta_history.history(dt_, max(1, min(int(limit), 1000))):
            when = item.get("timestamp")
            metrics = item.get("operationMetrics") or {}
            versions.append({
                "version": item.get("version"),
                "timestamp": _utc(when) if when else None,
                "operation": item.get("operation"),
                "mode": (item.get("operationParameters") or {}).get("mode"),
                "rows_added": _int(metrics.get("num_added_rows")),
                "files_added": _int(metrics.get("num_added_files")),
                "files_removed": _int(metrics.get("num_removed_files")),
            })
        return {"table": f"{entry['schema']}.{entry['table']}", "folder": entry["folder"],
                "version": dt_.version(), "own": entry.get("kind") == OWN, "versions": versions}

    def drop_delta(self, table: str, confirm: bool = False) -> dict[str, Any]:
        """Delete one of the project's Delta tables: its view, and its folder with every version.

        Without ``confirm`` nothing is deleted; it says what would be."""
        schema, name = delta.split_name(table or "")
        if not self._is_own(schema, name):
            raise ValueError(f"{table} isn't one of {self.project.name}'s Delta tables. Tables in registered "
                             "folders are never deleted from here.")
        key = self._own_key(schema, name)
        entry = self.project.catalog[key]
        folder = Path(entry["folder"])
        out = {"table": f"{entry['schema']}.{entry['table']}", "folder": str(folder), "files": entry.get("files"),
               "bytes": entry.get("bytes"), "version": (entry.get("delta") or {}).get("version")}
        if not confirm:
            return out | {"dropped": False, "confirm_required": True}
        with self._lock:
            con = self._open_locked()
            con.execute(f"DROP VIEW IF EXISTS {q(entry['schema'])}.{q(entry['table'])}")
            _remove_tree(folder, self.tables_dir)
            self.project.catalog.pop(key, None)
            with self._meta_lock:
                self.store.save(self.project)
        return out | {"dropped": True}

    def cancel(self, query_id: str | None = None, not_started: bool = False) -> bool:
        """Stop the running query (``query_id``'s, or any). True when one was running.

        ``not_started``: ``query_id`` is about to run (its thread hasn't reached the engine yet);
        it is stopped as soon as it starts."""
        if query_id and query_id not in self._running:
            if not_started:
                self._cancel_first.add(query_id)
                return True
            return False
        if not self._running:
            return False
        for qid, state in list(self._running.items()):
            if query_id in (None, qid):
                state["cancelled"] = True
        threading.Thread(target=self._interrupt_until_stopped, args=(query_id,), daemon=True,
                         name="local query cancel").start()
        return True

    def _interrupt_until_stopped(self, query_id: str | None, seconds: float = 10.0) -> None:
        """Interrupt until the query has stopped: an interrupt that lands just before DuckDB starts a
        statement is otherwise lost."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            running = [q for q, st in list(self._running.items()) if st["cancelled"] and query_id in (None, q)]
            if not running or self._con is None:
                return
            self._con.interrupt()
            time.sleep(0.05)

    @property
    def running(self) -> list[str]:
        return list(self._running)


class QueryCancelled(RuntimeError):
    pass


def _lines_above_problem(above: int, table: Found) -> str:
    one = above == 1
    lines, verb, it = ("line", "doesn't", "it") if one else (f"{above} lines", "don't", "them")
    return (f"The first {lines} of this file {verb} look like the rest, so {'it is' if one else 'they are'} probably "
            f"a title or notes above the header. {table.schema}.{table.table} keeps {it} as rows, so no line is left "
            f"out. Remove {it} from the file to read it with its header.")


def _lines_above_the_rows(con: duckdb.DuckDBPyConnection, path: str) -> int:
    """How many lines at the start of a CSV file DuckDB's sniffer would have skipped as not part of the
    table (a title, notes): file_select reads them as rows (skip = 0), and the folder's issues say so."""
    try:
        row = first_row(con.execute("SELECT SkipRows FROM sniff_csv(?)", [path]))
    except duckdb.Error as exc:  # the view itself was made: a file the sniffer can't read fails its queries
        _log.info("Couldn't sniff %s: %s", path, describe(exc))
        return 0
    return int(row[0]) if row and row[0] else 0


def _invalidated(con: duckdb.DuckDBPyConnection) -> bool:
    """True when DuckDB has invalidated the connection's database after a fatal or internal error."""
    try:
        cur = con.cursor()
    except duckdb.FatalException:
        return True
    try:
        cur.execute("SELECT 1")
    except duckdb.FatalException:
        return True
    finally:
        cur.close()
    return False


def _release(con: duckdb.DuckDBPyConnection) -> None:
    """Free what a query that stopped early still holds. A stream stopped part way (Stop, the time
    limit, an error, or closed unread) leaves DuckDB's pending result on the connection, with its
    memory and spill files in tmp/, until the connection runs something else: so run something now."""
    for _ in range(3):  # Stop's last interrupt may still land on this SELECT 1
        try:
            run_through(con, "SELECT 1")  # run to its end: on 2.0 an unread result keeps the connection busy
            return
        except duckdb.InterruptException:
            time.sleep(0.06)
        except duckdb.Error:
            return  # closed or broken: the next query reopens it or says so


_ONE_QUERY = ("The rows to write come from one query (SELECT, WITH ... SELECT, FROM or VALUES), with no "
              "other statements.")


_PIVOT = re.compile(r"\bPIVOT\b", re.IGNORECASE)


def _bound(con: duckdb.DuckDBPyConnection, sql: str, params: dict[str, Any] | None) -> dict[str, Any] | None:
    """The values of the ``$name`` parameters ``sql`` uses, from ``params``; refused by name when one is
    missing, so a run never goes ahead with a parameter left out."""
    try:
        used: set[str] = set()
        for statement in con.extract_statements(sql):
            used |= set(statement.named_parameters)
    except duckdb.Error:
        return None  # DuckDB reports the error itself when the statement runs
    if not used:
        return None
    given = params or {}
    missing = sorted(used - set(given))
    if missing:
        raise ValueError(f"The query uses {', '.join('$' + m for m in missing)}; give "
                         f"{'it a value' if len(missing) == 1 else 'them values'} (params).")
    return {k: given[k] for k in used}


def _only_reads(con: duckdb.DuckDBPyConnection, sql: str) -> None:
    """Refuse rows to write that come from anything but one SELECT, as DuckDB itself reads it: a
    CTE can start a DELETE, INSERT or UPDATE (WITH c AS (...) DELETE FROM t)."""
    try:
        statements = con.extract_statements(sql)
    except duckdb.Error as exc:
        raise ValueError(_short(exc)) from None
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise ValueError(_one_query(sql))


def _one_query(sql: str) -> str:
    """Why rows to write must come from one query, with a way out for a PIVOT: DuckDB runs one that
    finds its own columns as two statements (it first makes a type holding the values it found)."""
    if _PIVOT.search(sql):
        return ("A PIVOT that finds its columns itself runs as two statements here. List the values it turns "
                "into columns: PIVOT t ON region IN ('EU', 'US') USING sum(amount).")
    return _ONE_QUERY


_EXPLAIN_ONE = "Explain takes one query that reads (SELECT, WITH ... SELECT, FROM or VALUES), with no other statements."


def _one_read(con: duckdb.DuckDBPyConnection, steps: list[dict[str, Any]]) -> None:
    """Explaining with analyze runs the query, so only one query that reads is explained."""
    if len(steps) != 1 or steps[0]["write"] is not None:
        raise ValueError(_EXPLAIN_ONE)
    try:
        _only_reads(con, steps[0]["sql"])
    except ValueError:
        raise ValueError(_EXPLAIN_ONE) from None


def _analyze(con: duckdb.DuckDBPyConnection, sql: str) -> Any:
    """EXPLAIN ANALYZE with DuckDB's detailed JSON profile. The profile comes back as the result; the
    settings are put back after, so later queries aren't profiled (and nothing is printed to stdout,
    which carries the engine's RPC)."""
    try:
        con.execute("SET enable_profiling = 'json'")
        con.execute("SET profiling_mode = 'detailed'")
        result = con.execute("EXPLAIN ANALYZE " + sql)
        rows = result.fetchall()
    finally:
        for name in ("enable_profiling", "profiling_mode"):
            try:
                con.execute(f"RESET {name}")
            except duckdb.Error:
                pass
    return _Rows(rows)


class _FunctionNames:
    """The database's function names, read the first time a name is looked up, then kept for that one query."""

    def __init__(self, load: Callable[[], set[str]]) -> None:
        self._load = load
        self._names: set[str] | None = None

    def __contains__(self, name: object) -> bool:
        if self._names is None:
            self._names = self._load()
        return name in self._names


class _Rows:
    """A fetched result that fetches again (explain reads its one row after the profile is reset)."""

    def __init__(self, rows: list[tuple]):
        self.rows = rows
        self.description = [("explain_key",), ("explain_value",)]

    def fetchall(self) -> list[tuple]:
        return self.rows


def _profile_1x(raw: dict[str, Any]) -> dict[str, Any]:
    """DuckDB 2.0's JSON profile in 1.x's shape. 2.0 puts the totals under "query", "system" and "io",
    and the plan in an "operator" list (under a RESULT_COLLECTOR) of nodes with type, timing,
    intermediate_rows and rows_scanned (#1341)."""
    if "operator" not in raw:
        return raw
    query, system, io = raw.get("query") or {}, raw.get("system") or {}, raw.get("io") or {}

    def node(n: dict[str, Any]) -> dict[str, Any]:
        return {"operator_name": n.get("type", ""), "operator_timing": n.get("timing"),
                "operator_cardinality": n.get("intermediate_rows"), "operator_rows_scanned": n.get("rows_scanned"),
                "extra_info": n.get("extra_info"), "children": [node(c) for c in n.get("children") or []]}

    roots = [node(n) for n in raw.get("operator") or []]
    while len(roots) == 1 and roots[0]["operator_name"] == "RESULT_COLLECTOR":
        roots = roots[0]["children"]
    return {"latency": query.get("total_time"), "cpu_time": query.get("cpu_time"),
            "cumulative_rows_scanned": query.get("total_rows_scanned"),
            "system_peak_buffer_memory": system.get("peak_buffer_memory"),
            "system_peak_temp_dir_size": system.get("peak_temp_dir_size"),
            "total_bytes_read": io.get("total_bytes_read"), "children": roots}


def _explained(raw: Any, mode: str) -> dict[str, Any]:
    if mode == "plan":
        roots = raw if isinstance(raw, list) else [raw]
        plan = [_plan_node(n) for n in roots]
        return {"mode": "plan", "plan": plan, "text": "\n".join(_render(plan)), "totals": None, "slowest": [],
                "hints": []}
    raw = _profile_1x(raw)
    roots = [c for c in raw.get("children", []) if c.get("operator_name") != "EXPLAIN_ANALYZE"]
    for wrapper in raw.get("children", []):
        if wrapper.get("operator_name") == "EXPLAIN_ANALYZE":
            roots += wrapper.get("children", [])
    plan = [_ran_node(n) for n in roots]
    flat = [n for root in plan for n in _walk(root)]
    spent = sum(n["seconds"] for n in flat) or 0.0
    slowest = sorted(flat, key=lambda n: -n["seconds"])[:3]
    totals = {"seconds": round(float(raw.get("latency") or 0), 6),
              "cpu_seconds": round(float(raw.get("cpu_time") or 0), 6),
              "rows": plan[0]["rows"] if plan else 0,
              "rows_scanned": int(raw.get("cumulative_rows_scanned") or 0),
              "peak_memory_bytes": int(raw.get("system_peak_buffer_memory") or 0),
              "spilled_bytes": int(raw.get("system_peak_temp_dir_size") or 0),
              "bytes_read": int(raw.get("total_bytes_read") or 0)}
    hints = []
    if totals["spilled_bytes"]:
        hints.append(f"The query spilled {totals['spilled_bytes']:,} bytes to the project's tmp folder. A higher "
                     "memory_limit keeps it in memory; spilling is slower but lets it finish.")
    return {"mode": "analyze", "plan": plan, "text": "\n".join(_render(plan)), "totals": totals,
            "slowest": [{"operator": n["operator"], "seconds": n["seconds"],
                         "share": round(n["seconds"] / spent, 3) if spent else 0.0} for n in slowest],
            "hints": hints}


def _details(info: Any) -> dict[str, Any]:
    return {k: v for k, v in (info or {}).items() if k != "Estimated Cardinality"}


def _estimate(info: Any) -> int | None:
    value = (info or {}).get("Estimated Cardinality")
    try:
        return int(str(value).lstrip("~"))
    except (TypeError, ValueError):
        return None


def _plan_node(node: dict[str, Any]) -> dict[str, Any]:
    info = node.get("extra_info")
    return {"operator": node.get("name", ""), "estimated_rows": _estimate(info), "details": _details(info),
            "children": [_plan_node(c) for c in node.get("children", [])]}


def _ran_node(node: dict[str, Any]) -> dict[str, Any]:
    info = node.get("extra_info")
    return {"operator": node.get("operator_name") or node.get("operator_type", ""),
            "rows": int(node.get("operator_cardinality") or 0),
            "rows_scanned": int(node.get("operator_rows_scanned") or 0),
            "seconds": round(float(node.get("operator_timing") or 0), 6),
            "estimated_rows": _estimate(info), "details": _details(info),
            "children": [_ran_node(c) for c in node.get("children", [])]}


def _walk(node: dict[str, Any]) -> Any:
    yield node
    for child in node["children"]:
        yield from _walk(child)


def _render(plan: list[dict[str, Any]], depth: int = 0) -> list[str]:
    lines = []
    for node in plan:
        bits = [node["operator"]]
        if "rows" in node:
            bits.append(f"rows={node['rows']:,}")
            bits.append(f"{node['seconds']:.4f}s")
        elif node["estimated_rows"] is not None:
            bits.append(f"~{node['estimated_rows']:,} rows")
        lines.append("  " * depth + "  ".join(bits))
        lines += _render(node["children"], depth + 1)
    return lines


# The length check tsql.py gives a VARCHAR(n) or CHAR(n) column, as DuckDB writes it back: (n, column).
_TEXT_LENGTH = re.compile(r"CASE\s+WHEN \(\(strlen\(rtrim\(.+, ' '\)\) > (\d+)\)\) THEN .*column ''(.+?)''\.'\)\) "
                          r"ELSE .*", re.DOTALL)
_RENAME = re.compile(r"^\s*ALTER\s+(TABLE|VIEW)\b.*\bRENAME\b", re.IGNORECASE | re.DOTALL)
_ALTER = re.compile(r"^\s*ALTER\s+TABLE\s+(IF\s+EXISTS\s+)?(?P<name>[^\s;]+)\s+(ADD|DROP|ALTER)\b", re.IGNORECASE)
_TRUNCATE = re.compile(r"^\s*TRUNCATE\s+(TABLE\s+)?(?P<name>[^\s;]+)\s*;?\s*", re.IGNORECASE)
_DROP = re.compile(r"^\s*DROP\s+(TABLE|VIEW)\s+(IF\s+EXISTS\s+)?(?P<name>[^\s;]+)\s*;?\s*$", re.IGNORECASE)


class _ScriptOwn:
    """``is_own(schema, table)`` for one script: true for the project's Delta tables and for one an earlier
    statement of the script creates (CREATE TABLE ... USING DELTA), which exists by the time the next runs."""

    def __init__(self, is_own: Any, key: Any) -> None:
        self._is_own, self._key = is_own, key
        self._made: set[Any] = set()

    def __call__(self, schema: str | None, table: str) -> bool:
        return self._key(schema, table) in self._made or bool(self._is_own(schema, table))

    def made(self, write: Any) -> None:
        if write is not None and (write.mode == "create" or write.replace):
            self._made.add(self._key(write.schema, write.table))


def _split_script(sql: str) -> list[str]:
    """The statements of a script, split at semicolons outside strings, quotes and comments."""
    from sqlglot import Dialect
    from sqlglot.tokens import TokenType

    try:
        tokens = Dialect.get_or_raise("duckdb").tokenize(sql)
    except Exception as exc:  # noqa: BLE001 - the splitter's own errors vary; all become one plain message
        raise ValueError(f"Could not split the script into statements: {exc}") from None
    out, begin = [], 0
    for token in tokens:
        if token.token_type == TokenType.SEMICOLON:
            out.append(sql[begin:token.start])
            begin = token.end + 1
    out.append(sql[begin:])
    return [t.strip() for t in out if t.strip()]


def _size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _utc(ms: float) -> str:
    """A Delta commit time (milliseconds since 1970) as 2026-10-01T12:30:00.123Z."""
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ms / 1000)) + f".{int(ms) % 1000:03d}Z"


def _int(value: Any) -> int | None:
    try:
        return None if value is None else int(value)
    except (TypeError, ValueError):
        return None


# Windows' path limit without long paths, and room for what delta-rs adds under a table folder: a
# separator and part-00000-<36-character uuid>-c000.zstd.parquet (54), with some to spare.
_WINDOWS_PATH_LIMIT = 260
_DATA_FILE_ROOM = 64


def _check_path_room(name: str, folder: Path, partitions: list[str]) -> None:
    """Refuse, before anything is written, a Delta table whose data files would pass Windows' 260
    characters on a PC where long paths are off. delta-rs writes them anyway, but the flush to disk
    and DuckDB then can't open them, so the table would be committed and unreadable. Partition
    values aren't known yet; only their column names are counted."""
    from ..support_bundle import long_paths_enabled
    if long_paths_enabled() is not False:
        return
    need = len(os.path.abspath(folder)) + _DATA_FILE_ROOM + sum(len(p) + 3 for p in partitions)
    if need >= _WINDOWS_PATH_LIMIT:
        raise ValueError(f"{name} isn't written: its files' paths would be about {need} characters, past the "
                         f"{_WINDOWS_PATH_LIMIT} Windows allows on this PC because long paths aren't turned on. "
                         "Move the project to a folder with a shorter path, or ask IT to turn on long paths.")


def _remove_tree(folder: Path, tables_dir: Path) -> None:
    """Delete a Delta table's folder, which must be a table folder inside the project's Tables folder."""
    folder, root = folder.resolve(), tables_dir.resolve()
    if folder.parent.parent != root:
        raise ValueError(f"{folder} isn't a table folder of this project, so it wasn't deleted.")
    if folder.is_dir():
        trees.remove(folder)


class _Held:
    """A result read whole, as a T-SQL script's is (WR-705), read as a DuckDB result is (_collect, arrow_reader)."""

    def __init__(self, table: pa.Table) -> None:
        self.table = table
        self.description = [(f.name, str(f.type)) for f in table.schema]

    def to_arrow_reader(self, batch_rows: int) -> pa.RecordBatchReader:
        return pa.RecordBatchReader.from_batches(self.table.schema, self.table.to_batches(max_chunksize=batch_rows))


_CHANGES_DATA = {"insert", "update", "delete", "merge", "create", "drop", "alter", "truncate"}
_COUNTED = {"insert", "update", "delete", "merge", "create"}  # DuckDB's Count is T-SQL's @@ROWCOUNT for these
_RESHAPES = {"create", "drop", "alter"}  # the tables' columns change, so the translator reads them again


class _ScriptRunner:
    """What tsql_script runs a script's statements with: the project's connection, its time limit and Stop."""

    def __init__(self, engine: "LocalEngine", con: duckdb.DuckDBPyConnection, state: dict[str, Any], query_id: str,
                 run: dict[str, Any], as_of: list[str], params: dict[str, Any] | None, confirm: bool) -> None:
        self.engine, self.con, self.state, self.query_id, self.run_record = engine, con, state, query_id, run
        self.as_of, self.params, self.confirm = as_of, params, confirm
        self.known = _FunctionNames(lambda: engine._function_names(con))
        self.columns = engine._column_types(con)
        self.schema: Any = None
        self.views = 0  # time travel views made so far, so each has its own name

    def translate(self, tree: Any, text: str) -> tuple[str, list[str]]:
        if self.schema is None:
            self.schema = tsql._schema(self.columns)
        return tsql._one(text, tree, self.columns, self.known, self.schema)

    def run(self, sql: str, kind: str) -> tuple[Any, int, bool]:
        steps = self.engine._duckdb_steps(self.con, [sql], self.views, tsql=True)
        table, rows, changed = None, 0, False
        for step in steps:
            self.views += len(step["as_of"])
            result = self.engine._run_step(self.con, step, True, self.state, self.query_id, self.run_record,
                                           self.as_of, self.params, False, self.confirm, None, False, "tsql")
            table = None
            if result is not None and result.description:
                reader = arrow_reader(result, 100_000)
                try:
                    table = reader.read_all()
                finally:
                    reader.close()
            done = step["kind"]
            if step["change"] is not None and table is not None:
                rows = sum(int(table.column(c)[0].as_py() or 0) for c in ("rows_inserted", "rows_updated",
                                                                         "rows_deleted"))
                changed = True
            elif step["write"] is not None and table is not None:
                rows, changed = int(table.column("rows_written")[0].as_py() or 0), True
            elif done == "select" and table is not None:
                rows = table.num_rows
            elif done in _COUNTED and table is not None and table.column_names == ["Count"] and table.num_rows == 1:
                rows = int(table.column("Count")[0].as_py() or 0)
            else:
                rows = 0
            changed = changed or done in _CHANGES_DATA
            if done in _RESHAPES or step["write"] is not None:
                self.columns, self.schema = self.engine._column_types(self.con), None
        return table, rows, changed

    def rows(self, sql: str, last_only: bool = False) -> tuple[int, list[tuple[Any, ...]]]:
        cursor = self.con.execute(sql)
        if not last_only:
            found = cursor.fetchall()
            return len(found), found
        count, last = 0, None
        while chunk := cursor.fetchmany(10_000):
            count += len(chunk)
            last = chunk[-1]
        return count, [] if last is None else [last]

    def check(self) -> None:
        if self.state["cancelled"] or self.state["timed_out"]:
            raise duckdb.InterruptException("cancelled")

    def error(self, exc: Exception, sql: str, kind: str) -> Exception:
        return _as_warehouse_says(exc, {"sql": sql, "kind": kind})


def _place_in_script(step: dict[str, Any], i: int, n: int) -> tuple[int, int, str]:
    """Where step ``i`` of ``n`` is in the user's script, as (index from 0, count, kind). A T-SQL step has its
    place in the script as the user wrote it, so a skipped SET NOCOUNT still counts (WR-256)."""
    return step.get("place") or (i, n, step["kind"])


def _in_script(exc: Exception, i: int, n: int, kind: str, settings_before: bool = False) -> Exception:
    """``exc`` from statement ``i`` (from 0) of a T-SQL script of ``n``, naming the statement and what already ran.
    A script stops at the first error, and the statements before it stay done, as a batch does in a warehouse
    when nothing wraps it in a transaction. ``settings_before``: every statement before it is a session setting the
    local engine skips, such as SET NOCOUNT ON, so none changed data (WR-256)."""
    ran = ("Nothing before it ran" if i == 0 else
           "Only session settings came before it, and they change no data" if settings_before else  # WR-256
           "Statement 1 ran, and what it changed is kept" if i == 1 else
           f"Statements 1 to {i} ran, and what they changed is kept")
    left = n - i - 1
    if left:
        ran += f"; {'the last statement' if left == 1 else f'the {left} after it'} didn't run"
    error = _short(exc)
    if not error.endswith((".", "!", "?")):
        error += "."
    words = f"Statement {i + 1} of {n} ({kind.split()[0].upper()}) failed: {error} {ran}."
    try:
        return type(exc)(words)
    except TypeError:  # an error type that needs more than a message: as it was
        return exc


def _without_leading_comments(text: str) -> str:
    """``text`` from its first word: spaces, ``--`` lines and ``/* */`` comments (which T-SQL nests) skipped."""
    i = 0
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if text.startswith("--", i):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end + 1
        elif text.startswith("/*", i):
            depth, i = 1, i + 2
            while i < len(text) and depth:
                if text.startswith("/*", i):
                    depth, i = depth + 1, i + 2
                elif text.startswith("*/", i):
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
        else:
            return text[i:]


def _refused_in_script(said: Exception, where: "tsql.Placed") -> str:
    """The refusal of one statement or batch of a T-SQL script, naming it (WR-238, WR-256). The script is translated
    whole before any of it runs, so nothing ran, where a warehouse would also stop the batch before it runs for an
    error it finds in compiling it, such as Msg 239."""
    error = str(said)
    if not error.endswith((".", "!", "?")):
        error += "."
    return (f"{where.place} was refused: {error} None of the script ran, "
            "because every statement is checked before the first one runs.")


# How DuckDB's own errors start ("Out of Range Error: ..."), also when pyarrow's reader passes one on as OSError
_DUCKDB_ERROR = re.compile(r"^[A-Z][A-Za-z ]* Error: ")


def _as_warehouse_says(exc: Exception, step: dict[str, Any]) -> Exception:
    """WR-233: a DuckDB error from a T-SQL statement in SQL Server's words where they map with certainty, and
    without a suggestion of DuckDB's own system tables; DuckDB's text goes to the log for support."""
    text = str(exc)
    if not isinstance(exc, (duckdb.Error, OSError)):
        words = tsql_errors.numbered(tsql_errors.own(text))  # WR-234: such as the duplicate CTE name (WR-738: 213)
        return exc if words == text else _same_kind(exc, words)
    mapped = tsql_errors.warehouse(text, step.get("sql") or "", step.get("kind") or "")
    words = tsql_errors.without_system_hint(text) if mapped is None else mapped
    if words == text:
        return exc
    words = tsql_errors.numbered(words)
    # Only DuckDB's message, never the statement it quotes after it ("LINE 1: ..."), which can hold a value
    _log.info("Local T-SQL error shown as %r; DuckDB said: %s", words.split("\n", 1)[0],
              one_line(text.split("\n\nLINE ", 1)[0], 1000))
    return _same_kind(exc, words)


def _same_kind(exc: Exception, words: str) -> Exception:
    try:
        return type(exc)(words)
    except TypeError:  # an error type that needs more than a message: as it was
        return exc


MAX_TABLE_COLUMNS = 1024  # a Fabric Warehouse table's most, as Microsoft's tables page gives it


def _within_column_limit(con: duckdb.DuckDBPyConnection, sql: str) -> None:
    """Refuse, in SQL Server's words (error 1702), a CREATE TABLE, SELECT ... INTO or ALTER TABLE ... ADD that
    would give a table more than 1,024 columns, which a Fabric Warehouse table can't have. Nothing is made."""
    import sqlglot
    from sqlglot import exp
    try:
        tree = sqlglot.parse_one(sql, read=KfDuckDB)
    except sqlglot.errors.SqlglotError:
        return  # DuckDB reads it and says what's wrong
    names: list[str] = []
    verb = "CREATE"
    if isinstance(tree, exp.Create) and str(tree.args.get("kind") or "").upper() == "TABLE":
        target = tree.this.this if isinstance(tree.this, exp.Schema) else tree.this
        if isinstance(tree.expression, exp.Query):
            if len(tree.expression.selects) <= MAX_TABLE_COLUMNS and not any(
                    isinstance(s, exp.Star) or isinstance(s, exp.Column) and isinstance(s.this, exp.Star)
                    for s in tree.expression.selects):
                return
            try:
                names = [r[0] for r in con.execute(f"DESCRIBE {tree.expression.sql(dialect=KfDuckDB)}").fetchall()]
            except duckdb.Error:
                return  # the statement's own run says what's wrong
        elif isinstance(tree.this, exp.Schema):
            names = [c.name for c in tree.this.expressions if isinstance(c, exp.ColumnDef)]
    elif isinstance(tree, exp.Alter) and str(tree.args.get("kind") or "").upper() == "TABLE":
        verb, target = "ALTER", tree.this
        added = [a.name for a in tree.args.get("actions") or [] if isinstance(a, exp.ColumnDef)]
        if not added:
            return
        try:
            names = [r[0] for r in con.execute(f"DESCRIBE {target.sql(dialect=KfDuckDB)}").fetchall()] + added
        except duckdb.Error:
            return
    else:
        return
    if len(names) > MAX_TABLE_COLUMNS:
        table = target.name if isinstance(target, exp.Table) else str(target)
        raise ValueError(f"{verb} TABLE failed because column '{names[MAX_TABLE_COLUMNS]}' in table '{table}' "
                         f"exceeds the maximum of {MAX_TABLE_COLUMNS} columns.")


def _kind(statement: str) -> str:
    text = _without_leading_comments(statement)  # WR-236: "/* c */ SELECT 1" is a SELECT
    word = text.split(None, 1)[0].lower() if text.strip() else ""
    return {"with": "select", "from": "select", "values": "select", "table": "select"}.get(word, word)


class ResultStream:
    """A query's whole result, batch by batch. Closing it (or reading it to the end) frees the
    project's connection; a pyarrow reader's own close() wouldn't, so this wraps one."""

    def __init__(self, schema: pa.Schema, batches: Any, generator: Any, notes: list[str] | None = None,
                 messages: list[str] | None = None):
        self.schema = schema
        self.notes = notes or []  # T-SQL: where this PC's answer can differ from a warehouse's (translation notes)
        self.messages = messages or []  # T-SQL: what PRINT and RAISERROR of severity 10 or less said (WR-705)
        self._generator = generator
        self.reader = pa.RecordBatchReader.from_batches(schema, batches)

    def __iter__(self) -> Iterator[pa.RecordBatch]:
        return iter(self.reader)

    def read_next_batch(self) -> pa.RecordBatch:
        return self.reader.read_next_batch()

    def read_all(self) -> pa.Table:
        try:
            return self.reader.read_all()
        finally:
            self.close()

    def __arrow_c_stream__(self, requested_schema: Any = None) -> Any:
        return self.reader.__arrow_c_stream__(requested_schema)

    def close(self) -> None:
        self._generator.close()  # runs the query's cleanup: frees the connection
        self.reader.close()

    def __enter__(self) -> "ResultStream":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def _next_commit_exists(folder: str, entry: dict[str, Any]) -> bool:
    """Whether the Delta table in ``folder`` has a commit after the version ``entry`` was read at."""
    version = (entry.get("delta") or {}).get("version")
    if not isinstance(version, int):
        return False
    return os.path.exists(os.path.join(folder, "_delta_log", f"{version + 1:020d}.json"))


def _committed(folder: Path, before: int, query_id: str) -> bool:
    """Whether this change committed a version, by its own commit metadata: another writer's commit in the
    meantime doesn't count."""
    from deltalake import DeltaTable
    try:
        table = DeltaTable(str(folder))
        return any(v.get("fabric_desktop.query") == query_id
                   for v in delta_history.history(table, max(1, table.version() - before)))
    except Exception:  # noqa: BLE001  # silent-ok: an unreadable log means it may have committed, and the error says so
        return True


def _about(run: dict[str, Any], project: str) -> dict[str, Any]:
    about = {"query_id": run["query_id"], "statements": run["statements"], "engine": "local",
             "dialect": run["dialect"], "project": project}
    if "translation" in run:
        about["translation"] = run["translation"]
    if "messages" in run:
        about["messages"] = run["messages"]  # WR-705: PRINT, and RAISERROR of severity 10 or less, in order
    return about


def _fabric_check(sql: str) -> dict[str, Any]:
    """What SQL-002's static check says about running this T-SQL in a Fabric Warehouse. Running here is
    no proof it runs there; this says what's known not to."""
    from ..sqlcompat import analyze
    report = analyze(sql, "warehouse")
    return {"target": report["target"]["id"], "outcome": report["outcome"], "counts": report["counts"],
            "findings": [{k: d[k] for k in ("severity", "rule", "title", "line", "col")}
                         for d in report["diagnostics"] if d["severity"] in ("error", "warning")][:20]}


def _chain(first: pa.RecordBatch, rest: Any) -> Any:
    yield first
    yield from rest


# The most rows local_query (and the deprecated local_query_status) returns in one answer.
MAX_QUERY_ROWS = 100_000


def shown_rows_note(shown: int, total: int | None, truncated: bool, asked: int) -> str:
    """WR-225: the sentence a local_query answer carries when it holds fewer rows than the query returned:
    both counts and what to change. "" when every row is there."""
    if not truncated:
        return ""
    shown_of = (f"Showing the first {shown:,} of {total:,} rows." if total is not None
                else f"Showing the first {shown:,} rows; the query returned more.")
    over = (f" A limit of {asked:,} is more than one answer holds ({MAX_QUERY_ROWS:,})."
            if asked > MAX_QUERY_ROWS else "")
    more = (f"Pass a larger limit (up to {MAX_QUERY_ROWS:,}), or run" if shown < MAX_QUERY_ROWS else "Run")
    return (f"{shown_of}{over} {more} it with sql_start (target \"local\") "
            "to page through and export every row.")


def _collect(result: Any, limit: int, count: bool) -> dict[str, Any]:
    if result is None or not result.description:
        return {"columns": [], "rows": [], "row_count": 0, "truncated": False}
    reader = arrow_reader(result, min(max(limit, 1), 10_000) if limit else 10_000)
    kept: list[pa.RecordBatch] = []
    have = total = 0
    truncated = False
    try:
        for batch in reader:
            total += batch.num_rows
            if have < limit:
                take = batch.slice(0, limit - have)
                kept.append(take)
                have += take.num_rows
            if total > limit:
                truncated = True
                if not count:
                    break
    finally:
        reader.close()  # on DuckDB 2.0 a reader stopped early, or by an error, keeps the connection busy
    table = pa.Table.from_batches(kept, schema=reader.schema)
    columns = [c.to_pylist() for c in table.columns]
    return {"columns": [{"name": f.name, "type": str(f.type)} for f in reader.schema],
            "rows": [[_json(v) for v in row] for row in zip(*columns, strict=True)],
            "row_count": total if (count or not truncated) else None, "truncated": truncated}


def _json(value: Any) -> Any:
    import math
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    return str(value)


def _short(exc: BaseException) -> str:
    text = str(exc).strip()
    return text.split("\n\nLINE")[0][:1000] or type(exc).__name__
