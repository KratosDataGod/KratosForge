"""Where an environment's tables live: Delta tables on this PC, or in OneLake.

Each layer is a lakehouse named LH_<Layer>. Run metadata (run log, quality results,
watermarks, schema history, deployments, restores) goes to the ``meta`` schema of LH_Meta in the
same environment, so the same rows exist locally in Dev and in OneLake for Test and Prod.
Quarantined rows go to the ``quarantine`` schema of the entity's own lakehouse.
"""

from __future__ import annotations

import datetime as dt
import fnmatch
import logging
import os
import re
import time
from pathlib import Path
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Callable, cast
from urllib.parse import unquote

import polars as pl
import pyarrow as pa
from deltalake import CommitProperties, DeltaTable, write_deltalake
from deltalake.exceptions import TableNotFoundError

from .. import delta_profile, delta_read, durable, keep_in_fabric, maintenance
from ..errors import NotSetUp
from ..leases import LeaseBusy, LeaseLost, Leases, LocalBackend, check_held, table_key
from ..retrying import commit_conflict, held_write_message, local_retry, lost_commit, staged_commit_race
from ..onelake import FileStore, TableRef, options_for_checked
from ..redact import describe
from .. import delta_history

_log = logging.getLogger(__name__)
_LEASE_LOST = {"removed": 0, "note": "the run no longer holds the table's lease, so the files this write left are "
                                     "left for VACUUM"}

# How many versions an append may move up past other writers' commits before it gives up.
APPEND_COMMIT_RETRIES = 100
# How many times an append is sent again after losing the Windows staged-commit race (retrying.staged_commit_race).
APPEND_RACE_ATTEMPTS = 10
META_LAKEHOUSE = "LH_Meta"
# On this PC a meta table (run log, watermarks, ...) is compacted at every this-many-th commit. Each
# run appends one small file to each, and reading them (the last good run, the watermark) costs a
# little more per file: without it the 2,000th run of an entity spent over a second reading them.
META_COMPACT_EVERY = 100
# The organization's one landing zone: raw files from every source, in the platform's workspace.
# Entities read it with [source] landing = "<folder>/<pattern>"; each team builds its own Bronze from it.
# With one central landing workspace (Preview), each source is in a zone, and each zone is its own
# lakehouse there (LH_Landing for Shared, LH_Landing_<Name> for the rest): see Store.landing_zone.
LANDING_LAKEHOUSE = "LH_Landing"
SHARED_ZONE = "shared"
# A column type as META_SCHEMAS spells it: the class (pl.String) or an instance (pl.Datetime("us")).
# polars takes either in a schema.
Dtype = pl.DataType | type[pl.DataType]

META_SCHEMAS: dict[str, dict[str, Dtype]] = {
    "run_log": {"run_id": pl.String, "batch_id": pl.String, "entity": pl.String, "env": pl.String,
                "status": pl.String, "metadata": pl.String, "logic": pl.String, "load_date": pl.String,
                "started_at": pl.String, "seconds": pl.Float64, "rows_read": pl.Int64, "rows_written": pl.Int64,
                "quarantined": pl.Int64, "delta_version": pl.Int64, "backfill": pl.String, "message": pl.String,
                "steps": pl.String,
                # Set by the headless agent: which worker and host ran it, which try, which queued job.
                "worker": pl.String, "host": pl.String, "attempt": pl.Int64, "job_id": pl.String},
    "dq_results": {"run_id": pl.String, "entity": pl.String, "check": pl.String, "failed": pl.Int64,
                   "action": pl.String},
    "watermarks": {"entity": pl.String, "value": pl.String, "run_id": pl.String, "at": pl.String},
    # One row per kind of change a commit made to an entity's table (meta/drift.py schema_changes):
    # the Delta version that made it and the entity's schema version. Older rows don't have the last four.
    "schema_history": {"entity": pl.String, "run_id": pl.String, "change": pl.String, "columns": pl.String,
                       "at": pl.String, "detail": pl.String, "breaking": pl.Boolean, "delta_version": pl.Int64,
                       "schema_version": pl.Int64},
    # A promote's release record (meta/release.py): the commit, whether the files matched it, the
    # engine, and the full receipt. Older rows don't have these columns and read as empty.
    "deployments": {"env": pl.String, "version": pl.String, "source_env": pl.String, "at": pl.String,
                    "commit": pl.String, "branch": pl.String, "dirty": pl.Boolean, "pushed": pl.Boolean,
                    "engine_version": pl.String, "lock_hash": pl.String, "by": pl.String,
                    "receipt_id": pl.String, "receipt": pl.String},
    "entities": {"version": pl.String, "name": pl.String, "config": pl.String, "at": pl.String},
    # Every file of a release promoted here, base64, so the environment runs and rolls back to
    # exactly what was released (meta/snapshot.py).
    "release_files": {"version": pl.String, "path": pl.String, "sha256": pl.String, "content": pl.String,
                      "at": pl.String},
    "restores": {"entity": pl.String, "env": pl.String, "from_version": pl.Int64, "to_version": pl.Int64,
                 "new_version": pl.Int64, "by": pl.String, "reason": pl.String, "at": pl.String},
    # Files an entity has loaded (path under the lakehouse's Files, size, modified time), so the next
    # run reads only new or changed ones. Written after the table commit.
    "loaded_files": {"entity": pl.String, "lakehouse": pl.String, "path": pl.String, "size": pl.Int64,
                     "modified": pl.String, "run_id": pl.String, "at": pl.String},
}
# Delta returns rows in no particular order, so every meta table is sorted by when it was written.
_ORDER = {"run_log": "started_at", "dq_results": None, "watermarks": "at", "schema_history": "at",
          "deployments": "at", "entities": "at", "restores": "at", "loaded_files": "at",
          "release_files": "at"}


def ran_on(run: dict[str, Any]) -> str:
    """Where a run_log row ran, in words: Fabric, an agent (by name and host), or this PC."""
    if str(run.get("batch_id") or "").startswith("fabric-"):
        return "Fabric"
    if run.get("worker"):
        return f"Agent {run['worker']}" + (f" on {run['host']}" if run.get("host") else "")
    return "This PC"


def _read(uri: str, options: dict[str, str] | None, version: int | None = None) -> pl.DataFrame | None:
    try:
        table = DeltaTable(uri, storage_options=options, version=version)
    except TableNotFoundError:
        return None
    return cast(pl.DataFrame, pl.from_arrow(delta_read.arrow(table)))  # a Table gives a DataFrame


read_table_uri = _read  # any Delta table by URI: a local path, or OneLake with storage options


def open_table(uri: str, options: dict[str, str] | None, version: int | None = None) -> DeltaTable | None:
    """The Delta table (its log, not its data), or None when there is none."""
    try:
        return DeltaTable(uri, storage_options=options, version=version)
    except TableNotFoundError:
        return None


