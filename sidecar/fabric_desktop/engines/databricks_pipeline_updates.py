"""Start an update of a Lakeflow declarative pipeline through the Pipelines API (DBX-004, Preview; tested
against fakes, not a live workspace, and no screen yet: a screen waits for an approved mockup).

    plan_update(pipeline_id, options)   checks the options on this PC and sends nothing
    PipelineUpdates.start               POST /api/2.0/pipelines/{id}/updates   starts an update, which bills DBUs
    PipelineUpdates.recent_updates      GET  /api/2.0/pipelines/{id}/updates   the latest updates, to check after a lost reply

Building, checking, deploying and watching a pipeline already have their homes: databricks_bundle_check
and databricks_pipeline_sources check a bundle's pipelines on this PC, databricks_bundles deploys them,
and Monitor > Databricks reads their updates. This module only starts one.

Source: the Databricks SDK for Python 0.172.0, ``databricks/sdk/service/pipelines.py`` (PipelinesAPI.
start_update, list_updates and get, and their types), read 2026-12-03:
- start_update: "Starts a new update for the pipeline. If there is already an active update for the
  pipeline, the request will fail and the active update will remain running."
- full_refresh: "If true, this update will reset all tables before running."
- full_refresh_selection: "A list of tables to update with fullRefresh. If both refresh_selection and
  full_refresh_selection are empty, this is a full graph update. Full Refresh on a table means that the
  states of the table will be reset before the refresh." refresh_selection: "A list of tables to update
  without fullRefresh."
- validate_only: "this update only validates the correctness of pipeline source code but does not
  materialize or publish any datasets."
- development: "Reuses compute for faster iteration and disables automatic retries. Not recommended for
  production."
- The response is ``update_id``. GetPipelineResponse has ``name``, ``state`` and ``latest_updates``
  (``update_id``, ``state``, ``creation_time``); UpdateInfoState lists CANCELED, COMPLETED, CREATED,
  FAILED, INITIALIZING, QUEUED, RESETTING, RUNNING, SETTING_UP_TABLES, STOPPING, WAITING_FOR_RESOURCES.

**Strict options.** Only ``refresh_selection``, ``full_refresh``, ``full_refresh_selection``,
``validate_only`` and ``development`` are sent. Any other key, such as ``rewind_spec``,
``replace_where_overrides`` or ``reset_checkpoint_selection``, is refused by name: it isn't offered yet.
Two rules are this module's own, not the API's: ``full_refresh`` isn't sent with a selection, so it is
clear which tables are reset, and ``validate_only`` isn't sent with a reset, since a validation
materializes nothing.

**A reset needs the name typed.** ``full_refresh`` and ``full_refresh_selection`` reset tables' state,
so starting one needs the pipeline's name typed back exactly, as for any overwrite in this app.

**One confirm, one send.** start needs a ``RemoteAuthorization`` the person gave in the app for
``UPDATE_ENGINE`` on this workspace host, in the last two minutes, and spends it (JobAuthoring's check).
The pipeline is read first: when an update is already active, nothing is sent. The POST goes through
retrying.send_remote with ``repeatable=False``: after a timeout or a 5xx the update may have started,
so it isn't sent again and the message says to check the pipeline's updates first. Whether a
validate-only update starts compute is UNVERIFIED; every update is treated as one that may bill DBUs.

Like JobAuthoring, nothing here writes an audit line, and no RPC calls it yet. An RPC that does must keep
one instance per workspace, build the authorization only from the app's confirm flow, and keep start
out of audit.READ_ONLY.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Callable

from .databricks_auth import TokenProvider
from .databricks_job_authoring import _HINTS, _ID, JobAuthoring, JobsError, Sender
from .databricks_sql import Client

UPDATE_ENGINE = "databricks-pipelines-update"
PIPELINES = "/api/2.0/pipelines"
OPTIONS = ("refresh_selection", "full_refresh", "full_refresh_selection", "validate_only", "development")
MAX_SELECTION = 100           # this module's own cap on tables named in one update
MAX_TABLE = 255
ACTIVE = ("CREATED", "QUEUED", "INITIALIZING", "RESETTING", "SETTING_UP_TABLES", "RUNNING", "WAITING_FOR_RESOURCES",
          "STOPPING")
RECENT = 5


class PipelineOptionsError(ValueError):
    """The options aren't ones this module sends; ``problems`` lists each. Nothing was sent."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        more = f" There are {len(problems)} problems in all." if len(problems) > 1 else ""
        super().__init__(f"{problems[0]}{more} Fix the options and try again. Nothing was sent.")


