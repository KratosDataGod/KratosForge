"""Send each run's OpenLineage event to a catalog address the project sets (WR-695, Preview).

Off until ``openlineage_url`` is set for an environment in environments.toml::

    [dev]
    openlineage_url = "https://lineage.example/api/v1/lineage"

Only HTTPS, and an address can't hold a user name, password, query, ; part or fragment, so no credential is
kept in the project's files. Nor can it be this PC or a private network address. The project only names the
address: each PC decides whether it may be reached. In the app the person says yes to a host once (Allow on the
run's result, kept as ``lineage_hosts`` in this PC's settings); an agent sends only to the hosts agent.toml lists
(``agent.lineage_hosts``) and, when IT's policy sets ``lineage_hosts``, only to those on both lists; and IT's policy ``allow_lineage_send = false`` stops both. After a run on this PC, each table it finished (ok or failed) gets the same RunEvent the
Downloads export writes (meta/openlineage.py): the run's id, result and time, the table's name and where it
is kept, the tables it read (addresses cleaned of passwords, keys and query text), column names and types,
column lineage and derive expressions. Never row data, file contents, tokens or email addresses.

Sending never fails or holds up a run: the tables are written before anything is sent, every error is
caught, each post has a deadline for the whole request (not only for each read), the run's sends together have
one too, and once the catalog can't be reached or is too slow the rest of that run's events aren't tried. What happened is said on each result (``lineage`` and ``lineage_message``).

Each run that had something to send also adds one ``lineage_send`` line to the audit trail of the app or agent
that ran it (WR-450): the catalog's host, how many tables' events were sent and how many weren't, and why not. A
policy or host refusal is recorded too, so the trail shows every host this PC sent run lineage to, or would have.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import socket
import threading
import time
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlparse

SETTING = "openlineage_url"
MAX_URL = 2000
TIMEOUT = (3, 5)  # connect, read: seconds
POST_SECONDS = 10.0  # the whole of one post, however slowly the catalog answers
RUN_SECONDS = 30.0  # all of one run's posts together
OFF_BY_POLICY = "Your organization's policy turns off sending lineage, so nothing was sent."
_log = logging.getLogger(__name__)
_GONE = ("ConnectionError", "ConnectTimeout", "ReadTimeout", "Timeout", "SSLError", "ProxyError")


def check_url(address: Any) -> str | None:
    """What's wrong with an ``openlineage_url``, or None when it can be used (or isn't set)."""
    if address is None or (isinstance(address, str) and not address.strip()):
        return None  # blank is the same as not set: off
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
    if parsed.query or parsed.fragment or parsed.params or ";" in parsed.path:
        return "can't hold ?, ; or # parts, because a key there would be kept in the project's files"
    if not parsed.hostname.isascii():  # a look-alike (Cyrillic а in аpple.com) would read as the real name
        return "must give its host name in ASCII, as its xn-- form for a name in another script"
    if internal(parsed.hostname):
        return "can't be this PC or a private network address (localhost, 127.x, 10.x, 192.168.x, 169.254.x and the like)"
    return None


def internal(host: str) -> bool:
    """``host`` names this PC or is a loopback, private, link-local or reserved IP address, in any form the
    resolver takes (127.1 and 2130706433 are 127.0.0.1). A name that resolves inward is the host OK's job."""
    h = host.strip().rstrip(".").lower()
    if h == "localhost" or h.endswith(".localhost"):
        return True
    try:
        ip: ipaddress.IPv4Address | ipaddress.IPv6Address = ipaddress.ip_address(h)
    except ValueError:
        try:
            ip = ipaddress.IPv4Address(socket.inet_aton(h))
        except OSError:
            return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not ip.is_global


def url_for(project: Any, env: str) -> str:
    """The environment's catalog address, or "" when none is set or it isn't usable (the save gate says why)."""
    address = (getattr(project, "environments", {}) or {}).get(env, {}).get(SETTING)
    if not address or check_url(address) is not None:
        return ""
    return str(address).strip()


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").rstrip(".").lower()


def host_problem(host: Any) -> str | None:
    """Why ``host`` can't be a lineage host (as Allow or agent.lineage_hosts names it), or None."""
    if not isinstance(host, str) or not host.strip() or any(c in host for c in "/:@?#;[] \t"):
        return "isn't a host name, like lineage.contoso.com"
    return check_url(f"https://{host.strip()}/")