def _at(loaded: DeltaTable | None, uri: str, options: dict[str, str] | None, version: int | None) -> DeltaTable:
    """The table at ``version`` (None: the latest): ``loaded`` when that is the table as loaded at that
    version, else loaded again. Raises TableNotFoundError when there's none."""
    if loaded is not None and (version is None or loaded.version() == version):
        return loaded
    return DeltaTable(uri, storage_options=options, version=version)


def lazy(table: DeltaTable, uri: str, options: dict[str, str] | None) -> pl.LazyFrame:
    """``table`` as a LazyFrame, so a filter or column list is applied while reading: files whose
    statistics rule them out are skipped and unused columns are never loaded."""
    if delta_read.needs_kernel(table):
        # Polars' and pyarrow's Delta readers get column mapping or deletion vectors wrong: read the rows whole.
        return pl.from_arrow(delta_read.arrow(table)).lazy()  # type: ignore[union-attr]
    if options is None and "://" not in uri:
        # On this PC Polars reads the files itself and skips them by their Delta statistics.
        return pl.scan_delta(table)
    # In OneLake, read through delta-rs's own file system (the one every other read uses), which still
    # pushes the column list down to the Parquet files. Not the filter: a file Polars wrote holds string_view,
    # and pyarrow has no kernel to compare it with a string (WR-187), so Polars filters the rows it reads.
    return pl.scan_pyarrow_dataset(table.to_pyarrow_dataset(), allow_pyarrow_filter=False)


def _scan(uri: str, options: dict[str, str] | None, version: int | None = None) -> pl.LazyFrame | None:
    """The table (at ``version``, default the latest) as a LazyFrame (see lazy); None when there's none."""
    table = open_table(uri, options, version)
    return None if table is None else lazy(table, uri, options)


scan_table_uri = _scan


def _key_bounds(df: pl.DataFrame, on: list[str]) -> list[str]:
    """``t.k >= lo AND t.k <= hi`` for each integer or text key in ``df`` (other types are left
    unbounded). Null keys never match in a MERGE, so leaving them out of the range is safe."""
    out = []
    for c in on:
        col = df[c].drop_nulls()
        if not len(col):
            continue
        if col.dtype.is_integer():
            lo, hi = str(col.min()), str(col.max())
        elif col.dtype == pl.String:
            lo, hi = ("'" + str(v).replace("'", "''") + "'" for v in (col.min(), col.max()))
        else:
            continue
        out += [f"t.`{c}` >= {lo}", f"t.`{c}` <= {hi}"]
    return out


