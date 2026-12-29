"""Create, validate and start Databricks jobs through the Jobs API 2.2 (Preview; tested against fakes,
not a live workspace, and no screen yet: the screen waits for an approved mockup, DBX-003).

    validate_job(spec)            checks a job spec on this PC and sends nothing
    plan_create(spec)             what create would send, and sends nothing
    JobAuthoring.create_job       POST /api/2.2/jobs/create    makes a job (doesn't run it)
    JobAuthoring.run_now          POST /api/2.2/jobs/run-now   starts a run, which bills DBUs
    JobAuthoring.jobs_named       GET  /api/2.2/jobs/list      the jobs of one name, to check after a lost reply

**Strict spec.** validate_job accepts only the create fields listed in ``TOP`` and the task, cluster,
environment and schedule fields below, and refuses any other key by name. A job runs real code on
billed compute, so a field this module doesn't know is refused rather than passed through unread.

**Created paused.** A job is never created to start runs on its own. A ``schedule``, ``trigger`` or
``continuous`` block with ``pause_status`` UNPAUSED is refused, and one without it is sent with
PAUSED (Databricks' default is UNPAUSED). The person unpauses the job in Databricks when it's ready.

**Each write behind its own confirm.** create_job and run_now need a ``RemoteAuthorization`` the
person gave in the app (reason ``confirmed``, never a profile's policy), for that action
(``CREATE_ENGINE`` or ``RUN_ENGINE``) and this workspace host, given in the last
``CONFIRM_SECONDS``. Each authorization is spent by one call: a second call needs a new confirm.
Neither action deletes or overwrites anything, so no typed name is asked (the repo asks a typed name
for deletes, overwrites and Prod; Databricks workspaces have no Prod mapping here yet).

**Never sent twice.** Both writes go through retrying.send_remote with ``repeatable=False``: a
timeout, a dropped connection or a 5xx may mean the job was made or the run started, so the request
isn't sent again and the error says to check first. A 429 (refused unread) is the only answer
send_remote sends again. run_now always sends an ``idempotency_token`` (made here when not given) and
returns it: starting again with the same token can't start a second run (Jobs API run-now).

**Why a sender of its own.** databricks_sql.Client (another workstream's) offers public GET helpers
and named writes but no public generic POST, so the writes here go through ``Sender``, which builds
the request the same way (bearer token, 60 s timeout, send_remote) without touching Client. Reads use
Client.

**Audit.** Like the other engine modules, this one records no audit line itself: the RPC layer
audits every call not in audit.READ_ONLY. No RPC calls this module yet.

Tokens never appear in a message: refusals pass through redact, and only the status, Databricks'
own one-line message and a next step are shown.
"""

from __future__ import annotations

import json
import copy
import datetime as dt
import re
import threading
import time
import uuid
from typing import Any, Callable

from .. import redact
from ..retrying import send_remote
from .authorization import CONFIRM_MINUTES, RemoteAuthorization, RemoteNotAuthorized
from .databricks_auth import DatabricksAuthError, TokenProvider
# _never_sent is kept as an import, not copied: it walks an error's cause, context, reason and args
# for requests' and urllib3's connect failures (19 lines), and Client decides "nothing was sent" with it,
# so a copy could drift from the Client's own answer for the same failure.
from .databricks_sql import Client, _never_sent

CREATE_PATH = "/api/2.2/jobs/create"
RUN_NOW_PATH = "/api/2.2/jobs/run-now"
LIST_PATH = "/api/2.2/jobs/list"
CREATE_ENGINE = "databricks-jobs-create"
RUN_ENGINE = "databricks-jobs-run"
CONFIRM_SECONDS = 120         # a confirm older than this is asked again
TIMEOUT = 60

MAX_TASKS = 100               # this module's own cap; the Jobs API allows more
MAX_TAGS = 25                 # Jobs API: at most 25 tags on a job
MAX_CONCURRENT = 1000         # Jobs API: max_concurrent_runs can't exceed 1000
MAX_ENVIRONMENTS = 10         # Jobs API: environments holds at most 10
MAX_NAME = 4096
MAX_BODY = 4_000_000          # bytes of JSON; far above any real job spec

