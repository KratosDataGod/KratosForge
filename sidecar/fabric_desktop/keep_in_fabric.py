"""Workspaces an organization keeps in Fabric (policy ``keep_in_fabric_workspaces``, Preview).

For a workspace on that list, KratosForge never reads its data onto this PC: no local notebook reads or
writes, no table previews or profiles, no local SQL over its tables, no Side by side, no exports. Work
there runs in Fabric (Run in Fabric, Fabric schedules, Publish), and browsing names, schemas and lineage
still works, since those are metadata.

It's enforced where every PC-side OneLake data access gets its options or its file call:
onelake.storage_options(token, uri), onelake.read_storage_options and onelake.FileStore. A guard test
(tests/test_keep_in_fabric_guard.py) keeps other modules from building OneLake options themselves.

It is a guardrail, not a security boundary. The OneLake token is for the whole storage audience, so a
person can still read whatever their OneLake access allows with another tool, or with a direct call in
a notebook cell. Fabric's own workspace roles and OneLake data access roles are the real control.

Matching is by workspace id only. OneLake also takes a workspace's name in an address, so while any
workspace is kept in Fabric, an address whose workspace part isn't an id, or that can't be parsed, is
refused too. A list that can't be read, or that holds anything but ids and "*", keeps every workspace
in Fabric (app_settings.RESTRICTED), and the message says the setting couldn't be read.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from .redact import describe

_log = logging.getLogger(__name__)

KEY = "keep_in_fabric_workspaces"
EVERY = "*"
_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
# OneLake's hosts: the DFS and blob endpoints, with or without a region in front.
_ONELAKE = re.compile(r"(?:[a-z0-9-]+-)?onelake\.(?:dfs|blob)\.fabric\.microsoft\.com", re.IGNORECASE)


class KeptInFabric(PermissionError):
    """A read or write of a kept-in-Fabric workspace's data on this PC, refused. ``workspace_id`` is
    the id (or the address's workspace part); ``unreadable`` means the policy itself couldn't be read,
    so every workspace is held back until IT fixes it."""

    def __init__(self, workspace_id: str, purpose: str, unreadable: bool = False):
        self.workspace_id = workspace_id
        self.purpose = purpose
        self.unreadable = unreadable
        if unreadable:
            text = ("Your organization's \"Keep in Fabric\" setting couldn't be read, so until IT fixes it, no "
                    "workspace's data is read on this PC. Run in Fabric still works.")
        else:
            text = ("This workspace is kept in Fabric by your organization, so its data can't be read on this PC. "
                    "Run it in Fabric instead.")
        super().__init__(text)


@dataclass(frozen=True)
class Policy:
    """What the policy says now: ``ids`` (lower case), ``every`` for "*", and ``unreadable`` when the
    list couldn't be read or wasn't valid, which also sets ``every``."""
    ids: frozenset[str]
    every: bool
    unreadable: bool

    @property
    def active(self) -> bool:
        return self.every or bool(self.ids)


def policy() -> Policy:
    """The list as it applies now. Policy is read again each call (app_settings caches the file)."""
    from . import app_settings
    raw, error = app_settings.read_policy()
    unreadable = False
    if error or app_settings._restricted(KEY, raw, error):
        unreadable = True
    else:
        unknown = app_settings.group_policy_unknown()
        if unknown and app_settings._unknown(KEY, unknown):
            unreadable = True
    value = app_settings.value(KEY)
    if not app_settings.keep_in_fabric_list_ok(value):  # from any source: a name or a non-text item
        unreadable = True
    items = [str(v).strip().lower() for v in value] if isinstance(value, list) else []
    every = unreadable or EVERY in items
    return Policy(frozenset(i for i in items if i != EVERY), every, unreadable)


def workspace_of(address: str) -> tuple[bool, str]:
    """(is it a OneLake address, its workspace part). ``abfss://<workspace>@onelake.dfs...``,
    ``https://onelake.dfs.../<workspace>/...`` and the blob forms. A local path or another store gives
    (False, ""); a OneLake address that can't be parsed gives (True, "")."""
    text = str(address or "").strip()
    try:
        parts = urlsplit(text)
    except ValueError:
        return ("onelake" in text.lower(), "")
    scheme = parts.scheme.lower()
    if scheme in ("abfss", "abfs"):
        user, _, host = parts.netloc.rpartition("@")
        host = host.split(":", 1)[0]
    elif scheme in ("https", "http"):
        user, host = "", parts.hostname or ""
    else:
        user = host = ""
    if scheme in ("abfss", "abfs", "https", "http"):
        host = host.lower()
        host = host[:-1] if host.endswith(".") else host  # a trailing dot names the same host
        if not _ONELAKE.fullmatch(host):
            # Another Fabric or OneLake address (a regional, private link or table endpoint) is refused
            # while any workspace is kept in Fabric, since its workspace can't be told from it here.
            maybe = "onelake" in host or host.endswith(".fabric.microsoft.com") or (scheme.startswith("abfs") and not host)
            return (True, "") if maybe else (False, "")
        if scheme.startswith("abfs"):
            return True, user
        return True, parts.path.lstrip("/").split("/", 1)[0]
    return ("onelake" in text.lower() and "://" in text, "")


def refusal(address: str, purpose: str, rules: Policy | None = None) -> KeptInFabric | None:
    """Why reading or writing ``address`` on this PC is refused, or None when it's allowed."""
    rules = rules or policy()
    if not rules.active:
        return None
    onelake, workspace = workspace_of(address)
    if not onelake:
        return None
    return refusal_for(workspace, purpose, rules)


def refusal_for(workspace_id: str, purpose: str, rules: Policy | None = None) -> KeptInFabric | None:
    """``refusal`` for a workspace id. A workspace part that isn't an id is refused while any
    workspace is kept in Fabric, since a name can't be matched safely."""
    rules = rules or policy()
    if not rules.active:
        return None
    workspace = str(workspace_id or "").strip()
    if rules.every:
        return KeptInFabric(workspace, purpose, rules.unreadable)
    if not _GUID.fullmatch(workspace) or workspace.lower() in rules.ids:
        return KeptInFabric(workspace, purpose)
    return None


def check(address: str, purpose: str) -> None:
    """Raise KeptInFabric when ``address``'s data may not be read or written on this PC."""
    if (refused := refusal(address, purpose)) is not None:
        _audit(refused)
        raise refused


def check_workspace(workspace_id: str, purpose: str) -> None:
    """``check`` for a workspace id, as the OneLake file API's calls give it."""
    if (refused := refusal_for(workspace_id, purpose)) is not None:
        _audit(refused)
        raise refused


def kept(workspace_id: str) -> bool:
    """Whether a workspace is kept in Fabric, for the screens: no audit line, no exception."""
    return refusal_for(workspace_id, "check") is not None


def summary() -> dict[str, object]:
    """For Settings > Help and about: the ids listed, "*" and whether the list couldn't be read."""
    rules = policy()
    return {"active": rules.active, "every": rules.every, "unreadable": rules.unreadable,
            "workspace_ids": sorted(rules.ids)}


# Where refusals are recorded: the app's or the agent's audit log once it sets one (use_audit_log), else
# this PC's data folder's, as for a notebook kernel's own process.
_LOG: Any = None
# One line per workspace and purpose a minute, so a cell retrying in a loop doesn't fill the trail.
AUDIT_EVERY_SECONDS = 60.0
_LAST: dict[tuple[str, str], float] = {}
_LAST_LOCK = threading.Lock()


def use_audit_log(log: Any) -> None:
    """Record refusals in ``log`` (an audit.AuditLog): the app's service and the agent call this."""
    global _LOG
    _LOG = log


def _audit(refused: KeptInFabric) -> None:
    """An audit line for a refusal: the workspace, what was refused and whether the list couldn't be
    read. Never data. A failure to write it never turns a refusal into an allow."""
    key = (refused.workspace_id.lower(), refused.purpose)
    now = time.monotonic()
    with _LAST_LOCK:
        if now - _LAST.get(key, -AUDIT_EVERY_SECONDS) < AUDIT_EVERY_SECONDS:
            return
        _LAST[key] = now
    try:
        log = _LOG
        if log is None:
            from .app_settings import user_path
            from .audit import AuditLog
            log = AuditLog(user_path().parent / "audit")  # %LOCALAPPDATA%\FabricDesktop\audit, as service.data_dir
        log.record("keep_in_fabric_refused", "refused", 0.0,
                   {"workspace_id": refused.workspace_id[:64], "purpose": refused.purpose[:80],
                    "unreadable": refused.unreadable})
    except Exception as exc:  # noqa: BLE001 - the refusal stands whether or not the line is written
        _log.warning("Couldn't record a Keep in Fabric refusal in the audit trail: %s", describe(exc))