class Store:
    env: str
    # Central landing (Preview): reads {"zones": {id: zone}, "sources": {source: zone id, "" for Shared}}
    # from the platform's catalog, called on the first landing read only. None: no central landing,
    # so [source] landing reads this environment's own LH_Landing, as before.
    landing_zones: Callable[[], dict[str, Any] | None] | None = None
    _landing: dict[str, Any] | None = None
    # Each entity table's own Delta profile and readers ((lakehouse, schema, table) -> (profile, readers)),
    # from its delta_features (Project.delta_policies; the Engine sets it). A table not here, like the run
    # log, is checked with the default profile and readers. Replaced whole, never changed in place.
    delta_policies: dict[tuple[str, str, str], tuple[delta_profile.Profile, tuple[str, ...]]] = {}
    # Each layer lakehouse's Keep history in days (Layer.retention_days; the Engine sets it): a write's log
    # cleanup keeps what time travel inside it reads (maintenance.after_write). Replaced whole, never changed.
    history_days: dict[str, int] = {}

    def _after_write(self, lakehouse: str, uri: str, before: int | None, table: DeltaTable) -> None:
        """After a write's commit (made with maintenance.WRITE_HOOKS): the log cleanup its checkpoint left."""
        maintenance.after_write(uri, before, table, self.options(), self.history_days.get(lakehouse))

    def delta_policy(self, lakehouse: str, schema: str, table: str) -> tuple[delta_profile.Profile | None, tuple[str, ...] | None]:
        """The profile and readers a write to this table is checked with (None, None: the defaults)."""
        return self.delta_policies.get((lakehouse, schema, table), (None, None))

    def _check_delta(self, lakehouse: str, schema: str, table: str, current: DeltaTable) -> None:
        """Refuse a write to ``current`` before anything is committed when it is outside the table's
        profile, or uses a feature one of its readers can't read (delta_profile.check_table)."""
        delta_profile.check_table(current, *self.delta_policy(lakehouse, schema, table))

    def landing_map(self) -> dict[str, Any] | None:
        if self.landing_zones is None:
            return None
        if self._landing is None:
            self._landing = self.landing_zones() or {}  # None: no map known, so no zones
        return self._landing

    def landing_zone(self, source: str) -> dict[str, Any] | None:
        """The zone a source's files land in, or None when there are no zones (its own LH_Landing)."""
        found = self.landing_map()
        if not found or not found.get("zones"):
            return None
        zones = found["zones"]
        zone = zones.get(found.get("sources", {}).get(source.lower()) or SHARED_ZONE) or zones.get(SHARED_ZONE)
        # Shared sources read this environment's own LH_Landing until reads are switched (core.switch_landing_reads).
        if zone and zone.get("id", SHARED_ZONE) == SHARED_ZONE and not zone.get("switched_at"):
            return None
        return zone

    def landing_lakehouse(self, zone: dict[str, Any]) -> str:
        """The lakehouse name a zone is read as, in this store."""
        return zone.get("lakehouse_name") or LANDING_LAKEHOUSE

    def uri(self, lakehouse: str, schema: str, table: str) -> str:
        raise NotImplementedError

    def options(self) -> dict[str, str] | None:
        return None

    def file_paths(self, lakehouse: str, pattern: str) -> list[Path]:
        return self.fetch_files(lakehouse, self.list_files(lakehouse, pattern))

    def list_files(self, lakehouse: str, pattern: str) -> list[dict[str, Any]]:
        """Files under the lakehouse's Files matching ``pattern``, without reading them:
        ``{"path"`` (under Files)``, "size", "modified"}``, sorted by path."""
        raise NotImplementedError

    def fetch_files(self, lakehouse: str, entries: list[dict[str, Any]]) -> list[Path]:
        """Local paths for listed files (OneLake downloads them)."""
        raise NotImplementedError

    # ---- tables

    def read(self, lakehouse: str, schema: str, table: str, version: int | None = None) -> pl.DataFrame | None:
        """The table now, or as it was at a Delta ``version`` (time travel)."""
        return _read(self.uri(lakehouse, schema, table), self.options(), version)

    def scan(self, lakehouse: str, schema: str, table: str, version: int | None = None) -> pl.LazyFrame | None:
        """The table to filter and select from before reading it (see _scan); None when there's none."""
        return _scan(self.uri(lakehouse, schema, table), self.options(), version)

    def table(self, lakehouse: str, schema: str, table: str) -> tuple[DeltaTable | None, str, dict[str, str] | None]:
        """The Delta table with its address and storage options, for :func:`lazy` and the preflight."""
        uri, options = self.uri(lakehouse, schema, table), self.options()
        return open_table(uri, options), uri, options

    def exists(self, lakehouse: str, schema: str, table: str) -> bool:
        return DeltaTable.is_deltatable(self.uri(lakehouse, schema, table), storage_options=self.options())

    def _committed(self, uri: str, table: DeltaTable) -> int:
        """After a write's commit: the table's new version. Its schema is kept too, read from the log
        this write already opened, so the run that wrote it needn't read the log again (written_schema)."""
        delta_profile.note_after_write(table)
        version = table.version()
        try:
            kept = (version, lazy(table, uri, self.options()).collect_schema())
            self._written = {**getattr(self, "_written", {}), uri: kept}
        except Exception as exc:  # noqa: BLE001  # silent-ok: the commit stands; written_schema then reads the log
            _log.debug("Couldn't keep the schema of %s after writing it: %s", uri, describe(exc))
        return version

    def written_schema(self, lakehouse: str, schema: str, table: str, version: int) -> pl.Schema | None:
        """The table's schema at ``version`` when this store's last write to it made that version,
        else None (read it from the log instead)."""
        kept = getattr(self, "_written", {}).get(self.uri(lakehouse, schema, table))
        return kept[1] if kept and kept[0] == version else None

    def version(self, lakehouse: str, schema: str, table: str) -> int | None:
        try:
            return DeltaTable(self.uri(lakehouse, schema, table), storage_options=self.options()).version()
        except TableNotFoundError:
            return None

    def count(self, lakehouse: str, schema: str, table: str, version: int | None = None) -> int:
        """Rows in the table, from the Delta log's file statistics: no data is read. A file written
        without them (CONVERT TO DELTA, some other writers) would be left out of that sum, so then
        the rows are counted from the files themselves."""
        uri = self.uri(lakehouse, schema, table)
        try:
            dt_ = DeltaTable(uri, storage_options=self.options(), version=version)
        except TableNotFoundError:
            return 0
        actions = pa.table(dt_.get_add_actions(flatten=True))
        if "num_records" in actions.column_names and actions.column("num_records").null_count == 0:
            return dt_.count()
        return int(lazy(dt_, uri, self.options()).select(pl.len()).collect().item())

    def write(self, lakehouse: str, schema: str, table: str, df: pl.DataFrame, mode: str = "overwrite",
              metadata: dict[str, str] | None = None, read_version: int | None | bool = False) -> int:
        """Write the table. ``read_version`` is the Delta version the rows were worked out from
        (see read_at; None when there was no table): an overwrite then commits only if no other
        writer committed since, and raises CommitFailedError otherwise, so a read-merge-overwrite
        never drops another writer's rows. False (the default) writes whatever is there."""
        from deltalake.exceptions import CommitFailedError
        uri = self.uri(lakehouse, schema, table)
        data = df.to_arrow()
        # The log is loaded once for the type checks, the profile check, the write and the new version:
        # delta-rs moves a table it was handed on to the version it committed. On OneLake every load
        # is a round trip per commit file.
        current = open_table(uri, self.options())
        safe = self._delta_safe(uri, schema, table, data.schema, mode == "append", current)
        if safe != data.schema:
            data = data.cast(safe)
        if isinstance(self, LocalStore):
            Path(uri).mkdir(parents=True, exist_ok=True)
        if current is not None:
            self._check_delta(lakehouse, schema, table, current)
        wanted = {"overwrite": "overwrite", "error": None}.get(
            "error" if mode == "overwrite" and read_version is None else mode, "merge")
        schema_mode = delta_read.schema_mode_for(current, data.schema.names, wanted, f"{schema}.{table}")
        # An append goes through the table as loaded: delta-rs commits it on top of any commit made since.
        target: Any = current if mode == "append" and current is not None else uri
        extra: dict[str, Any] = {}
        if mode == "overwrite" and read_version is not False:
            if read_version is None:
                extra["mode"] = "error"  # there was no table: someone else creating it first is a conflict
            else:
                # Replacing every row as a predicate against the version read makes Delta check for
                # commits since then (a plain overwrite doesn't).
                target = _at(current, uri, self.options(), int(read_version))
                extra["predicate"] = "true"
        try:
            check_held()  # the table's lease is still ours, with time to commit (HD-016)
            # Appends never conflict with each other, so one that loses the race for a version is made on
            # the next; delta-rs's default 15 tries ran out with four runs appending to the run log at once.
            retries = APPEND_COMMIT_RETRIES if mode == "append" else None
            before = current.version() if current is not None else None  # delta-rs moves a table it's handed on
            for attempt in range(APPEND_RACE_ATTEMPTS):
                try:
                    write_deltalake(target, data, **({"mode": mode} | extra), storage_options=self.options(),
                                    schema_mode=schema_mode, post_commithook_properties=maintenance.WRITE_HOOKS,
                                    commit_properties=CommitProperties(custom_metadata=metadata, max_commit_retries=retries)
                                    if metadata or retries else None)
                    break
                except OSError as exc:  # on Windows that same race can surface as the staged commit refused
                    if not staged_commit_race(exc):
                        raise
                    if mode != "append" or attempt == APPEND_RACE_ATTEMPTS - 1:
                        # Nothing was committed: the conflict delta-rs reports elsewhere, in its own type.
                        raise commit_conflict(f"{schema}.{table}'s next version") from exc
                    time.sleep(0.05 * (attempt + 1))
                except CommitFailedError as exc:
                    # Two first appends to a table not made yet each create it; the one that loses is
                    # refused ("Protocol changed", or "Metadata changed" when it lost to another
                    # writer's schema meanwhile), and is made again as an append to the table as it
                    # is now, with that table's checks.
                    text = str(exc).lower()
                    if mode != "append" or attempt == APPEND_RACE_ATTEMPTS - 1 \
                            or not ("protocol changed" in text or "metadata changed" in text):
                        raise
                    time.sleep(0.05 * (attempt + 1))  # let the other writer's commit settle
                    check_held()  # still our table's lease, with time to commit, before writing again
                    current = open_table(uri, self.options())
                    if current is None:
                        raise
                    before = current.version()
                    self._check_delta(lakehouse, schema, table, current)
                    safe = self._delta_safe(uri, schema, table, data.schema, True, current)
                    if safe != data.schema:
                        data = data.cast(safe)
                    target = current
        except Exception as exc:
            if extra.get("mode") == "error" and "already exists" in str(exc):
                raise CommitFailedError(f"{table} was created by another writer meanwhile") from exc
            raise
        committed = target if isinstance(target, DeltaTable) else DeltaTable(uri, storage_options=self.options())
        version = self._committed(uri, committed)
        self._after_write(lakehouse, uri, before, committed)
        return version

    def write_stream(self, lakehouse: str, schema: str, table: str, rows: Any,
                     metadata: dict[str, str] | None = None, read_version: int | None = None) -> int:
        """Replace the table with ``rows`` (a pyarrow RecordBatchReader), written as they come, in
        one commit. As with write(), the commit is made against ``read_version`` (None: there was
        no table), so another writer committing meanwhile makes it fail instead of being lost."""
        from deltalake.exceptions import CommitFailedError
        uri = self.uri(lakehouse, schema, table)
        safe = self._delta_safe(uri, schema, table, rows.schema, False)
        if safe != rows.schema:
            rows = pa.RecordBatchReader.from_batches(safe, (b.cast(safe) for b in rows))
        if isinstance(self, LocalStore):
            Path(uri).mkdir(parents=True, exist_ok=True)
        current = delta_profile.open_target(uri, self.options(), *self.delta_policy(lakehouse, schema, table))
        was = current.version() if current is not None else None
        target: Any = uri
        extra: dict[str, Any] = {"mode": "error"}
        if read_version is not None:
            target = _at(current, uri, self.options(), int(read_version))
            extra = {"mode": "overwrite", "predicate": "true"}
        self.last_cleanup = None
        before: set[str] | None = None
        if self.removes_unwritten:
            try:
                before = self._data_files(lakehouse, schema, table)
            except Exception as exc:  # noqa: BLE001 - the write goes ahead; only its cleanup is lost
                _log.warning("Couldn't list %s.%s before writing it: %s", schema, table, describe(exc))
        try:
            check_held()
            write_deltalake(target, rows, **extra, storage_options=self.options(),
                            schema_mode=delta_read.schema_mode_for(current, rows.schema.names,
                                                                   "overwrite" if read_version is not None else None,
                                                                   f"{schema}.{table}"),
                            post_commithook_properties=maintenance.WRITE_HOOKS,
                            commit_properties=CommitProperties(custom_metadata=metadata) if metadata else None)
        except Exception as exc:
            if not self.removes_unwritten:
                self.last_cleanup = {"removed": 0, "note": "the files this write left are left for VACUUM: in OneLake "
                                                           "another writer's files that aren't committed yet can't be "
                                                           "told apart from them"}
            elif isinstance(exc, LeaseLost):
                self.last_cleanup = dict(_LEASE_LOST)
            elif before is None:
                self.last_cleanup = {"removed": 0, "note": "couldn't list the table's files before the write, so any "
                                                           "it left are left for VACUUM"}
            else:
                self.last_cleanup = self._remove_unwritten(lakehouse, schema, table, before, read_version)
            if read_version is None and "already exists" in str(exc):
                raise CommitFailedError(f"{table} was created by another writer meanwhile") from exc
            if (conflict := lost_commit(exc, f"{schema}.{table}'s next version")) is not None:
                raise conflict from exc  # Windows: lost the staged-commit race; nothing was committed
            raise
        committed = target if isinstance(target, DeltaTable) else DeltaTable(uri, storage_options=self.options())
        version = self._committed(uri, committed)
        self._after_write(lakehouse, uri, was, committed)
        return version

    def _delta_safe(self, uri: str, schema: str, table: str, columns: pa.Schema, append: bool,
                    loaded: DeltaTable | None | bool = False) -> pa.Schema:
        """``columns`` with each type delta-rs can't write made Fabric-safe, or a plain error naming the
        table and column (localdata.delta.delta_safe), before anything is written (#954). ``loaded`` is
        the table as the write already loaded it (None: there's none), so its log isn't loaded again;
        False (the default) loads it here, once."""
        from ..localdata import delta as local_delta
        held: list[DeltaTable | None] = [] if loaded is False else [loaded]  # type: ignore[list-item]

        def table_now() -> DeltaTable | None:
            if not held:
                held.append(open_table(uri, self.options()))
            return held[0]

        def existing() -> dict[str, pa.DataType]:
            current = table_now()
            return {} if current is None else \
                {f.name.lower(): f.type for f in pa.schema(current.schema().to_arrow())}
        try:
            safe = local_delta.delta_safe(columns, existing if append else None)
        except ValueError as exc:
            raise ValueError(f"Table {schema}.{table}: {exc}") from None
        if append:
            # An append or a MERGE keeps the table's types, and delta-rs would cast to them without a
            # word (EA-001): stop one that would change values, as write_table does.
            current = table_now()
            if current is not None:
                from ..publish import refuse_conversions
                refuse_conversions(safe, current, f"{schema}.{table}")
        return safe

    def _merge_source(self, uri: str, schema: str, table: str, df: pl.DataFrame,
                      loaded: DeltaTable | None | bool = False) -> pa.Table:
        """``df`` as Arrow a MERGE can take: types made Fabric-safe as for an append, so a TIME column
        stops with a plain message and a UInt32 isn't narrowed to INT (#954). ``loaded`` as for _delta_safe."""
        data = df.to_arrow()
        safe = self._delta_safe(uri, schema, table, data.schema, True, loaded)
        return data.cast(safe) if safe != data.schema else data

    # ---- files a write that didn't commit left behind (PB-067)

    # What the last write_stream that failed did about its files: {"removed": n, "note": text}, or None.
    last_cleanup: dict[str, Any] | None = None
    # Only on this PC: the run's lease covers every writer of a local table. In OneLake a Fabric job can
    # be writing the same table, and its uncommitted files look just like this write's, so they're
    # all left for VACUUM there.
    removes_unwritten = False

    def _data_files(self, lakehouse: str, schema: str, table: str) -> set[str]:
        """The table folder's files outside _delta_log, as paths relative to the folder."""
        raise NotImplementedError

    def _delete_data_files(self, lakehouse: str, schema: str, table: str, paths: list[str]) -> None:
        raise NotImplementedError

    def _remove_unwritten(self, lakehouse: str, schema: str, table: str, before: set[str],
                          read_version: int | None) -> dict[str, Any]:
        """After a stream that didn't commit: remove the data files it wrote. Those are the files that
        weren't in the folder when it started and that no version of the table's log names. Only
        while the log is still at ``read_version``: a commit by another writer meanwhile means
        another writer was at work, and its files can't be told from these, so they are all left
        for VACUUM. The run holds the table's lease (leases.py), so no other run of this app writes it;
        a run that no longer holds it (expired, taken over) removes nothing, since the new holder's
        files can't be told from these either."""
        try:
            check_held()
        except LeaseLost:
            return dict(_LEASE_LOST)
        try:
            current = open_table(self.uri(lakehouse, schema, table), self.options())
            if (current.version() if current is not None else None) != read_version:
                return {"removed": 0, "note": "another writer committed to the table meanwhile, so the files this "
                                              "write left are left for VACUUM"}
            # With no commit since the write started, no version of the log can name a file that wasn't
            # there then; the latest version's files are left out anyway, to be sure. Each in every spelling
            # (as the log writes it, and decoded: region=North%2520America is the folder region=North%20America),
            # compared as the disk does (on Windows, ignoring case), so a second spelling only keeps a file.
            from ..maintenance import path_key
            named: set[str] = set()
            if current is not None:
                for p in cast(list[str], pa.table(current.get_add_actions()).column("path").to_pylist()):
                    named |= {path_key(p), path_key(unquote(p))}
            new = sorted(p for p in self._data_files(lakehouse, schema, table) - before if path_key(p) not in named)
            self._delete_data_files(lakehouse, schema, table, new)
            return {"removed": len(new), "note": f"removed {len(new)} data file{'' if len(new) == 1 else 's'} this write left"}
        except Exception as exc:  # noqa: BLE001 - the write's own error is what the run reports
            _log.warning("Couldn't remove the files a failed write left in %s.%s: %s", schema, table, describe(exc))
            return {"removed": 0, "note": f"couldn't remove the files this write left ({describe(exc)}); VACUUM "
                                          "removes them later"}

    def read_at(self, lakehouse: str, schema: str, table: str) -> tuple[pl.DataFrame | None, int | None]:
        """The table and the Delta version it was read at (None, None when there's no table), so a
        write computed from it can commit against that same version."""
        try:
            t = DeltaTable(self.uri(lakehouse, schema, table), storage_options=self.options())
        except TableNotFoundError:
            return None, None
        return cast(pl.DataFrame, pl.from_arrow(delta_read.arrow(t))), t.version()

    def schema_at(self, lakehouse: str, schema: str, table: str) -> tuple[pl.Schema | None, int | None]:
        """The table's schema and the Delta version it was read at, as read_at gives them but without
        reading a row: for a write that replaces every row and needs only those. (None, None) when
        there's no table."""
        uri, options = self.uri(lakehouse, schema, table), self.options()
        t = open_table(uri, options)
        if t is None:
            return None, None
        return lazy(t, uri, options).collect_schema(), t.version()

    def read_where(self, lakehouse: str, schema: str, table: str, where: pl.Expr,
                   columns: list[str] | None = None, version: int | None = None
                   ) -> tuple[pl.DataFrame | None, int | None]:
        """Only the rows matching ``where`` (and only ``columns``), with the Delta version they were
        read at (default the latest), as read_at gives the whole table. Files whose statistics rule
        ``where`` out are skipped, so a few rows of a large table cost a few files. (None, None)
        when there's no table."""
        uri, options = self.uri(lakehouse, schema, table), self.options()
        t = open_table(uri, options, version)
        if t is None:
            return None, None
        lf = lazy(t, uri, options).filter(where)
        return (lf.select(columns) if columns else lf).collect(), t.version()

    def column_max(self, lakehouse: str, schema: str, table: str, column: str,
                   version: int | None = None) -> Any:
        """The highest value of ``column`` (None when there are no rows or no table), from the Delta
        log's file statistics when every file has them, so no data is read. A file without them
        means the column itself is read (that column only)."""
        uri, options = self.uri(lakehouse, schema, table), self.options()
        t = open_table(uri, options, version)
        if t is None:
            return None
        actions = pa.table(t.get_add_actions(flatten=True))
        name = f"max.{column}"
        if name in actions.column_names and actions.num_rows and actions.column(name).null_count == 0:
            # A file's max can be a row since deleted (a deletion vector), so this can be higher
            # than the true max, never lower.
            return max(actions.column(name).to_pylist())
        return lazy(t, uri, options).select(pl.col(column).max()).collect().item()

    def create_if_absent(self, lakehouse: str, schema: str, table: str, columns: dict[str, Dtype]) -> bool:
        """Create an empty table, only if there is none: never overwrites one another writer made or
        filled. True if this call created it."""
        uri = self.uri(lakehouse, schema, table)
        try:
            DeltaTable(uri, storage_options=self.options())
            return False
        except TableNotFoundError:
            pass
        if isinstance(self, LocalStore):
            Path(uri).mkdir(parents=True, exist_ok=True)
        # mode="ignore" is one put-if-absent commit of version 0: when two writers race, one creates it
        # and the other leaves it as it is.
        DeltaTable.create(uri, schema=pl.DataFrame(schema=columns).to_arrow().schema, mode="ignore",
                          storage_options=self.options())
        return True

    def merge_insert(self, lakehouse: str, schema: str, table: str, df: pl.DataFrame, on: list[str],
                     version: int | None = None) -> int:
        """Insert the rows whose ``on`` columns aren't in the table yet, as one Delta MERGE commit.

        With ``version`` (the one the rows were computed from, see read_at), the commit fails with
        CommitFailedError if any other writer committed since, so nothing is decided on stale data.
        """
        from deltalake.exceptions import CommitFailedError
        uri = self.uri(lakehouse, schema, table)
        data = self._merge_source(uri, schema, table, df)
        try:
            target = DeltaTable(uri, storage_options=self.options(), version=version)
        except TableNotFoundError:
            if version is not None:
                raise
            # A new table: created empty only if still absent, then merged into like any other.
            empty = cast(pl.DataFrame, pl.from_arrow(data.schema.empty_table()))
            self.create_if_absent(lakehouse, schema, table, dict(empty.schema))
            target = DeltaTable(uri, storage_options=self.options(), version=0)
        current = DeltaTable(uri, storage_options=self.options())
        self._check_delta(lakehouse, schema, table, current)
        if version is not None and current.version() != version:
            raise CommitFailedError(f"{table} changed since version {version}")
        predicate = " AND ".join(f"t.{c} = s.{c}" for c in on)
        check_held()
        # No retry: delta-rs (1.7 on) commits a MERGE on top of another writer's commit that only added rows
        # it didn't match, but the rows here were worked out from ``version`` (the next surrogate key), so
        # any commit since must fail (WR-182).
        target.merge(data, predicate, source_alias="s", target_alias="t",
                     commit_properties=CommitProperties(max_commit_retries=0) if version is not None else None,
                     post_commithook_properties=maintenance.WRITE_HOOKS).when_not_matched_insert_all().execute()
        committed = DeltaTable(uri, storage_options=self.options())
        version = self._committed(uri, committed)
        self._after_write(lakehouse, uri, current.version(), committed)
        return version

    def upsert(self, lakehouse: str, schema: str, table: str, df: pl.DataFrame, on: list[str],
               metadata: dict[str, str] | None = None, prune: list[str] | None = None,
               read_version: int | None = None, new_from: tuple[str, int] | None = None,
               delete_flag: str | None = None) -> tuple[int, dict[str, Any]]:
        """Replace the rows whose ``on`` columns match and add the rest, as one Delta MERGE commit.

        Only the files holding matched rows are rewritten; the rest of the table is never read into
        memory. New columns in ``df`` are added to the table. Returns the new version and delta-rs's
        merge metrics (rows updated and inserted, files added and removed). Raises CommitFailedError
        when another writer's commit conflicts, like any other write. ``prune`` names other columns
        whose range in ``df`` bounds every matching target row (default: the ``on`` columns).
        ``read_version`` is the version ``df`` was worked out from: the MERGE then commits against
        it, so a commit by another writer since then raises CommitFailedError instead of being
        merged over (new surrogate keys depend on the keys the table already had). ``new_from``
        (column, first new key) makes rows from that key up part of what the MERGE reads, so a
        concurrent insert there conflicts. ``delete_flag`` names a boolean column of ``df``: its true
        rows delete the matching table rows instead (the source deletes of [load] deletes = "hard"),
        in the same commit, and the column is never written.
        """
        uri = self.uri(lakehouse, schema, table)
        # One load of the log for the type checks, the profile check, the MERGE and the new version (see write).
        current = open_table(uri, self.options())
        data = self._merge_source(uri, schema, table, df, current)
        if current is not None:
            self._check_delta(lakehouse, schema, table, current)
        target = _at(current, uri, self.options(), read_version)
        # The keys' range bounds the target rows that can match, so delta-rs skips files by their
        # statistics and scans less (a 1,000-row merge into 5 million rows peaks at half the memory).
        bounds = " AND ".join(_key_bounds(df, prune or on))
        if bounds and new_from:
            # Also read the rows from the first new key up, so a writer that inserted keys there
            # meanwhile is a conflict rather than a key handed out twice.
            col, first = new_from
            bounds = f"(({bounds}) OR t.`{col}` >= {int(first)})"
        predicate = " AND ".join(([bounds] if bounds else []) + [f"t.`{c}` = s.`{c}`" for c in on])
        check_held()
        evolve = delta_read.schema_mode_for(current, data.schema.names, "merge", f"{schema}.{table}") is not None
        before = current.version() if current is not None else None
        # Worked out from read_version: no retry on top of a commit since then, which delta-rs (1.7 on) makes
        # when that commit only added rows the MERGE didn't read (WR-182, as merge_insert).
        retries = 0 if read_version is not None else None
        merger = target.merge(data, predicate, source_alias="s", target_alias="t", merge_schema=evolve,
                              post_commithook_properties=maintenance.WRITE_HOOKS,
                              commit_properties=CommitProperties(custom_metadata=metadata, max_commit_retries=retries)
                              if metadata or retries is not None else None)
        if delete_flag:
            # Rows flagged in df remove their match from the table; the flag itself is never written.
            flag = f"coalesce(s.`{delete_flag}`, false)"  # a null flag is a row to keep, never one dropped
            merger = merger.when_matched_delete(flag) \
                .when_matched_update_all(except_cols=[delete_flag]) \
                .when_not_matched_insert_all(predicate=f"NOT {flag}", except_cols=[delete_flag])
        else:
            merger = merger.when_matched_update_all().when_not_matched_insert_all()
        metrics = merger.execute()
        version = self._committed(uri, target)
        self._after_write(lakehouse, uri, before, target)
        return version, metrics

    def history(self, lakehouse: str, schema: str, table: str, limit: int = 20) -> list[dict[str, Any]]:
        try:
            return delta_history.history(DeltaTable(self.uri(lakehouse, schema, table), storage_options=self.options()), limit)
        except TableNotFoundError:
            return []

    def has_commit(self, lakehouse: str, schema: str, table: str, key: str, value: str,
                   since: int | None = None) -> bool:
        """Whether a commit after version ``since`` (None: any commit) carries ``key`` = ``value`` in
        its commit metadata. Reads only the commits made since then, however many other writers made."""
        try:
            t = DeltaTable(self.uri(lakehouse, schema, table), storage_options=self.options())
        except TableNotFoundError:
            return False
        if since is not None and t.version() <= since:
            return False
        limit = None if since is None else t.version() - since
        return any(commit.get(key) == value for commit in delta_history.history(t, limit))

    # ---- files

    def read_files(self, lakehouse: str, pattern: str, entries: list[dict[str, Any]] | None = None,
                   before_read: Callable[[list[Path]], None] | None = None) -> tuple[pl.DataFrame | None, list[str]]:
        """Every file matching ``pattern`` as one frame, or only ``entries`` (from list_files).
        ``before_read`` is given the local paths before any is read, and may raise to stop the read."""
        paths = self.fetch_files(lakehouse, entries) if entries is not None else self.file_paths(lakehouse, pattern)
        if before_read is not None:
            before_read(paths)
        frames = []
        for p in paths:
            suffix = p.suffix.lower()
            if suffix == ".csv":
                frames.append(pl.read_csv(p, try_parse_dates=True, infer_schema_length=10000))
            elif suffix == ".parquet":
                frames.append(pl.read_parquet(p))
            elif suffix in (".json", ".jsonl", ".ndjson"):
                frames.append(pl.read_ndjson(p) if suffix != ".json" else pl.read_json(p))
            else:
                raise ValueError(f"Can't read {p.name}: use CSV, Parquet or JSON")
        if not frames:
            return None, []
        return pl.concat(frames, how="diagonal_relaxed"), [p.name for p in paths]

    # ---- run metadata

    def meta_append(self, table: str, rows: list[dict[str, Any]], metadata: dict[str, str] | None = None) -> None:
        if not rows:
            return
        schema = META_SCHEMAS[table]
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")
        df = pl.DataFrame([{k: r.get(k) for k in schema} | ({"at": r.get("at") or now} if "at" in schema else {})
                           for r in rows], schema=schema)
        version = self.write(META_LAKEHOUSE, "meta", table, df, mode="append", metadata=metadata)
        self._tidy_meta(table, version)

    def _tidy_meta(self, table: str, version: int) -> None:
        """After an append to a meta table: on this PC, compact it now and then (LocalStore). In
        OneLake Fabric's own table maintenance does that."""

    def meta(self, table: str) -> pl.DataFrame:
        df = self.read(META_LAKEHOUSE, "meta", table)
        if df is None:
            return pl.DataFrame(schema=META_SCHEMAS[table])
        order = _ORDER.get(table)
        return df.sort(order, maintain_order=True) if order else df

    def meta_where(self, table: str, where: pl.Expr) -> pl.DataFrame:
        """The rows of a meta table that match ``where``, in meta()'s order: meta(table).filter(where)
        without reading the whole table (files whose statistics rule ``where`` out are skipped)."""
        df, _ = self.read_where(META_LAKEHOUSE, "meta", table, where)
        if df is None:
            return pl.DataFrame(schema=META_SCHEMAS[table])
        order = _ORDER.get(table)
        return df.sort(order, maintain_order=True) if order else df


