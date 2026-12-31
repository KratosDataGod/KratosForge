"""Runs entities: the generic steps every table goes through, with custom code at fixed points.

    read -> contract -> surrogate keys -> clean -> derive -> hook after_clean -> custom step -> lookups
         -> hook before_write -> output contract -> checks (gate 2) -> write -> log

The engine is the only code that writes a managed table. Custom code receives rows and
returns rows; it can read only the tables it declared and cannot write anything.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import socket
import time
import uuid
from collections.abc import Iterator
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, cast

import polars as pl

if TYPE_CHECKING:
    import pyarrow as pa  # annotations only; loads import it where they need it

from .. import disk_full, jsonfile, keep_in_fabric, retrying
from ..leases import LeaseBusy
from . import batches as batches_mod
from . import drift as drift_mod
from . import keys as keys_mod
from . import preflight
from .project import (
    sql_expr,
    SYSTEM_COLUMNS,
    Entity,
    GateError,
    Project,
    entity_makes,
    impact,
    load_python,
    parse_lookback,
    renamed,
    run_order,
    validate,
)
from .store import LANDING_LAKEHOUSE, META_LAKEHOUSE, META_SCHEMAS, LocalStore, Store, lazy, open_table, read_table_uri

# A write that loses a Delta commit race re-reads the table and merges again, this many times.
WRITE_ATTEMPTS = 3
# Tries for a meta write after the table commit (watermark, run log, quarantine). It never makes the
# table be written again: the rows are already in.
AFTER_COMMIT_ATTEMPTS = 3
# Commit metadata naming one after-commit append, so a retry can tell the append already committed.
APPEND_KEY = "fabric_desktop_append"
_log = logging.getLogger(__name__)
# A run's run-log row is appended after it lets go of the table's lock, so its last commit can be
# seconds old with the row still on its way. Only a commit older than this, well past any lease's
# life and the few retries of that append, counts as a run that stopped before it was recorded.
UNLOGGED_AFTER = dt.timedelta(minutes=15)
OUT_OF_MEMORY_ADVICE = ("Close other apps and run it again, or read it in batches (batch_by under [load]) "
                        "or run it in Fabric.")


def _out_of_memory(exc: BaseException) -> bool:
    """True for an allocation that failed in Python or Arrow (pyarrow's ArrowMemoryError is a
    MemoryError), or Polars' and DuckDB's own words for it, anywhere in ``exc``'s chain."""
    seen: list[BaseException] = []
    cur: BaseException | None = exc
    while cur is not None and cur not in seen and len(seen) < 20:
        seen.append(cur)
        text = str(cur).lower()
        if isinstance(cur, MemoryError) or "memory allocation of" in text or (
                "out of memory" in text and not disk_full.is_spill_full(text)):  # a full temp drive is disk
            return True
        cur = cur.__cause__ or cur.__context__
    return False


_LOG_TABLE = re.compile(r"/Tables/([^/?#\s]+)/([^/?#\s]+)/_delta_log/")


def _commit_dropped_message(exc: BaseException, entity_table: str) -> str:
    """What to say when the connection dropped while a Delta log entry was being written
    (retrying.log_commit_dropped): the table the log is in (the run's own, unless the error names another)."""
    found = _LOG_TABLE.search(str(exc))
    name = ".".join(found.groups()) if found else entity_table
    return (f"The connection to OneLake dropped while the commit to {name} was being written, so it may or may "
            "not have gone in. Look at the table's history before running this again, so an append isn't in "
            "the table twice.")


# What this app writes in a commit's metadata (new_run_id, Project.version, Project.fingerprint). Any
# writer to the table can set commit metadata, so a run is recorded from it only in these formats.
_RUN_ID = re.compile(r"r-\d{8}-\d{6}-[0-9a-f]{12}")
_VERSION = re.compile(r"[0-9a-f]{7}")
_LOGIC = re.compile(r"[0-9a-f]{8}")


def _ours(value: Any, form: re.Pattern[str]) -> str:
    """``value`` when it is a string in this app's ``form``, else ""."""
    return value if isinstance(value, str) and form.fullmatch(value) else ""
# Commit metadata listing the files a run read, so they count as loaded if its list wasn't saved.
FILES_KEY = "fabric_desktop_files"
# Most files listed there: above it the commit lists none (every history read parses the list).
FILES_IN_COMMIT = 5000

# Columns the quarantine adds to each held row: why, which run, when, and the row's own id.
QUARANTINE_COLUMNS = ["_check", "_run_id", "_loaded_at", "_qid"]
FAR_PAST = dt.date(1900, 1, 1)
# The Unknown member's date in a dimension that is the semantic model's date table ([model] date_column):
# Power BI refuses a date table with a blank date. It's day 0 of Excel and Power BI's date serials.
UNKNOWN_DATE = dt.date(1899, 12, 30)
FAR_FUTURE = dt.date(9999, 12, 31)
# [load] deletes = "soft": the columns that mark a row whose key the source no longer has. deleted_at
# is the run's start in UTC.
DELETED_AT_TYPE = pl.Datetime("us", "UTC")
# [load] deletes = "hard": the MERGE source column that flags a key to remove (never written).
_DELETE_FLAG = "__fd_delete"
_SIMPLE_TYPES: dict[str, pl.DataType] = {
    "string": pl.String(), "str": pl.String(), "int64": pl.Int64(), "bigint": pl.Int64(), "int32": pl.Int32(),
    "int": pl.Int32(), "float64": pl.Float64(), "double": pl.Float64(), "float32": pl.Float32(),
    "bool": pl.Boolean(), "boolean": pl.Boolean(), "date": pl.Date(),
    # Fabric reads Delta timestamps as UTC; naive timestamps would need a newer Delta writer version.
    "datetime": pl.Datetime("us", "UTC"), "timestamp": pl.Datetime("us", "UTC"),
}


def _scd2_effective(versions: pl.LazyFrame, incoming: pl.DataFrame, e: Entity) -> pl.DataFrame:
    """The incoming rows a Type 2 merge would act on: new keys, keys whose tracked columns changed,
    and keys with a non-null Type 1 value that differs from any of their versions (scd2_merge copies
    it onto every version). Reads only the key, tracked and Type 1 columns."""
    scd = e.spec["scd"]
    bk, tracked = e.keys, list(scd["tracked"])
    type1 = [c for c in scd.get("type1", []) if c in incoming.columns]
    keys = incoming.select(bk).unique().drop_nulls()
    have = versions.select(bk + ["is_current"] + tracked + type1).join(keys.lazy(), on=bk, how="semi").collect()
    current = have.filter(pl.col("is_current")).select(bk + tracked).with_columns(pl.lit(True).alias("__known"))
    j = incoming.with_row_index("__r").join(current, on=bk, how="left", suffix="__c")
    same = pl.all_horizontal([pl.col(c).eq_missing(pl.col(f"{c}__c")) for c in tracked])
    keep = set(j.filter(pl.col("__known").is_null() | ~same)["__r"].to_list())
    if type1:
        t1 = incoming.with_row_index("__r").select(["__r"] + bk + type1).join(
            have.select(bk + type1), on=bk, how="inner", suffix="__v")
        differs = pl.any_horizontal([pl.col(c).is_not_null() & ~pl.col(c).eq_missing(pl.col(f"{c}__v")) for c in type1])
        keep |= set(t1.filter(differs)["__r"].to_list())
    return incoming.with_row_index("__r").filter(pl.col("__r").is_in(list(keep))).drop("__r")


def _type_changes(df: pl.DataFrame, have: pl.Schema) -> str:
    """Why a MERGE can't be used: a column whose type differs from the table's ('' if none)."""
    changed = [f"{c} {have[c]} to {t}" for c, t in df.schema.items() if c in have and have[c] != t]
    return f"rewrote the table because column types changed ({', '.join(changed)})" if changed else ""


def _fill(value: bool, n: int) -> pl.Series:
    return pl.Series([value] * n, dtype=pl.Boolean)


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


class CheckStop(Exception):
    pass


def type_change_refused(entity: str, changes: list[str]) -> CheckStop:
    """The stop for column types that would narrow or change kind ("qty int64 to int32"), worded the
    same for a batched load and an unbatched one."""
    return CheckStop(f"schema change refused: {'; '.join(changes)} would narrow a column's type or change its kind, "
                     "which breaks readers of the table. Nothing was written. Change the contract or the source "
                     f"back, or, to rewrite {entity} with the new types, add this line under [contract] in its "
                     "entity file: overwrite_schema = true (and take it out again after the run)")


class Abandoned(Exception):
    """Raised by a ``table_lock`` to stop a run without writing or recording the table: the work
    was handed to another worker (the agent's mailbox takeover), which runs it instead."""


class NothingNew(Exception):
    """The source has nothing this run hasn't loaded already (every file is loaded)."""


class DecisionNeeded(Exception):
    def __init__(self, message: str, options: list[str]):
        super().__init__(message)
        self.options = options


def polars_type(name: str) -> pl.DataType:
    name = name.strip().lower()
    m = re.fullmatch(r"decimal\((\d+),\s*(\d+)\)", name)
    if m:
        return pl.Decimal(int(m.group(1)), int(m.group(2)))
    if name not in _SIMPLE_TYPES:
        raise ValueError(f"unknown column type {name!r}")
    return _SIMPLE_TYPES[name]


def _stop_if_unreadable(before: pl.DataFrame, after: pl.DataFrame, keys: list[str], to: str) -> None:
    """[load] deletes: a source key that can't be read as the key's type would turn null and look gone
    from the source, so its row would be deleted. Stop instead."""
    for k in keys:
        bad = before.filter(before[k].is_not_null() & after[k].is_null())
        if bad.height:
            raise CheckStop(f"load deletes: {plural(bad.height, 'source key')} in {k} couldn't be read as {to} "
                            f"(for example {bad[k][0]!r}), so they would look gone from the source. Nothing was "
                            "written and no deletes were applied; check the source's key column")


def _cast(df: pl.DataFrame, col: str, dtype: pl.DataType) -> pl.Expr:
    src = df.schema[col]
    if src == dtype:
        return pl.col(col)
    if src == pl.String and dtype == pl.Date:
        return pl.col(col).str.strip_chars().str.to_date(strict=False)
    if src == pl.String and isinstance(dtype, pl.Datetime):
        return pl.col(col).str.strip_chars().str.to_datetime(strict=False, time_zone="UTC").cast(dtype)
    if isinstance(src, pl.Datetime) and isinstance(dtype, pl.Datetime) and src.time_zone is None:
        return pl.col(col).dt.replace_time_zone("UTC").cast(dtype)
    if src == pl.String and dtype == pl.Boolean:
        lower = pl.col(col).str.strip_chars().str.to_lowercase()
        return (pl.when(lower.is_in(["true", "1", "yes", "y"])).then(True)
                .when(lower.is_in(["false", "0", "no", "n"])).then(False).otherwise(None))
    if src == pl.String and dtype.is_numeric():
        return pl.col(col).str.strip_chars().cast(dtype, strict=False)
    return pl.col(col).cast(dtype, strict=False)


def _wm_literal(value: str, dtype: pl.DataType) -> Any:
    s = pl.Series([value])
    if dtype == pl.Date:
        return s.str.to_date().item()
    if isinstance(dtype, pl.Datetime):
        return s.str.to_datetime(time_zone="UTC").cast(dtype).item()
    return s.cast(dtype).item()


