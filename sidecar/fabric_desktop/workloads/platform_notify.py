"""Telling Teams channels about platform requests, broken shortcuts and deprecated products, once each.

Governance sends one event per change (a request waiting on someone, decided or withdrawn; a
shortcut broken or fixed; a data product deprecated, for the projects that read it; a policy exception
about to end, for whoever asked and the place it covers). Each event goes to the routes whose kinds and domains match it, or to
the default route when none does. An event is posted once per ``dedupe`` key: a shortcut that
stays broken isn't posted again, and ``shortcut.fixed`` is posted only when its break was, then
closes it, so the next break is news again. Quiet hours and Teams being unreachable work as for
incidents (notify.py): messages wait in a SQLite outbox on this machine.

People are named by UPN only. A request's reason and detail never go into a Teams message, which
anyone in the channel can read: the message names the request and says where to open it in the app.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, ContextManager

from .. import redact, sqlitefile
from . import deliver
from .notify import DEFAULT_ROUTE, Outbox, Quiet, flush, post_kept

KINDS = ("request.waiting", "request.decided", "request.withdrawn", "shortcut.broken", "shortcut.fixed",
         "product.deprecated", "incident.impact", "product.changed", "exception.ending")
OPENS = {"request.waiting": "request", "shortcut.broken": "shortcut"}  # kinds that open a dedupe key
CLOSES = {"request.decided": "request.waiting", "request.withdrawn": "request.waiting", "shortcut.fixed": "shortcut.broken"}
VIEWS = {"platform": ("requests",), "shortcuts": ("health",), "metadata": ("links",), "incident": ("detail",),
         "onelake": ("products",), "governance": ("exceptions",)}
SEVERITIES = ("info", "warn")
_UPN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_ROLE = re.compile(r"^(platform_admin|requester|(domain_owner|product_owner|project):[A-Za-z0-9._-]+)$")
_TITLES = {"request.waiting": "Waiting on you", "request.decided": "Decided", "request.withdrawn": "Withdrawn",
           "shortcut.broken": "Shortcut broken", "shortcut.fixed": "Shortcut fixed",
           "product.deprecated": "Data product deprecated", "incident.impact": "Incident upstream of your data",
           "product.changed": "Data product changed", "exception.ending": "Policy exception ending"}
_WHERE = {"requests": "Data mesh > Requests", "health": "Shortcuts > Health", "links": "Data mesh > Products and links > Links",
          "detail": "Monitor > KratosForge > Operations > Incidents", "products": "Data mesh > Products",
          "exceptions": "Platform > Govern > Governance"}


def _strs(value: Any, name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(f"{name} is a list of strings")
    return [v.strip() for v in value if v.strip()]


def validate(event: dict[str, Any]) -> dict[str, Any]:
    """The event in its checked form, or ValueError naming what's wrong with it."""
    if not isinstance(event, dict):
        raise ValueError("an event is an object")
    kind = event.get("kind")
    if kind not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}")
    out: dict[str, Any] = {"kind": kind}
    for key in ("id", "title"):
        value = str(event.get(key) or "").strip()
        if not value:
            raise ValueError(f"{key} is required")
        out[key] = (redact.secrets(value) if key == "title" else value)[:200]
    try:
        out["at"] = dt.datetime.fromisoformat(str(event.get("at") or "")).isoformat()
    except ValueError:
        raise ValueError("at is an ISO 8601 time") from None
    # Title and detail go to Teams, the bell and the notice record: a token or SAS address in them never does.
    out["detail"] = redact.secrets(str(event.get("detail") or ""))[:500]
    out["domain"] = str(event.get("domain") or "")
    out["env"] = str(event.get("env") or "")
    out["severity"] = str(event.get("severity") or "info")
    if out["severity"] not in SEVERITIES:
        raise ValueError(f"severity is one of {', '.join(SEVERITIES)}")
    to = event.get("to") or {}
    if not isinstance(to, dict):
        raise ValueError("to is an object with people and roles")
    people, roles = _strs(to.get("people"), "to.people"), _strs(to.get("roles"), "to.roles")
    if bad := [p for p in people if not _UPN.fullmatch(p)]:
        raise ValueError(f"to.people are UPNs (name@domain), not {bad[0]!r}")
    if bad := [r for r in roles if not _ROLE.fullmatch(r)]:
        raise ValueError(f"to.roles are platform_admin, requester, domain_owner:<id>, product_owner:<id> or "
                         f"project:<name>, not {bad[0]!r}")
    if not people and not roles:
        raise ValueError("to names at least one person or role")
    out["to"] = {"people": people, "roles": roles}
    opened = event.get("open") or {}
    view = opened.get("view") if isinstance(opened, dict) else None
    if not isinstance(view, str) or view not in VIEWS or opened.get("tab") not in VIEWS[view]:
        raise ValueError("open is {view: platform, tab: requests}, {view: shortcuts, tab: health}, "
                         "{view: metadata, tab: links}, {view: incident, tab: detail}, {view: onelake, tab: products} "
                         "or {view: governance, tab: exceptions}")
    out["open"] = {"view": opened["view"], "tab": opened["tab"], "target": str(opened.get("target") or "")}
    out["dedupe"] = str(event.get("dedupe") or f"{kind}:{out['id']}")
    return out