# The names Delta gives files in _delta_log that start with a version: a commit, a checksum, a
# checkpoint (classic, multi-part or v2), a compacted log, each perhaps staged as <name>#<n>.
_DELTA_LOG_NAME = re.compile(r"\d{20}(\.json|\.crc|\.checkpoint(\.[0-9A-Za-z-]+)*\.(parquet|json)|\.\d{20}\.compacted\.json)(#\d+)?")
_VERSIONED = re.compile(r"(\d{20})")


def sync_conflicts(log: Path) -> list[tuple[int, str]]:
    """Commits in the table log folder ``log`` that a file sync client set aside, as (version, file name).

    When two PCs write the same table in a synced folder (OneDrive, Dropbox, Google Drive) each makes
    the same next version, and the sync client keeps one and saves the other beside it under another
    name ("00000000000000000005-PC2.json", "... (conflicted copy).json"). Delta reads only the one
    with its own name, so the other PC's rows are lost though its run said it wrote them. Any file
    here that starts with a version but isn't a name Delta uses is one of those."""
    try:
        names = [entry.name for entry in os.scandir(log) if entry.is_file()]
    except OSError:  # no log yet, or it can't be listed: nothing to report
        return []
    found = []
    for name in names:
        version = _VERSIONED.match(name)
        if version and not _DELTA_LOG_NAME.fullmatch(name):
            found.append((int(version.group(1)), name))
    return sorted(found)


