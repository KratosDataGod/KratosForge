"""Run a job locally and publish its result to OneLake as a Delta table.

delta-rs writes the Parquet data files first and makes them visible with a
single atomic commit to ``_delta_log``, so Fabric never sees a half-written
version. The table delta-rs would create is staged locally first (schema
only), so the Delta profile is checked before anything leaves the machine.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import time
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from pathlib import Path
from collections.abc import Iterable
from typing import Any, Callable

import pyarrow as pa
from deltalake import CommitProperties, DeltaTable, WriterProperties, write_deltalake
from deltalake.exceptions import TableNotFoundError

from . import delta_profile, delta_read, maintenance, runlog
from .fabric_api import FabricClient
from .jobs import Job, run_local
from .leases import LeaseLost, LocalBackend, check_held, onelake_table_lease, table_lease
from .onelake import TableRef, lakehouse_table_ref, storage_options
from .redact import describe
from .retrying import data_upload_dropped, log_commit_dropped, write_token_refused
from . import delta_history

_log = logging.getLogger(__name__)


@dataclass
class RunRecord:
    job: str
    table_uri: str
    mode: str
    rows: int
    delta_version: int
    seconds: float
    finished_at: str
    # With the target's v_order: the Fabric table maintenance job queued after the write, or why it wasn't.
    v_order_job: str | None = None
    v_order_error: str | None = None


def stage_locally(data: pa.Table, root: Path, *parts: str) -> DeltaTable:
    """The table delta-rs would create for ``data``, on disk, so its protocol is checked against the profile
    before anything leaves the PC. Only the schema decides that, so no rows are written: copying every
    row here cost about a second per 70 MB on each write and kept every old copy.

    It is made in a folder of its own under ``root`` (the staging folder) and deleted once checked, so
    nothing stays on disk (two writes to one table at once never share it). ``root/<parts>``, where
    builds before #609 kept full copies of every write, is deleted too. ``parts`` (a job's name, or
    lakehouse, schema and table) must each be one plain folder name: a name such as ".." or one
    with a separator could otherwise point the delete outside the staging folder. The returned
    table is loaded, so its protocol and schema can still be read."""
    for part in parts:
        if not part or part in (".", "..", "_writes") or any(c in part for c in "/\\:") or Path(part).is_absolute():
            raise ValueError(f"{part!r} can't be a staging folder name: use a plain name, without .. or separators, and not _writes.")
    root = root.resolve()
    staging_dir = root.joinpath(*parts).resolve()
    if root not in staging_dir.parents:
        raise ValueError(f"{staging_dir} isn't inside the staging folder {root}.")
    staging_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(staging_dir, ignore_errors=True)  # an old build's full copies
    here = Path(tempfile.mkdtemp(prefix=f"{staging_dir.name}-", dir=staging_dir.parent))
    try:
        write_deltalake(str(here), data.schema.empty_table(), mode="overwrite", schema_mode="overwrite")
        table = DeltaTable(str(here))
        delta_profile.check_table(table)
        return table
    finally:
        shutil.rmtree(here, ignore_errors=True)


def resolve_target(job: Job, fabric: FabricClient) -> TableRef:
    """The job's target table: Tables/<schema>/<table> in a lakehouse with schemas, Tables/<table> in one
    without (WR-828: a job wrote Tables/dbo/<table> there, a folder Fabric doesn't list), as a notebook's
    lakehouse.write_table addresses it (onelake.lakehouse_table_ref). A lakehouse the job creates has schemas."""
    t = job.target
    lakehouse = fabric.find_lakehouse(t.workspace_id, t.lakehouse)
    if lakehouse is None:
        lakehouse = fabric.create_lakehouse(t.workspace_id, t.lakehouse)
        schemas = True  # FabricClient.create_lakehouse creates it with schemas
    else:
        schemas = _has_schemas(fabric, t.workspace_id, lakehouse)
    return lakehouse_table_ref(t.workspace_id, lakehouse["id"], t.lakehouse, schemas, t.schema, t.table)


def _has_schemas(fabric: FabricClient, workspace_id: str, lakehouse: dict[str, Any]) -> bool:
    """Whether ``lakehouse`` has schemas: Fabric gives a defaultSchema only for one created with them. Its
    properties are read from the lakehouse itself when the list didn't carry them. A failed lookup raises:
    guessing wrong puts the table in the wrong folder, so nothing is written."""
    props = lakehouse.get("properties")
    if not isinstance(props, dict):
        try:
            props = fabric.get_lakehouse(workspace_id, lakehouse["id"]).get("properties") or {}
        except Exception as exc:
            raise RuntimeError(f"Couldn't ask Fabric whether {lakehouse.get('displayName') or 'the lakehouse'} uses "
                               f"schemas ({describe(exc)}), so its table folder isn't known. Nothing was "
                               "written; run the job again.") from exc
    return bool(props.get("defaultSchema"))


SCHEMA_MODES = ("auto", "overwrite", "merge", None)


def resolve_schema_mode(mode: str, schema_mode: str | None) -> str | None:
    if schema_mode not in SCHEMA_MODES:
        raise ValueError(f"schema_mode must be one of {SCHEMA_MODES}, got {schema_mode!r}")
    if schema_mode == "auto":
        return "overwrite" if mode == "overwrite" else None
    if schema_mode == "overwrite" and mode != "overwrite":
        raise ValueError("A table's schema can only be replaced by an overwrite.")
    return schema_mode


# The commit metadata key that keeps what an overwrite wrote (write_queue.fingerprint).
ROWS_KEY = "kratosforge.rows"


def writer_properties() -> WriterProperties:
    """zstd unless the onelake_compression setting says snappy: about a quarter fewer bytes to upload
    for the same encoding time. Fabric's Spark, SQL analytics endpoint and delta-rs all read it."""
    from . import app_settings
    try:
        codec = str(app_settings.value("onelake_compression")).lower()
    except Exception:  # noqa: BLE001 - a broken settings file keeps the default
        codec = "zstd"
    if codec == "snappy":
        return WriterProperties(compression="SNAPPY")
    return WriterProperties(compression="ZSTD", compression_level=3)


class CommitOutcomeUnknown(RuntimeError):
    """A table write whose Delta log entry may or may not have gone in (retrying.log_commit_dropped)."""


def commit_outcome_unknown(name: str) -> CommitOutcomeUnknown:
    """The error for a write whose connection dropped while its Delta log entry was being written: never
    written again by itself, since an append whose commit went in would be in the table twice."""
    return CommitOutcomeUnknown(f"Writing {name}: the connection to OneLake dropped while the commit was being "
                                "written, so it may or may not have gone in. Look at the table's history before "
                                "writing it again, so an append isn't in the table twice.")


class DataUploadDropped(ConnectionError):
    """A table write whose data files' upload kept dropping (retrying.data_upload_dropped) after its tries:
    nothing was committed. A ConnectionError, so a caller that tries passing outages again (is_retryable) does."""


def data_upload_failed(name: str) -> DataUploadDropped:
    return DataUploadDropped(f"Writing {name}: the connection to OneLake kept dropping while its data was uploading "
                             "(Wi-Fi, a VPN or a proxy), even after trying again. Nothing was committed, so the table "
                             "is as it was. Write it again once you're connected.")


# A job's write whose data file upload was dropped is written again, whole (nothing of it was committed),
# as a notebook's is (lakehouse.UPLOAD_ATTEMPTS): on top of object_store's own retries of each part.
JOB_UPLOAD_ATTEMPTS = 3
JOB_UPLOAD_RETRY_WAIT = 15.0  # seconds, then twice that


class WriteTokenExpired(RuntimeError):
    """OneLake refused a table write's sign-in token partway through (retrying.write_token_refused) and
    nothing was committed, so the write can be sent again with a fresh token (HD-034)."""


def unchanged(table: DeltaTable | None, rows: str | None) -> bool:
    """Whether ``table`` holds exactly the rows ``rows`` names: its newest commit is an overwrite this
    app made with the same fingerprint, so nothing has changed the table since."""
    if table is None or not rows:
        return False
    last = (delta_history.history(table, 1) or [{}])[0]
    return last.get(ROWS_KEY) == rows and (last.get("operationParameters") or {}).get("mode") == "Overwrite"


def publish(data: Any, ref: TableRef, mode: str, storage_token: str | Callable[[], str], schema_mode: str | None = "auto",
            rows: str | None = None, skip_unchanged: bool = False, predicate: str | None = None,
            within: str | delta_profile.Profile | None = None, readers: Iterable[str] | None = None) -> DeltaTable:
    """Write ``data`` (an Arrow table or a stream of batches) to ``ref``. ``schema_mode`` "auto" replaces
    the schema on overwrite (as jobs always have); None refuses a different schema, as Spark does without
    overwriteSchema; "merge" adds new columns. ``rows`` is the data's fingerprint, kept in an
    overwrite's commit; with ``skip_unchanged`` an overwrite of the same rows writes nothing, and the
    returned table has ``skipped`` set. ``predicate`` makes an overwrite replace only the rows that
    match it (each written row must match it too); it is never skipped as unchanged. ``within`` and
    ``readers`` are the table's Delta profile and readers (delta_profile.check_table; None: the defaults).

    ``storage_token`` is best passed as a function that returns a current token: the write lease is
    renewed with it for as long as the write takes, so a write that outlasts one token keeps its
    lease. delta-rs gets one token for the whole write; if OneLake refuses it partway through and
    nothing was committed, WriteTokenExpired is raised and the write can be sent again."""
    token: Callable[[], str] = storage_token if callable(storage_token) else (lambda: storage_token)
    opts = storage_options(token(), ref.uri, "write a table from this PC")
    how = resolve_schema_mode(mode, schema_mode)
    committed: DeltaTable | None = None
    try:
        with _lease(ref, token):
            # One load of the log for the profile check, the write and the new version: delta-rs moves a
            # table it was handed on to the version it committed. Loaded under the lease, so no other
            # KratosForge writer can commit in between.
            table = delta_profile.open_target(ref.uri, opts, within, readers)
            if mode == "overwrite" and skip_unchanged and predicate is None and unchanged(table, rows):
                table.skipped = True  # type: ignore[union-attr]
                return table  # type: ignore[return-value]
            meta = CommitProperties(custom_metadata={ROWS_KEY: rows}) if rows and mode == "overwrite" and predicate is None else None
            had = _files(table) if table is not None and mode != "overwrite" else {}
            if table is not None and how != "overwrite":
                refuse_conversions(data.schema, table, f"{ref.schema}.{ref.table}")
            # Replacing every row as a predicate makes Delta check for commits since the version loaded
            # (a plain overwrite doesn't, and would keep rows a writer outside the lease appended meanwhile).
            extra = {"predicate": predicate or "true"} if mode == "overwrite" and table is not None else {}
            how = delta_read.schema_mode_for(table, data.schema.names, how, f"{ref.schema}.{ref.table}")
            check_held()  # the lease is still ours, with time to commit (HD-016)
            before = table.version() if table is not None else None
            try:
                write_deltalake(table if table is not None else ref.uri, data, mode=mode, storage_options=opts, schema_mode=how,  # type: ignore[call-overload]  # mode/how are checked strs, not Literals
                                writer_properties=writer_properties(), commit_properties=meta,
                                post_commithook_properties=maintenance.WRITE_HOOKS, **extra)
            except Exception as exc:
                if write_token_refused(exc):
                    raise _after_refusal(ref, before, token, exc) from exc
                if log_commit_dropped(exc):  # a job, a notebook cell or a live test: each says the same
                    raise commit_outcome_unknown(f"{ref.schema}.{ref.table}") from exc
                raise
            # A current token for the load after the commit: a long write may have outlasted the first one.
            committed = table if table is not None else DeltaTable(ref.uri, storage_options=storage_options(token(), ref.uri))
            table = committed
            # Under the lease still: the log cleanup the commit's checkpoint left, keeping what time travel reads.
            maintenance.after_write(ref.uri, before, committed, storage_options(token(), ref.uri))
    except LeaseLost:
        if committed is None:
            raise
        # The commit went through and the lease lapsed only after it (EA-006): the rows are in the
        # table, so report the write as done. Raising would make a rerun write them twice.
        table = committed
        table.lease_warning = (f"Wrote {ref.schema}.{ref.table} (Delta version {table.version()}), but its write "  # type: ignore[attr-defined]
                               f"lease expired while writing, so another writer may have overlapped. Check the "
                               f"table's history; don't run the write again.")
        _log.warning("%s", table.lease_warning)  # type: ignore[attr-defined]
    delta_profile.note_after_write(table, within=within)
    table.skipped = False  # type: ignore[attr-defined]
    # What this write uploaded: the version's files it didn't have before (all of them, on overwrite).
    now = _files(table)
    table.written_bytes = sum(n for path, n in now.items() if path not in had) if now is not None and had is not None else None  # type: ignore[attr-defined]
    return table


_UNKNOWN = object()


def _after_refusal(ref: TableRef, before: int | None, token: Callable[[], str], exc: BaseException) -> Exception:
    """The error for a write whose token OneLake refused partway through. Every refusal is checked
    against the table, not against the error's wording: still at the version the write started from
    (under the lease) means nothing went in; anything else, or a table that can't be read, may mean
    the commit went in, so the error says to check its history."""
    name = f"{ref.schema}.{ref.table}"
    _log.warning("OneLake refused the token while writing %s: %s", name, describe(exc))
    expired = WriteTokenExpired(f"Writing {name}: OneLake refused the sign-in token partway through the write (it "
                                "expired during a long upload). Nothing was committed.")
    now: object = _UNKNOWN
    try:
        now = DeltaTable(ref.uri, storage_options=storage_options(token(), ref.uri)).version()
    except TableNotFoundError:
        now = None
    except Exception as check:  # noqa: BLE001 - the version can't be read, so the outcome isn't known
        _log.warning("Couldn't read %s's version after the refused token: %s", name, describe(check))
    if now == before:
        return expired
    return RuntimeError(f"Writing {name}: OneLake refused the sign-in token while the commit was being written, "
                        "so it may or may not have gone in. Look at the table's history before writing it again, "
                        "so an append isn't in the table twice.")


def refuse_conversions(source: pa.Schema, table: DeltaTable, name: str) -> None:
    """Stop a write into an existing table that would change values to fit its column types
    (localdata.delta.conversions, EA-001), before anything is uploaded or committed."""
    from .localdata.delta import conversions
    found = conversions(source, pa.schema(table.schema().to_arrow()))
    if not found:
        return
    what = "; ".join(f"{col} is {_type_label(have)} here but {_type_label(want)} in the table" for col, have, want in found)
    raise ValueError(f"Writing to {name} would change values to fit its column types ({what}): 2.75 in a whole-number "
                     "column would become 2, a timestamp in a date column would lose its time. Nothing was written. Cast "
                     "the column to the table's type first, or replace the table's schema with an overwrite "
                     "(schema_mode=\"overwrite\").")


def _type_label(t: pa.DataType) -> str:
    from .frames import type_name
    if pa.types.is_integer(t):
        return {8: "tinyint", 16: "smallint", 32: "int"}.get(t.bit_width, "bigint")
    if pa.types.is_floating(t):
        return "float" if t.bit_width < 64 else "double"
    return type_name(t)


def _files(table: DeltaTable) -> dict[str, int] | None:
    """The table's data files and their sizes, from the log delta-rs already holds; None if it can't say."""
    try:
        files = pa.table(table.get_add_actions(flatten=True))
        paths, sizes = files.column("path").to_pylist(), files.column("size_bytes").to_pylist()
    except Exception as exc:  # noqa: BLE001 - only the timing's byte count is missing
        _log.info("Couldn't list the files of %s: %s", table.table_uri, describe(exc))
        return None
    return dict(zip(paths, sizes, strict=True))


WRITER = "KratosForge"


def _lease(ref: TableRef, token: Callable[[], str]) -> AbstractContextManager[Any]:
    """The table's write lease (leases.table_lease): waits for another writer, then raises LeaseBusy.
    Each renewal asks ``token`` again, so a write longer than one token keeps its lease (HD-034)."""
    if ref.uri.startswith("abfss://"):
        return onelake_table_lease(ref.workspace_id, ref.lakehouse_id, ref.schema, ref.table,
                                   token, owner=WRITER)
    return table_lease(LocalBackend(_local_leases(ref)), ref.schema, ref.table, owner=WRITER)


def _local_leases(ref: TableRef) -> Path:
    """A table on disk (tests point TableRef there) keeps its lease files beside it."""
    return Path(ref.uri).parent / "_leases"


def _queue_v_order(fabric: FabricClient | None, ref: TableRef, version: int,
                   capacity_gate: Callable[[str, str], str | None] | None = None) -> tuple[str | None, str | None]:
    """Queue Fabric's table maintenance job with V-Order for a table just written: OPTIMIZE alone, with no
    VACUUM, so no version a reader may still need is removed. The write has committed, so a failure here
    is reported with the run, never raised: raising would call a written table failed, and a rerun would
    write it again.

    ``capacity_gate`` (workspace id, table) says, as a clause, why Optimize may not run on the capacity now
    (Blocked is a hard stop, WR-410; a job also stops on a Warning or an unknown capacity). With no gate, or a
    gate that fails, V-Order isn't started: an Optimize never runs unchecked."""
    name = ref.table if ref.flat else f"{ref.schema}.{ref.table}"
    if capacity_gate is None:
        return None, (f"Wrote {name} (Delta version {version}), but it wasn't V-Ordered, because this run couldn't "
                      "check the capacity first. To V-Order it, run Optimize on it from X-ray.")
    try:
        refusal = capacity_gate(ref.workspace_id, name)
    except Exception as exc:  # noqa: BLE001 - the rows are committed; an unchecked Optimize doesn't start
        _log.warning("Couldn't check the capacity before V-Order of %s: %s", name, describe(exc))
        refusal = f"the capacity check failed ({describe(exc)})"
    if refusal:
        return None, (f"Wrote {name} (Delta version {version}), but it wasn't V-Ordered, because {refusal}. "
                      "The rows are in the table. To V-Order it later, run Optimize on it from X-ray.")
    if fabric is None:
        return None, (f"Wrote {name} (Delta version {version}), but it wasn't V-Ordered, because only Fabric V-Orders "
                      "a table and this run had no Fabric connection. To V-Order it, run table maintenance on it in Fabric.")
    try:
        job_id = fabric.run_table_maintenance(ref.workspace_id, ref.lakehouse_id, ref.table,
                                              None if ref.flat else ref.schema, v_order=True, vacuum_retention=None)
    except Exception as exc:  # noqa: BLE001 - said with the run; the rows are already in the table
        _log.warning("Wrote %s, but V-Order wasn't queued: %s", name, describe(exc))
        return None, (f"Wrote {name} (Delta version {version}), but Fabric didn't start V-Order for it "
                      f"({describe(exc)}). The rows are in the table. To V-Order it, run table maintenance on it in Fabric.")
    return str(job_id), None


def run_job(job: Job, fabric: FabricClient, storage_token: Callable[[], str],
            work_dir: Path, history_file: Path | None = None, *,
            guard: Callable[[str, str, str, str], str | None],
            capacity_gate: Callable[[str, str], str | None] | None = None) -> RunRecord:
    """Run the job here and write its table. ``guard`` (workspace id, lakehouse, schema, table)
    says why the target may not be written; then nothing runs or is written. It is required, so no caller
    writes a table unchecked (service.run_job passes meta_service._job_guard, which refuses Test and Prod).
    ``capacity_gate`` is checked before a V-Order (see _queue_v_order)."""
    t = job.target
    if not str(t.workspace_id).strip():
        raise ValueError(f"{job.name} has no workspace (target.workspace_id is empty). Set it to your workspace ID "
                         "(the GUID after /groups/ in the workspace's address in Fabric), then run it again.")
    if str(t.workspace_id).strip("0-") == "":  # the examples' 00000000-0000-…: nowhere to write yet
        raise ValueError(f"{job.name} still has the example's placeholder workspace (target.workspace_id = "
                         f"{t.workspace_id}). Set it to your workspace ID (the GUID after /groups/ in the workspace's "
                         "address in Fabric), then run it again.")
    if (reason := guard(t.workspace_id, t.lakehouse, t.schema, t.table)):
        raise PermissionError(reason)
    started = time.monotonic()
    data = run_local(job)
    stage_locally(data, work_dir / "staging", job.name)
    ref = resolve_target(job, fabric)
    # Written again when nothing was committed: once at once after a refused token (WriteTokenExpired),
    # and up to JOB_UPLOAD_ATTEMPTS in all after a dropped data file upload.
    refused, table = False, None
    for attempt in range(JOB_UPLOAD_ATTEMPTS + 1):
        try:
            table = publish(data, ref, job.target.mode, storage_token)
            break
        except WriteTokenExpired as exc:  # nothing was committed: once more, with a fresh token
            if refused:
                raise
            refused = True
            _log.warning("Writing %s again with a fresh token: %s", job.name, describe(exc))
        except Exception as exc:  # noqa: BLE001 - only a dropped data file upload is tried again
            if not data_upload_dropped(exc):
                raise
            if attempt >= JOB_UPLOAD_ATTEMPTS - 1 + refused:
                raise data_upload_failed(f"{ref.schema}.{ref.table}") from exc
            wait = JOB_UPLOAD_RETRY_WAIT * (attempt + 1 - refused)
            _log.warning("Writing %s again in %.0f s: a data file's upload was dropped (%s)", job.name, wait, describe(exc))
            time.sleep(wait)
    assert table is not None
    version = table.version()
    v_order_job, v_order_error = (_queue_v_order(fabric, ref, version, capacity_gate) if job.target.v_order else (None, None))
    record = RunRecord(
        job=job.name,
        table_uri=ref.uri,
        mode=job.target.mode,
        rows=data.num_rows,
        delta_version=version,
        seconds=round(time.monotonic() - started, 2),
        finished_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        v_order_job=v_order_job,
        v_order_error=v_order_error,
    )
    if history_file:
        runlog.append(history_file, asdict(record))
    return record