def recipients(to: dict[str, list[str]]) -> str:
    """Who a message is for, in words: UPNs as given, roles by name."""
    names = list(to["people"])
    for role in to["roles"]:
        kind, _, target = role.partition(":")
        names.append({"platform_admin": "platform admins", "requester": "the requester",
                      "domain_owner": f"owners of domain {target}", "product_owner": f"owners of data product {target}",
                      "project": f"the team of project {target}"}[kind])
    return ", ".join(names)


def message(event: dict[str, Any]) -> tuple[str, list[str]]:
    """(title, lines) for one event. A request's detail stays out; a shortcut's says what broke, and a
    deprecated product's when it stops and which links read it."""
    lines = [f"For {recipients(event['to'])}."]
    scope = " · ".join(x for x in (f"Domain {event['domain']}" if event["domain"] else "",
                                   event["env"].title() if event["env"] else "") if x)
    if scope:
        lines.append(scope)
    if event["kind"].startswith(("shortcut.", "incident.", "product.", "exception.")) and event["detail"]:
        lines.append(event["detail"])
    lines.append(f"Open it in KratosForge: {_WHERE[event['open']['tab']]}.")
    return f"{_TITLES[event['kind']]}: {event['title']}", lines


@dataclass(frozen=True)
class PlatformRoute:
    """A channel for some platform events. An empty filter matches everything."""
    name: str
    url: str
    kinds: tuple[str, ...] = ()
    domains: tuple[str, ...] = ()

    def matches(self, event: dict[str, Any]) -> bool:
        def ok(allowed: tuple[str, ...], value: str) -> bool:
            return not allowed or value.lower() in {a.lower() for a in allowed}
        return ok(self.kinds, event["kind"]) and ok(self.domains, event["domain"])

    @staticmethod
    def parse(raw: dict[str, Any]) -> "PlatformRoute":
        name = str(raw.get("name") or "").strip()
        url = str(raw.get("url") or "").strip()
        if not name:
            raise ValueError("every route has a name")
        try:
            url = deliver.check(url)
        except ValueError as exc:
            raise ValueError(f"route {name}: {exc}") from None
        kinds = tuple(_strs(raw.get("kinds"), f"route {name}: kinds"))
        if bad := [k for k in kinds if k not in KINDS]:
            raise ValueError(f"route {name}: {bad[0]!r} isn't a kind; kinds are {', '.join(KINDS)}")
        return PlatformRoute(name, url, kinds, tuple(_strs(raw.get("domains"), f"route {name}: domains")))


@dataclass
class PlatformRouting:
    routes: list[PlatformRoute] = field(default_factory=list)
    quiet: Quiet | None = None

    def by_name(self, name: str) -> PlatformRoute | None:
        return next((r for r in self.routes if r.name == name), None)

    def for_event(self, event: dict[str, Any]) -> list[PlatformRoute]:
        named = [r for r in self.routes if r.name != DEFAULT_ROUTE and r.url and r.matches(event)]
        if named:
            return named
        default = self.by_name(DEFAULT_ROUTE)
        return [default] if default and default.url else []

    @staticmethod
    def parse(raw: dict[str, Any], saved: bool = False) -> "PlatformRouting":
        """``saved``: read back from settings, where quiet hours an older build saved with seconds
        still read (Quiet.parse_saved). Without it (saving), quiet hours are hours and minutes."""
        given = raw.get("routes") if isinstance(raw, dict) else None
        if not isinstance(raw, dict) or not isinstance(given or [], list) or not all(isinstance(r, dict) for r in given or []):
            raise ValueError("The saved notification routes aren't a list of routes. Set the routes again, then save."
                             if saved else "routes is a list of routes")
        routes = [PlatformRoute.parse(r) for r in given or []]
        names = [r.name for r in routes]
        if len(set(names)) != len(names):
            raise ValueError("route names are unique")
        quiet_text = str(raw.get("quiet") or "").strip()
        try:
            read = Quiet.parse_saved if saved else Quiet.parse
            quiet = read(quiet_text, tuple(_strs(raw.get("quiet_exempt"), "quiet_exempt"))) if quiet_text else None
        except ValueError:
            raise ValueError("quiet hours look like 22:00-07:00") from None
        return PlatformRouting(routes, quiet)