def _policy_allows() -> bool:
    from .. import app_settings
    return app_settings.value("allow_lineage_send") is not False


def _hosts_set_by_it() -> bool:
    """Whether the organization's policy sets this PC's lineage hosts, so the person can't add one."""
    from .. import app_settings
    return app_settings.load()["lineage_hosts"]["source"] == "policy"


def _hosts_unknown() -> bool:
    """Whether Group Policy may set this PC's lineage hosts but couldn't be read just now. Then no policy list
    applies at all (app_settings leaves a trust-widening setting at its default while it's unknown), which for
    an agent would mean agent.toml's list alone, wider than the one IT may have fixed (WR-454)."""
    from .. import app_settings
    unknown = app_settings.group_policy_unknown()
    return bool(unknown) and app_settings._unknown("lineage_hosts", unknown)


def pc_hosts() -> list[str]:
    """The catalog hosts the person said yes to on this PC (app settings ``lineage_hosts``)."""
    from .. import app_settings
    return [str(h).strip().rstrip(".").lower() for h in app_settings.value("lineage_hosts") or []
            if host_problem(h) is None]


def allow_host(host: str) -> list[str]:
    """Add ``host`` to this PC's lineage hosts, after the person confirmed it; the list as saved."""
    from .. import app_settings
    if (why := host_problem(host)) is not None:
        raise ValueError(f"{host!r} {why}")
    if not _policy_allows():
        raise ValueError(OFF_BY_POLICY.replace(", so nothing was sent", ""))
    if _hosts_set_by_it():
        from .. import app_settings
        raise ValueError(f"Your organization sets the catalogs this PC sends lineage to, so one can't be added here. "
                         f"{app_settings.ask_it('lineage_hosts')}")
    hosts = pc_hosts()
    host = host.strip().rstrip(".").lower()
    if host not in hosts:
        app_settings.save({"lineage_hosts": [*hosts, host]})
    return pc_hosts()


def send(project: Any, env: str, store: Any, results: list[dict[str, Any]], http: Any = None,
         agent_hosts: Iterable[str] | None = None, audit: Any = None) -> None:
    """Post the OpenLineage event of each run in ``results`` to the environment's catalog address, when one is
    set and this PC may reach it, and say on each result whether it went. ``agent_hosts``: an agent's
    agent.lineage_hosts, used instead of this PC's lineage_hosts. ``audit``: the AuditLog the run's
    ``lineage_send`` line goes to (None: none is written). Never raises: a run's tables are already
    written."""
    try:
        _send(project, env, store, results, http, agent_hosts)
    except Exception as exc:  # noqa: BLE001  # silent-ok: said on each result; a run never fails on lineage
        for r in results:
            if r.get("status") in ("ok", "failed") and "lineage" not in r:
                r["lineage"], r["lineage_message"] = "not sent", f"The lineage event wasn't sent ({type(exc).__name__})."
    if audit is not None:
        _record(audit, project, env, results)


MAX_REASONS = 5  # distinct reasons a lineage_send line keeps: one run's results rarely give more than two


def _record(audit: Any, project: Any, env: str, results: list[dict[str, Any]]) -> None:
    """One ``lineage_send`` audit line for a run that had events for a catalog: nothing when no address is
    set or no table finished. A line that can't be written is logged, never raised: the run is written."""
    try:
        url = url_for(project, env)
        tried = [r for r in results if r.get("lineage") in ("sent", "not sent")]
        if not url or not tried:
            return
        sent = sum(1 for r in tried if r["lineage"] == "sent")
        reasons = sorted({str(r.get("lineage_message") or "") for r in tried if r["lineage"] != "sent"} - {""})
        audit.record("lineage_send", "ok" if sent == len(tried) else "error", 0.0,
                     {"env": env, "catalog_host": _host(url), "tables": len(tried), "sent": sent,
                      "not_sent": len(tried) - sent, "reasons": reasons[:MAX_REASONS]},
                     reason="" if sent == len(tried) else "partial" if sent else "failed")
    except Exception:  # noqa: BLE001  # silent-ok: logged; a run never fails on its lineage record
        _log.exception("Couldn't record where run lineage was sent")