def _pipeline_id(value: Any) -> str:
    text = str(value) if isinstance(value, str) else ""
    if not _ID.fullmatch(text):
        raise ValueError("A pipeline ID is letters, digits and dashes, like 3f2a7c1e-.... Copy it from the pipeline's "
                         "page in Databricks. Nothing was sent.")
    return text


def _tables(value: Any, where: str, out: list[str]) -> list[str]:
    if not isinstance(value, list) or not value:
        out.append(f"{where} is a list of one or more table names.")
        return []
    if len(value) > MAX_SELECTION:
        out.append(f"{where} names {len(value)} tables. This version sends at most {MAX_SELECTION}; start more updates "
                   "or refresh the whole pipeline.")
        return []
    seen: set[str] = set()
    names: list[str] = []
    for i, name in enumerate(value):
        if not isinstance(name, str) or not name.strip() or len(name) > MAX_TABLE or not name.isprintable():
            out.append(f"{where}[{i}] is a table name of 1 to {MAX_TABLE} printable characters.")
            continue
        if name.lower() in seen:
            out.append(f"{where} names {name[:100]!r} twice. Name each table once.")
            continue
        seen.add(name.lower())
        names.append(name)
    return names


def problems(options: Any) -> list[str]:
    """What's wrong with ``options`` for one update, by field. Empty means start would send them."""
    if options is None:
        return []
    if not isinstance(options, dict):
        return ["The options are a mapping of field to value, like {\"refresh_selection\": [\"orders\"]}."]
    out: list[str] = []
    for key in options:
        if key not in OPTIONS:
            out.append(f"The options have {str(key)[:100]!r}, which this version doesn't send. Remove it, or start "
                       "that update in Databricks.")
    for flag in ("full_refresh", "validate_only", "development"):
        if flag in options and not isinstance(options[flag], bool):
            out.append(f"{flag} is true or false.")
    picked = [k for k in ("refresh_selection", "full_refresh_selection") if k in options]
    sets = {k: {n.lower() for n in _tables(options[k], k, out)} for k in picked}
    if len(sets) == 2 and sets["refresh_selection"] & sets["full_refresh_selection"]:
        both = sorted(sets["refresh_selection"] & sets["full_refresh_selection"])[0]
        out.append(f"{both[:100]!r} is in both refresh_selection and full_refresh_selection. Put it in one.")
    if options.get("full_refresh") is True and picked:
        out.append("full_refresh resets every table, so it isn't sent with a selection. Use full_refresh_selection "
                   "for some tables, or full_refresh alone for all.")
    if options.get("validate_only") is True and (options.get("full_refresh") is True or "full_refresh_selection" in options):
        out.append("A validate-only update materializes nothing, so it isn't sent with a reset. Remove full_refresh "
                   "and full_refresh_selection.")
    return out


def resets(options: dict[str, Any] | None) -> list[str] | bool:
    """True when every table is reset, the tables reset when some are, else False."""
    options = options or {}
    if options.get("full_refresh") is True:
        return True
    return list(options.get("full_refresh_selection") or []) or False


def plan_update(pipeline_id: Any, options: Any = None) -> dict[str, Any]:
    """What start would send, and what it would reset, on this PC. Sends nothing."""
    pid = _pipeline_id(pipeline_id)
    found = problems(options)
    if found:
        return {"ok": False, "pipeline_id": pid, "problems": found}
    body = {k: (list(v) if isinstance(v, list) else v) for k, v in (options or {}).items()}
    reset = resets(body)
    if body.get("validate_only"):
        what = "a validation of the pipeline's source code, which materializes nothing"
    elif reset is True:
        what = "every table, reset first"
    else:
        parts = [", ".join(body["refresh_selection"])] if body.get("refresh_selection") else []
        parts += [", ".join(reset) + ", reset first"] if reset else []
        what = " and ".join(parts) or "the whole pipeline"
    return {"ok": True, "pipeline_id": pid, "path": f"{PIPELINES}/{pid}/updates", "body": body, "resets": reset,
            "needs_typed_name": bool(reset),
            "note": f"Starts an update of {what}. It may start compute, which bills DBUs."
                    + (" Resetting clears the tables' state, so type the pipeline's name to start it." if reset else "")}