class LocalStore(Store):
    """Delta tables on this PC, laid out like OneLake: <root>/<lakehouse>/Tables/<schema>/<table>."""

    def __init__(self, root: Path, env: str = "dev", landing: Path | None = None):
        self.root = Path(root)
        self.env = env
        # The PC's shared landing folder (every project on this PC reads the same one).
        self.landing = Path(landing) if landing else None

    def uri(self, lakehouse: str, schema: str, table: str) -> str:
        return str(self.root / lakehouse / "Tables" / schema / table)

    def sync_conflicts(self, lakehouse: str, schema: str, table: str) -> list[tuple[int, str]]:
        """The table's commits a file sync client set aside (module ``sync_conflicts``)."""
        return sync_conflicts(Path(self.uri(lakehouse, schema, table)) / "_delta_log")

    # Runs at once on this PC can hit the Windows Delta log race (retrying.windows_log_race). Each call here
    # is safe to repeat: a read, create-if-absent, or an insert-only MERGE (a repeat after a commit
    # that landed inserts nothing, and one pinned to a version fails with CommitFailedError instead).
    def read(self, lakehouse: str, schema: str, table: str, version: int | None = None) -> pl.DataFrame | None:
        return local_retry(lambda: super(LocalStore, self).read(lakehouse, schema, table, version))

    def scan(self, lakehouse: str, schema: str, table: str, version: int | None = None) -> pl.LazyFrame | None:
        return local_retry(lambda: super(LocalStore, self).scan(lakehouse, schema, table, version))

    def read_at(self, lakehouse: str, schema: str, table: str) -> tuple[pl.DataFrame | None, int | None]:
        return local_retry(lambda: super(LocalStore, self).read_at(lakehouse, schema, table))

    def schema_at(self, lakehouse: str, schema: str, table: str) -> tuple[pl.Schema | None, int | None]:
        return local_retry(lambda: super(LocalStore, self).schema_at(lakehouse, schema, table))

    def read_where(self, lakehouse: str, schema: str, table: str, where: pl.Expr,
                   columns: list[str] | None = None, version: int | None = None
                   ) -> tuple[pl.DataFrame | None, int | None]:
        return local_retry(lambda: super(LocalStore, self).read_where(lakehouse, schema, table, where, columns,
                                                                       version))

    def column_max(self, lakehouse: str, schema: str, table: str, column: str,
                   version: int | None = None) -> Any:
        return local_retry(lambda: super(LocalStore, self).column_max(lakehouse, schema, table, column, version))

    def create_if_absent(self, lakehouse: str, schema: str, table: str, columns: dict[str, Dtype]) -> bool:
        created = local_retry(lambda: super(LocalStore, self).create_if_absent(lakehouse, schema, table, columns))
        if created:
            durable.sync_commits(self.uri(lakehouse, schema, table), 0, 0)
        return created

    def merge_insert(self, lakehouse: str, schema: str, table: str, df: pl.DataFrame, on: list[str],
                     version: int | None = None) -> int:
        return local_retry(lambda: super(LocalStore, self).merge_insert(lakehouse, schema, table, df, on, version))

    def landing_lakehouse(self, zone: dict[str, Any]) -> str:
        return LANDING_LAKEHOUSE  # on this PC every zone is the one local landing folder

    def write(self, lakehouse: str, schema: str, table: str, df: pl.DataFrame, mode: str = "overwrite",
              metadata: dict[str, str] | None = None, read_version: int | None | bool = False) -> int:
        with self._held_named(lakehouse, schema, table):
            return super().write(lakehouse, schema, table, df, mode, metadata, read_version)

    def write_stream(self, lakehouse: str, schema: str, table: str, rows: Any,
                     metadata: dict[str, str] | None = None, read_version: int | None = None) -> int:
        with self._held_named(lakehouse, schema, table):
            return super().write_stream(lakehouse, schema, table, rows, metadata, read_version)

    @contextmanager
    def _held_named(self, lakehouse: str, schema: str, table: str) -> Iterator[None]:
        """A write that stopped because OneDrive, a virus scanner or the indexer held one of the table's
        files (retrying.held_write_message) is said so, naming the file and, where Windows says, the
        program; only when the log shows no new commit since the write started, so "nothing was
        committed" is true. Any other failure is raised as it was."""
        log = Path(self.uri(lakehouse, schema, table)) / "_delta_log"
        before = _latest_commit(log)
        try:
            yield
        except OSError as exc:
            held = held_write_message(f"Writing {schema}.{table}", exc)
            if held is None or _latest_commit(log) != before:
                raise
            raise OSError(held) from exc

    removes_unwritten = True

    def _tidy_meta(self, table: str, version: int) -> None:
        """Compact the meta table at every META_COMPACT_EVERY-th commit, so its file count (and the time
        each run spends reading it) stays bounded. Compaction only rewrites files into one and keeps
        every row and every version; VACUUM (Optimize on the Maintain page) is what removes the old
        files. A writer that finds the table being compacted already skips its round. Never raises:
        the append stands either way, and the next round tries again."""
        if version <= 0 or version % META_COMPACT_EVERY:
            return
        uri = self.uri(META_LAKEHOUSE, "meta", table)
        try:
            with self.compaction_lease(META_LAKEHOUSE, "meta", table, wait=0), maintenance.compaction_lock(uri, wait=0):
                kept = maintenance.kept_days(DeltaTable(uri).metadata().configuration)
                maintenance.keep_log(uri, maintenance.retention_hours(max(kept or 0, maintenance.MIN_RETENTION_DAYS)))
                dt_ = DeltaTable(uri)
                dt_.optimize.compact()
                durable.sync_commits(uri, version + 1, dt_.version())
        except LeaseBusy:  # silent-ok: another writer is compacting it right now, which is all this round needed
            _log.debug("The %s table is being compacted by another writer; skipped this round", table)
        except Exception as exc:  # noqa: BLE001 - only slower reads until the next round
            _log.warning("Couldn't compact the %s table: %s", table, describe(exc))

    def _remove_unwritten(self, lakehouse: str, schema: str, table: str, before: set[str],
                          read_version: int | None) -> dict[str, Any]:
        """Under the table's compaction lock: a compaction (the Maintain page's Optimize, a notebook's OPTIMIZE)
        doesn't take the table's write lease, and the files it has written but not yet committed, or committed
        after the version was checked here, look just like this write's. While one runs, nothing is removed."""
        try:
            with maintenance.compaction_lock(self.uri(lakehouse, schema, table), wait=0):
                return super()._remove_unwritten(lakehouse, schema, table, before, read_version)
        except LeaseBusy:
            return {"removed": 0, "note": "the table was being compacted meanwhile, so the files this write left are "
                                          "left for VACUUM"}

    def compaction_lease(self, lakehouse: str, schema: str, table: str, wait: float) -> Any:
        """Held around every compaction of a table on this PC (the meta tables now and then, Optimize
        on the Maintain page), by any process. Two compactions of one table at once each commit,
        neither refused as a conflict, and the rows they rewrote are then in the table twice. Appends
        meanwhile are safe, so this is a lease of its own, not the table's write lease. Waits up to
        ``wait`` seconds, then raises LeaseBusy."""
        leases = Leases(LocalBackend(self.root / "_leases"), owner="KratosForge compaction", ttl=120, wait=wait)
        return leases.hold("compact/" + table_key(lakehouse, schema, table))

    def _committed(self, uri: str, table: DeltaTable) -> int:
        """On this PC, each commit is also flushed to disk (durable.py) before the write returns."""
        version = super()._committed(uri, table)
        durable.sync_commits(uri, version, version)
        return version

    def _data_files(self, lakehouse: str, schema: str, table: str) -> set[str]:
        root = Path(self.uri(lakehouse, schema, table))
        if not root.is_dir():
            return set()
        return {p.relative_to(root).as_posix() for p in root.rglob("*")
                if p.is_file() and p.relative_to(root).parts[0] != "_delta_log"}

    def _delete_data_files(self, lakehouse: str, schema: str, table: str, paths: list[str]) -> None:
        root = Path(self.uri(lakehouse, schema, table))
        for rel in paths:
            (root / rel).unlink(missing_ok=True)

    def files_dir(self, lakehouse: str) -> Path:
        if lakehouse == LANDING_LAKEHOUSE and self.landing is not None:
            return self.landing / "Files"
        return self.root / lakehouse / "Files"

    def list_files(self, lakehouse: str, pattern: str) -> list[dict[str, Any]]:
        root = self.files_dir(lakehouse)
        out = []
        for p in sorted(p for p in root.glob(pattern) if p.is_file()):
            st = p.stat()
            out.append({"path": p.relative_to(root).as_posix(), "size": st.st_size,
                        "modified": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).isoformat()})
        return out

    def fetch_files(self, lakehouse: str, entries: list[dict[str, Any]]) -> list[Path]:
        root = self.files_dir(lakehouse)
        return [root / e["path"] for e in entries]