def _refuse(finished: list[dict[str, Any]], message: str, host: str = "") -> None:
    for r in finished:
        r["lineage"], r["lineage_message"] = "not sent", message
        if host:
            r["lineage_host"] = host  # the app offers Allow for it


def _send(project: Any, env: str, store: Any, results: list[dict[str, Any]], http: Any,
          agent_hosts: Iterable[str] | None) -> None:
    url = url_for(project, env)
    finished = [r for r in results if r.get("status") in ("ok", "failed") and r.get("run_id") and r.get("entity")]
    if not url or not finished:
        return
    host = _host(url)
    if not _policy_allows():
        return _refuse(finished, OFF_BY_POLICY)
    if agent_hosts is not None:
        if _hosts_unknown():  # IT's list may be fixed but can't be read: an agent sends nowhere (WR-454)
            return _refuse(finished, f"Group Policy's lineage hosts can't be read or used just now, so nothing was sent to "
                                     f"{host}. The next run tries again. If this keeps happening, ask IT to check "
                                     "the KratosForge policy on this PC.")
        if _hosts_set_by_it() and host not in pc_hosts():  # IT's list binds agents too (WR-451)
            from .. import app_settings
            return _refuse(finished, f"{host} isn't one of the catalogs your organization lets this PC send lineage to, "
                                     f"so nothing was sent. {app_settings.ask_it('lineage_hosts')}")
        if host not in {str(h).strip().rstrip(".").lower() for h in agent_hosts}:
            return _refuse(finished, f"{host} isn't in agent.lineage_hosts in agent.toml, so nothing was sent. Add it there to send lineage to it.")
    elif _hosts_unknown():  # IT's list may be fixed but is unknown: no Allow, which save() would refuse (WR-1012, WR-456)
        return _refuse(finished, f"Group Policy's lineage hosts can't be read or used just now, so nothing was sent to "
                                 f"{host}. The next run tries again. If this keeps happening, ask IT to check the KratosForge "
                                 "policy on this PC.")
    elif host not in pc_hosts():
        if _hosts_set_by_it():  # no Allow: the person can't add to a list IT sets
            from .. import app_settings
            return _refuse(finished, f"{host} isn't one of the catalogs your organization lets this PC send lineage to, "
                                     f"so nothing was sent. {app_settings.ask_it('lineage_hosts')}")
        return _refuse(finished, f"{host} isn't one of this PC's lineage hosts, so nothing was sent. "
                                 "Choose Allow to send there from now on.", host)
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
    started = time.monotonic()
    for r in finished:
        ev = events.get(r["entity"])
        if ev is None:
            r["lineage"], r["lineage_message"] = "not sent", "This run has no start time, so it has no lineage event."
            continue
        if not unreachable and time.monotonic() - started > RUN_SECONDS:
            unreachable = f"Sending stopped after {RUN_SECONDS:g} seconds, so this table's lineage event wasn't sent."
        if unreachable:
            r["lineage"], r["lineage_message"] = "not sent", unreachable
            continue
        try:
            resp = _post(http, url, json.dumps(ev, separators=(",", ":")))
        except _TooSlow:
            r["lineage"] = "not sent"
            r["lineage_message"] = f"{host} didn't answer within {POST_SECONDS:g} seconds, so the lineage event wasn't sent."
            unreachable = r["lineage_message"]  # a catalog this slow holds up every post: the rest aren't tried
            continue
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


class _TooSlow(Exception):
    pass


def _post(http: Any, url: str, body: str) -> Any:
    """One post, given at most POST_SECONDS in all. The socket timeouts only bound each read, so a catalog
    sending a byte at a time could hold a post open for ever: the post runs on a daemon thread the run stops
    waiting for, and the connection is left to close on its own."""
    box: dict[str, Any] = {}

    def go() -> None:
        try:
            box["resp"] = http.post(url, data=body, headers={"Content-Type": "application/json"},
                                    timeout=TIMEOUT, allow_redirects=False)
        except BaseException as exc:  # noqa: BLE001  # silent-ok: raised again on the run's thread below
            box["exc"] = exc

    t = threading.Thread(target=go, name="lineage-post", daemon=True)
    t.start()
    t.join(POST_SECONDS)
    if t.is_alive():
        raise _TooSlow()
    if "exc" in box:
        raise box["exc"]
    return box["resp"]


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