class PipelineUpdates(JobAuthoring):
    """Pipeline updates on one workspace. Reuses JobAuthoring's confirm check (single use, two minutes,
    this host) and its send-once POST; its own refusal hints are added for the updates path."""

    def __init__(self, client: Client, sender: Sender, now: Callable[[], dt.datetime] | None = None):
        super().__init__(client, sender, now)
        self._hints = dict(_HINTS)

    def _hint_for(self, path: str) -> None:
        self._hints[path] = {
            400: "Check the options and the table names against the pipeline, then start it again.",
            403: "Ask the pipeline's owner for CAN RUN on the pipeline.",
            404: "Check the pipeline ID. The pipeline may have been deleted.",
            409: "An update is already running. Wait for it, or stop it in Databricks.",
        }

    @classmethod
    def for_tokens(cls, tokens: TokenProvider, http: Any = None) -> PipelineUpdates:
        return cls(Client(tokens, http), Sender(tokens, http))

    def _pipeline(self, pid: str) -> dict[str, Any]:
        got = self.client.get(f"{PIPELINES}/{pid}")
        return got if isinstance(got, dict) else {}

    def start(self, pipeline_id: Any, authorization: Any, options: Any = None, typed_name: str = "") -> dict[str, Any]:
        """Start one update (POST pipelines/{id}/updates), once. It may bill DBUs."""
        plan = plan_update(pipeline_id, options)
        if not plan["ok"]:
            raise PipelineOptionsError(plan["problems"])
        pid = plan["pipeline_id"]
        self._require(authorization, UPDATE_ENGINE, "Starting a pipeline update")
        pipeline = self._pipeline(pid)
        name = str(pipeline.get("name") or "")
        active = [u for u in pipeline.get("latest_updates") or [] if isinstance(u, dict) and u.get("state") in ACTIVE]
        if active:
            raise JobsError(f"Pipeline {name or pid!r} already has an update {str(active[0]['state']).lower()}. Wait for "
                            "it to finish, or stop it in Databricks. Nothing was sent.")
        if plan["needs_typed_name"] and (not name or typed_name != name):
            raise JobsError("This update resets tables, so type the pipeline's name exactly as Databricks shows it"
                            + (f" ({name})" if name else "") + ". Nothing was sent.")
        path = plan["path"]
        self._hint_for(path)
        unsure = (f"The update may have started, so it wasn't sent again. Check the updates of {name or pid!r} in "
                  "Monitor before you start it again.")
        reply = self._post(path, plan["body"], unsure)
        update_id = str(reply.get("update_id", ""))
        if not _ID.fullmatch(update_id):
            raise JobsError(f"Databricks answered without an update ID. {unsure}", 200, True)
        return {"ok": True, "host": self.host, "pipeline_id": pid, "name": name, "update_id": update_id,
                "resets": plan["resets"], "note": plan["note"]}

    def recent_updates(self, pipeline_id: Any) -> list[dict[str, Any]]:
        """The latest updates (GET pipelines/{id}/updates, a read): what to check after start may have happened."""
        pid = _pipeline_id(pipeline_id)
        got = self.client.get(f"{PIPELINES}/{pid}/updates", {"max_results": str(RECENT)})
        rows = got.get("updates") if isinstance(got, dict) else None
        return [{"update_id": str(u.get("update_id", "")), "state": str(u.get("state", "")),
                 "created": u.get("creation_time") if isinstance(u.get("creation_time"), int) else None,
                 "full_refresh": u.get("full_refresh") is True, "validate_only": u.get("validate_only") is True}
                for u in (rows if isinstance(rows, list) else [])[:RECENT] if isinstance(u, dict)]