_KEY = re.compile(r"^[\w\-]{1,100}$", re.ASCII)       # task_key, job_cluster_key, environment_key
_JOB_ID = re.compile(r"^[0-9]{1,19}$")
_IDEMPOTENCY = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # Jobs API: at most 64 characters
_PARAM_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,255}$")
_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")

TOP = ("name", "tasks", "job_clusters", "environments", "schedule", "trigger", "continuous", "max_concurrent_runs", "tags")
TASK = ("task_key", "description", "depends_on", "notebook_task", "sql_task", "python_wheel_task",
        "job_cluster_key", "existing_cluster_id", "environment_key", "libraries", "timeout_seconds")
TASK_TYPES = ("notebook_task", "sql_task", "python_wheel_task")
NOTEBOOK = ("notebook_path", "base_parameters", "source", "warehouse_id")
SQL = ("warehouse_id", "query", "file", "parameters")
WHEEL = ("package_name", "entry_point", "parameters", "named_parameters")
JOB_CLUSTER = ("job_cluster_key", "new_cluster")
NEW_CLUSTER = ("spark_version", "node_type_id", "driver_node_type_id", "num_workers", "autoscale", "spark_conf",
               "custom_tags", "data_security_mode", "policy_id")
ENVIRONMENT = ("environment_key", "spec")
ENV_SPEC = ("client", "environment_version", "dependencies")
SCHEDULE = ("quartz_cron_expression", "timezone_id", "pause_status")
TRIGGER = ("pause_status", "periodic", "file_arrival")
PERIODIC = ("interval", "unit")
PERIODIC_UNITS = ("HOURS", "DAYS", "WEEKS")
FILE_ARRIVAL = ("url", "min_time_between_triggers_seconds", "wait_after_last_change_seconds")
CONTINUOUS = ("pause_status",)
# Blocks that would start runs on their own once unpaused. A job is always created with them PAUSED.
STARTERS = ("schedule", "trigger", "continuous")
PAUSED_NOTE = ("The job is created paused, so nothing runs on its own. Unpause it in Databricks when it's ready, "
               "and each run then bills DBUs.")