class Ledger:
    """Which dedupe keys were posted and which are still open, next to the outbox."""

    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self.path, self.clock = Path(path), clock
        # A file SQLite can't read is moved aside and the ledger starts empty. It forgets what was sent
        # and which breaks are open: an alert already sent may be sent once more, and a fix for a break
        # posted before isn't posted. Nothing else is lost.
        self.set_aside = sqlitefile.open_store(
            self.path, self._first_open,
            then="an alert already sent may be sent once more, and a fix for a break posted before isn't posted")

    def _first_open(self) -> None:
        with self._db() as db:
            sqlitefile.check(db)
            db.execute("CREATE TABLE IF NOT EXISTS sent (key TEXT PRIMARY KEY, kind TEXT, at REAL, open INTEGER)")

    def _db(self) -> ContextManager[sqlite3.Connection]:
        return sqlitefile.transaction(self.path)

    # ``db``: a transaction already open on this ledger's file, so a key changes together with the
    # outbox rows of the same notice (send), or not at all.
    def get(self, key: str, db: sqlite3.Connection | None = None) -> tuple[str, bool] | None:
        if db is None:
            with self._db() as conn:
                return self.get(key, conn)
        row = db.execute("SELECT kind, open FROM sent WHERE key = ?", (key,)).fetchone()
        return (row[0], bool(row[1])) if row else None

    def mark(self, key: str, kind: str, is_open: bool, db: sqlite3.Connection | None = None) -> None:
        if db is None:
            with self._db() as conn:
                return self.mark(key, kind, is_open, conn)
        db.execute("INSERT OR REPLACE INTO sent (key, kind, at, open) VALUES (?, ?, ?, ?)",
                   (key, kind, self.clock(), int(is_open)))
        return None

    def forget(self, key: str, db: sqlite3.Connection | None = None) -> None:
        if db is None:
            with self._db() as conn:
                return self.forget(key, conn)
        db.execute("DELETE FROM sent WHERE key = ?", (key,))
        return None

    def prune(self, older_than: float) -> int:
        """Delete closed and one-off keys last marked more than ``older_than`` seconds ago. Open keys (a
        request still waiting, a shortcut still broken) are never deleted, so they're never posted twice.
        The same one-off event reported again after that long is posted again."""
        with self._db() as db:
            return db.execute("DELETE FROM sent WHERE open = 0 AND at < ?", (self.clock() - older_than,)).rowcount

    def open_keys(self) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute("SELECT key, kind, at FROM sent WHERE open = 1 ORDER BY at").fetchall()
        return [{"key": r[0], "kind": r[1], "at": r[2]} for r in rows]


def _opened_key(event: dict[str, Any]) -> str:
    """The key of the event a closing event closes: ``shortcut.fixed:<id>`` closes ``shortcut.broken:<id>``."""
    opener = CLOSES[event["kind"]]
    key = event["dedupe"]
    return opener + key[len(event["kind"]):] if key.startswith(event["kind"]) else f"{opener}:{event['id']}"


def decide(event: dict[str, Any], ledger: Ledger, db: sqlite3.Connection | None = None) -> str | None:
    """Why this event isn't posted, or None when it should be."""
    seen = ledger.get(event["dedupe"], db)
    if event["kind"] in OPENS:
        return "already posted and still open" if seen and seen[1] else None
    if seen:
        return "already posted"
    if event["kind"] == "shortcut.fixed":
        opened = ledger.get(_opened_key(event), db)
        if not (opened and opened[1]):
            return "its break wasn't posted"
    return None