class OneLakeStore(Store):
    """Delta tables in an environment's workspace: one lakehouse per layer, addressed by GUID."""

    def __init__(self, env: str, workspace_id: str, lakehouse_ids: dict[str, str],
                 storage_token: Callable[[], str], cache_dir: Path, files: FileStore | None = None,
                 lakehouse_workspaces: dict[str, str] | None = None):
        self.env = env
        self.workspace_id = workspace_id
        self.lakehouse_ids = lakehouse_ids
        # A layer can live in another workspace (its designation's): lakehouse name -> workspace id.
        self.lakehouse_workspaces = dict(lakehouse_workspaces or {})
        self._token = storage_token
        self.cache_dir = Path(cache_dir)
        self._files = files or FileStore(storage_token)

    def _lakehouse_id(self, lakehouse: str) -> str:
        if lakehouse not in self.lakehouse_ids:
            how = "run Dev to create it" if self.env == "dev" else "promote to create it"
            raise NotSetUp(f"{lakehouse} doesn't exist in the {self.env} workspace yet; {how}")
        return self.lakehouse_ids[lakehouse]

    def workspace_of(self, lakehouse: str) -> str:
        return self.lakehouse_workspaces.get(lakehouse) or self.workspace_id

    def landing_lakehouse(self, zone: dict[str, Any]) -> str:
        """A zone's lakehouse in the central landing workspace, the same one for every environment."""
        name = zone.get("lakehouse_name") or LANDING_LAKEHOUSE
        if not zone.get("lakehouse_id") or not zone.get("workspace_id"):
            raise LookupError(f"the landing zone {zone.get('name') or zone.get('id')} has no lakehouse yet: "
                              "a platform admin sets it up in Platform > Set up > Landing zone")
        self.lakehouse_ids[name] = zone["lakehouse_id"]
        self.lakehouse_workspaces[name] = zone["workspace_id"]
        return name

    def uri(self, lakehouse: str, schema: str, table: str) -> str:
        """A table's address. Every read and write here opens an address from this, so each is checked
        against the workspaces kept in Fabric (keep_in_fabric) here, and options() needn't be."""
        uri = TableRef(self.workspace_of(lakehouse), self._lakehouse_id(lakehouse), schema, table).uri
        keep_in_fabric.check(uri, "read or write a metadata framework table on this PC")
        return uri

    def options(self) -> dict[str, str]:
        return options_for_checked(self._token())

    def list_files(self, lakehouse: str, pattern: str) -> list[dict[str, Any]]:
        lh = self._lakehouse_id(lakehouse)
        directory, _, name_pattern = f"Files/{pattern.strip('/')}".rpartition("/")
        out = [{"path": entry["path"].removeprefix("Files/"), "size": entry["size"], "modified": entry["modified"]}
               for entry in self._files.list(self.workspace_of(lakehouse), lh, directory)
               if not entry["is_dir"] and fnmatch.fnmatch(entry["name"], name_pattern)]
        return sorted(out, key=lambda e: e["path"])

    def fetch_files(self, lakehouse: str, entries: list[dict[str, Any]]) -> list[Path]:
        """Downloads each file to the cache. OneLake tells Orders.csv from orders.csv but Windows doesn't,
        so a file whose path differs from an earlier one only in case goes under its own folder
        (``Files (2)``, ...): otherwise it would replace the first, which would then be read twice."""
        lh, ws = self._lakehouse_id(lakehouse), self.workspace_of(lakehouse)
        seen: dict[str, int] = {}
        out = []
        for e in entries:
            n = seen[e["path"].casefold()] = seen.get(e["path"].casefold(), 0) + 1
            folder = "Files" if n == 1 else f"Files ({n})"
            out.append(self._files.download(ws, lh, f"Files/{e['path']}",
                                            self.cache_dir / self.env / lakehouse / folder / e["path"]))
        return out


_COMMIT_FILE = re.compile(r"(\d{20})\.json")


def _latest_commit(log: Path) -> int:
    """The newest version in a local table's _delta_log folder, by its commit file names; -1 for none."""
    try:
        names = os.listdir(log)
    except OSError:  # no table yet, or the folder can't be listed: no commit seen
        return -1
    return max((int(m.group(1)) for n in names if (m := _COMMIT_FILE.fullmatch(n))), default=-1)