class JobSpecError(ValueError):
    """The job spec isn't one this module sends; ``problems`` lists each. Nothing was sent."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        more = f" There are {len(problems)} problems in all." if len(problems) > 1 else ""
        super().__init__(f"{problems[0]}{more} Fix the spec and validate it again. Nothing was sent.")


class JobsError(RuntimeError):
    """Databricks refused or didn't answer a write. ``status`` is the HTTP status (None when no answer
    came). ``maybe_done`` is True when the job may have been made or the run started anyway."""

    def __init__(self, message: str, status: int | None = None, maybe_done: bool = False,
                 idempotency_token: str = ""):
        super().__init__(message)
        self.status = status
        self.maybe_done = maybe_done
        self.idempotency_token = idempotency_token


# ---------------------------------------------------------------- validate


def _unknown(where: str, value: dict[str, Any], allowed: tuple[str, ...], out: list[str]) -> None:
    for key in value:
        if key not in allowed:
            out.append(f"{where} has the field {str(key)[:100]!r}, which this version doesn't send. Remove it, "
                       "or create this job in Databricks.")


def _obj(value: Any, where: str, out: list[str]) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        out.append(f"{where} must be an object. Write it as {{...}}.")
        return None
    return value


def _text(value: Any, where: str, out: list[str], limit: int = 1000) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(c in value for c in "\r\n\x00"):
        out.append(f"{where} must be text of 1 to {limit} characters on one line. Fill it in.")
        return ""
    return value


def _strings(value: Any, where: str, out: list[str]) -> None:
    if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
        out.append(f"{where} must map names to text values. Quote each value.")


def _string_list(value: Any, where: str, out: list[str]) -> None:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        out.append(f"{where} must be a list of text values. Quote each value.")


def _int(value: Any, where: str, low: int, high: int, out: list[str]) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        out.append(f"{where} must be a whole number from {low} to {high}. Change it.")


def _id(value: Any, where: str, out: list[str]) -> None:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        out.append(f"{where} isn't an ID Databricks gives. Copy it from the workspace.")


def _notebook(task: dict[str, Any], where: str, out: list[str]) -> None:
    _unknown(where, task, NOTEBOOK, out)
    path = _text(task.get("notebook_path"), f"{where} notebook_path", out)
    if path and not path.startswith("/"):
        out.append(f"{where} notebook_path must be a full workspace path, like /Workspace/Users/you@contoso.com/etl. "
                   "Write the whole path.")
    if "base_parameters" in task:
        _strings(task["base_parameters"], f"{where} base_parameters", out)
    if task.get("source", "WORKSPACE") != "WORKSPACE":
        out.append(f"{where} source can only be WORKSPACE here, since Git sources aren't sent. Use a workspace notebook.")
    if "warehouse_id" in task:
        _id(task["warehouse_id"], f"{where} warehouse_id", out)


def _sql(task: dict[str, Any], where: str, out: list[str]) -> None:
    _unknown(where, task, SQL, out)
    _id(task.get("warehouse_id"), f"{where} warehouse_id", out)
    kinds = [k for k in ("query", "file") if k in task]
    if len(kinds) != 1:
        out.append(f"{where} needs exactly one of query or file. Pick one.")
    if "query" in task and (q := _obj(task["query"], f"{where} query", out)) is not None:
        _unknown(f"{where} query", q, ("query_id",), out)
        _id(q.get("query_id"), f"{where} query query_id", out)
    if "file" in task and (f := _obj(task["file"], f"{where} file", out)) is not None:
        _unknown(f"{where} file", f, ("path", "source"), out)
        _text(f.get("path"), f"{where} file path", out)
        if f.get("source", "WORKSPACE") != "WORKSPACE":
            out.append(f"{where} file source can only be WORKSPACE here. Use a workspace file.")
    if "parameters" in task:
        _strings(task["parameters"], f"{where} parameters", out)


def _wheel(task: dict[str, Any], where: str, out: list[str]) -> None:
    _unknown(where, task, WHEEL, out)
    _text(task.get("package_name"), f"{where} package_name", out, 200)
    if "entry_point" in task:
        _text(task["entry_point"], f"{where} entry_point", out, 200)
    if "parameters" in task and "named_parameters" in task:
        out.append(f"{where} has both parameters and named_parameters. Keep one of them.")
    if "parameters" in task:
        _string_list(task["parameters"], f"{where} parameters", out)
    if "named_parameters" in task:
        _strings(task["named_parameters"], f"{where} named_parameters", out)


def _libraries(value: Any, where: str, out: list[str]) -> None:
    if not isinstance(value, list):
        out.append(f"{where} libraries must be a list. Write it as [...].")
        return
    for i, lib in enumerate(value):
        here = f"{where} library {i + 1}"
        if (lib := _obj(lib, here, out)) is None:
            continue
        _unknown(here, lib, ("whl", "pypi"), out)
        if len(lib) != 1:
            out.append(f"{here} needs exactly one of whl or pypi. Pick one.")
        if "whl" in lib:
            _text(lib["whl"], f"{here} whl", out)
        if "pypi" in lib and (p := _obj(lib["pypi"], f"{here} pypi", out)) is not None:
            _unknown(f"{here} pypi", p, ("package", "repo"), out)
            _text(p.get("package"), f"{here} pypi package", out, 200)
            if "repo" in p and not _text(p["repo"], f"{here} pypi repo", out, 2000).startswith("https://"):
                out.append(f"{here} pypi repo must be an https:// address of a package index. Fix the address.")


def _task(task: dict[str, Any], i: int, clusters: set[str], environments: set[str], out: list[str]) -> str:
    key = task.get("task_key")
    where = f"Task {key}" if isinstance(key, str) and _KEY.fullmatch(key) else f"Task {i + 1}"
    _unknown(where, task, TASK, out)
    if not (isinstance(key, str) and _KEY.fullmatch(key)):
        out.append(f"{where} needs a task_key of 1 to 100 letters, digits, _ or -. Name the task.")
        key = ""
    if "description" in task:
        _text(task["description"], f"{where} description", out)
    kinds = [k for k in TASK_TYPES if k in task]
    if len(kinds) != 1:
        out.append(f"{where} needs exactly one of notebook_task, sql_task or python_wheel_task. Pick one.")
    compute = [k for k in ("job_cluster_key", "existing_cluster_id", "environment_key") if k in task]
    if len(compute) > 1:
        out.append(f"{where} names more than one compute ({', '.join(compute)}). Keep one.")
    if "job_cluster_key" in task and task["job_cluster_key"] not in clusters:
        out.append(f"{where} uses a job_cluster_key that job_clusters doesn't define. Add the cluster or fix the key.")
    if "existing_cluster_id" in task:
        _id(task["existing_cluster_id"], f"{where} existing_cluster_id", out)
    if "environment_key" in task and task["environment_key"] not in environments:
        out.append(f"{where} uses an environment_key that environments doesn't define. Add the environment or fix the key.")
    for kind in kinds:
        body = _obj(task[kind], f"{where} {kind}", out)
        if body is None:
            continue
        if kind == "notebook_task":
            _notebook(body, f"{where} notebook_task", out)
            if "environment_key" in task:
                out.append(f"{where} is a notebook task, which doesn't take an environment_key. Leave compute out "
                           "to run it serverless.")
        elif kind == "sql_task":
            _sql(body, f"{where} sql_task", out)
            if compute:
                out.append(f"{where} is a SQL task, which runs on its warehouse_id. Remove {compute[0]}.")
        else:
            _wheel(body, f"{where} python_wheel_task", out)
            if not compute:
                out.append(f"{where} is a Python wheel task, which needs a job_cluster_key, an existing_cluster_id "
                           "or an environment_key. Add one.")
    if "libraries" in task:
        _libraries(task["libraries"], where, out)
        if "environment_key" in task or (not compute and "sql_task" not in task):
            out.append(f"{where} has libraries on serverless compute. Put them in its environment's dependencies instead.")
    if "timeout_seconds" in task:
        _int(task["timeout_seconds"], f"{where} timeout_seconds", 0, 7 * 86400, out)
    return str(key)


def _depends(tasks: list[dict[str, Any]], keys: list[str], out: list[str]) -> None:
    graph: dict[str, list[str]] = {}
    for task, key in zip(tasks, keys, strict=True):
        deps = task.get("depends_on", [])
        if not isinstance(deps, list):
            out.append(f"Task {key} depends_on must be a list of objects that each name a task_key. Rewrite it.")
            continue
        names = []
        for d in deps:
            if not isinstance(d, dict) or set(d) != {"task_key"} or d["task_key"] not in keys or d["task_key"] == key:
                out.append(f"Task {key} depends on a task that isn't another task of this job. Name an existing task_key.")
                continue
            names.append(d["task_key"])
        graph[key] = names
    state: dict[str, int] = {}

    def loops(node: str) -> bool:
        state[node] = 1
        for nxt in graph.get(node, []):
            if state.get(nxt) == 1 or (state.get(nxt) is None and loops(nxt)):
                return True
        state[node] = 2
        return False
    if any(state.get(k) is None and loops(k) for k in graph):
        out.append("The tasks' depends_on lists go round in a circle. Remove one dependency so the tasks have an order.")


def _job_clusters(value: Any, out: list[str]) -> set[str]:
    keys: set[str] = set()
    if not isinstance(value, list):
        out.append("job_clusters must be a list. Write it as [...].")
        return keys
    for i, c in enumerate(value):
        where = f"Job cluster {i + 1}"
        if (c := _obj(c, where, out)) is None:
            continue
        _unknown(where, c, JOB_CLUSTER, out)
        key = c.get("job_cluster_key")
        if not (isinstance(key, str) and _KEY.fullmatch(key)) or key in keys:
            out.append(f"{where} needs its own job_cluster_key of 1 to 100 letters, digits, _ or -. Name it.")
        else:
            keys.add(key)
        if (nc := _obj(c.get("new_cluster"), f"{where} new_cluster", out)) is None:
            continue
        _unknown(f"{where} new_cluster", nc, NEW_CLUSTER, out)
        _text(nc.get("spark_version"), f"{where} spark_version", out, 100)
        _text(nc.get("node_type_id"), f"{where} node_type_id", out, 100)
        if ("num_workers" in nc) == ("autoscale" in nc):
            out.append(f"{where} needs exactly one of num_workers or autoscale. Pick one.")
        if "num_workers" in nc:
            _int(nc["num_workers"], f"{where} num_workers", 0, 10000, out)
        if "autoscale" in nc and (a := _obj(nc["autoscale"], f"{where} autoscale", out)) is not None:
            _unknown(f"{where} autoscale", a, ("min_workers", "max_workers"), out)
            _int(a.get("min_workers"), f"{where} min_workers", 0, 10000, out)
            _int(a.get("max_workers"), f"{where} max_workers", 1, 10000, out)
        for k in ("spark_conf", "custom_tags"):
            if k in nc:
                _strings(nc[k], f"{where} {k}", out)
        for k in ("driver_node_type_id", "data_security_mode", "policy_id"):
            if k in nc:
                _text(nc[k], f"{where} {k}", out, 100)
    return keys


def _environments(value: Any, out: list[str]) -> set[str]:
    keys: set[str] = set()
    if not isinstance(value, list) or len(value) > MAX_ENVIRONMENTS:
        out.append(f"environments must be a list of at most {MAX_ENVIRONMENTS}. Write it as [...].")
        return keys
    for i, e in enumerate(value):
        where = f"Environment {i + 1}"
        if (e := _obj(e, where, out)) is None:
            continue
        _unknown(where, e, ENVIRONMENT, out)
        key = e.get("environment_key")
        if not (isinstance(key, str) and _KEY.fullmatch(key)) or key in keys:
            out.append(f"{where} needs its own environment_key of 1 to 100 letters, digits, _ or -. Name it.")
        else:
            keys.add(key)
        if (spec := _obj(e.get("spec"), f"{where} spec", out)) is None:
            continue
        _unknown(f"{where} spec", spec, ENV_SPEC, out)
        if not ("client" in spec or "environment_version" in spec):
            out.append(f"{where} spec needs an environment_version (or client). Add the serverless environment version.")
        for k in ("client", "environment_version"):
            if k in spec:
                _text(spec[k], f"{where} {k}", out, 20)
        if "dependencies" in spec:
            _string_list(spec["dependencies"], f"{where} dependencies", out)
    return keys


def _paused(block: dict[str, Any], where: str, out: list[str]) -> None:
    status = block.get("pause_status", "PAUSED")
    if status == "UNPAUSED":
        out.append(f"{where} pause_status is UNPAUSED, which would start runs on their own. KratosForge creates every "
                   "job paused, so set it to PAUSED or leave it out, and unpause the job in Databricks when it's ready.")
    elif status != "PAUSED":
        out.append(f"{where} pause_status must be PAUSED, or left out. Jobs are created paused here.")


def _schedule(value: Any, out: list[str]) -> None:
    if (s := _obj(value, "schedule", out)) is None:
        return
    _unknown("schedule", s, SCHEDULE, out)
    cron = _text(s.get("quartz_cron_expression"), "schedule quartz_cron_expression", out, 200)
    if cron and len(cron.split()) not in (6, 7):
        out.append("schedule quartz_cron_expression needs 6 or 7 fields, like 0 0 2 * * ? for 2 a.m. daily. Fix it.")
    _text(s.get("timezone_id"), "schedule timezone_id", out, 100)
    _paused(s, "schedule", out)


def _trigger(value: Any, out: list[str]) -> None:
    if (t := _obj(value, "trigger", out)) is None:
        return
    _unknown("trigger", t, TRIGGER, out)
    _paused(t, "trigger", out)
    kinds = [k for k in ("periodic", "file_arrival") if k in t]
    if len(kinds) != 1:
        out.append("trigger needs exactly one of periodic or file_arrival. Pick one.")
    if "periodic" in t and (p := _obj(t["periodic"], "trigger periodic", out)) is not None:
        _unknown("trigger periodic", p, PERIODIC, out)
        _int(p.get("interval"), "trigger periodic interval", 1, 10000, out)
        if p.get("unit") not in PERIODIC_UNITS:
            out.append(f"trigger periodic unit must be one of {', '.join(PERIODIC_UNITS)}. Pick one.")
    if "file_arrival" in t and (f := _obj(t["file_arrival"], "trigger file_arrival", out)) is not None:
        _unknown("trigger file_arrival", f, FILE_ARRIVAL, out)
        _text(f.get("url"), "trigger file_arrival url", out)
        for k in FILE_ARRIVAL[1:]:
            if k in f:
                _int(f[k], f"trigger file_arrival {k}", 0, 86400, out)


def _continuous(value: Any, out: list[str]) -> None:
    if (c := _obj(value, "continuous", out)) is None:
        return
    _unknown("continuous", c, CONTINUOUS, out)
    _paused(c, "continuous", out)


def paused_body(spec: dict[str, Any]) -> dict[str, Any]:
    """The body create sends for a valid ``spec``: a copy with every schedule, trigger and continuous
    block set to PAUSED (Databricks' default when pause_status is left out is UNPAUSED)."""
    body = copy.deepcopy(spec)
    for key in STARTERS:
        if isinstance(body.get(key), dict):
            body[key]["pause_status"] = "PAUSED"
    return body


def problems(spec: Any) -> list[str]:
    """Every reason ``spec`` can't be sent to jobs/create, in plain sentences; empty when it can."""
    out: list[str] = []
    if not isinstance(spec, dict):
        return ["A job spec is an object with a name and a list of tasks. Start from one with both."]
    _unknown("The job", spec, TOP, out)
    _text(spec.get("name"), "The job's name", out, MAX_NAME)
    clusters = _job_clusters(spec["job_clusters"], out) if "job_clusters" in spec else set()
    environments = _environments(spec["environments"], out) if "environments" in spec else set()
    tasks = spec.get("tasks")
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= MAX_TASKS:
        out.append(f"The job needs a tasks list of 1 to {MAX_TASKS} tasks. Add a task.")
    else:
        good = [t for t in tasks if isinstance(t, dict)]
        if len(good) != len(tasks):
            out.append("Each task must be an object with its own task_key. Rewrite the tasks list.")
        keys = [_task(t, i, clusters, environments, out) for i, t in enumerate(good)]
        twice = sorted({k for k in keys if k and keys.count(k) > 1})
        if twice:
            out.append(f"More than one task is called {', '.join(twice)}. Give each task its own task_key.")
        else:
            _depends(good, keys, out)
    starters = [k for k in STARTERS if k in spec]
    if len(starters) > 1:
        out.append(f"The job has {' and '.join(starters)}. A job takes only one of schedule, trigger or continuous. Keep one.")
    if "schedule" in spec:
        _schedule(spec["schedule"], out)
    if "trigger" in spec:
        _trigger(spec["trigger"], out)
    if "continuous" in spec:
        _continuous(spec["continuous"], out)
    if "max_concurrent_runs" in spec:
        _int(spec["max_concurrent_runs"], "max_concurrent_runs", 1, MAX_CONCURRENT, out)
    if "tags" in spec:
        _strings(spec["tags"], "tags", out)
        if isinstance(spec["tags"], dict) and len(spec["tags"]) > MAX_TAGS:
            out.append(f"A job takes at most {MAX_TAGS} tags. Remove some.")
    if not out and len(json.dumps(spec)) > MAX_BODY:
        out.append(f"The job spec is larger than {MAX_BODY // 1_000_000} MB. Make it smaller, "
                   "for example with fewer or shorter parameters.")
    return out


def validate_job(spec: Any) -> dict[str, Any]:
    """Check ``spec`` on this PC. Sends nothing."""
    found = problems(spec)
    if found:
        return {"ok": False, "problems": found, "error": str(JobSpecError(found))}
    starts = [k for k in STARTERS if k in spec]
    return {"ok": True, "problems": [], "tasks": len(spec["tasks"]), "scheduled": bool(starts),
            "note": PAUSED_NOTE if starts else "Creating the job doesn't run it."}


def plan_create(spec: Any) -> dict[str, Any]:
    """What create_job would send for ``spec``, without sending it."""
    checked = validate_job(spec)
    if not checked["ok"]:
        return checked | {"sent": False}
    return {"ok": True, "sent": False, "method": "POST", "path": CREATE_PATH, "body": paused_body(spec),
            "note": checked["note"]}


# ---------------------------------------------------------------- send


class Sender:
    """One POST to the workspace, through retrying.send_remote with ``repeatable=False``. Returns the
    response as it is: the caller reads it. Errors never quote the token."""

    def __init__(self, tokens: TokenProvider, http: Any = None, sleep: Callable[[float], None] = time.sleep):
        if http is None:
            from ..http_session import session
            http = session()
        self.host = tokens.host
        self.tokens = tokens
        self._http = http
        self._sleep = sleep

    def post(self, path: str, body: dict[str, Any]) -> tuple[Any, str]:
        """(response, the token it was sent with). Raises the network error as it came."""
        token = self.tokens.token()
        headers = {"Authorization": f"Bearer {token}"}

        def send() -> Any:
            return self._http.request("POST", self.host + path, headers=headers, timeout=TIMEOUT, json=body)
        resp, _ = send_remote(send, False, self._sleep)
        return resp, token


def _message(resp: Any) -> str:
    try:
        body = resp.json()
    except ValueError:
        body = {}
    text = body.get("message") if isinstance(body, dict) else ""
    return redact.secrets(redact.one_line(text or "")).strip()


_HINTS = {
    CREATE_PATH: {400: "Fix the spec as Databricks says, validate it again, then create it.",
                  403: "Ask a workspace admin to let you create jobs, and for access to the compute and notebooks it uses.",
                  404: "Check the workspace URL."},
    RUN_NOW_PATH: {400: "Check the job ID and its parameters, then start it again.",
                   403: "Ask the job's owner for CAN MANAGE RUN on the job.",
                   404: "Check the job ID in the Jobs list. The job may have been deleted."},
}


class JobAuthoring:
    """Job writes on one workspace. ``client`` (databricks_sql.Client) reads; ``sender`` writes. Both
    must be for the same workspace host.

    The single-use record of confirms (``_spent``) lives on this instance. An RPC that wires this up
    must keep one instance per workspace for the life of the process (or move the spent set to module
    scope); building a new one per call would let one confirm be used again within its 120 seconds.
    It must also build the RemoteAuthorization only from the app's own confirm flow, never from fields
    the caller sends, and keep create and run out of audit.READ_ONLY."""

    _hints = _HINTS   # what to do after a refusal, by path and status; a subclass adds its own paths

    def __init__(self, client: Client, sender: Sender, now: Callable[[], dt.datetime] | None = None):
        if client.host != sender.host:
            raise ValueError("The reader and the sender are for different workspaces. Open one connection.")
        self.client = client
        self.sender = sender
        self.host = client.host
        self._now = now or (lambda: dt.datetime.now(dt.timezone.utc))
        self._spent: set[RemoteAuthorization] = set()
        self._lock = threading.Lock()

    @classmethod
    def for_tokens(cls, tokens: TokenProvider, http: Any = None) -> JobAuthoring:
        return cls(Client(tokens, http), Sender(tokens, http))

    def _require(self, authorization: Any, engine: str, what: str) -> None:
        if not isinstance(authorization, RemoteAuthorization) or authorization.reason != "confirmed":
            raise RemoteNotAuthorized(f"{what} needs your confirm in the app, and a profile's policy can't give it. "
                                      "Confirm it, then try again. Nothing was sent.")
        if authorization.engine != engine or authorization.target != self.host:
            raise RemoteNotAuthorized(f"The confirm was for another action or workspace, not for {what.lower()} on "
                                      f"{self.host}. Confirm this one, then try again. Nothing was sent.")
        now = self._now()
        given = authorization.expires_at - dt.timedelta(minutes=CONFIRM_MINUTES)
        if now >= authorization.expires_at or (now - given).total_seconds() > CONFIRM_SECONDS:
            raise RemoteNotAuthorized(f"The confirm for {what.lower()} is more than {CONFIRM_SECONDS // 60} minutes old. "
                                      "Confirm it again. Nothing was sent.")
        with self._lock:
            if authorization in self._spent:
                raise RemoteNotAuthorized(f"That confirm was already used once. Confirm {what.lower()} again. "
                                          "Nothing was sent.")
            self._spent.add(authorization)

    def _post(self, path: str, body: dict[str, Any], unsure: str, token: str = "") -> dict[str, Any]:
        """Send once. ``unsure`` is what to say when the write may have happened."""
        try:
            resp, sent_with = self.sender.post(path, body)
        except DatabricksAuthError as exc:
            raise JobsError(f"{redact.secrets(str(exc))} Nothing was sent.", idempotency_token=token) from None
        except Exception as exc:  # noqa: BLE001 - every network failure becomes the person's message
            if _never_sent(exc):
                raise JobsError(f"Couldn't reach {self.host} ({type(exc).__name__}). Nothing was sent. Check the "
                                "connection and try again.", idempotency_token=token) from None
            raise JobsError(f"{self.host} didn't answer ({type(exc).__name__}). {unsure}", maybe_done=True,
                            idempotency_token=token) from None
        status = int(resp.status_code)
        if status >= 500:
            raise JobsError(f"Databricks failed the request (HTTP {status}). {unsure}", status, True, token)
        if status == 401:
            self.sender.tokens.drop(sent_with)
            again = self.sender.tokens.sign_in_again or "Sign in to the workspace again."
            raise JobsError(f"Databricks refused the sign-in (HTTP 401). {again} Nothing was created or started.",
                            status, idempotency_token=token)
        if status >= 400:
            said = _message(resp)
            hint = self._hints.get(path, {}).get(status, "Check the request in Databricks and try again.")
            raise JobsError(f"Databricks refused the request (HTTP {status}). " + (f"{said} " if said else "")
                            + f"{hint} Nothing was created or started.", status, idempotency_token=token)
        try:
            reply = resp.json() if resp.content else {}
        except ValueError:
            reply = None
        if not isinstance(reply, dict):
            raise JobsError(f"Databricks answered (HTTP {status}) with something this version can't read. {unsure}",
                            status, True, token)
        return reply

    def create_job(self, spec: Any, authorization: Any) -> dict[str, Any]:
        """Make the job (POST jobs/create), once. Doesn't run it."""
        found = problems(spec)
        if found:
            raise JobSpecError(found)
        self._require(authorization, CREATE_ENGINE, "Creating a job")
        name = str(spec["name"])
        unsure = (f"The job may have been created, so it wasn't sent again. Check the Jobs list for {name!r} "
                  "before you try again.")
        reply = self._post(CREATE_PATH, paused_body(spec), unsure)
        job_id = str(reply.get("job_id", ""))
        if not _JOB_ID.fullmatch(job_id):
            raise JobsError(f"Databricks answered without a job ID. {unsure}", 200, True)
        starts = any(k in spec for k in STARTERS)
        return {"ok": True, "host": self.host, "job_id": job_id, "name": name, "paused": starts,
                "note": PAUSED_NOTE if starts else "The job was created. It runs only when started."}

    def run_now(self, job_id: Any, authorization: Any, idempotency_token: str = "",
                job_parameters: dict[str, str] | None = None) -> dict[str, Any]:
        """Start one run of ``job_id`` (POST jobs/run-now), once. The run bills DBUs. The returned
        ``idempotency_token`` starts no second run if the person starts it again with it."""
        job = str(job_id)
        if not _JOB_ID.fullmatch(job):
            raise ValueError("A job ID is a number. Copy it from the Jobs list. Nothing was sent.")
        token = idempotency_token or str(uuid.uuid4())
        if not _IDEMPOTENCY.fullmatch(token):
            raise ValueError("An idempotency token is 1 to 64 letters, digits, _ or -. Leave it empty to get a new one. "
                             "Nothing was sent.")
        body: dict[str, Any] = {"job_id": int(job), "idempotency_token": token}
        if job_parameters:
            if not all(isinstance(k, str) and _PARAM_NAME.fullmatch(k) and isinstance(v, str)
                       for k, v in job_parameters.items()):
                raise ValueError("Job parameters map names (letters, digits, _, - or .) to text values. Fix them. "
                                 "Nothing was sent.")
            body["job_parameters"] = dict(job_parameters)
        self._require(authorization, RUN_ENGINE, "Starting a job run")
        unsure = ("The run may have started, so it wasn't sent again. Check the job's runs in Monitor, or start it "
                  "again with the same idempotency token, which can't start a second run.")
        reply = self._post(RUN_NOW_PATH, body, unsure, token)
        run_id = str(reply.get("run_id", ""))
        if not _JOB_ID.fullmatch(run_id):
            raise JobsError(f"Databricks answered without a run ID. {unsure}", 200, True, token)
        return {"ok": True, "host": self.host, "job_id": job, "run_id": run_id, "idempotency_token": token}

    def jobs_named(self, name: str) -> list[dict[str, str]]:
        """The jobs called ``name`` (GET jobs/list, a read): what to check after create may have happened."""
        rows = self.client.list(LIST_PATH, "jobs", {"name": str(name)})
        return [{"job_id": str(j.get("job_id", "")), "name": str((j.get("settings") or {}).get("name", "")),
                 "created": str(j.get("created_time", ""))} for j in rows if isinstance(j, dict)]