def _settle(event: dict[str, Any], ledger: Ledger, db: sqlite3.Connection) -> None:
    """The ledger after posting ``event``: its key, the waits it closes, and the fixes it makes news again."""
    ledger.mark(event["dedupe"], event["kind"], event["kind"] in OPENS, db)
    if event["kind"] in OPENS:  # waiting again after a decision: the next decision is news
        for closer in (k for k, v in CLOSES.items() if v == event["kind"]):
            ledger.forget(closer + event["dedupe"][len(event["kind"]):] if event["dedupe"].startswith(event["kind"])
                          else f"{closer}:{event['id']}", db)
    if event["kind"] in CLOSES:
        opened = _opened_key(event)
        if ledger.get(opened, db):
            ledger.mark(opened, CLOSES[event["kind"]], False, db)
        if event["kind"] == "shortcut.fixed":
            ledger.forget(event["dedupe"], db)  # the next fix of the next break is news again
            ledger.forget(opened, db)


def send(events: list[dict[str, Any]], routing: PlatformRouting, outbox: Outbox, ledger: Ledger,
         post: Callable[[str, str, list[str]], None], now: dt.datetime | None = None) -> dict[str, Any]:
    """Post what these (validated) events need, after anything still waiting. A failed post never
    raises: the message waits in the outbox. The outbox and the ledger must be one file.

    Returns counts plus one result per event: ``sent``, ``queued`` (Teams unreachable, retried
    on the next call), ``held`` (quiet hours), ``unconfirmed`` (sent with no answer, so it may have
    arrived and isn't sent again) or ``skipped`` with the reason. ``dropped``, ``unconfirmed``,
    ``waiting``, ``error`` and a failing route's rest between tries are as for notify.send."""
    if outbox.path != ledger.path:  # a caller's mistake, not a delivery problem
        raise ValueError("the outbox and the ledger are one file, so a notice and its key are kept together")
    now = now or dt.datetime.fromtimestamp(outbox.clock()).astimezone()
    sent = queued = held = 0
    dropped = outbox.trim()  # never sent: the caller logs and counts them
    down = outbox.resting({r.name: r.url for r in routing.routes})
    failed: dict[str, str] = {}
    unconfirmed: list[int] = []
    sent += flush(outbox, routing.by_name, post, down, failed, "From {when}; it couldn't be sent then.", unconfirmed)
    results: list[dict[str, Any]] = []
    for event in events:
        live: list[tuple[int, PlatformRoute]] = []
        # One transaction per notice: its key and its outbox rows are kept together or not at all, and
        # IMMEDIATE makes another process sending the same notice wait, then find it already posted.
        with sqlitefile.transaction(outbox.path) as db:
            db.execute("BEGIN IMMEDIATE")
            why = decide(event, ledger, db)
            routes = routing.for_event(event) if why is None else []
            if why is None and not routes:
                why = "no route matches and no default route is set"
            if why:
                results.append({"dedupe": event["dedupe"], "result": "skipped", "reason": why})
                continue
            title, lines = message(event)
            hold = routing.quiet.until(now, event["severity"]) if routing.quiet else None
            outcome = "sent"
            for r in routes:
                if hold:
                    outbox.add(title, lines, "", route=r.name, not_before=hold.timestamp(), db=db)
                    held += 1
                    outcome = "held"
                elif r.name in down:
                    outbox.add(title, lines, down[r.name], route=r.name, db=db)
                    queued += 1
                    outcome = "queued" if outcome == "sent" else outcome
                else:
                    live.append((outbox.sending(title, lines, route=r.name, db=db), r))
            # Kept messages are in the outbox and will go out: the key counts as posted.
            _settle(event, ledger, db)
        for item_id, r in live:  # posted after the commit: a stop from here on leaves them in the outbox
            if r.name in down:  # failed for an earlier notice in this call: it waits with the rest
                outbox.not_sent(item_id, down[r.name])
                ok = False
            else:
                ok = post_kept(outbox, item_id, r, title, lines, post, down, failed, unconfirmed)
            sent += ok
            if ok:
                continue
            if item_id in unconfirmed:
                outcome = "unconfirmed" if outcome in ("sent", "queued") else outcome
            else:
                queued += 1
                outcome = "queued" if outcome == "sent" else outcome
        results.append({"dedupe": event["dedupe"], "result": outcome, "routes": [r.name for r in routes]})
    return {"sent": sent, "queued": queued, "held": held, "dropped": dropped, "unconfirmed": len(unconfirmed),
            "waiting": outbox.count(), "events": results, "error": next(iter(failed.values()), None)}