def _wm_text(value: Any) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _wm_minus(e: Entity, value: Any, dtype: pl.DataType) -> Any:
    """The watermark moved back by the entity's [load] lookback (unchanged without one): a duration
    for a date or datetime watermark, a number for a numeric one. A date goes back whole days, rounded
    up, so "2 hours" reads the watermark's own day again."""
    lookback = parse_lookback(e.spec.get("load", {}).get("lookback"))
    if not lookback:
        return value
    when = dtype == pl.Date or isinstance(dtype, pl.Datetime)
    if isinstance(lookback, dt.timedelta) and when:
        if dtype == pl.Date:  # date - timedelta(hours=2) is the same date: round up to whole days
            return value - dt.timedelta(days=-(-lookback // dt.timedelta(days=1)))
        return value - lookback
    if isinstance(lookback, int) and dtype.is_numeric():
        return value - lookback
    want = "a duration such as \"2 hours\"" if when else "a whole number" if dtype.is_numeric() else None
    raise CheckStop(f"load lookback {lookback if isinstance(lookback, int) else e.spec['load']['lookback']!r} "
                    f"doesn't fit the watermark's type ({dtype}): "
                    + (f"use {want}" if want else "a lookback needs a date, datetime or number watermark"))


@dataclass
class Step:
    name: str
    rows: int
    seconds: float
    detail: str = ""


@dataclass
class RunResult:
    run_id: str
    entity: str
    status: str  # ok | failed | needs_decision | skipped
    steps: list[Step] = field(default_factory=list)
    rows_read: int = 0
    rows_written: int = 0
    quarantined: int = 0
    delta_version: int | None = None
    message: str = ""
    options: list[str] = field(default_factory=list)
    # A failure another try may fix (network, throttling, a table busy with another writer).
    retryable: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = self.__dict__ | {"steps": [s.__dict__ for s in self.steps]}
        return d


class HookContext:
    """What custom code receives as ``ctx``."""

    def __init__(self, engine: "Engine", entity: Entity):
        self._engine, self._entity = engine, entity
        self.run_id = engine.run_id
        self.load_date = engine.load_date
        self.env = engine.store.env
        self.params = dict(entity.spec.get("params", {}))
        self.notes: list[str] = []

    def read_table(self, name: str) -> pl.DataFrame:
        if name not in self._entity.code_reads():
            raise PermissionError(f"{self._entity.name} custom code read {name} without declaring it in reads")
        df = self._engine.read_entity(name)
        if df is None:
            raise LookupError(f"{name} has not been loaded in {self.env} yet")
        return df.drop([c for c in SYSTEM_COLUMNS if c in df.columns])

    def log(self, message: str) -> None:
        self.notes.append(str(message))


def new_run_id() -> str:
    """A run's id: when it started, to the second, then 48 random bits. Every entity run gets its own,
    and several start in the same second, so the random part has to be wide enough never to repeat:
    the run log, its run detail and the data-quality results are found by this id."""
    return f"r-{dt.datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:12]}"


class Engine:
    # Batch ids start with this; the Fabric runner uses "fabric-" so the app can tell where a run ran.
    batch_prefix = "b-"

    def __init__(self, project: Project, store: Store, load_date: dt.date | None = None,
                 keys_store: Store | None = None, source_options: Callable[[], dict[str, str] | None] | None = None,
                 table_lock: Callable[[Entity], AbstractContextManager[Any]] | None = None,
                 run_context: dict[str, Any] | None = None, link_table: Callable[[str], str] | None = None,
                 merge_writes: bool = True):
        self.project, self.store = project, store
        # Each table's own Delta features choice (delta_features), checked by every write to it.
        if project is not None and store is not None:  # some callers only want its helpers
            store.delta_policies = project.delta_policies()
            store.history_days = {l.lakehouse: l.retention_days for l in project.layers}
        # Incremental and replayed rows go into the table with a Delta MERGE (or an append), which
        # rewrites only the files they touch. False always reads the whole table and overwrites it,
        # as before 0.20; kept for comparison (examples/benchmark/large_tables.py).
        self.merge_writes = merge_writes
        # Before reading a Delta source, estimate the read from its log and stop a read that can't
        # fit in this machine's free memory (preflight.py). None for the free memory skips the check.
        self.available_memory: Callable[[], int | None] = preflight.available_memory
        # Where a link ([source] link = "alias") points in this environment: another team's table.
        self.link_table = link_table or self._no_links
        # Held for the whole of an entity's run, so no other writer (another agent, the app) can
        # read and overwrite the same table in between. The agent passes one; the app runs without.
        self.table_lock = table_lock or (lambda entity: nullcontext())
        # A note per run under way, on this PC (_mark_running): None keeps no notes (OneLake).
        self.running_dir: Path | None = store.root / "_running" if isinstance(store, LocalStore) else None
        self._running: Path | None = None
        # Extra run_log fields: which worker, host and attempt ran it (the agent sets these).
        self.run_context = dict(run_context or {})
        # Storage options for a source table elsewhere in OneLake ([source] table = "abfss://...").
        self.source_options = source_options or store.options
        self.keys_store = keys_store or store  # where LH_Keys lives: the environment's Keys workspace
        self.load_date = load_date or dt.date.today()
        self.run_id = ""
        self._evolved: list[str] = []
        self._replay_rows: pl.DataFrame | None = None
        self._held: list[pl.DataFrame] | None = None  # during a replay, rows that fail again wait here
        # Rows quarantined during a run, written only once the table commit has succeeded: a run that
        # writes nothing quarantines nothing, so its retry doesn't quarantine the same rows twice.
        self._pending_quarantine: list[tuple[Entity, pl.DataFrame]] = []
        # Rows per batch for [load] batch_by; None works it out from free memory (batches.py).
        self.batch_rows: int | None = None
        # During a batched load, the values unique checks have seen in earlier batches.
        self._seen: dict[str, pl.Series] | None = None
        # The run's start in UTC: what deleted_at says for a row a soft-delete run marks.
        self.run_at = dt.datetime.now(dt.timezone.utc)
        # [load] lookback: the saved watermark this run read back from, which the new one never goes below.
        self._wm_floor: str | None = None
        # [load] deletes: every key the source has, read once per run (None until read).
        self._src_keys: pl.DataFrame | None = None

    def _no_links(self, alias: str) -> str:
        raise CheckStop(f"link {alias} can't be resolved here: connect a platform, or pin its location for "
                        f"{self.store.env} in metadata/links/{alias}.toml")

    # ---- reading managed tables

    def lakehouse(self, entity: Entity) -> str:
        return self.project.layer(entity.layer).lakehouse

    def landing_lakehouse(self, pattern: str) -> str:
        """Where a [source] landing pattern's files are: with central landing (Preview), the lakehouse
        of its source's zone, the same for every environment; else this environment's LH_Landing.
        A zone Dev and Test don't read stops the entity there."""
        source = pattern.strip("/").split("/")[0]
        find = getattr(self.store, "landing_zone", None)
        try:
            zone = find(source) if find else None
        except Exception as exc:  # noqa: BLE001 - any catalog problem stops the entity with its reason
            raise CheckStop(f"the landing zones couldn't be read from the platform's catalog ({exc})") from exc
        if zone is None:
            return LANDING_LAKEHOUSE
        if self.store.env in ("dev", "test") and zone.get("devtest") != "read":
            kind = "secure zone" if zone.get("secure") else "zone"
            raise CheckStop(f"{source} is in the {kind} {zone.get('name') or zone.get('id')}, which Dev and Test don't read")
        try:
            return self.store.landing_lakehouse(zone)
        except LookupError as exc:
            raise CheckStop(str(exc)) from exc

    def read_entity(self, name: str) -> pl.DataFrame | None:
        e = self.project.entities[name]
        return self.store.read(self.lakehouse(e), e.schema, e.table)

    def read_source_table(self, uri: str) -> pl.DataFrame | None:
        """An existing Delta table the entity loads from: an adopted lakehouse table, read as it is."""
        return read_table_uri(uri, self._uri_options(uri))

    def _uri_options(self, uri: str) -> dict[str, str] | None:
        """The storage options for a source address: the one place a source's options are made, so every
        source read (a table, a link or an adopted table) is checked against Keep in Fabric first."""
        keep_in_fabric.check(uri, "read a source table for the metadata framework on this PC")
        return self.source_options() if uri.startswith(("abfss://", "https://")) else None

    # ---- batches

    def run_many(self, names: list[str] | None = None, backfill: str | None = None) -> list[RunResult]:
        order = run_order(self.project)
        targets = order if names is None else [n for n in order if n in set(names)]
        batch = self.batch_prefix + uuid.uuid4().hex[:8]
        blocked: set[str] = set()
        results = []
        for n in targets:
            upstream = [r for r in self.project.entities[n].reads() if r in blocked]
            if upstream:
                results.append(RunResult("", n, "skipped", message=f"skipped because {', '.join(upstream)} did not finish"))
                blocked.add(n)
                continue
            res = self.run(n, backfill=backfill, batch_id=batch)
            if res.status != "ok":
                blocked.add(n)
            results.append(res)
        return results

    def replay(self, name: str, rows: pl.DataFrame) -> tuple[RunResult, pl.DataFrame | None]:
        """Run quarantined rows (as text, perhaps fixed by hand) through the output contract, derive,
        the checks and the write. Returns the run and the rows that failed again, to keep in quarantine;
        nothing is held back from a run that didn't write."""
        self._replay_rows, self._held = rows, []
        try:
            res = self.run(name, backfill="replay")
            held = pl.concat(self._held, how="diagonal_relaxed") if self._held else None
        finally:
            self._replay_rows, self._held = None, None
        return res, held

    def backfill(self, name: str) -> list[RunResult]:
        """Rebuild an entity and everything downstream of it, in dependency order."""
        return self.run_many([name, *impact(self.project, name)], backfill="full")

    # ---- one entity

    def check_deployed(self) -> None:
        if self.store.env == "dev":
            return
        deps = self.store.meta_where("deployments", pl.col("env") == self.store.env)
        deployed = deps["version"][-1] if deps.height else None
        if deployed != self.project.version:
            raise GateError("promote", [(f"{self.store.env} is on metadata {deployed or 'nothing yet'}, and this "
                                        f"project is {self.project.version}. Promote it first.")])

    def run(self, name: str, backfill: str | None = None, batch_id: str = "") -> RunResult:
        try:
            return self._run(name, backfill, batch_id)
        finally:
            self._unmark_running()

    def _run(self, name: str, backfill: str | None, batch_id: str) -> RunResult:
        errors = validate(self.project, self.load_date)
        if errors:
            raise GateError("save", errors)
        self.check_deployed()
        if name not in self.project.entities:
            raise KeyError(f"no entity named {name}")
        self.project.purge_code()
        self.run_id = new_run_id()
        e = self.project.entities[name]
        res = RunResult(self.run_id, name, "ok")
        started = time.perf_counter()
        self.run_at = dt.datetime.now(dt.timezone.utc)
        started_at = self.run_at.isoformat(timespec="microseconds")
        self._wm_floor, self._src_keys = None, None
        self._dq: list[dict[str, Any]] = []
        self._schema_from: pl.Schema | None = None  # the table's schema before this run's commit
        self._files_read: tuple[str, list[dict[str, Any]]] | None = None
        self._files_recovered: list[dict[str, Any]] = []
        self._pending_quarantine = []
        unsaved = ""  # the schema history's note, if it couldn't be saved: kept whatever the run's message becomes
        synced = ""  # commits a file sync client set aside: kept whatever the run's message becomes
        try:
            with self.table_lock(e):
                self._record_unlogged(e, res)
                synced = self._sync_note(e, res)
                self._record_stopped(e, res)
                self._mark_running(e, started_at, backfill, batch_id)
                self._schema_from = self._table_schema(e)  # what this run's commit changes goes in the schema history
                try:
                    if backfill == "migrate":
                        self._migrate(e, res)
                    if not (self._batched_applies(e, backfill) and self._run_batched(e, res, backfill)):
                        df = self._replayed(e, res) if backfill == "replay" else self._transform(e, res, backfill)
                        df, _ = self._checks(e, df, res)
                        self._write(e, df, res, backfill)
                    self._flush_quarantine(res)
                    self._record_files(e, res)
                finally:
                    # Still under the lock, so the next run of this entity reads this run's schema version
                    # and numbers its own after it. The lock is held through _after_commit's few short retries
                    # on a slow meta lakehouse; it never raises.
                    if res.delta_version is not None and not self._after_commit(
                            res, "the schema history", (META_LAKEHOUSE, "meta", "schema_history"),
                            lambda m: self.store.meta_append("schema_history", self._schema_rows(e, res), metadata=m)):
                        unsaved = res.steps[-1].detail
        except Abandoned:
            raise  # nothing was written; the worker that has the work now records its own run
        except NothingNew as ex:  # nothing to do is a successful run
            res.steps.append(Step("read", 0, 0.0, str(ex)))
            # Files found only in a commit's metadata are saved now. This is after the table lock, so two
            # runs may both save them: harmless, as the list is read as a set.
            self._record_files(e, res)
        except DecisionNeeded as ex:
            res.status, res.message, res.options = "needs_decision", str(ex), ex.options
            return res
        except CheckStop as ex:
            res.status, res.message = "failed", str(ex)
        except Exception as ex:  # noqa: BLE001 - custom code and source errors are reported, not raised
            from ..retrying import is_retryable
            res.status, res.message, res.retryable = "failed", f"{type(ex).__name__}: {ex}", is_retryable(ex)
            if isinstance(ex, LeaseBusy):  # another run or notebook is writing the table: its own words say so
                res.message = str(ex)
            if disk_full.is_disk_full(ex):  # delta-rs words it as a parse or copy error; say what it is
                res.steps.append(Step("error", 0, 0.0, res.message[:2000]))
                res.message = disk_full.message(
                    self._local_path((self.lakehouse(e), e.schema, e.table)),
                    "The table was not changed." if res.delta_version is None else "")
            elif retrying.log_commit_dropped(ex):  # object_store's words; and the run mustn't be rerun blind
                res.steps.append(Step("error", 0, 0.0, res.message[:2000]))
                res.message = _commit_dropped_message(ex, f"{e.schema}.{e.table}")
            elif _out_of_memory(ex):  # a bare "MemoryError: " says nothing the user can act on
                res.steps.append(Step("error", 0, 0.0, res.message[:2000]))
                res.message = " ".join(part for part in (
                    "This PC ran out of memory during the run.",
                    "The table was not changed." if res.delta_version is None else "",
                    OUT_OF_MEMORY_ADVICE) if part)
        finally:
            self._pending_quarantine = []  # a run that didn't commit quarantines nothing
            if unsaved and unsaved not in res.message:  # a failure after the commit replaced the message
                res.message = f"{res.message}; {unsaved}" if res.message else unsaved
            if synced and synced not in res.message:
                res.message = f"{res.message}; {synced}" if res.message else synced
        seconds = round(time.perf_counter() - started, 3)
        log = [{
            "run_id": self.run_id, "batch_id": batch_id, "entity": name, "env": self.store.env,
            "status": res.status, "metadata": self.project.version, "logic": self.project.fingerprint(e),
            "load_date": self.load_date.isoformat(), "started_at": started_at, "seconds": seconds,
            "rows_read": res.rows_read, "rows_written": res.rows_written, "quarantined": res.quarantined,
            "delta_version": res.delta_version, "backfill": backfill or "", "message": res.message,
            "steps": json.dumps([s.__dict__ for s in res.steps])} | self.run_context]
        # The run's records, after its commit: if they can't be saved the run's result still stands
        # (raising here would lose it, and a caller retrying would write the table again).
        for table, rows in (("run_log", log), ("dq_results", self._dq)):
            if rows:
                def append(m: dict[str, str], t: str = table, r: list[dict[str, Any]] = rows) -> None:
                    self.store.meta_append(t, r, metadata=m)
                self._after_commit(res, f"the {table.replace('_', ' ')}", (META_LAKEHOUSE, "meta", table), append)
        return res

    def _mark_running(self, e: Entity, started_at: str, backfill: str | None, batch_id: str) -> None:
        """Leave a note that this run is under way, removed when it ends (run). A run that runs out of
        memory takes the engine with it, with no exception to catch, so the note is all that is left
        of it; the next run of the table records it (_record_stopped). Never fails the run."""
        if self.running_dir is None:
            return
        from ..schedule_service import process_identity
        note = {"run_id": self.run_id, "entity": e.name, "started_at": started_at, "pid": os.getpid(),
                "pc": socket.gethostname(),  # not "host": run_context may carry its own
                "identity": process_identity(os.getpid()), "load_date": self.load_date.isoformat(),
                "backfill": backfill or "", "batch_id": batch_id} | self.run_context
        path = self.running_dir / f"{self.run_id}.json"
        try:
            jsonfile.write_text(path, json.dumps(note))  # a note read half-written would be skipped
            self._running = path
        except OSError as exc:
            _log.warning("Couldn't note that run %s is under way: %s", self.run_id, exc)

    def _unmark_running(self) -> None:
        path, self._running = self._running, None
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                _log.warning("Couldn't remove the note for run %s: %s", path.stem, exc)

    def _record_stopped(self, e: Entity, res: RunResult) -> None:
        """Record, as failed, a run of ``e`` whose process ended before it did: the app closed, the
        engine was restarted, the PC shut down, or it ran out of memory, which ends the engine at once
        (Rust aborts when an allocation fails, and the OS kills a process past its memory). Called under the table's lock. A run that committed is
        left to _record_unlogged; one already in the run log needs nothing. Never fails the run."""
        if self.running_dir is None or not self.running_dir.is_dir():
            return
        from ..schedule_service import _pid_alive
        for path in sorted(self.running_dir.glob("r-*.json")):
            try:
                note = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(note, dict) or note.get("entity") != e.name or note.get("run_id") == self.run_id:
                    continue
                run = str(note.get("run_id", ""))
                if note.get("pc") != socket.gethostname():
                    continue  # another PC's run, in a synced folder: its PID means nothing here
                if note.get("pid") == os.getpid() or _pid_alive(note.get("pid"), note.get("identity")):
                    continue  # its process is still running (or may be): not stopped
                if not _RUN_ID.fullmatch(run):
                    path.unlink(missing_ok=True)
                    continue
                history = self.store.history(self.lakehouse(e), e.schema, e.table, 20) \
                    if self.store.exists(self.lakehouse(e), e.schema, e.table) else []
                committed = any(c.get("fabric_desktop_run_id") == run for c in history)
                logged = self.store.meta_where("run_log", (pl.col("entity") == e.name) & (pl.col("run_id") == run))
            except Exception as exc:  # noqa: BLE001 - only the earlier run's record is missed; this run goes on
                _log.warning("Couldn't check %s for a run that stopped: %s", path.name, exc)
                continue
            if committed or logged.height:  # committed: _record_unlogged records it; logged: nothing to do
                path.unlink(missing_ok=True)
                continue
            self._stopped_leftovers(e, run, note, res)
            message = ("Stopped: the engine ended during this run (the app closed, the engine was restarted, "
                       "the PC shut down, or it ran out of memory), so nothing was written to the table. "
                       f"Run it again. Recorded by run {self.run_id}.")
            def text(key: str, note: dict[str, Any] = note) -> str:
                return str(note.get(key, ""))[:200]
            row = {"run_id": run, "batch_id": text("batch_id"), "entity": e.name,
                   "env": self.store.env, "status": "failed", "metadata": self.project.version,
                   "logic": self.project.fingerprint(e), "load_date": text("load_date"),
                   "started_at": text("started_at"), "seconds": None, "rows_read": None,
                   "rows_written": None, "quarantined": None, "delta_version": None,
                   "backfill": text("backfill"), "message": message, "steps": "[]"}
            row |= {k: v if v is None or isinstance(v, int) else text(k) for k, v in note.items()
                    if k in self.run_context}
            def append(m: dict[str, str], r: dict[str, Any] = row) -> None:
                self.store.meta_append("run_log", [r], metadata=m)
            if self._after_commit(res, "the record of a run that stopped", (META_LAKEHOUSE, "meta", "run_log"),
                                  append):
                res.steps.append(Step("record", 0, 0.0, f"recorded run {run}, which stopped before it "
                                                        "wrote anything"))
                path.unlink(missing_ok=True)

    def _stopped_leftovers(self, e: Entity, run: str, note: dict[str, Any], res: RunResult) -> None:
        """The files run ``run`` left in ``e``'s table when its process ended mid-write (PB-067), as a dry
        run: they are counted on this run's steps, and nothing is deleted. Only on this PC, and only under
        this run's lease on the table, so no other metadata run is writing it. That lease doesn't stop
        compaction or a notebook or SQL write to the table, so the list is reported, never deleted from
        (maintenance.stopped_run_leftovers says what counts). Never fails the run."""
        from .. import maintenance
        from ..leases import holding, table_key
        lh = self.lakehouse(e)
        if not isinstance(self.store, LocalStore) or not holding(table_key(lh, e.schema, e.table)):
            return
        t0 = time.perf_counter()
        try:
            since = dt.datetime.fromisoformat(str(note.get("started_at"))).timestamp()
            found = maintenance.stopped_run_leftovers(self.store.uri(lh, e.schema, e.table), since)
        except Exception as exc:  # noqa: BLE001 - only the dry run is missed; Compact still finds them later
            _log.warning("Couldn't look for the files run %s left in %s: %s", run, e.name, exc)
            res.steps.append(Step("clean up", 0, 0.0, f"couldn't look for the files run {run} left "
                                                      f"({type(exc).__name__}): Compact finds them later"))
            return
        if found["refused"]:
            res.steps.append(Step("clean up", 0, round(time.perf_counter() - t0, 3),
                                  f"run {run} stopped mid-write; {found['refused']}"))
            return
        n = len(found["files"])
        if not n:
            return
        res.steps.append(Step("clean up", n, round(time.perf_counter() - t0, 3),
                              f"dry run: run {run} stopped mid-write and left {n} file{'' if n == 1 else 's'} "
                              f"({found['bytes'] / 1024 / 1024:.1f} MB) that no version of the table names; "
                              "nothing was removed"))

    def _record_unlogged(self, e: Entity, res: RunResult) -> None:
        """Record the last run that committed to ``e``'s table but has no run-log row: it stopped between
        its commit and that row (the app was closed, the PC switched off). Its rows are in the table and
        carry its run id, so without this they name a run the Runs page has never heard of. Called under
        the table's lock, so no other run of this table is between its commit and its row unless it let
        go of the lock UNLOGGED_AFTER ago. Never fails the run: this is only its record."""
        try:
            lh = self.lakehouse(e)
            history = self.store.history(lh, e.schema, e.table, 20)  # newest first
            run = next((c.get("fabric_desktop_run_id") for c in history if c.get("fabric_desktop_run_id")), None)
            if not _ours(run, _RUN_ID):
                return  # not a run id this app made: no run of ours to record
            commits = [c for c in history if c.get("fabric_desktop_run_id") == run]
            newest = commits[0]
            age = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromtimestamp(
                int(newest.get("timestamp", 0)) / 1000, dt.timezone.utc)
            if age < UNLOGGED_AFTER:
                return
            logged = self.store.meta_where("run_log", (pl.col("entity") == e.name) & (pl.col("run_id") == run))
            if logged.height:
                return
            version = int(newest["version"])
            rows, _ = self.store.read_where(lh, e.schema, e.table, pl.col("_run_id") == run,
                                            ["_run_id", "_loaded_at"], version)
            first = dt.datetime.fromtimestamp(int(commits[-1].get("timestamp", 0)) / 1000, dt.timezone.utc)
            loaded: Any = rows["_loaded_at"][0] if rows is not None and rows.height else None
            note = (f"Stopped after its commit (Delta version {version}) and before it was recorded; "
                    f"recorded from the table's history by run {self.run_id}")
            row = {"run_id": run, "batch_id": "", "entity": e.name, "env": self.store.env, "status": "ok",
                   "metadata": _ours(newest.get("fabric_desktop_metadata"), _VERSION),
                   "logic": _ours(newest.get("fabric_desktop_logic"), _LOGIC),
                   "load_date": loaded.isoformat() if isinstance(loaded, dt.date) else str(loaded or ""),
                   "started_at": first.isoformat(timespec="microseconds"), "seconds": None,
                   "rows_read": None, "rows_written": rows.height if rows is not None else None, "quarantined": None,
                   "delta_version": version, "backfill": "", "message": note, "steps": "[]"}
        except Exception as exc:  # noqa: BLE001 - only the earlier run's record is missed; this run goes on
            _log.warning("Couldn't check %s for a run that stopped before it was recorded: %s", e.name, exc)
            return
        if self._after_commit(res, "the record of a run that stopped", (META_LAKEHOUSE, "meta", "run_log"),
                              lambda m: self.store.meta_append("run_log", [row], metadata=m)):
            res.steps.append(Step("record", 0, 0.0, f"recorded run {run}, which stopped after its commit "
                                                    f"(Delta version {version}) and before it was recorded"))

    def _after_commit(self, res: RunResult, what: str, where: tuple[str, str, str],
                      write: Callable[[dict[str, str]], None]) -> bool:
        """An append that follows the table commit: tried a few times, and on failure noted on the
        run instead of raised. Never a reason to write the table again.

        ``write`` appends to the table at ``where`` (lakehouse, schema, table) with the commit
        metadata it is given. That metadata names this one append, so before trying again it looks
        for a commit carrying it: an attempt that committed and then failed (a lost response, a read
        after the commit that failed) is not appended a second time."""
        token = f"{self.run_id}:{uuid.uuid4().hex[:8]}"
        try:
            since = self.store.version(*where)
        except Exception:  # noqa: BLE001 - unknown: the check below then reads the whole history
            since = None
        tried = [0]

        def once() -> None:
            tried[0] += 1
            if tried[0] > 1 and self.store.has_commit(*where, APPEND_KEY, token, since):
                return  # the last attempt committed before it failed
            write({APPEND_KEY: token})

        try:
            retrying.retry_call(once, lambda exc: True, AFTER_COMMIT_ATTEMPTS, lambda n: 0.2 * n, time.sleep)
            return True
        except Exception as exc:  # noqa: BLE001 - the table is committed whatever happens here
            if disk_full.is_disk_full(exc):
                free = disk_full.free_space(self._local_path(where))
                note = (f"couldn't save {what}, as the disk is full{f' ({free})' if free else ''}. The table's "
                        "write stands; free some space before the next run")
            else:
                note = f"couldn't save {what} ({type(exc).__name__}: {exc})"
            res.steps.append(Step("record", 0, 0.0, note))
            res.message = f"{res.message}; {note}" if res.message else note
            return False

    def _sync_note(self, e: Entity, res: RunResult) -> str:
        """Say so when another PC's write to this table, or its run record, was lost to a file sync
        conflict (store.sync_conflicts): the project's folder is synced and two PCs wrote it at once.
        The run goes ahead (it can't bring the lost commit back); the note stays on every run until
        the set-aside file is deleted."""
        if not isinstance(self.store, LocalStore):
            return ""
        lh = self.lakehouse(e)
        notes = []
        for (lakehouse, schema, table), what in (((lh, e.schema, e.table), "this table"),
                                                  ((META_LAKEHOUSE, "meta", "run_log"), "the run log")):
            lost = self.store.sync_conflicts(lakehouse, schema, table)
            if lost:
                files = ", ".join(name for _, name in lost[:3]) + (f" and {len(lost) - 3} more" if len(lost) > 3 else "")
                notes.append(f"another PC's write to {what} was lost: two PCs wrote it at once in a synced folder "
                             f"(OneDrive or similar), and the sync kept one and set the other aside as {files} in "
                             f"{self.store.uri(lakehouse, schema, table)}{os.sep}_delta_log")
        if not notes:
            return ""
        note = ("; ".join(notes) + ". Run this project on one PC only, check the table and backfill it if rows are "
                "missing, then delete the set-aside files to clear this note")
        res.steps.append(Step("sync", 0, 0.0, note))
        return note

    def _local_path(self, where: tuple[str, str, str]) -> str | None:
        """The folder of a table on this PC, for the free space a disk-full message names; None in OneLake."""
        return self.store.uri(*where) if isinstance(self.store, LocalStore) else None

    def _flush_quarantine(self, res: RunResult) -> None:
        pending, self._pending_quarantine = self._pending_quarantine, []
        for e, rows in pending:
            where = (self.lakehouse(e), "quarantine", f"{e.schema}_{e.table}")

            def append(m: dict[str, str], w: tuple[str, str, str] = where, rows: pl.DataFrame = rows) -> None:
                self.store.write(*w, rows, mode="append", metadata=m)
            self._after_commit(res, f"{plural(rows.height, 'quarantined row')}", where, append)

    def _step(self, res: RunResult, name: str, t0: float, rows: int, detail: str = "") -> None:
        res.steps.append(Step(name, rows, round(time.perf_counter() - t0, 3), detail))

    def _last_ok(self, e: Entity) -> dict[str, Any] | None:
        log = self.store.meta_where("run_log", (pl.col("entity") == e.name) & (pl.col("status") == "ok"))
        return log.row(-1, named=True) if log.height else None

    def _watermark(self, e: Entity) -> str | None:
        w = self.store.meta_where("watermarks", pl.col("entity") == e.name)
        saved = w["value"][-1] if w.height else None
        # Each write also carries its watermark in the Delta commit. If the newest such commit's run
        # never saved its watermark (the save failed after the commit), that commit's value is the
        # real one: going by the saved one would load the same rows again.
        if not e.spec.get("load", {}).get("watermark"):
            return saved
        try:
            history = self.store.history(self.lakehouse(e), e.schema, e.table, 20)
        except Exception:  # noqa: BLE001 - no history to go by: the saved watermark is all there is
            return saved
        for commit in history:  # newest first
            value, run = commit.get("fabric_desktop_watermark"), commit.get("fabric_desktop_run_id")
            if value is not None and run:
                return saved if run in set(w["run_id"].to_list()) else value
        return saved

    # ---- steps before the checks

    def _read(self, e: Entity, res: RunResult, full: bool) -> pl.DataFrame:
        t0 = time.perf_counter()
        src = e.spec.get("source", {})
        if not src:
            df, detail = pl.DataFrame(), "no source: the custom step provides the rows"
        elif "files" in src or "landing" in src:
            pattern = src.get("landing") or src["files"]
            where = self.landing_lakehouse(pattern) if "landing" in src else self.lakehouse(e)
            try:
                listed = self.store.list_files(where, pattern)
            except LookupError as exc:
                if "landing" not in src:
                    raise
                raise CheckStop(f"there's no landing zone for {self.store.env} yet: create or join the platform in "
                                f"Platform > Settings ({exc})") from exc
            if not listed:
                raise CheckStop(f"no files match {pattern} in {where}/Files")
            todo, detail = listed, f"{plural(len(listed), 'file')}"
            if self._tracks_files(e):
                if not full:
                    done = self._loaded_files(e, where, res)
                    todo = [f for f in listed if (f["path"], f["size"], f["modified"]) not in done]
                    detail = f"{plural(len(todo), 'new file')} of {len(listed)}"
                    if not todo:
                        raise NothingNew(f"no new files: all {plural(len(listed), 'file')} matching {pattern} are loaded")
                self._files_read = (where, todo)  # a full rebuild has loaded every file too
            guard = e.spec.get("load", {}).get("memory_guard", True) is not False
            read, names = self.store.read_files(where, pattern, todo, before_read=self._files_fit if guard else None)
            if read is None:
                raise CheckStop(f"no files match {pattern} in {where}/Files")
            df = read
            if src.get("add_source_columns", True):
                df = df.with_columns(pl.lit(self.load_date).alias("_load_date")) if "_load_date" in e.columns else df
        else:
            lf, keep, est, detail = self._plan_read(e, full)
            if e.spec.get("load", {}).get("memory_guard", True) is not False:
                why = preflight.too_big(est, self.available_memory())
                if why:
                    raise CheckStop(why)
            df = lf.select(keep).collect()
        df, detail = self._renamed(src, df, detail)
        res.rows_read = df.height
        self._step(res, "read", t0, df.height, detail)
        return df

    def _files_fit(self, paths: list[Path]) -> None:
        """Stop before landing files are read when their Parquet files alone won't fit in free memory
        (preflight.files_too_big); a CSV or JSON file's size in memory can't be told, so it isn't checked."""
        est = preflight.parquet_estimate(paths)
        why = preflight.files_too_big(est, self.available_memory()) if est is not None else ""
        if why:
            raise CheckStop(why)

    @staticmethod
    def _renamed(src: dict[str, Any], df: pl.DataFrame, detail: str) -> tuple[pl.DataFrame, str]:
        renames = {k: v for k, v in src.get("rename", {}).items() if k in df.columns}
        if renames:  # columns the source renamed, mapped back to the names the contract uses
            df = df.rename(renames)
            detail += "; renamed " + ", ".join(f"{k} to {v}" for k, v in renames.items())
        return df, detail

    def _open_source(self, e: Entity) -> tuple[Any, str, dict[str, str] | None]:
        """A Delta source (table, link or entity): the table, its uri and storage options."""
        src = e.spec["source"]
        if "table" in src or "link" in src:
            uri = src["table"] if "table" in src else self.link_table(src["link"])
            options = self._uri_options(uri)
            table = open_table(uri, options)
            if table is None:
                what = f"link {src['link']}" if "link" in src else (src.get("from") or src["table"])
                raise CheckStop(f"the source table {what} doesn't exist")
        else:
            up = self.project.entities[src["entity"]]
            table, uri, options = self.store.table(self.lakehouse(up), up.schema, up.table)
            if table is None:
                raise CheckStop(f"{src['entity']} has not been loaded in {self.store.env} yet")
        return table, uri, options

    def _source_keys(self, e: Entity) -> pl.DataFrame:
        """Every key the source has now, as the table holds it: renamed, cast to the contract types
        and through the entity's clean rules on key columns. Reads only the key columns (and is_deleted,
        when the source has it)."""
        if self._src_keys is not None:
            return self._src_keys
        src = e.spec["source"]
        lf = lazy(*self._open_source(e))
        back = {v: k for k, v in (src.get("rename") or {}).items()}
        cols = [back.get(k, k) for k in e.keys]
        names = lf.collect_schema().names()
        missing = [c for c in cols if c not in names]
        if missing:
            raise CheckStop(f"load deletes: the source has no key column {', '.join(missing)}")
        schema = lf.collect_schema()
        if schema.get("is_deleted") == pl.Boolean and "deleted_at" in names and "is_deleted" not in cols:
            # A soft-delete source (a table written with deletes = "soft") keeps its deleted keys as rows marked
            # is_deleted; they are gone from it, and its watermark won't bring them here again.
            lf = lf.filter(~pl.col("is_deleted").fill_null(False))
        df = lf.select(cols).unique().collect(engine="streaming")
        df, _ = self._renamed(src, df, "")
        raw = df.select(e.keys).drop_nulls()
        df = raw.select([_cast(raw, k, polars_type(e.columns[k])).alias(k) for k in e.keys])
        rules = [r for r in e.spec.get("clean", []) if r.get("column") in e.keys and "dedupe_keep" not in r]
        if rules:
            df, _ = apply_clean(df, rules, e.keys)  # row for row: dedupe_keep is left out
        _stop_if_unreadable(raw, df, e.keys, "the contract type (or a clean rule blanks it)")
        self._src_keys = df.unique()
        return self._src_keys

    def _gone_keys(self, e: Entity, df: pl.DataFrame, backfill: str | None, res: RunResult) -> pl.DataFrame | None:
        """[load] deletes: the keys the table holds as live rows that the source no longer has. None
        when deletes don't apply to this run (not set, the first load, a rebuild or a replay)."""
        if e.mode != "incremental" or e.deletes not in ("soft", "hard") or backfill not in (None, "none"):
            return None
        target = self.store.scan(self.lakehouse(e), e.schema, e.table)
        if target is None:
            return None
        t0 = time.perf_counter()
        if "is_deleted" in target.collect_schema().names():
            target = target.filter(pl.col("is_deleted").is_null() | ~pl.col("is_deleted"))
        have = target.select(e.keys).unique().drop_nulls().collect(engine="streaming")
        source = self._source_keys(e)
        if not source.height and have.height:
            raise CheckStop(f"load deletes: the source has no live rows, so every row of {e.name} would be "
                            f"{'marked deleted' if e.deletes == 'soft' else 'removed'}. Nothing was written; "
                            "check the source")
        typed = source.select([pl.col(k).cast(have.schema[k], strict=False) for k in e.keys])
        _stop_if_unreadable(source, typed, e.keys, "the table's key type")
        gone = have.join(typed, on=e.keys, how="anti")
        if df.height and all(k in df.columns for k in e.keys):
            gone = gone.join(df.select([pl.col(k).cast(have.schema[k], strict=False) for k in e.keys]),
                             on=e.keys, how="anti")
        kind, limit = e.max_deletes
        allowed = int(limit * have.height) if kind == "share" else int(limit)
        if gone.height > allowed:
            said = f"{limit * 100:g}%" if kind == "share" else plural(int(limit), "key")
            raise CheckStop(f"load deletes: {plural(gone.height, 'key')} of {plural(have.height, 'live key')} in "
                            f"{e.name} {'is' if gone.height == 1 else 'are'} gone from the source, more than "
                            f"max_deletes allows ({said}). Nothing was "
                            "written. A source cut short looks like this: check it, and raise [load] max_deletes "
                            "if the deletes are real")
        what = "to mark deleted" if e.deletes == "soft" else "to remove"
        earlier = next((i for i, st in enumerate(res.steps) if st.name == "deletes"), None)
        self._step(res, "deletes", t0, gone.height,
                   f"compared {plural(source.height, 'source key')} with {plural(have.height, 'live key')} "
                   f"in the table: {plural(gone.height, 'key')} gone from the source {what}")
        if earlier is not None:  # a retry after a commit conflict compares again: its step replaces the first
            res.steps[earlier] = res.steps.pop()
        return gone

    def _tombstones(self, e: Entity, gone: pl.DataFrame) -> pl.DataFrame:
        """deletes = "soft": the table's rows for the gone keys, marked deleted as of this run."""
        lf = self.store.scan(self.lakehouse(e), e.schema, e.table)
        assert lf is not None  # the keys gone were read from this table
        rows = lf.join(gone.lazy(), on=e.keys, how="semi").collect(engine="streaming")
        return rows.with_columns(pl.lit(True).alias("is_deleted"),
                                 pl.lit(self.run_at).cast(DELETED_AT_TYPE).alias("deleted_at"),
                                 pl.lit(self.run_id).alias("_run_id"), pl.lit(self.load_date).alias("_loaded_at"))

    def _plan_read(self, e: Entity, full: bool) -> tuple[pl.LazyFrame, list[str], preflight.Estimate, str]:
        """A Delta source (table, link or entity) ready to read: the scan with its filter, the columns
        to read, the estimate from its log, and the read step's text so far."""
        src = e.spec["source"]
        table, uri, options = self._open_source(e)
        lf = lazy(table, uri, options)
        # The filter and the column list go into the scan, so only the files and columns this run
        # needs are read: an incremental run of a large table reads its new rows, not all of it.
        schema = dict(lf.collect_schema())
        names = list(schema)
        detail = "full"
        after = None
        wm_col = e.spec.get("load", {}).get("watermark")
        if e.mode == "incremental" and wm_col and not full:
            wm = self._watermark(e)
            # The watermark is a contract column, saved from the output; the source may call it something else.
            src_wm = {v: k for k, v in (src.get("rename") or {}).items()}.get(wm_col, wm_col)
            if wm is not None and src_wm in names:
                saved = _wm_literal(wm, schema[src_wm])
                # A lookback reads again the rows just before the watermark, so late rows land; the
                # MERGE on the key makes the rows already loaded replace themselves.
                after = (src_wm, _wm_minus(e, saved, schema[src_wm]))
                lf = lf.filter(pl.col(src_wm) > after[1])
                detail = f"incremental, {wm_col} after {wm}"
                if after[1] != saved:
                    self._wm_floor = wm
                    detail = (f"incremental, {wm_col} after {_wm_text(after[1])} "
                              f"(the watermark {wm} less the lookback {e.spec['load']['lookback']})")
        keep = self._source_columns(e, names)
        total = len([c for c in names if c not in SYSTEM_COLUMNS])
        if len(keep) < total:
            detail += f"; read {plural(len(keep), 'column')} of {total}"
        est = preflight.estimate(table, keep, schema, after)
        detail += f"; {est.text()}"
        return lf, keep, est, detail

    def preflight(self, name: str, backfill: str | None = None) -> dict[str, Any]:
        """What running ``name`` would read, without reading it: for the run dialog."""
        e = self.project.entities[name]
        src = e.spec.get("source", {})
        if not any(k in src for k in ("table", "link", "entity")):
            return {"entity": name, "estimate": None, "note": "only Delta sources (tables, links, entities) are estimated"}
        _, _, est, detail = self._plan_read(e, backfill == "full")
        free = self.available_memory()
        guard = e.spec.get("load", {}).get("memory_guard", True) is not False
        if self._batched_applies(e, backfill):
            col = e.spec["load"]["batch_by"]
            return {"entity": name, "estimate": est.to_dict(), "detail": detail, "free_memory_bytes": free,
                    "stop": "", "guard": guard, "batch_by": col,
                    "note": f"read in batches by {col}: memory is needed per batch, and the largest batch is "
                            "checked against free memory when the run starts"}
        return {"entity": name, "estimate": est.to_dict(), "detail": detail, "free_memory_bytes": free,
                "stop": preflight.too_big(est, free) if guard else "", "guard": guard}

    # ---- full loads in batches ([load] batch_by, batches.py)

    def _batched_applies(self, e: Entity, backfill: str | None) -> bool:
        """Whether this run replaces the table from a Delta source in batches: a full load, or an
        incremental entity's first load or full rebuild, with [load] batch_by set."""
        if not e.spec.get("load", {}).get("batch_by") or backfill in ("replay", "migrate"):
            return False
        src = e.spec.get("source", {})
        if not any(k in src for k in ("table", "link", "entity")) or "custom" in e.spec.get("step", {}):
            return False
        if e.mode == "full" or (e.mode == "incremental" and backfill == "full"):
            return True
        return e.mode == "incremental" and not self.store.exists(self.lakehouse(e), e.schema, e.table)

    def _run_batched(self, e: Entity, res: RunResult, backfill: str | None) -> bool:
        """Read, transform, check and write the source one batch at a time, replacing the table in
        one Delta commit. False when the source is empty or fits in one batch: the ordinary path
        handles that, without the batched path's extra copy."""
        import queue
        import threading

        import pyarrow as pa

        self._before_read(e, backfill)
        t0 = time.perf_counter()
        src, load = e.spec["source"], e.spec["load"]
        col = load["batch_by"]
        src_col = {v: k for k, v in (src.get("rename") or {}).items()}.get(col, col)
        lf, keep, est, detail = self._plan_read(e, True)
        if src_col not in keep:
            raise CheckStop(f"batch_by {col}: the source has no column {src_col}")
        counts = lf.group_by(src_col).len().collect(engine="streaming")
        if not int(counts["len"].sum()):
            return False
        free = self.available_memory()
        plan = batches_mod.plan(counts, src_col, self.batch_rows or batches_mod.batch_rows(est, free))
        if len(plan) == 1:
            return False
        biggest = max(plan, key=lambda b: b.rows)
        if load.get("memory_guard", True) is not False:
            part = est.part(biggest.rows)
            if preflight.too_big(part, free):
                raise CheckStop(f"batch_by {col}: the batch {biggest.text()} alone holds {biggest.rows:,} rows, about "
                                f"{preflight.mb(int(part.memory_bytes * preflight.HEADROOM))} with the steps after "
                                f"the read, but this machine has {preflight.mb(free or 0)} free. Batch by a column "
                                "with more values, run it in Fabric, or set memory_guard = false under [load] to try anyway")
        self._step(res, "plan batches", t0, int(counts["len"].sum()),
                   f"{detail}; {batches_mod.count(len(plan))} by {col}, the largest {biggest.rows:,} rows")
        lh = self.lakehouse(e)
        read_version = self.store.version(lh, e.schema, e.table)
        rebuild = e.mode == "incremental" and read_version is not None
        wm_col = load.get("watermark")
        metadata = {"fabric_desktop_run_id": self.run_id, "fabric_desktop_metadata": self.project.version,
                    "fabric_desktop_logic": self.project.fingerprint(e)}
        state: dict[str, Any] = {"written": 0, "kept": 0, "wm": None, "keys": []}
        mark = len(res.steps)
        stamp = [pl.lit(self.run_id).alias("_run_id"), pl.lit(self.load_date).alias("_loaded_at")]
        if e.soft_deletes:  # every row the source has is live
            stamp += [pl.lit(False).alias("is_deleted"), pl.lit(None, dtype=DELETED_AT_TYPE).alias("deleted_at")]

        def tables() -> Iterator[pa.Table]:
            for b in plan:
                tb = time.perf_counter()
                df = lf.filter(b.expr(src_col)).select(keep).collect(engine="streaming")
                df, _ = self._renamed(src, df, "")
                res.rows_read += df.height
                self._step(res, "read", tb, df.height)
                df, _ = self._checks(e, self._steps(e, df, res), res)
                state["written"] += df.height
                if wm_col and wm_col in df.columns and df.height:
                    top = df[wm_col].max()
                    state["wm"] = top if state["wm"] is None or (top is not None and top > state["wm"]) else state["wm"]
                if rebuild and e.keys:
                    state["keys"].append(df.select(e.keys))
                yield df.with_columns(stamp).to_arrow()
                del df  # not held while the next batch is read
            if rebuild and e.keys:  # rows the table has whose keys the source no longer has stay, as before
                old = self.store.scan(lh, e.schema, e.table, read_version)
                assert old is not None  # read_version is this table's
                seen = pl.concat(state["keys"]).unique()
                old_counts = old.group_by(col).len().collect(engine="streaming")
                for b in batches_mod.plan(old_counts, col, self.batch_rows or batches_mod.batch_rows(est, free)):
                    kept = old.filter(b.expr(col)).join(seen.lazy(), on=e.keys, how="anti").collect(engine="streaming")
                    state["kept"] += kept.height
                    yield kept.to_arrow()

        # The batches are worked out on a thread of their own and handed to the Delta writer one at a
        # time: the writer pulls rows from inside delta-rs, where the steps (which read and write Delta
        # tables themselves) can't run. The next batch is started only when the writer asks for it, so
        # one batch is in memory at a time, plus what the writer still holds of the one before.
        handoff: queue.Queue[Any] = queue.Queue(maxsize=1)
        wanted = threading.Semaphore(0)
        stop, done = threading.Event(), object()

        def put(item: Any) -> bool:
            while not stop.is_set():
                try:
                    handoff.put(item, timeout=0.2)
                    return True
                except queue.Full:
                    continue
            return False

        def asked() -> bool:
            while not stop.is_set():
                if wanted.acquire(timeout=0.2):
                    return True
            return False

        def produce() -> None:
            try:
                batches = tables()
                while (t := next(batches, done)) is not done:
                    if not put(t):
                        return
                    t = None
                    if not asked():
                        return
                put(done)
            except BaseException as ex:  # noqa: BLE001 - a check that stops, an error in a hook: the commit never happens
                put(ex)

        def take() -> Any:
            item = handoff.get()
            if isinstance(item, BaseException):
                failure.append(item)
                raise item
            return item

        failure: list[BaseException] = []
        self._seen = {}
        worker = threading.Thread(target=produce, name=f"batches {e.name}", daemon=True)
        worker.start()
        try:
            first = take()
            before = None
            if read_version is not None:
                at_version = self.store.scan(lh, e.schema, e.table, read_version)
                assert at_version is not None  # read_version is this table's
                before = at_version.collect_schema()
            schema, kept_types = _first_batch_schema(e, first, before)
            self._refuse_type_changes(e, before, cast(pl.DataFrame, pl.from_arrow(schema.empty_table())).schema)

            def fit(t: pa.Table) -> pa.Table:  # every batch in the first one's columns and types
                for name, old in kept_types.items():
                    # A column the first batch left empty took the table's type. A later batch with
                    # values of another kind is the change an unbatched load refuses: refuse it too.
                    col_ = t.column(name) if name in t.column_names else None
                    if col_ is None or col_.null_count == t.num_rows:
                        continue
                    new_ = cast(pl.DataFrame, pl.from_arrow(t.select([name]).slice(0, 0))).schema[name]
                    if new_ != old and not (name not in e.columns and drift_mod.widens(new_, old)):
                        stop_ = type_change_refused(
                            e.name, [f"{name} {drift_mod.type_text(old)} to {drift_mod.type_text(new_)}"])
                        failure.append(stop_)
                        raise stop_
                cols = [t.column(f.name).cast(f.type) if f.name in t.column_names else pa.nulls(t.num_rows, f.type)
                        for f in schema]
                return pa.Table.from_arrays(cols, schema=schema)

            def record_batches() -> Iterator[pa.RecordBatch]:
                item = first
                while item is not done:
                    # Small record batches: delta-rs holds each one until written, so one per batch
                    # would double the peak.
                    yield from fit(item).to_batches(max_chunksize=131_072)
                    item = None  # let go of the batch before the next one is worked out
                    wanted.release()
                    item = take()

            tw = time.perf_counter()
            try:
                version = self.store.write_stream(lh, e.schema, e.table, pa.RecordBatchReader.from_batches(
                    schema, record_batches()), metadata=metadata, read_version=read_version)
            except Exception:
                # Nothing was committed; the files the stream had written are removed (PB-067).
                cleanup = self.store.last_cleanup
                if cleanup:
                    self._step(res, "clean up", tw, cleanup["removed"], cleanup["note"])
                if failure:
                    raise failure[0] from None
                raise
        finally:
            stop.set()
            worker.join()
            self._seen = None
            self._fold(res, mark)
        if state["wm"] is not None:
            self._advance_watermark(e, pl.DataFrame({wm_col: [state["wm"]]}), backfill, res)
        res.rows_written, res.delta_version = state["written"], version
        total = state["written"] + state["kept"]
        info = (f"rebuilt: {state['written']} rows from the full source" if rebuild
                else f"replaced with {plural(state['written'], 'row')}")
        if state["kept"]:
            info += f", kept {plural(state['kept'], 'row')} whose keys the source doesn't have"
        self._step(res, "write", tw, total, f"{info} from {batches_mod.count(len(plan))}, in one Delta commit; "
                                            f"Delta version {version}")
        return True

    def _fold(self, res: RunResult, mark: int) -> None:
        """A batched load's per-batch steps and quality results, as one each."""
        res.steps[mark:] = [Step(*s) for s in batches_mod.fold_steps(res.steps[mark:])]
        failed: dict[tuple[str, str], int] = {}
        for r in self._dq:
            failed[(r["check"], r["action"])] = failed.get((r["check"], r["action"]), 0) + r["failed"]
        self._dq = [{"run_id": self.run_id, "entity": res.entity, "check": c, "failed": n, "action": a}
                    for (c, a), n in failed.items()]

    def _tracks_files(self, e: Entity) -> bool:
        """Incremental and dimension loads from files read only files they haven't loaded (a full
        backfill reads them all). Full loads, and ``[source] new_files_only = false``, read them all."""
        return e.mode in ("incremental", "scd1", "scd2") and e.spec.get("source", {}).get("new_files_only", True) is not False

    def _loaded_files(self, e: Entity, lakehouse: str, res: RunResult) -> set[tuple[str, int, str]]:
        m = self.store.meta_where("loaded_files", (pl.col("entity") == e.name) & (pl.col("lakehouse") == lakehouse))
        done = {(r["path"], r["size"], r["modified"]) for r in m.iter_rows(named=True)}
        # Each write also carries the files it read in its Delta commit. If the run never saved its
        # list (the save failed after the commit), those files are loaded all the same: going by the
        # saved list would load them again, and a load without keys would add their rows twice. Only
        # the last 20 commits are looked at, as for the watermark.
        try:
            history = self.store.history(self.lakehouse(e), e.schema, e.table, 20)
        except Exception as exc:  # noqa: BLE001 - no history to go by: the saved list is all there is
            res.steps.append(Step("files", 0, 0.0, f"couldn't read the table's history ({type(exc).__name__}: {exc}), "
                                                   "so only the saved list of loaded files is used"))
            return done
        saved = set(m["run_id"].to_list())
        for commit in history:
            run, files = commit.get("fabric_desktop_run_id"), _committed_files(commit, lakehouse)
            if not run or run in saved or not files:
                continue
            new = [f for f in files if (f["path"], f["size"], f["modified"]) not in done]
            done |= {(f["path"], f["size"], f["modified"]) for f in files}
            self._files_recovered += [{"entity": e.name, "lakehouse": lakehouse, "run_id": run} | f for f in new]
        return done

    def _files_metadata(self, res: RunResult) -> dict[str, str]:
        """The files this run read, for its table commit (see _loaded_files)."""
        if not self._files_read:
            return {}
        where, files = self._files_read
        if len(files) > FILES_IN_COMMIT:
            res.steps.append(Step("files", len(files), 0.0, f"too many files to list in the Delta commit (over "
                                                            f"{FILES_IN_COMMIT:,}): if the list of loaded files "
                                                            "can't be saved, the next run reads them again"))
            return {}
        listed = [[f["path"], f["size"], f["modified"]] for f in files]
        return {FILES_KEY: json.dumps({"lakehouse": where, "files": listed}, separators=(",", ":"))}

    def _record_files(self, e: Entity, res: RunResult) -> None:
        """After the table commit: the files this run read are loaded, and so are any a run committed
        without saving its list (saved under that run). If this fails, the next run finds them in
        the commit instead."""
        rows = list(self._files_recovered)
        if self._files_read:
            where, files = self._files_read
            rows += [{"entity": e.name, "lakehouse": where, "run_id": self.run_id, "path": f["path"],
                      "size": f["size"], "modified": f["modified"]} for f in files]
        if rows:
            self._after_commit(res, f"the list of {plural(len(rows), 'file')} read",
                               (META_LAKEHOUSE, "meta", "loaded_files"),
                               lambda m: self.store.meta_append("loaded_files", rows, metadata=m))

    def _expected_needed(self, e: Entity, columns: list[str]) -> tuple[set[str], set[str]]:
        """The source columns the contract expects, and those this entity uses."""
        own = set(e.columns) | set(e.derived) | set(e.hook_adds)
        src = e.spec.get("source", {})
        if "entity" in src:  # by the names [source] rename gives them, as the rows have them once read
            expected = set(renamed(entity_makes(self.project.entities[src["entity"]]), src.get("rename")))
        else:
            expected = own
        lookups = {c for lk in e.spec.get("lookup", []) for c in (lk.get("on"), lk.get("at")) if c}
        exprs = set()
        for d in e.spec.get("derive", []):
            exprs |= set(sql_expr(d["expr"]).meta.root_names())
        bks = {c for k in keys_mod.entity_keys(e) for c in k["business_key"]}
        needed = own | lookups | exprs | bks | (set(columns) if e.spec.get("step") else set())
        return expected, needed

    def _source_columns(self, e: Entity, columns: list[str]) -> list[str]:
        """The columns of a source table worth reading: never system columns, and from another entity
        only what this one uses, plus any column its contract doesn't know (drift is still seen)."""
        columns = [c for c in columns if c not in SYSTEM_COLUMNS]
        src = e.spec.get("source", {})
        if "entity" not in src or src.get("rename"):
            return columns
        expected, needed = self._expected_needed(e, columns)
        return [c for c in columns if c in needed or c not in expected]

    def _contract_in(self, e: Entity, df: pl.DataFrame, res: RunResult) -> pl.DataFrame:
        t0 = time.perf_counter()
        policy = e.spec.get("contract", {}).get("drift") or self.project.layer(e.layer).drift
        self._evolved = []
        src = e.spec.get("source", {})
        expected, needed = self._expected_needed(e, df.columns)
        new = [c for c in df.columns if c not in expected]
        if "entity" in src:
            df = df.select([c for c in df.columns if c in needed or c in new])
        missing = [c for c in e.columns if c not in df.columns and c not in e.derived and c not in e.hook_adds
                   and c not in e.mode_columns()] if not e.spec.get("step") and src else []
        if missing:
            raise CheckStop(f"schema drift: the source no longer has {', '.join(missing)}")
        detail = "no drift"
        if new and policy == "strict":
            raise CheckStop(f"schema drift: new columns {', '.join(new)} (layer {e.layer} does not allow new columns)")
        if new and policy == "evolve":
            self._evolved = new
            # The schema history records them once they are in the table, with the version that added them.
            detail = f"kept new columns {', '.join(new)}; add them to the contract to keep them for good"
        elif new:
            df = df.drop(new)
            detail = f"ignored new columns {', '.join(new)}"
        self._step(res, "contract", t0, df.height, detail)
        return df

    def _keys(self, e: Entity, df: pl.DataFrame, res: RunResult) -> pl.DataFrame:
        """Cell 1 of the template: MERGE new business keys into LH_Keys, then key every row."""
        if not keys_mod.entity_keys(e):
            return df
        t0 = time.perf_counter()
        df, details = keys_mod.assign(self.keys_store, self.project, e, df)
        self._step(res, "surrogate keys", t0, df.height, "; ".join(details))
        return df

    def _clean(self, e: Entity, df: pl.DataFrame, res: RunResult) -> pl.DataFrame:
        rules = e.spec.get("clean", [])
        if not rules:
            return df
        t0 = time.perf_counter()
        df, changed = apply_clean(df, rules, e.keys)
        self._step(res, "clean", t0, df.height, f"{plural(len(rules), 'rule')}, {plural(changed, 'value')} changed")
        return df

    def _call(self, e: Entity, ref: str, df: pl.DataFrame, ctx: HookContext, res: RunResult, label: str) -> pl.DataFrame:
        t0 = time.perf_counter()
        before = df.height
        out = load_python(ref)(df, ctx)
        if isinstance(out, pl.LazyFrame):
            out = out.collect()
        if not isinstance(out, pl.DataFrame):
            raise CheckStop(f"{label} {ref} must return a Polars DataFrame, not {type(out).__name__}")
        lost = [k for k in e.keys if k in df.columns and k not in out.columns]
        if lost:
            raise CheckStop(f"{label} {ref} dropped key columns {', '.join(lost)}")
        declared = set(df.columns) | set(e.columns) | set(e.hook_adds) | e.mode_columns() | set(self._evolved)
        if label == "custom step":
            declared |= {c for lk in e.spec.get("lookup", []) for c in (lk.get("on"), lk.get("at")) if c}
        extra = [c for c in out.columns if c not in declared]
        if extra:
            raise CheckStop(f"{label} {ref} added columns {', '.join(extra)} that are not in the contract")
        notes = f"; {'; '.join(ctx.notes)}" if ctx.notes else ""
        ctx.notes.clear()
        self._step(res, label, t0, out.height, f"{ref} ({out.height - before:+d} rows){notes}")
        return out

    def _lookup(self, df: pl.DataFrame, lk: dict[str, Any], res: RunResult) -> pl.DataFrame:
        t0 = time.perf_counter()
        dim_e = self.project.entities[lk["dim"]]
        scan = self.store.scan(self.lakehouse(dim_e), dim_e.schema, dim_e.table)
        if scan is None:
            raise CheckStop(f"{dim_e.name} has not been loaded in {self.store.env} yet")
        sk, on, at = lk["as"], lk["on"], lk.get("at")
        dim_sk = dim_e.surrogate_key
        assert dim_sk is not None  # a lookup's dim is a dimension, which project.py requires a surrogate key of
        history = "valid_from" in scan.collect_schema().names()
        if not history:
            at = None  # a Type 1 dimension has one row per key, so the fact date doesn't matter
        # Only the key columns of the dimension are read, however wide it is.
        dim = scan.select([on, dim_sk] + (["valid_from", "valid_to"] if history else [])).collect()
        d = dim.filter(pl.col(dim_sk) != -1).select([on, pl.col(dim_sk).alias("__sk")]
                                                   + (["valid_from", "valid_to"] if at else []))
        df = df.with_row_index("__r")
        j = df.select(["__r", on] + ([at] if at else [])).join(d, on=on, how="inner")
        if at:
            day = pl.col(at).cast(pl.Date) if df.schema[at] != pl.Date else pl.col(at)
            j = j.filter((day >= pl.col("valid_from")) & (day < pl.col("valid_to")))
        j = j.select("__r", "__sk").unique("__r", keep="first")
        out = df.join(j, on="__r", how="left").with_columns(pl.col("__sk").fill_null(-1).alias(sk))
        out = out.drop("__r", "__sk")
        unknown = int((out[sk] == -1).sum())
        self._step(res, f"lookup {dim_e.name}", t0, out.height, f"{plural(unknown, 'row')} to the Unknown member (-1)")
        return out

    def _transform(self, e: Entity, res: RunResult, backfill: str | None) -> pl.DataFrame:
        self._before_read(e, backfill)
        df = self._read(e, res, backfill == "full")
        return self._steps(e, df, res)

    def _before_read(self, e: Entity, backfill: str | None) -> None:
        """Decisions a run needs before it reads anything."""
        if e.mode == "scd2" and backfill != "migrate":
            existing = self.store.scan(self.lakehouse(e), e.schema, e.table)
            if existing is not None and "valid_from" not in existing.collect_schema().names():
                raise DecisionNeeded(f"{e.name} is a Type 1 table today. Migrating it to Type 2 keeps every "
                                     "surrogate key and starts each row's history at 1900-01-01.", ["migrate"])
        last = self._last_ok(e)
        changed = last is not None and last["logic"] != self.project.fingerprint(e) and backfill != "migrate"
        if changed and e.mode in ("incremental", "scd1", "scd2") and backfill is None:
            raise DecisionNeeded(
                f"{e.name}'s logic changed since its last run. Rows already loaded were built with the old logic.",
                ["none", "full"])

    def _steps(self, e: Entity, df: pl.DataFrame, res: RunResult) -> pl.DataFrame:
        """Every step from the input contract to the output contract, on rows already read."""
        df = self._contract_in(e, df, res)
        df = self._keys(e, df, res)
        df = self._clean(e, df, res)
        s = e.spec
        if s.get("derive"):
            t0 = time.perf_counter()
            for d in s["derive"]:
                df = df.with_columns(sql_expr(d["expr"]).alias(d["column"]))
            self._step(res, "derive", t0, df.height, ", ".join(e.derived))
        ctx = HookContext(self, e)
        if "after_clean" in s.get("hooks", {}):
            df = self._call(e, s["hooks"]["after_clean"], df, ctx, res, "hook after_clean")
        if "custom" in s.get("step", {}):
            df = self._call(e, s["step"]["custom"], df, ctx, res, "custom step")
        for lk in s.get("lookup", []):
            df = self._lookup(df, lk, res)
        if "before_write" in s.get("hooks", {}):
            df = self._call(e, s["hooks"]["before_write"], df, ctx, res, "hook before_write")
        return self._contract_out(e, df, res)

    def _replayed(self, e: Entity, res: RunResult) -> pl.DataFrame:
        """Quarantined rows back to contract types, with derived columns worked out again from any fixes."""
        t0 = time.perf_counter()
        rows = self._replay_rows
        assert rows is not None  # replay() sets them for its run
        df = rows.drop([c for c in QUARANTINE_COLUMNS if c in rows.columns])
        res.rows_read = df.height
        self._step(res, "read", t0, df.height, f"{plural(df.height, 'quarantined row')} to replay")
        self._evolved = []
        df = self._contract_out(e, df, res)
        redone = []
        t0 = time.perf_counter()
        for d in e.spec.get("derive", []):
            expr = sql_expr(d["expr"])
            if all(c in df.columns for c in expr.meta.root_names()):
                df = df.with_columns(expr.alias(d["column"]))
                redone.append(d["column"])
        if redone:
            self._step(res, "derive", t0, df.height, ", ".join(redone))
            df = self._contract_out(e, df, res)
        return df

    def _contract_out(self, e: Entity, df: pl.DataFrame, res: RunResult) -> pl.DataFrame:
        """Shape and types exactly as the contract says; rows that can't be cast go to quarantine."""
        want = [c for c in e.columns if c not in e.mode_columns() or c in df.columns]
        missing = [c for c in want if c not in df.columns]
        if missing:
            raise CheckStop(f"output is missing contract columns {', '.join(missing)}")
        df = df.select(want + self._evolved)
        casts, failed = [], pl.lit(False)
        for c in want:
            dtype = polars_type(e.columns[c])
            expr = _cast(df, c, dtype)
            casts.append(expr.alias(c))
            failed = failed | (pl.col(c).is_not_null() & expr.is_null())
        flagged = df.with_columns(failed.alias("__bad"))
        n_bad = int(flagged["__bad"].sum())
        df = flagged.with_columns(casts)
        if n_bad:
            self._dq.append({"run_id": self.run_id, "entity": e.name, "check": "contract types",
                             "failed": n_bad, "action": "quarantine"})
            self._quarantine(e, flagged.filter(pl.col("__bad")).drop("__bad"), "contract types")
            res.quarantined += n_bad
        return df.filter(~pl.col("__bad")).drop("__bad")

    # ---- gate 2: on write

    def _checks(self, e: Entity, df: pl.DataFrame, res: RunResult) -> tuple[pl.DataFrame, int]:
        t0 = time.perf_counter()
        bad_total = _fill(False, df.height)
        reasons = pl.Series([""] * df.height, dtype=pl.String)
        ran = 0
        for c in e.spec.get("check", []):
            col = c.get("column")
            name = c.get("name") or col or "check"
            if c.get("not_null") or c.get("unique"):
                bad = _fill(False, df.height)
                if c.get("not_null"):
                    bad = bad | df[col].is_null()
                if c.get("unique"):
                    bad = bad | (df[col].is_duplicated() & df[col].is_not_null())
                    if self._seen is not None:  # a batched load: values earlier batches wrote count too
                        seen = self._seen.get(col)
                        if seen is not None:
                            bad = bad | (df[col].is_in(seen.implode()) & df[col].is_not_null())
                        self._seen[col] = pl.concat([seen, df[col].drop_nulls()]) if seen is not None \
                            else df[col].drop_nulls()
            elif "exists_in" in c:
                tgt, ref_col = c["exists_in"].rsplit(".", 1)
                ref_e = self.project.entities[tgt]
                ref_scan = self.store.scan(self.lakehouse(ref_e), ref_e.schema, ref_e.table)
                ref = ref_scan.select(ref_col).collect() if ref_scan is not None else None
                bad = (~df[col].is_in(ref[ref_col].implode()) & df[col].is_not_null()) if ref is not None \
                    else _fill(True, df.height)
            elif "accepted_values" in c:
                bad = ~df[col].is_in(pl.Series(c["accepted_values"]).implode()) & df[col].is_not_null()
            elif "range" in c:
                lo, hi = c["range"].get("min"), c["range"].get("max")
                bad = _fill(False, df.height)
                if lo is not None:
                    bad = bad | (df[col] < lo).fill_null(False)
                if hi is not None:
                    bad = bad | (df[col] > hi).fill_null(False)
            elif "expr" in c:
                bad = ~df.select(sql_expr(c["expr"]).fill_null(False)).to_series()
            elif "python" in c:
                out = load_python(c["python"])(df, HookContext(self, e))
                bad = ~(out if isinstance(out, pl.Series) else df.select(out).to_series()).fill_null(False)
            else:
                continue
            ran += 1
            n = int(bad.sum())
            on_fail = c.get("on_fail", "stop")
            self._dq.append({"run_id": self.run_id, "entity": e.name, "check": name, "failed": n, "action": on_fail})
            if n and on_fail == "stop":
                raise CheckStop(f"check {name} failed on {n} row{'s' if n != 1 else ''}, so nothing was written")
            if on_fail == "quarantine":
                reasons = pl.select(pl.when(bad & (reasons == "")).then(pl.lit(name)).otherwise(reasons)).to_series()
                bad_total = bad_total | bad
        n_bad = int(bad_total.sum())
        if n_bad:
            self._quarantine(e, df.filter(bad_total).with_columns(reasons.filter(bad_total).alias("_check")), None)
        res.quarantined += n_bad
        self._step(res, "checks", t0, df.height - n_bad, f"{plural(ran, 'check')}, {plural(n_bad, 'row')} quarantined")
        return df.filter(~bad_total), n_bad

    def _quarantine(self, e: Entity, rows: pl.DataFrame, check: str | None) -> None:
        if check is not None:
            rows = rows.with_columns(pl.lit(check).alias("_check"))
        rows = rows.select([pl.col(c).cast(pl.String) for c in rows.columns]).with_columns(
            pl.lit(self.run_id).alias("_run_id"), pl.lit(self.load_date).alias("_loaded_at"),
            pl.Series("_qid", [uuid.uuid4().hex[:12] for _ in range(rows.height)], dtype=pl.String))
        if self._held is not None:
            self._held.append(rows)
            return
        self._pending_quarantine.append((e, rows))

    # ---- write

    def _write(self, e: Entity, df: pl.DataFrame, res: RunResult, backfill: str | None) -> None:
        from deltalake.exceptions import CommitFailedError

        # Another writer committed first: merge again against the table as it is now. Only the table
        # commit is retried here; what follows it (below) can't make the rows go in twice.
        committed = retrying.retry_call(lambda: self._write_once(e, df, res, backfill),
                                        lambda exc: isinstance(exc, CommitFailedError), WRITE_ATTEMPTS,
                                        lambda n: 0.5 * n, time.sleep)
        if committed:
            self._advance_watermark(e, df, backfill, res)

    def _table_schema(self, e: Entity, version: int | None = None) -> pl.Schema | None:
        if version is not None:  # the version this run's write made: the store kept its schema
            kept = getattr(self.store, "written_schema", lambda *a: None)
            written = kept(self.lakehouse(e), e.schema, e.table, version)
            if written is not None:
                return written
        lf = self.store.scan(self.lakehouse(e), e.schema, e.table, version)
        return None if lf is None else lf.collect_schema()

    def _refuse_type_changes(self, e: Entity, before: pl.Schema | None, after: pl.Schema) -> None:
        """Delta's rule, as the notebook writer applies it: a rewrite may add columns and widen a
        column's type, but narrowing it or changing it to another kind needs overwriteSchema, here
        ``overwrite_schema = true`` under [contract]. Checked before anything is written."""
        if before is None or e.spec.get("contract", {}).get("overwrite_schema") is True:
            return
        refused = [c["detail"] for c in drift_mod.schema_changes(before, after) if c["change"] in ("narrowed", "retyped")]
        if refused:
            raise type_change_refused(e.name, refused)

    def _schema_rows(self, e: Entity, res: RunResult) -> list[dict[str, Any]]:
        """The schema history for this run's commit: each change it made to the table's schema, with
        the Delta version that made it and the entity's next schema version (one per commit)."""
        changes = drift_mod.schema_changes(self._schema_from, self._table_schema(e, res.delta_version))
        if not changes:
            return []
        # This entity's rows only: files whose statistics rule the entity out aren't read.
        seen, _ = self.store.read_where(META_LAKEHOUSE, "meta", "schema_history", pl.col("entity") == e.name)
        if seen is None:
            seen = pl.DataFrame(schema=META_SCHEMAS["schema_history"])
        if "schema_version" not in seen.columns:
            seen = seen.with_columns(schema_version=pl.lit(None, pl.Int64))
        # Rows from before schema versions were recorded have none: each of their runs counts as one, so
        # the numbering continues after them (and stays above any version that started again at 1).
        older = seen.filter(pl.col("schema_version").is_null())["run_id"].n_unique()
        top = cast(int | None, seen["schema_version"].max())
        return [{"entity": e.name, "run_id": self.run_id, "delta_version": res.delta_version,
                 "schema_version": max(older, int(top or 0)) + 1} | c for c in changes]

    def _merge_plan(self, e: Entity, df: pl.DataFrame, backfill: str | None) -> tuple[str, str]:
        """How the rows go in without rewriting the table: "upsert" (MERGE on the keys), "append", or
        "" with the reason the table has to be read and rewritten instead."""
        if not self.merge_writes:
            return "", ""
        if e.mode in ("scd1", "scd2"):
            return "", ""  # dimensions: see _write_dimension
        if not (backfill == "replay" or (e.mode == "incremental" and backfill != "full")):
            return "", ""  # a full load or a rebuild replaces the table anyway
        target = self.store.scan(self.lakehouse(e), e.schema, e.table)
        if target is None:
            return "", ""
        have = target.collect_schema()
        changed = _type_changes(df, have)
        if changed:
            return "", changed
        if e.soft_deletes and "is_deleted" not in have:
            # A MERGE would leave the rows already there with an empty is_deleted; the one rewrite marks them live.
            return "", "rewrote the table once to add is_deleted and deleted_at (deletes = \"soft\")"
        if not e.keys:
            return "append", ""
        if df.select(e.keys).is_duplicated().any():
            return "", f"rewrote the table because new rows repeat a key ({', '.join(e.keys)})"
        return "upsert", ""

    def _write_merged(self, e: Entity, df: pl.DataFrame, how: str, backfill: str | None,
                      metadata: dict[str, str], hard: pl.DataFrame | None = None) -> tuple[int, str]:
        """``hard``: keys whose rows the same MERGE removes ([load] deletes = "hard")."""
        lh = self.lakehouse(e)
        scan = self.store.scan(lh, e.schema, e.table)
        assert scan is not None  # a merge writes to a table that exists
        have = scan.collect_schema()
        # A column the table has and the rows don't is null in them, as when the table was rewritten.
        df = df.with_columns([pl.lit(None, dtype=t).alias(c) for c, t in have.items() if c not in df.columns])
        what = "replayed" if backfill == "replay" else ("merged" if how == "upsert" else "appended")
        if how == "append":
            version = self.store.write(lh, e.schema, e.table, df, mode="append", metadata=metadata)
            return version, f"{what} {plural(df.height, 'row')} (Delta append, no files rewritten)"
        flag = None
        # Soft-delete marks ride along with the rows; the step names them on their own.
        rows = int((~df["is_deleted"]).sum()) if e.soft_deletes and "is_deleted" in df.columns else df.height
        if hard is not None and hard.height:
            flag = _DELETE_FLAG
            gone = hard.select([pl.col(k).cast(df.schema[k]) for k in e.keys])
            df = pl.concat([df.with_columns(pl.lit(False).alias(flag)), gone.with_columns(pl.lit(True).alias(flag))],
                           how="diagonal_relaxed")
        version, m = self.store.upsert(lh, e.schema, e.table, df, e.keys, metadata, delete_flag=flag)
        removed, added = m.get("num_target_files_removed", 0), m.get("num_target_files_added", 0)
        return version, (f"{what} {plural(rows, 'row')} on {', '.join(e.keys)}: "
                         f"{m.get('num_target_rows_updated', 0)} updated, {m.get('num_target_rows_inserted', 0)} new "
                         f"(Delta MERGE rewrote {plural(removed, 'file')}, added {added})")

    def _write_dimension(self, e: Entity, df: pl.DataFrame,
                         metadata: dict[str, str]) -> tuple[int | None, str, int] | str:
        """A Type 1 or Type 2 dimension without reading all of it.

        Only the versions of the business keys that arrived (and the Unknown member) are read,
        merged by the same scd1_merge/scd2_merge a full rewrite uses, checked, and written back with
        one MERGE on the surrogate key. A Type 2 key whose row would change nothing (same tracked
        values, no new Type 1 value) is left out first, so a full snapshot of a large dimension
        touches only what changed. Returns (version, detail, rows in the table), or the reason the
        whole table is read and rewritten instead ("" for no reason worth showing)."""
        lh, sk, bk = self.lakehouse(e), e.surrogate_key, e.keys
        # Everything below is worked out from one version, and the MERGE commits against it: a
        # writer that adds keys in between makes the commit fail, and _write runs it again.
        read_version = self.store.version(lh, e.schema, e.table)
        lf = self.store.scan(lh, e.schema, e.table, read_version)
        if lf is None or not sk or not bk:
            return ""
        have = lf.collect_schema()
        if sk not in have or any(c not in have for c in bk) or (e.mode == "scd2" and "is_current" not in have):
            return ""
        changed = _type_changes(df, have)
        if changed:
            return changed
        if df.select(bk).is_duplicated().any():
            return f"rewrote the table because new rows repeat a key ({', '.join(bk)})"
        if needs_unknown_date(lf, e):
            # The MERGE never touches the Unknown member, so the one rewrite that gives it a date is a full one.
            return f"rewrote the table once to give the Unknown member the date {UNKNOWN_DATE}, for the model's date table"
        arrived = df.height
        near = lf  # range filters skip files by their statistics; semi joins keep exactly the keys asked for
        keys = df.select(bk).unique().drop_nulls()
        for c in bk:
            if keys.height and (keys[c].dtype.is_integer() or keys[c].dtype == pl.String):
                near = near.filter(pl.col(c).is_between(keys[c].min(), keys[c].max()))
        unchanged = 0
        total = self.store.count(lh, e.schema, e.table)
        if e.mode == "scd2":
            df = _scd2_effective(near, df, e)
            unchanged = arrived - df.height
            if not df.height:  # nothing would change: no commit at all
                return (self.store.version(lh, e.schema, e.table),
                        f"{plural(unchanged, 'row')} unchanged; nothing to write", total)
            keys = df.select(bk).unique().drop_nulls()
        subset = pl.concat([near.join(keys.lazy(), on=bk, how="semi").collect(),
                            lf.filter(pl.col(sk) == -1).collect()], how="diagonal_relaxed")
        if total and subset.height * 2 > total:
            return (f"rewrote the table because most of it changed ({plural(subset.height, 'row')} of {total} "
                    "belong to the keys that arrived)")
        top = lf.select(pl.col(sk).max()).collect().item()
        next_key = max(int(top or 0), 0) + 1
        if e.mode == "scd1":
            out, info = scd1_merge(subset, df, e, next_key)
        else:
            out, info = scd2_merge(subset, df, e, self.load_date, next_key)
            problems = scd2_invariants(out, sk, bk)
            if problems:
                raise CheckStop("Type 2 checks failed: " + "; ".join(problems))
            if unchanged:
                info += f", {plural(unchanged, 'row')} unchanged"
        # The Unknown member never changes here, so it stays out of the MERGE.
        out = out.filter(pl.col(sk) != -1)
        version, m = self.store.upsert(lh, e.schema, e.table, out, [sk], metadata, prune=bk,
                                       read_version=read_version, new_from=(sk, next_key))
        removed, added = m.get("num_target_files_removed", 0), m.get("num_target_files_added", 0)
        detail = (f"{info}; read {plural(subset.height, 'row')} of the table for "
                  f"{plural(keys.height, 'business key')} (Delta MERGE rewrote {plural(removed, 'file')}, added {added})")
        return version, detail, self.store.count(lh, e.schema, e.table)

    def _write_once(self, e: Entity, df: pl.DataFrame, res: RunResult, backfill: str | None) -> bool:
        """One attempt at the table commit; True when something was committed."""
        t0 = time.perf_counter()
        lh = self.lakehouse(e)
        gone = self._gone_keys(e, df, backfill, res)  # [load] deletes: keys the source no longer has
        n_gone = gone.height if gone is not None else 0
        if df.height == 0 and not n_gone and (e.mode in ("incremental", "scd1", "scd2") or backfill == "replay") \
                and self.store.exists(lh, e.schema, e.table):
            self._step(res, "write", t0, self.store.count(lh, e.schema, e.table), "nothing new to write")
            return False
        df = df.with_columns(pl.lit(self.run_id).alias("_run_id"), pl.lit(self.load_date).alias("_loaded_at"))
        metadata = {"fabric_desktop_run_id": self.run_id, "fabric_desktop_metadata": self.project.version,
                    "fabric_desktop_logic": self.project.fingerprint(e)}
        mark = self._new_watermark(e, df, backfill)
        if mark is not None:
            metadata["fabric_desktop_watermark"] = mark
        metadata |= self._files_metadata(res)
        # Before any merge: scd1_merge, scd2_merge and the relaxed concats below join the new rows to
        # the table's, and would fail on a change of kind, or quietly keep the old type, first.
        df = _fit_to_table(e, df, self._schema_from)
        self._refuse_type_changes(e, self._schema_from, df.schema)
        live = df.height
        deleted = ""
        if e.soft_deletes:
            # Every row the source has is live; a key it no longer has keeps its row, marked deleted.
            df = df.with_columns(pl.lit(False).alias("is_deleted"), pl.lit(None, dtype=DELETED_AT_TYPE).alias("deleted_at"))
            if gone is not None and n_gone:
                df = pl.concat([df, self._tombstones(e, gone)], how="diagonal_relaxed")
                deleted = f"; marked {plural(n_gone, 'row')} deleted (gone from the source)"
        elif n_gone:
            deleted = f"; removed {plural(n_gone, 'row')} deleted at the source"
        hard = gone if (n_gone and e.deletes == "hard") else None
        how, why = self._merge_plan(e, df, backfill)
        if how:
            version, info = self._write_merged(e, df, how, backfill, metadata, hard)
            res.rows_written, res.delta_version = live, version
            self._step(res, "write", t0, self.store.count(lh, e.schema, e.table),
                       f"{info}{deleted}; Delta version {version}")
            return True
        if e.mode in ("scd1", "scd2") and self.merge_writes:
            done = self._write_dimension(e, df, metadata)
            if isinstance(done, tuple):
                dim_version, info, rows = done
                res.rows_written, res.delta_version = df.height, dim_version
                self._step(res, "write", t0, rows, f"{info}; Delta version {dim_version}")
                return True
            why = done
        # The version read is the one the commit is made against: if another writer (the app, an
        # agent, a run in Fabric) commits in between, the commit fails and _write merges again.
        existing: pl.DataFrame | None = None
        if e.mode in ("scd1", "scd2", "incremental") or backfill == "replay":
            existing, read_version = self.store.read_at(lh, e.schema, e.table)
            before = None if existing is None else existing.schema
        else:
            # A plain replace keeps none of the table's rows: only its schema (for the type check below)
            # and the version the commit is made against are needed, so its rows aren't read into memory.
            before, read_version = self.store.schema_at(lh, e.schema, e.table)
        if e.mode == "scd1":
            out, info = scd1_merge(existing, df, e)
        elif e.mode == "scd2":
            out, info = scd2_merge(existing, df, e, self.load_date)
            problems = scd2_invariants(out, _surrogate_key(e), e.keys)
            if problems:
                raise CheckStop("Type 2 checks failed: " + "; ".join(problems))
        elif backfill == "replay" and existing is not None and e.mode not in ("scd1", "scd2"):
            # Replayed rows join the table: they replace rows with the same key, or are added.
            keep = existing.join(df.select(e.keys), on=e.keys, how="anti") if e.keys else existing
            out = pl.concat([keep, df], how="diagonal_relaxed")
            info = f"replayed {plural(df.height, 'row')}"
        elif e.mode == "incremental" and existing is not None and backfill != "full":
            keep = existing.join(df.select(e.keys), on=e.keys, how="anti") if e.keys else existing
            if hard is not None:
                keep = keep.join(hard.select([pl.col(k).cast(keep.schema[k]) for k in e.keys]), on=e.keys, how="anti")
            out = pl.concat([keep, df], how="diagonal_relaxed")
            info = f"merged {live} rows on {', '.join(e.keys)}" if e.keys else f"appended {live} rows"
        elif e.mode == "incremental" and existing is not None:
            keep = existing.join(df.select(e.keys), on=e.keys, how="anti") if e.keys else existing.clear()
            out = pl.concat([keep, df], how="diagonal_relaxed")
            info = f"rebuilt: {df.height} rows from the full source"
        else:
            out, info = df, f"replaced with {plural(df.height, 'row')}"
        out = with_unknown_date(out, e)
        if e.soft_deletes:  # rows written before deletes were turned on are live
            out = out.with_columns(pl.col("is_deleted").fill_null(False))
        if why:
            info = f"{info}; {why}"
        self._refuse_type_changes(e, before, out.schema)
        version = self.store.write(lh, e.schema, e.table, out, mode="overwrite", metadata=metadata,
                                   read_version=read_version)
        res.rows_written, res.delta_version = live, version
        self._step(res, "write", t0, out.height, f"{info}{deleted}; Delta version {version}")
        return True

    def _new_watermark(self, e: Entity, df: pl.DataFrame, backfill: str | None) -> str | None:
        wm_col = e.spec.get("load", {}).get("watermark")
        # Replayed rows are old rows: they never move the watermark.
        if wm_col and backfill != "replay" and wm_col in df.columns and df.height and df[wm_col].max() is not None:
            top = df[wm_col].max()
            if self._wm_floor is not None and backfill in (None, "none"):
                # A lookback re-read only older rows: the watermark stays where it was, never goes back.
                floor = _wm_literal(self._wm_floor, df.schema[wm_col])
                if top < floor:
                    return self._wm_floor
            return _wm_text(top)
        return None

    def _advance_watermark(self, e: Entity, df: pl.DataFrame, backfill: str | None, res: RunResult) -> None:
        mark = self._new_watermark(e, df, backfill)
        if mark is not None:
            self._after_commit(res, "the watermark", (META_LAKEHOUSE, "meta", "watermarks"), lambda m: self.store.meta_append(
                "watermarks", [{"entity": e.name, "value": mark, "run_id": self.run_id}], metadata=m))

    def _migrate(self, e: Entity, res: RunResult) -> None:
        t0 = time.perf_counter()
        df = self.read_entity(e.name)
        if df is None or "valid_from" in df.columns:
            self._step(res, "migrate", t0, 0, "nothing to migrate")
            return
        df = df.with_columns(pl.lit(FAR_PAST).alias("valid_from"), pl.lit(FAR_FUTURE).alias("valid_to"),
                             pl.lit(True).alias("is_current"))
        version = self.store.write(self.lakehouse(e), e.schema, e.table, df, metadata={
            "fabric_desktop_run_id": self.run_id, "fabric_desktop_migration": "type1_to_type2"})
        self._step(res, "migrate", t0, df.height, f"Type 1 to Type 2, every key kept; Delta version {version}")


# --------------------------------------------------------------------------- dimensions


def apply_clean(df: pl.DataFrame, rules: list[dict[str, Any]], keys: list[str]) -> tuple[pl.DataFrame, int]:
    """Apply ``[[clean]]`` rules in order; returns the cleaned rows and how many values changed."""
    changed = 0
    for r in rules:
        col = r.get("column")
        if "dedupe_keep" in r:
            which, _, order = r["dedupe_keep"].partition(":")
            before = df.height
            # Empty values sort to the far end from the kept row, so a dated row always wins
            # over an empty one and a key whose rows are all empty still keeps one. A NaN counts as
            # empty (Polars sorts it above every number). The sort is stable, so on a tie newest
            # keeps the tied row that came last in the rows read and oldest the one that came first.
            newest = which == "newest"
            by = pl.col(order)
            if order in df.columns and df.schema[order].is_float():
                by = by.fill_nan(None)
            df = df.sort(by, nulls_last=not newest, maintain_order=True).unique(
                subset=keys, keep="last" if newest else "first", maintain_order=True)
            changed += before - df.height
            continue
        if col not in df.columns:
            continue
        expr = pl.col(col)
        if df.schema[col] == pl.String:
            if r.get("trim"):
                expr = expr.str.strip_chars()
            case = r.get("case")
            if case == "lower":
                expr = expr.str.to_lowercase()
            elif case == "upper":
                expr = expr.str.to_uppercase()
            elif case == "title":
                expr = expr.str.to_titlecase()
            for old, new_ in r.get("replace", {}).items():
                expr = pl.when(expr == old).then(pl.lit(new_)).otherwise(expr)
            if r.get("null_if"):
                expr = pl.when(expr.is_in(r["null_if"])).then(None).otherwise(expr)
            if r.get("parse_date"):
                fmts = [f.replace("yyyy", "%Y").replace("MM", "%m").replace("dd", "%d") for f in r["parse_date"]]
                expr = pl.coalesce([expr.str.to_date(f, strict=False) for f in fmts])
        if "fill_null" in r:
            expr = expr.fill_null(r["fill_null"])
        if "round" in r:
            expr = expr.round(int(r["round"]))
        after = df.with_columns(expr.alias("__new"))
        changed += int((~after[col].cast(pl.String).eq_missing(after["__new"].cast(pl.String))).sum())
        df = after.with_columns(pl.col("__new").alias(col)).drop("__new")
    return df, changed


def _committed_files(commit: dict[str, Any], lakehouse: str) -> list[dict[str, Any]]:
    """The files a table commit says its run read from ``lakehouse``, from _files_metadata."""
    try:
        listed = json.loads(commit.get(FILES_KEY) or "{}")
        if listed.get("lakehouse") != lakehouse:
            return []
        return [{"path": str(p), "size": int(n), "modified": str(m)} for p, n, m in listed.get("files", [])]
    except (TypeError, ValueError, AttributeError):  # not written by _files_metadata: nothing to go by
        return []


def _next_key(existing: pl.DataFrame | None, sk: str) -> int:
    if existing is None or existing.height == 0:
        return 1
    return max(int(cast(int, existing[sk].max())), 0) + 1


def unknown_member(schema: pl.Schema, e: Entity) -> pl.DataFrame:
    row: dict[str, Any] = {}
    for c, t in schema.items():
        row[c] = "Unknown" if t == pl.String and c not in e.keys and not c.startswith("_") else None
    row[_surrogate_key(e)] = -1
    date_column = e.date_column
    if date_column is not None and date_column in schema:
        row[date_column] = _unknown_date(schema[date_column])
    if "valid_from" in schema:
        row |= {"valid_from": FAR_PAST, "valid_to": FAR_FUTURE, "is_current": True}
    return pl.DataFrame([row], schema=schema)


def _unknown_date(dtype: Any) -> Any:
    return dt.datetime.combine(UNKNOWN_DATE, dt.time()) if isinstance(dtype, pl.Datetime) else UNKNOWN_DATE


def needs_unknown_date(df: pl.DataFrame | pl.LazyFrame | None, e: Entity) -> bool:
    """Whether the table's Unknown member has no date yet, though the entity is the model's date table."""
    col, sk = e.date_column, e.surrogate_key
    if df is None or not col or not sk or col not in df.collect_schema():
        return False
    rows = df.lazy().filter((pl.col(sk) == -1) & pl.col(col).is_null()).select(pl.len()).collect().item()
    return bool(rows)


def with_unknown_date(df: pl.DataFrame, e: Entity) -> pl.DataFrame:
    """The table with its Unknown member's date filled in, when the entity is the model's date table."""
    col, sk = e.date_column, e.surrogate_key
    if not col or not sk or col not in df.columns:
        return df
    return df.with_columns(pl.when((pl.col(sk) == -1) & pl.col(col).is_null())
                           .then(pl.lit(_unknown_date(df.schema[col]), dtype=df.schema[col]))
                           .otherwise(pl.col(col)).alias(col))


def _by_key(df: pl.DataFrame, bk: list[str]) -> pl.DataFrame:
    """Rows in business-key order, so new surrogate keys go to the same rows on every run: the
    joins before them don't keep any row order."""
    return df.sort(bk, nulls_last=True, maintain_order=True)


def _ordered(df: pl.DataFrame, e: Entity) -> pl.DataFrame:
    sk = e.surrogate_key
    return df.select([sk] + [c for c in df.columns if c != sk])


def _first_batch_schema(e: Entity, first: pa.Table, table: pl.Schema | None) -> tuple[pa.Schema, dict[str, Any]]:
    """The schema every batch of a batched load is written in: the first batch's, except that a
    column the first batch leaves empty takes the table's type (a file that left it empty reads as
    text), as _fit_to_table does for a load in one go. Also returns those columns and their types."""
    schema = first.schema
    if table is None or not first.num_rows or e.spec.get("contract", {}).get("overwrite_schema") is True:
        return schema, {}
    kept: dict[str, Any] = {}
    for i, f in enumerate(schema):
        old = table.get(f.name)
        if old is None or first.column(f.name).null_count != first.num_rows:
            continue
        typed = pl.DataFrame(schema={f.name: old}).to_arrow().schema.field(f.name).type
        if typed != f.type:
            schema = schema.set(i, f.with_type(typed))
            kept[f.name] = old
    return schema, kept


def _fit_to_table(e: Entity, df: pl.DataFrame, table: pl.Schema | None) -> pl.DataFrame:
    """The new rows in the table's types where nothing is lost: a column with no values in this
    load (a file that left it empty reads as text), and a column the contract doesn't declare whose
    type the table's widens (an int32 batch into an int64 column). A narrowing the contract asks
    for, and any real change of kind, are left for _refuse_type_changes."""
    if table is None or e.spec.get("contract", {}).get("overwrite_schema") is True:
        return df  # overwrite_schema: the new rows' types are the ones asked for
    declared = e.columns
    casts = []
    for name, dtype in df.schema.items():
        old = table.get(name)
        if old is None or old == dtype:
            continue
        if (df.height and df[name].null_count() == df.height) or (name not in declared and drift_mod.widens(dtype, old)):
            casts.append(pl.col(name).cast(old))
    return df.with_columns(casts) if casts else df


def _surrogate_key(e: Entity) -> str:
    """A dimension's surrogate key column. Validation refuses a dimension without one; this names it
    for a caller that skipped validation."""
    sk = e.surrogate_key
    if not sk:
        raise CheckStop(f"{e.name}: dimensions need [scd] surrogate_key")
    return sk


def scd1_merge(existing: pl.DataFrame | None, incoming: pl.DataFrame, e: Entity,
               next_key: int | None = None) -> tuple[pl.DataFrame, str]:
    """``existing`` may be only the rows of the incoming business keys (and the Unknown member), with
    ``next_key`` the table's highest surrogate key plus one: the result is then those rows merged."""
    sk, bk = _surrogate_key(e), e.keys
    if existing is not None and "valid_from" in existing.columns:
        raise CheckStop(f"{e.name} is a Type 2 table; turning it back into Type 1 would lose history")
    if sk in incoming.columns:
        # The rows already carry their key from LH_Keys, so the dimension uses it instead of issuing one.
        incoming = _ordered(incoming.with_columns(pl.col(sk).cast(pl.Int64)), e)
        if existing is None:
            return pl.concat([unknown_member(incoming.schema, e), incoming.filter(pl.col(sk) != -1)]).sort(sk), \
                f"{incoming.height} new, keys from LH_Keys"
        updated = incoming.join(existing.select(bk), on=bk, how="semi").height
        untouched = existing.join(incoming.select(bk), on=bk, how="anti")
        out = pl.concat([untouched, incoming.filter(pl.col(sk) != -1)], how="diagonal_relaxed")
        return out.sort(sk), f"{incoming.height - updated} new, {updated} updated, keys from LH_Keys"
    if existing is None:
        rows = _by_key(incoming, bk).with_columns(pl.int_range(1, incoming.height + 1, dtype=pl.Int64).alias(sk))
        rows = _ordered(rows, e)
        return pl.concat([unknown_member(rows.schema, e), rows]), f"{incoming.height} new"
    keys = existing.select(bk + [sk])
    matched = incoming.join(keys, on=bk, how="inner")
    new = _by_key(incoming.join(keys, on=bk, how="anti"), bk)
    start = next_key or _next_key(existing, sk)
    new = new.with_columns(pl.int_range(start, start + new.height, dtype=pl.Int64).alias(sk))
    untouched = existing.join(incoming.select(bk), on=bk, how="anti")
    out = pl.concat([untouched, _ordered(matched, e), _ordered(new, e)], how="diagonal_relaxed")
    return out.sort(sk), f"{new.height} new, {matched.height} updated"


def scd2_merge(existing: pl.DataFrame | None, incoming: pl.DataFrame, e: Entity,
               load_date: dt.date, next_key: int | None = None) -> tuple[pl.DataFrame, str]:
    """As scd1_merge: ``existing`` may be only the incoming keys' versions, with ``next_key``."""
    scd = e.spec["scd"]
    sk, bk, tracked = _surrogate_key(e), e.keys, list(scd["tracked"])
    # Each version gets its own key, so a key that came with the rows (from LH_Keys) is replaced.
    incoming = incoming.drop(sk, strict=False)
    type1 = [c for c in scd.get("type1", []) if c in incoming.columns]
    first_from = load_date if scd.get("first_version_from") == "load_date" else FAR_PAST
    if existing is not None and "valid_from" not in existing.columns:
        raise DecisionNeeded(f"{e.name} exists as a Type 1 table. Migrating keeps every surrogate key and starts "
                             "each row's history at 1900-01-01.", ["migrate"])

    def versioned(df: pl.DataFrame, start: int, valid_from: Any) -> pl.DataFrame:
        df = _by_key(df, bk).with_columns(pl.int_range(start, start + df.height, dtype=pl.Int64).alias(sk),
                             (valid_from if isinstance(valid_from, pl.Expr) else pl.lit(valid_from)).alias("valid_from"),
                             pl.lit(FAR_FUTURE).alias("valid_to"), pl.lit(True).alias("is_current"))
        return _ordered(df, e)

    if existing is None:
        rows = versioned(incoming, 1, first_from)
        return pl.concat([unknown_member(rows.schema, e), rows]), f"{incoming.height} new"

    unknown = existing.filter(pl.col(sk) == -1)
    real = existing.filter(pl.col(sk) != -1)
    current = real.filter(pl.col("is_current")).select(bk + tracked + [sk])
    joined = incoming.join(current, on=bk, how="left", suffix="__cur")
    is_new = pl.col(sk).is_null()
    same = pl.all_horizontal([pl.col(c).eq_missing(pl.col(f"{c}__cur")) for c in tracked])
    drop = [sk] + [f"{c}__cur" for c in tracked]
    new = joined.filter(is_new).drop(drop)
    changed = joined.filter(~is_new & ~same).drop(drop)

    closing = changed.select(bk).with_columns(pl.lit(True).alias("__close"))
    real = real.join(closing, on=bk, how="left").with_columns(
        pl.when(pl.col("__close") & pl.col("is_current")).then(pl.lit(load_date)).otherwise(pl.col("valid_to")).alias("valid_to"),
        pl.when(pl.col("__close") & pl.col("is_current")).then(False).otherwise(pl.col("is_current")).alias("is_current"),
    ).drop("__close")
    t1 = 0
    if type1:
        before = real.select(bk + type1)
        real = real.update(incoming.select(bk + type1), on=bk, how="left")
        t1 = int((~pl.concat([before, real.select(type1).rename({c: f"{c}__n" for c in type1})], how="horizontal")
                  .select(pl.all_horizontal([pl.col(c).eq_missing(pl.col(f"{c}__n")) for c in type1])).to_series()).sum())
    start = next_key or _next_key(existing, sk)
    inserts = pl.concat([versioned(changed, start, load_date), versioned(new, start + changed.height, first_from)],
                        how="diagonal_relaxed")
    out = pl.concat([unknown, real, inserts], how="diagonal_relaxed")
    return out.sort(sk), f"{new.height} new, {changed.height} changed (new versions), {t1} Type 1 updates"


def scd2_invariants(df: pl.DataFrame, sk: str, bk: list[str]) -> list[str]:
    """The Validate section of the Type 2 template, run before every write."""
    errs = []
    real = df.filter(pl.col(sk) != -1)
    cur = real.filter(pl.col("is_current")).group_by(bk).len().filter(pl.col("len") != 1)
    if real.height and cur.height:
        errs.append(f"{cur.height} keys without exactly one current row")
    if df[sk].is_duplicated().any():
        errs.append("surrogate key is not unique")
    if df.filter(pl.col(sk) == -1).height != 1:
        errs.append("the Unknown member (-1) is missing")
    s = real.sort(bk + ["valid_from"])
    gaps = s.with_columns(pl.col("valid_from").shift(-1).over(bk).alias("__next")).filter(
        pl.col("__next").is_not_null() & (pl.col("__next") != pl.col("valid_to")))
    if gaps.height:
        errs.append(f"{gaps.height} gaps or overlaps in valid_from / valid_to")
    return errs
