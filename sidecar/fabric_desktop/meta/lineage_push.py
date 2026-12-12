"""Send each run's OpenLineage event to a catalog address the project sets (WR-695, Preview).

Off until ``openlineage_url`` is set for an environment in environments.toml::

    [dev]
    openlineage_url = "https://lineage.example/api/v1/lineage"

Only HTTPS, and an address can't hold a user name, password, query or fragment, so no credential is kept in
the project's files. After a run on this PC, each table it finished (ok or failed) gets the same RunEvent the
Downloads export writes (meta/openlineage.py): the run's id, result and time, the table's name and where it
is kept, the tables it read (addresses cleaned of passwords, keys and query text), column names and types,
column lineage and derive expressions. Never row data, file contents, tokens or email addresses.

Sending never fails or holds up a run: the tables are written before anything is sent, every error is
caught, each post has a short time limit, and once the catalog can't be reached the rest of that run's
events aren't tried. What happened is said on each result (``lineage`` and ``lineage_message``).
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

SETTING = "openlineage_url"
MAX_URL = 2000
TIMEOUT = (3, 5)  # connect, read: seconds
_GONE = ("ConnectionError", "ConnectTimeout", "ReadTimeout", "Timeout", "SSLError", "ProxyError")


def check_url(address: Any) -> str | None:
    """What's wrong with an ``openlineage_url``, or None when it can be used (or isn't set)."""
    if address is None or address == "":
        return None
    if not isinstance(address, str):
        return "must be an address in quotes, like \"https://lineage.example/api/v1/lineage\""
    if len(address) > MAX_URL:
        return f"is longer than {MAX_URL} characters"
    try:
        parsed = urlparse(address.strip())
        _ = parsed.port  # a port that isn't a number raises here
    except ValueError:
        return "isn't a web address. Use one like \"https://lineage.example/api/v1/lineage\""
    if parsed.scheme != "https" or not parsed.hostname:
        return "must start with https://"
    if parsed.username or parsed.password:
        return "can't hold a user name or password, because the project's files aren't a safe place for them"
    if parsed.query or parsed.fragment:
        return "can't hold ? or # parts, because a key there would be kept in the project's files"
    return None


def url_for(project: Any, env: str) -> str:
    """The environment's catalog address, or "" when none is set or it isn't usable (the save gate says why)."""
    address = (getattr(project, "environments", {}) or {}).get(env, {}).get(SETTING)
    if not address or check_url(address) is not None:
        return ""
    return str(address).strip()


def _host(url: str) -> str:
    return urlparse(url).hostname or "the catalog"


def send(project: Any, env: str, store: Any, results: list[dict[str, Any]], http: Any = None) -> None:
    """Post the OpenLineage event of each run in ``results`` to the environment's catalog address, when one is
    set, and say on each result whether it went. Never raises: a run's tables are already written."""
    try:
        _send(project, env, store, results, http)
    except Exception as exc:  # noqa: BLE001  # silent-ok: said on each result; a run never fails on lineage
        for r in results:
            if r.get("status") in ("ok", "failed") and "lineage" not in r:
                r["lineage"], r["lineage_message"] = "not sent", f"The lineage event wasn't sent ({type(exc).__name__})."


def _send(project: Any, env: str, store: Any, results: list[dict[str, Any]], http: Any) -> None:
    url = url_for(project, env)
    finished = [r for r in results if r.get("status") in ("ok", "failed") and r.get("run_id") and r.get("entity")]
    if not url or not finished:
        return
    host = _host(url)
    try:
        events = _events(project, env, store, finished)
    except Exception as exc:  # noqa: BLE001  # silent-ok: said on every result below; the run is already written
        for r in finished:
            r["lineage"], r["lineage_message"] = "not sent", f"Couldn't make the lineage event ({type(exc).__name__})."
        return
    if http is None:
        from .. import http_session
        http = http_session.session()
    unreachable = ""
    for r in finished:
        ev = events.get(r["entity"])
        if ev is None:
            r["lineage"], r["lineage_message"] = "not sent", "This run has no start time, so it has no lineage event."
            continue
        if unreachable:
            r["lineage"], r["lineage_message"] = "not sent", unreachable
            continue
        try:
            resp = http.post(url, data=json.dumps(ev, separators=(",", ":")),
                             headers={"Content-Type": "application/json"}, timeout=TIMEOUT, allow_redirects=False)
        except Exception as exc:  # noqa: BLE001  # silent-ok: said on the result; a run never fails on lineage
            why = type(exc).__name__
            r["lineage"] = "not sent"
            r["lineage_message"] = f"{host} couldn't be reached ({why}), so the lineage event wasn't sent."
            if why in _GONE:  # the catalog is down or blocked: the rest of this run's events aren't tried
                unreachable = r["lineage_message"]
            continue
        if 200 <= resp.status_code < 300:
            r["lineage"], r["lineage_message"] = "sent", f"Lineage event sent to {host}."
        else:
            r["lineage"] = "not sent"
            r["lineage_message"] = f"{host} answered {resp.status_code}, so the lineage event wasn't accepted."


def _events(project: Any, env: str, store: Any, finished: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each finished run's event, by entity: built from its run_log row, as the Downloads export builds them."""
    import polars as pl

    from . import openlineage
    from .store import OneLakeStore

    ids = sorted({str(r["run_id"]) for r in finished})
    wanted = {(str(r["run_id"]), str(r["entity"])) for r in finished}
    rows = json.loads(store.meta_where("run_log", pl.col("run_id").is_in(ids))
                      .select("run_id", "entity", "status", "started_at", "seconds").write_json())
    rows = [row for row in rows if (str(row.get("run_id")), str(row.get("entity"))) in wanted]
    workspace = store.workspace_id if isinstance(store, OneLakeStore) else None
    out = openlineage.run_events(project, rows, env, workspace)
    by_job = {str(ev["job"]["name"]): ev for ev in out["events"]}
    return {str(r["entity"]): by_job[job] for r in finished
            if (job := openlineage._safe_name(r["entity"])) in by_job}
