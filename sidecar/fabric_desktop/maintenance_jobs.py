"""The Fabric table maintenance jobs KratosForge started, kept on this PC so every process sees them (WR-676).

Fabric's list of a lakehouse's job runs doesn't say which table a TableMaintenance run is on, so
FabricClient.run_table_maintenance matches a running job to its table by this record. A job the app,
a scheduled run or an agent started on this PC is written here when it starts. A job a metadata run
queued in Fabric (Optimize after a run, fabric_compute) comes back with the run's results and is
written here when the app reads them (remember_results). Entries are kept for KEEP_DAYS.

A record that can't be read counts as empty: an unmatched running job still stops a start, so a lost
record only ever stops more, never less. A record that can't be written is logged and the start goes on."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
from pathlib import Path
from typing import Any

from . import jsonfile

_log = logging.getLogger(__name__)
KEEP_DAYS = 7  # a table maintenance run that lasts longer than this is still matched while it is recorded
LOCK_WAIT = 10.0  # seconds to wait for another process writing the record

Key = tuple[str, str, str]  # (lakehouse id, schema, table), folded; no schema is dbo


def key(lakehouse_id: str, schema: str | None, table: str) -> Key:
    """The record's key for one table: no schema is dbo in a lakehouse with schemas (and a lakehouse without
    them has no other schema), and Fabric's names don't depend on case."""
    return (str(lakehouse_id).casefold(), (schema or "dbo").casefold(), str(table).casefold())


def path() -> Path:
    """The record, in the app's data folder (service.data_dir, which a test pins this to). Worked out here, not
    imported, since a metadata run in Fabric starts jobs through this too and needs none of the service."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "FabricDesktop" / "table_maintenance_jobs.json"


def _read(where: Path) -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(where.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        _log.warning("Couldn't read the record of table maintenance jobs (%s); unmatched runs stop a start", exc)
        return {}
    jobs = data.get("jobs") if isinstance(data, dict) else None
    return {str(k): v for k, v in jobs.items() if isinstance(v, dict)} if isinstance(jobs, dict) else {}


def known() -> dict[str, Key]:
    """Every recorded job id, with its table's key."""
    out: dict[str, Key] = {}
    for job_id, v in _read(path()).items():
        parts = v.get("key")
        if isinstance(parts, list) and len(parts) == 3 and all(isinstance(p, str) for p in parts):
            out[job_id] = (parts[0], parts[1], parts[2])
    return out


def remember(jobs: dict[str, Key], now: dt.datetime | None = None) -> None:
    """Add ``jobs`` (job id: key) to the record, dropping entries older than KEEP_DAYS. Never raises."""
    if not jobs:
        return
    from .leases import _file_lock

    now = now or dt.datetime.now(dt.timezone.utc)
    cut = (now - dt.timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
    where = path()
    try:
        with _file_lock(where.with_suffix(".lock"), timeout=LOCK_WAIT):
            kept = {k: v for k, v in _read(where).items() if str(v.get("at") or "") >= cut}
            at = now.isoformat(timespec="seconds")
            kept.update({str(job_id): {"key": list(k), "at": at} for job_id, k in jobs.items()})
            jsonfile.write_json(where, {"jobs": kept})
    except Exception as exc:  # noqa: BLE001 - TimeoutError too: a start isn't held up by a record it can't write
        _log.warning("Couldn't record table maintenance job(s) %s: %s", ", ".join(jobs), exc)


def remember_results(results: list[dict[str, Any]]) -> None:
    """Record the table maintenance jobs a metadata run in Fabric started (each result's maintenance_job)."""
    jobs: dict[str, Key] = {}
    for r in results or []:
        job = r.get("maintenance_job") if isinstance(r, dict) else None
        if isinstance(job, dict) and job.get("id") and job.get("lakehouse_id") and job.get("table"):
            jobs[str(job["id"])] = key(str(job["lakehouse_id"]), job.get("schema"), str(job["table"]))
    remember(jobs)

