"""Day-to-day data engineering, mixed into ``Service``: compare a table across environments or
versions before a promote, review schema drift, fix and replay quarantined rows, and freshness
promises with alerts.

Each feature's logic lives in its own module under ``meta/`` (compare, drift, freshness) or in the
engine (replay); this file only connects them to the project, the stores and the UI.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import ExitStack, contextmanager
from typing import Any, Callable, Iterator

import polars as pl
import pyarrow as pa
from deltalake import DeltaTable
from deltalake.exceptions import TableNotFoundError

from . import http_session, jsonfile, retrying
from .meta import Engine, impact
from .meta import compare as compare_mod
from .meta import diff as diff_mod
from .meta import drift as drift_mod
from .meta import data_health as data_health_mod
from .meta import freshness as freshness_mod
from .meta import release
from .meta import store as store_mod
from .meta.project import ENVIRONMENTS
from .meta_service import NoMetadataProject
from . import sealed_settings
from .redact import describe, one_line
from .retrying import send_with_retry
from .leases import _file_lock
from .workloads import deliver
from .workloads.notify import LINE_MAX, answered

_log = logging.getLogger(__name__)


def _rows_in(table: Any) -> int:
    """Rows in a Delta table from its log's file statistics, or by counting the files when a writer left them out."""
    actions = pa.table(table.get_add_actions(flatten=True))
    if "num_records" in actions.column_names and actions.column("num_records").null_count == 0:
        import pyarrow.compute as pc  # here, not at the top: it adds about 30 ms to every engine start

        from . import delta_read
        return int(pc.sum(actions.column("num_records")).as_py() or 0) - delta_read.deleted_rows(table)
    from . import delta_read
    return delta_read.count(table)


def _rows(df: pl.DataFrame, limit: int) -> list[dict[str, Any]]:
    return json.loads(df.head(limit).write_json())


DATA_HEALTH_FILE = "data_health.json"
DATA_HEALTH_MAX = 100  # tables one PC watches
DATA_HEALTH_LIST_SECONDS = 120  # the whole list; a table not checked by then says so
DATA_HEALTH_LOCK_SECONDS = 10  # waiting longer for another process's save is an error, not a hang
DATA_HEALTH_RESET_DAYS = 7  # how long the list says it was started again after an unreadable file
_DH_LOCK = threading.Lock()  # this process's threads; _dh_locked adds a file lock for other processes
_DH_RUNNING_LOCK = threading.Lock()  # the checks still running, shared by refreshes


def _dh_duration(seconds: float) -> str:
    """How long, as a person would say it: "2 minutes", "1 minute", or "0.5 s" under a minute."""
    if seconds >= 60 and seconds % 60 == 0:
        minutes = int(seconds // 60)
        return f"{minutes} minute" + ("" if minutes == 1 else "s")
    return f"{seconds:g} s"


def _dh_key(env: str, entity: str, kind: str, version: Any) -> str:
    return f"{env}|{entity}|{kind}|{version}"


def _dh_time(text: str) -> dt.datetime:
    try:
        t = dt.datetime.fromisoformat(str(text))
    except ValueError:
        return dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


class DataOpsMixin:

    # ---- compare

    def _table(self, project: Any, name: str, env: str, version: int | str | None) -> pl.DataFrame | None:
        e = project.entities[name]
        store = self._store(project, env)  # type: ignore[attr-defined]
        return store.read(project.layer(e.layer).lakehouse, e.schema, e.table,
                          None if version in (None, "") else int(version))

    def _delta(self, project: Any, name: str, env: str, version: int | str | None) -> Any:
        """The table's Delta log (no data) at ``version``, default the latest; None when there's none."""
        e = project.entities[name]
        store = self._store(project, env)  # type: ignore[attr-defined]
        lakehouse = project.layer(e.layer).lakehouse
        return store_mod.open_table(store.uri(lakehouse, e.schema, e.table), store.options(),
                                    None if version in (None, "") else int(version))

    def meta_versions(self, name: str, env: str = "dev", limit: int = 15) -> list[dict[str, Any]]:
        """The table's Delta versions, newest first, for picking "before" in a compare."""
        project = self._project()  # type: ignore[attr-defined]
        e = project.entities[name]
        hist = self._store(project, env).history(project.layer(e.layer).lakehouse, e.schema, e.table, limit)  # type: ignore[attr-defined]
        return [{"version": h.get("version"), "at": dt.datetime.fromtimestamp(h["timestamp"] / 1000, dt.timezone.utc).isoformat()
                 if h.get("timestamp") else None, "operation": h.get("operation"), "run_id": h.get("fabric_desktop_run_id")}
                for h in hist]

    def meta_compare(self, name: str, left_env: str, right_env: str, left_version: int | None = None,
                     right_version: int | None = None) -> dict[str, Any]:
        project = self._project()  # type: ignore[attr-defined]
        e = project.entities[name]
        sides = [self._delta(project, name, env, v) for env, v in ((left_env, left_version), (right_env, right_version))]
        if any(t is None for t in sides):  # nothing to compare: only count the side that's there
            result = compare_mod.missing(e, *(None if t is None else _rows_in(t) for t in sides))
        elif max(_rows_in(t) for t in sides) > compare_mod.LIMIT_ROWS:
            # Too many rows to load both sides: stream them for counts, totals and a checksum.
            from . import delta_read
            result = compare_mod.hashed(e, *(delta_read.dataset(t) for t in sides))
        else:
            result = compare_mod.compare(e, self._table(project, name, left_env, left_version),
                                         self._table(project, name, right_env, right_version))
        return result | {
            "left": {"env": left_env, "version": left_version}, "right": {"env": right_env, "version": right_version}}

    def meta_promote_impact(self, source: str, target: str) -> dict[str, Any]:
        """Which tables will be built differently in ``target`` after this promote: their logic in the
        project differs from the logic of their last good run there. Reads only the run log."""
        project = self._project()  # type: ignore[attr-defined]
        try:
            log = self._store(project, target).meta("run_log")  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001 - the target isn't set up or can't be read: say so, don't block
            return {"source": source, "target": target, "tables": [], "problem": str(exc)}
        ok = log.filter(pl.col("status") == "ok")
        last = {r["entity"]: r for r in ok.iter_rows(named=True)}  # sorted by time, so the last one wins
        try:  # what each table's settings change, against the version deployed there
            deployed = self._deployed_entities(project, target)
        except Exception:  # noqa: BLE001 - the run log is enough for the states
            deployed = None
        diffs = {d["entity"]: d for d in diff_mod.project_changes(deployed, self._entity_texts(project))} \
            if deployed is not None else {}
        tables = []
        for name in sorted(project.entities):
            run = last.get(name)
            fp = project.fingerprint(project.entities[name])
            state = "new" if run is None else "changed" if run["logic"] != fp else "same"
            tables.append({"entity": name, "state": state, "last_run": run["started_at"] if run else None,
                           "rows": run["rows_written"] if run else None,
                           "changes": diffs[name]["changes"] if name in diffs else []})
        return {"source": source, "target": target, "tables": tables, "problem": None,
                "removed": sorted(n for n, d in diffs.items() if d["state"] == "removed")}

    # ---- meaningful diffs

    def _entity_texts(self, project: Any) -> dict[str, str]:
        return {name: e.path.read_text(encoding="utf-8") for name, e in project.entities.items()}

    def _deployed_entities(self, project: Any, env: str) -> dict[str, str] | None:
        """{name: config text} as promote last copied them to ``env``; None if it never was."""
        store = self._store(project, env)  # type: ignore[attr-defined]
        deps = store.meta_where("deployments", pl.col("env") == env)
        if not deps.height:
            return None
        version = deps["version"][-1]
        rows = store.meta_where("entities", pl.col("version") == version)
        return {r["name"]: r["config"] for r in rows.iter_rows(named=True)}

    def meta_diff(self, against: str = "head") -> dict[str, Any]:
        """What the project's tables change by meaning, against the last Git commit ("head") or
        the version last promoted to an environment ("test", "prod")."""
        project = self._project()  # type: ignore[attr-defined]
        base: dict[str, str] | None
        if against == "head":
            files = release.committed(project.root, "metadata/entities", ".toml")
            if files is None:
                return {"against": against, "entities": [], "problem": "The project isn't in Git, or nothing is committed yet."}
            base = {}
            for rel, text in files.items():
                name = (diff_mod.parse(text) or {}).get("name") or rel.rsplit("/", 1)[-1][:-len(".toml")]
                base[name] = text
        elif against in ENVIRONMENTS:
            try:
                base = self._deployed_entities(project, against)
            except Exception as exc:  # noqa: BLE001 - the environment can't be read: say so
                return {"against": against, "entities": [], "problem": str(exc)}
            if base is None:
                return {"against": against, "entities": [], "problem": f"Nothing has been promoted to {against.title()} yet."}
        else:
            raise ValueError(f"Compare against head or one of {', '.join(ENVIRONMENTS)}")
        return {"against": against, "entities": diff_mod.project_changes(base, self._entity_texts(project)),
                "problem": None}

    # ---- schema drift

    def meta_drift(self, name: str, env: str = "dev") -> dict[str, Any]:
        """How the entity's source differs from what its contract expects, right now."""
        project = self._project()  # type: ignore[attr-defined]
        e = project.entities[name]
        src = e.spec.get("source", {})
        source = None
        problem = None
        try:
            store = self._store(project, env)  # type: ignore[attr-defined]
            if "entity" in src:
                up = project.entities[src["entity"]]
                # Only the columns are compared, so no rows are read: the drift card opens with the
                # entity page and must not wait for a whole table to download.
                scan = store.scan(project.layer(up.layer).lakehouse, up.schema, up.table)
                source = scan.limit(0).collect() if scan is not None else None
                if source is None:
                    problem = f"{up.name} hasn't been loaded in {env} yet"
            elif "files" in src:
                source, _ = store.read_files(project.layer(e.layer).lakehouse, src["files"])
                if source is None:
                    problem = f"no files match {src['files']} yet"
            elif "table" in src:
                source = Engine(project, store, source_options=self._source_options).read_source_table(src["table"])  # type: ignore[attr-defined]
                if source is None:
                    problem = f"the source table {src.get('from') or src['table']} doesn't exist"
        except Exception as exc:  # noqa: BLE001 - the config side is still useful
            problem = str(exc)
        history = []
        try:
            h = store.meta_where("schema_history", pl.col("entity") == name).reverse()
            history = _rows(h, 10)
        except Exception as exc:  # noqa: BLE001 - schema history is optional; logged
            _log.info("No schema history for this entity: %s", describe(exc))
        return drift_mod.detect(project, e, source) | {"env": env, "problem": problem, "history": history}

    def meta_drift_apply(self, name: str, add: dict[str, str] | None = None, retype: dict[str, str] | None = None,
                         rename: dict[str, str] | None = None, remove: list[str] | None = None,
                         policy: str | None = None) -> dict[str, Any]:
        """Write the drift decisions into the entity file, through the save gate."""
        project = self._project()  # type: ignore[attr-defined]
        text = project.entities[name].path.read_text(encoding="utf-8")
        new = drift_mod.apply(text, add=add, retype=retype, rename=rename, remove=remove, policy=policy)
        return self.meta_save_entity(name, new)  # type: ignore[attr-defined]

    # ---- quarantine

    def _quarantine_table(self, project: Any, name: str, env: str) -> tuple[Any, str, str, pl.DataFrame | None]:
        store, lh, table, q, _ = self._quarantine_at(project, name, env)
        return store, lh, table, q

    def _quarantine_at(self, project: Any, name: str, env: str) -> tuple[Any, str, str, pl.DataFrame | None, int | None]:
        """The quarantine table with an id on every row, and the Delta version it was read at."""
        e = project.entities[name]
        store = self._store(project, env)  # type: ignore[attr-defined]
        lh, table = project.layer(e.layer).lakehouse, f"{e.schema}_{e.table}"
        q, version = store.read_at(lh, "quarantine", table)
        if q is not None:
            # Rows held before ids existed get one from their values, not their position: Delta
            # returns rows in no fixed order, so a position could point at another row next time.
            values = q.drop([c for c in ("_qid",) if c in q.columns])
            ids = pl.Series([f"old-{hashlib.sha1(line.encode(), usedforsecurity=False).hexdigest()[:16]}"
                             for line in values.write_ndjson().splitlines()], dtype=pl.String)
            q = q.with_columns(pl.col("_qid").fill_null(ids) if "_qid" in q.columns else ids.alias("_qid"))
        return store, lh, table, q, version

    def _drop_from_quarantine(self, project: Any, name: str, env: str, ids: set[str],
                              add: pl.DataFrame | None = None) -> None:
        """Remove rows by id (and add ``add``), committed against the version read, so rows a run
        quarantines meanwhile are kept: on a conflict it reads the table again and retries."""
        from deltalake.exceptions import CommitFailedError

        def once() -> None:
            store, lh, table, q, version = self._quarantine_at(project, name, env)
            if q is None:
                return
            rest = q.filter(~pl.col("_qid").is_in(list(ids)))
            out = pl.concat([rest, add], how="diagonal_relaxed") if add is not None else rest
            store.write(lh, "quarantine", table, out, mode="overwrite", read_version=version)

        # A lost commit race is tried again at once (5 tries), against a fresh read each time.
        retrying.retry_call(once, lambda exc: isinstance(exc, CommitFailedError), 5, lambda n: 0.0,
                            sleep=lambda s: None)

    def meta_quarantine(self, name: str, env: str = "dev", limit: int = 500) -> dict[str, Any]:
        project = self._project()  # type: ignore[attr-defined]
        e = project.entities[name]
        _, _, _, q = self._quarantine_table(project, name, env)
        meta = ["_qid", "_check", "_run_id", "_loaded_at"]
        if q is None or not q.height:
            return {"entity": name, "env": env, "columns": [], "rows": [], "total": 0, "checks": {},
                    "downstream": impact(project, name)}
        q = q.sort("_loaded_at", descending=True, nulls_last=True) if "_loaded_at" in q.columns else q
        columns = [c for c in q.columns if c not in meta]
        checks = q.group_by("_check").len().sort("len", descending=True) if "_check" in q.columns else None
        return {"entity": name, "env": env, "columns": columns, "editable": [c for c in columns if c in e.columns],
                "rows": _rows(q.select([c for c in meta if c in q.columns] + columns), limit), "total": q.height,
                "checks": {r["_check"] or "": r["len"] for r in checks.iter_rows(named=True)} if checks is not None else {},
                "downstream": impact(project, name)}

    def meta_replay(self, name: str, env: str, ids: list[str], edits: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
        """Replay the chosen quarantined rows, with any fixed values, into the table. Rows that pass are
        written and leave quarantine; rows that fail a check again stay, with the new reason."""
        project = self._project()  # type: ignore[attr-defined]
        store, lh, table, q = self._quarantine_table(project, name, env)
        if q is None:
            raise LookupError(f"{name} has no quarantined rows in {env}")
        wanted = set(ids)
        picked = q.filter(pl.col("_qid").is_in(list(wanted)))
        if not picked.height:
            raise LookupError("Those rows are no longer in quarantine. Refresh and try again.")
        for qid, changes in (edits or {}).items():
            for col, val in changes.items():
                if col not in picked.columns:
                    continue
                new = None if val is None or val == "" else str(val)
                picked = picked.with_columns(pl.when(pl.col("_qid") == qid).then(pl.lit(new, dtype=pl.String))
                                             .otherwise(pl.col(col)).alias(col))
        res, held = Engine(project, store, table_lock=self._table_lock(project, env, store)).replay(name, picked)  # type: ignore[attr-defined]
        out = res.to_dict()
        out["held"] = 0
        if res.status == "ok":
            self._drop_from_quarantine(project, name, env, wanted, held)
            out["held"] = 0 if held is None else held.height
        out["downstream"] = impact(project, name)
        return out

    def meta_discard_quarantine(self, name: str, env: str, ids: list[str]) -> dict[str, Any]:
        """Remove quarantined rows that should never load (test data, true duplicates)."""
        project = self._project()  # type: ignore[attr-defined]
        self._drop_from_quarantine(project, name, env, set(ids))
        return self.meta_quarantine(name, env)

    # ---- freshness

    def meta_set_freshness(self, name: str, within_hours: float | None = None, by: str | None = None,
                           envs: list[str] | None = None) -> dict[str, Any]:
        project = self._project()  # type: ignore[attr-defined]
        text = project.entities[name].path.read_text(encoding="utf-8")
        new = freshness_mod.set_promise(text, within_hours or None, by or None, envs or None)
        return self.meta_save_entity(name, new)  # type: ignore[attr-defined]

    def meta_freshness(self) -> dict[str, Any]:
        """Every freshness promise in every environment that has runs, late ones first. Teams
        hears about a late or failed table from its incident (incident_service.incidents_watch),
        so this only reports."""
        alerts = bool(self._settings().get("teams_webhook"))  # type: ignore[attr-defined]
        unreadable = self._alerts_unreadable()
        try:
            project = self._project()  # type: ignore[attr-defined]
        except NoMetadataProject:
            return {"items": [], "unavailable": {}, "alerts": alerts, "alerts_unreadable": unreadable}
        except Exception as exc:  # noqa: BLE001 - a broken project is not "nothing late": say why nothing was checked
            _log.warning("Couldn't read the metadata project to check freshness: %s", describe(exc))
            return {"items": [], "unavailable": {}, "alerts": alerts, "alerts_unreadable": unreadable,
                    "project_error": describe(exc)}
        data = self.meta_runs_all(limit=100000)  # type: ignore[attr-defined]
        envs = [env for env in ENVIRONMENTS if any(r["env"] == env for r in data["runs"])]
        items = freshness_mod.report({n: e.spec for n, e in project.entities.items()}, data["runs"], envs)
        return {"items": items, "unavailable": data["unavailable"], "alerts": alerts, "alerts_unreadable": unreadable}

    def meta_data_health(self, name: str, env: str = "dev") -> dict[str, Any]:
        """Freshness, volume and schema of one entity's table in ``env``, read from its Delta log on
        this PC (meta/data_health). Only reads: no Fabric job, and nothing in the table changes."""
        if env not in ENVIRONMENTS:
            raise ValueError(f"env is one of {', '.join(ENVIRONMENTS)}")
        project = self._project()  # type: ignore[attr-defined]
        if name not in project.entities:
            raise ValueError(f"{name} isn't an entity in the metadata project")
        e = project.entities[name]
        store = self._store(project, env)  # type: ignore[attr-defined]
        uri, options = store.uri(project.layer(e.layer).lakehouse, e.schema, e.table), store.options()
        promise = freshness_mod.promise(e.spec)
        within = promise["within_hours"] if promise and env in promise["envs"] else None
        out: dict[str, Any] = {"entity": name, "env": env}
        try:
            return out | data_health_mod.check(lambda v: DeltaTable(uri, version=v, storage_options=options), within)
        except TableNotFoundError:
            return out | {"state": "no_table", "why": f"There's no Delta table for {name} in {env} yet."}

    # ---- Monitor > Data health: the tables each person watches, and alerts they acknowledged or snoozed

    @contextmanager
    def _dh_locked(self) -> Iterator[None]:
        """Hold the Data health list for a read-change-write: this process's threads take turns, and so
        do other processes on this PC (a second app window, the MCP server), so neither loses the other's
        acknowledgement. A process stuck holding it is waited on for DATA_HEALTH_LOCK_SECONDS, then an error."""
        with _DH_LOCK, ExitStack() as held:
            try:
                held.enter_context(_file_lock(self.root / f"{DATA_HEALTH_FILE}.lock", timeout=DATA_HEALTH_LOCK_SECONDS))  # type: ignore[attr-defined]
            except TimeoutError:
                raise TimeoutError("Another KratosForge window or tool is saving the Data health list. Try again in a moment.") from None
            yield

    def _dh_read(self) -> dict[str, Any]:
        """The watched tables and quiet alerts. A file that can't be parsed (cut short by a crash, or
        edited by hand) is kept as ``data_health.json.corrupt-<time>``, the list starts again empty, and
        ``reset`` says so with the copy's name until DATA_HEALTH_RESET_DAYS pass. Call under _dh_locked."""
        path = self.root / DATA_HEALTH_FILE  # type: ignore[attr-defined]
        now = dt.datetime.now(dt.timezone.utc)
        try:
            state = json.loads(jsonfile.read_text(path))
            if not isinstance(state, dict) or not isinstance(state.get("watched") or [], list) \
                    or not isinstance(state.get("quiet") or {}, dict):
                raise ValueError("it isn't a Data health list")
        except FileNotFoundError:
            state = {}
        except (ValueError, RecursionError):  # RecursionError: nested too deeply to parse
            # Copied, not moved: if the fresh list can't be saved (a full disk), the damaged file is still
            # there, so the next read sets it aside again and still says the list started again.
            copy = jsonfile.set_aside(path, "Data health starts again with no watched tables", keep=True)
            state = {"reset": {"at": now.isoformat(timespec="seconds"), "copy": copy.name}}
            jsonfile.write_json(path, state)
        watched = [w for w in state.get("watched") or [] if isinstance(w, dict)
                   and isinstance(w.get("entity"), str) and w["entity"] and isinstance(w.get("env"), str) and w["env"]]
        quiet = {k: v for k, v in (state.get("quiet") or {}).items() if isinstance(k, str) and isinstance(v, dict)}
        out: dict[str, Any] = {"watched": watched, "quiet": quiet}
        reset = state.get("reset")
        if isinstance(reset, dict) and isinstance(reset.get("at"), str) and isinstance(reset.get("copy"), str):
            try:
                if now - _dh_time(reset["at"]) < dt.timedelta(days=DATA_HEALTH_RESET_DAYS):
                    out["reset"] = {"at": reset["at"], "copy": reset["copy"]}
            except ValueError:
                pass
        return out

    def _dh_write(self, state: dict[str, Any]) -> None:
        jsonfile.write_json(self.root / DATA_HEALTH_FILE, state)  # type: ignore[attr-defined]

    def meta_data_health_list(self, env: str = "dev") -> dict[str, Any]:
        """The watched tables in ``env``, each checked from its Delta log (meta_data_health), with the
        alerts acknowledged or snoozed on this PC marked. Only reads."""
        if env not in ENVIRONMENTS:
            raise ValueError(f"env is one of {', '.join(ENVIRONMENTS)}")
        try:
            names = sorted(self._project().entities)  # type: ignore[attr-defined]
        except NoMetadataProject:
            return {"env": env, "tables": [], "entities": [], "no_project": True, "rule": data_health_mod.rule()}
        with self._dh_locked():
            state = self._dh_read()
        watched = [w["entity"] for w in state["watched"] if w["env"] == env]
        known = set(names)

        def one(name: str) -> dict[str, Any]:
            if name not in known:  # renamed or removed in the project: say so, never a stale result
                return {"entity": name, "env": env, "state": "not_in_project",
                        "why": f"{name} isn't in the metadata project any more. Stop watching it to take it off the list."}
            try:
                return self.meta_data_health(name, env)
            except Exception as exc:  # noqa: BLE001 - one table that can't be read doesn't hide the others
                return {"entity": name, "env": env, "state": "error", "why": describe(exc)}

        # Four at a time, and the whole list within DATA_HEALTH_LIST_SECONDS: a table whose log read
        # hangs (OneLake not answering) shows as not checked, never holds up the others or reads as fine.
        # A check still running from an earlier refresh is waited on again, not started twice, so a
        # hung read leaves at most one thread per table however often the list is refreshed.
        running: dict[tuple[str, str], Future[dict[str, Any]]] = self.__dict__.setdefault("_dh_running", {})
        pool = ThreadPoolExecutor(max_workers=4)
        futures = []
        with _DH_RUNNING_LOCK:
            for name in watched:
                f = running.get((env, name))
                if f is None or f.done():
                    f = running[(env, name)] = pool.submit(one, name)
                futures.append(f)
        wait(futures, timeout=DATA_HEALTH_LIST_SECONDS)
        pool.shutdown(wait=False, cancel_futures=True)
        limit = _dh_duration(DATA_HEALTH_LIST_SECONDS)
        tables = [f.result() if f.done() and not f.cancelled() else
                  {"entity": name, "env": env, "state": "error",
                   "why": f"The check of {name} didn't finish within {limit}, so it's not shown as healthy. Check again later."}
                  for name, f in zip(watched, futures, strict=True)]
        now = dt.datetime.now(dt.timezone.utc)
        for t in tables:
            for a in t.get("alerts") or []:
                q = state["quiet"].get(_dh_key(env, t["entity"], a["kind"], a.get("version")))
                if q and (not q.get("until") or _dh_time(q["until"]) > now):
                    a["quiet"] = q
        self._dh_prune(env, tables)
        out = {"env": env, "tables": tables, "entities": names, "rule": data_health_mod.rule()}
        return out | ({"reset": state["reset"]} if "reset" in state else {})

    def _dh_prune(self, env: str, tables: list[dict[str, Any]]) -> None:
        """Forget acknowledgements and snoozes that no current alert matches: an alert is only ever on a
        table's latest load, so one for an older version can't come back. A table that couldn't be read
        keeps its own, since its alerts are unknown."""
        read = {t["entity"]: {_dh_key(env, t["entity"], a["kind"], a.get("version")) for a in t.get("alerts") or []}
                for t in tables if t.get("state") not in ("error", "no_table")}
        if not read:
            return
        try:
            with self._dh_locked():
                state = self._dh_read()
                keep = {k: v for k, v in state["quiet"].items()
                        if not (k.startswith(f"{env}|") and k.split("|")[1] in read and k not in read[k.split("|")[1]])}
                if len(keep) != len(state["quiet"]):
                    state["quiet"] = keep
                    self._dh_write(state)
        except OSError as exc:  # the list only reads: an old acknowledgement left now is forgotten on a later list
            _log.warning("Data health couldn't forget old acknowledgements now: %s", describe(exc))

    def meta_data_health_watch(self, name: str, env: str, watch: bool = True) -> dict[str, Any]:
        """Add a table to (or take it off) this PC's Data health list. Changes nothing in the table."""
        if env not in ENVIRONMENTS:
            raise ValueError(f"env is one of {', '.join(ENVIRONMENTS)}")
        if watch and name not in self._project().entities:  # type: ignore[attr-defined]
            raise ValueError(f"{name} isn't an entity in the metadata project")
        with self._dh_locked():
            state = self._dh_read()
            state["watched"] = [w for w in state["watched"] if (w["entity"], w["env"]) != (name, env)]
            if watch:
                if len(state["watched"]) >= DATA_HEALTH_MAX:
                    raise ValueError(f"Data health watches at most {DATA_HEALTH_MAX} tables; stop watching one first")
                state["watched"].append({"entity": name, "env": env,
                                         "added_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
            else:
                state["quiet"] = {k: v for k, v in state["quiet"].items() if not k.startswith(f"{env}|{name}|")}
            self._dh_write(state)
        return {"entity": name, "env": env, "watched": watch}

    def meta_data_health_quiet(self, name: str, env: str, kind: str, version: int, snooze_days: int = 0) -> dict[str, Any]:
        """Acknowledge one alert (``snooze_days`` 0: until a newer version alerts) or snooze it for a
        day. Only this PC's list changes; the table and any incident don't."""
        if env not in ENVIRONMENTS:
            raise ValueError(f"env is one of {', '.join(ENVIRONMENTS)}")
        if kind not in data_health_mod.ALERT_KINDS:
            raise ValueError(f"kind is one of {', '.join(data_health_mod.ALERT_KINDS)}")
        if snooze_days not in (0, 1):
            raise ValueError("snooze_days is 0 (acknowledge) or 1")
        now = dt.datetime.now(dt.timezone.utc)
        record = {"at": now.isoformat(timespec="seconds"), "by": self._wl_user(),  # type: ignore[attr-defined]
                  "until": (now + dt.timedelta(days=1)).isoformat(timespec="seconds") if snooze_days else None}
        with self._dh_locked():
            state = self._dh_read()
            if not any((w["entity"], w["env"]) == (name, env) for w in state["watched"]):
                raise ValueError(f"{name} isn't on the Data health list for {env}")
            state["quiet"][_dh_key(env, name, kind, int(version))] = record
            self._dh_write(state)
        return {"entity": name, "env": env, "kind": kind, "version": int(version), **record}

    def _alerts_unreadable(self) -> bool:
        """The Teams address is saved but this Windows account can't decrypt it (sealed_settings.py)."""
        return sealed_settings.unreadable(self._settings(), "teams_webhook")  # type: ignore[attr-defined]

    def meta_alerts(self) -> dict[str, Any]:
        """Whether incident alerts are set, their kind and what the UI may show (deliver.label: a host,
        or how many people). Never the address: a webhook or flow URL works like a password."""
        url = self._settings().get("teams_webhook", "")  # type: ignore[attr-defined]
        out: dict[str, Any] = {"set": bool(url), "kind": deliver.kind(url) if url else "",
                               "label": deliver.label(url, self._mail_server()) if url else ""}  # type: ignore[attr-defined]
        return out | ({"unreadable": True} if self._alerts_unreadable() else {})

    def meta_set_alerts(self, teams_webhook: str = "", test: bool = False) -> dict[str, Any]:
        """Where this PC's incident alerts go: a Teams webhook, a Power Automate flow (flow:https://...)
        or email (mailto:a@x;b@y, through the company mail server). workloads/deliver.py checks it."""
        url = deliver.check(teams_webhook or "")
        if url and deliver.kind(url) == "email" and self._mail_server() is None:  # type: ignore[attr-defined]
            raise ValueError("Set the company mail server first (Settings > Notifications), then email alerts can go out")
        if url and test:
            self._notice_post()(url, "KratosForge alerts are on",  # type: ignore[attr-defined]
                                ["Late or failed tables will be sent here, once each."])
        self._save_settings(teams_webhook=url)  # type: ignore[attr-defined]
        return self.meta_alerts()


def teams_card(title: str, lines: list[str]) -> dict[str, Any]:
    """A message for a Teams Workflows webhook ("When a Teams webhook request is received"). Each
    title and line is one line with anything credential-shaped removed, also for one queued by
    an older build."""
    title, lines = one_line(title, LINE_MAX), [one_line(line, LINE_MAX) for line in lines]
    body: list[dict[str, Any]] = [{"type": "TextBlock", "text": title, "weight": "Bolder", "size": "Medium", "wrap": True}]
    body += [{"type": "TextBlock", "text": line, "wrap": True, "spacing": "Small"} for line in lines[:20]]
    if len(lines) > 20:
        body.append({"type": "TextBlock", "text": f"and {len(lines) - 20} more in KratosForge", "wrap": True})
    return {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None,
            "content": {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
                        "version": "1.4", "body": body}}]}


# Teams posts happen in the agent's loop and in app requests, so one card never holds them long: a
# webhook that doesn't answer gives up after TEAMS_TIMEOUT, and throttling is waited out at most
# TEAMS_ATTEMPTS - 1 times for TEAMS_WAIT_CAP each. The caller's outbox keeps the card for later.
TEAMS_TIMEOUT = (5, 15)  # seconds to connect, then to each read
TEAMS_ATTEMPTS = 3
TEAMS_WAIT_CAP = 10.0


def post_teams(url: str, title: str, lines: list[str], sleep: Callable[[float], None] = time.sleep) -> None:
    """Post one card. A write: only Teams' throttling (429, refused unread) is sent again, as
    Retry-After says (capped). After a 500, 502 or 504, or a dropped connection, the card may have been
    posted: those raise notify.OutcomeUnknown, so the caller's outbox doesn't send it again."""
    http = http_session.session()
    r = send_with_retry(lambda: http.post(url, json=teams_card(title, lines), timeout=TEAMS_TIMEOUT), "POST",
                        sleep=sleep, attempts=TEAMS_ATTEMPTS, wait_cap=TEAMS_WAIT_CAP)
    if r.status_code >= 300:
        raise answered("Teams", r.status_code, _teams_error(r))


def _teams_error(resp: Any) -> str:
    """Teams' own error message, on one line, from its JSON body; nothing when there isn't one."""
    try:
        body = resp.json()
    except (ValueError, AttributeError):
        return ""
    err = body.get("error") if isinstance(body, dict) else None
    message = (err.get("message") if isinstance(err, dict) else err) if err else (body.get("message") if isinstance(body, dict) else None)
    text = one_line(message or "", 200)
    return f": {text}" if text else ""
