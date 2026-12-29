"""The account menu: the work accounts saved on this PC, which one KratosForge works as, Add account, and Sign
out of this account (Preview). The chosen account is the setting ``active_account`` (its home_account_id, never
a position in the saved list); every token is taken for it alone (auth.Authenticator ``account``). Only the
person chooses it: no policy sets it, and ``allowed_tenants`` still decides which accounts may sign in at all.

A scheduled run never uses the chosen account: it runs as the account its schedule was made under
(``Service.pinned_account``), or not at all."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from . import app_settings, jsonfile, organizations
from .auth import NO_ACCOUNT
from .redact import describe

_log = logging.getLogger(__name__)

METHODS = {"accounts_list", "account_switch", "account_add", "account_sign_out"}
TENANTS_FILE = "account-organizations.json"  # each account's own Switch organization choice (a guest's host)


def active(settings: dict[str, Any]) -> str:
    """The chosen account as the setting holds it: an id, NO_ACCOUNT once signed out of it, "" never chosen."""
    return str(settings["active_account"]["value"] or "").strip()


def same_account(auth: Any, account: str) -> bool:
    """``auth`` was built for this choice, or the sign-in window it opened made this the choice since."""
    if not hasattr(auth, "account_home"):
        return True  # a stand-in with no accounts (tests, an app identity)
    return getattr(auth, "requested_account", account) == account or (bool(account) and auth.account_home == account)


def settle(auth: Any, account: str, pinned: bool = False) -> None:
    """After building ``auth`` for a choice: on a PC that never chose (an upgrade), the one saved account is the
    choice when there is exactly one, else none is used until a sign-in window picks one. A window that picks one
    when none is chosen saves it. A pinned (scheduled) run takes only its own account, whatever is saved."""
    auth.requested_account = account
    if pinned:
        return
    if account == "":
        try:
            saved = auth.saved_accounts()
        except AttributeError:  # a stand-in with no saved sign-in (tests): left as built
            return
        if len(saved) == 1:
            auth.account_home = saved[0]["id"]
            _save_choice(saved[0]["id"])
        else:
            auth.account_home = NO_ACCOUNT
    auth.chosen = _save_choice


def _save_choice(home: str) -> None:
    try:
        app_settings.save({"active_account": home})
    except (OSError, ValueError) as exc:  # still used for this run; the next start asks again
        _log.warning("Couldn't save the chosen account: %s", describe(exc))


def _tenants(root: Path) -> dict[str, str]:
    try:
        data = json.loads((root / TENANTS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(data, dict) else {}


class AccountsMixin:
    root: Path
    _tables: Any
    _auth_lock: Any

    def _account_row(self, row: dict[str, str], chosen: str) -> dict[str, Any]:
        tenant_name = ""
        for org in organizations.recent(self.root):
            if org.get("tenant_id") == row["tenant"]:
                tenant_name = organizations.label(org)
        domain = row["username"].split("@", 1)[1] if "@" in row["username"] else ""
        return {"id": row["id"], "username": row["username"], "tenant": row["tenant"],
                "organization": tenant_name or domain or row["tenant"], "active": row["id"] == chosen}

    def accounts_list(self) -> dict[str, Any]:
        """The saved accounts, the chosen one marked, for the account menu. Reads the saved sign-in only; an
        account whose organization IT doesn't allow isn't listed. ``account`` tags the answer with the choice it
        was made for, so the app drops an answer that arrives after a switch."""
        auth = self.auth  # type: ignore[attr-defined]
        chosen = getattr(auth, "account_home", "") or ""
        rows = [r for r in auth.saved_accounts() if app_settings.tenant_allowed(r["tenant"])]
        return {"account": chosen if chosen != NO_ACCOUNT else "", "accounts": [self._account_row(r, chosen) for r in rows],
                "fixed_organization": app_settings.load()["sign_in_tenant"]["source"] == "policy"}

    def account_switch(self, account: str) -> dict[str, Any]:
        """Works as another saved account from now on. Calls already running finish as the old one; the app
        reloads its pages. A schedule keeps the account it was made under."""
        auth = self.auth  # type: ignore[attr-defined]
        before = getattr(auth, "account_home", "") or ""
        saved = {r["id"]: r for r in auth.saved_accounts()}
        if account not in saved:
            raise LookupError("That account isn't saved on this PC any more. Add it again from the account menu.")
        if not app_settings.tenant_allowed(saved[account]["tenant"]):
            raise PermissionError("Your organization only allows signing in with its own work accounts, so KratosForge "
                                  "can't switch to this account.")
        self._carry_organization(before, account)
        app_settings.save({"active_account": account})
        self._forget_account_reads()
        return self.accounts_list()

    def account_add(self) -> dict[str, Any]:
        """A sign-in window for any work account; the account it brings becomes the chosen one."""
        auth = self.auth  # type: ignore[attr-defined]
        before = getattr(auth, "account_home", "") or ""
        home = auth.add_account()
        self._carry_organization(before, home)
        app_settings.save({"active_account": home})
        self._forget_account_reads()
        return self.accounts_list()

    def account_sign_out(self) -> dict[str, Any]:
        """Signs out of the chosen account only; the other saved accounts keep their sign-in. Until another is
        chosen, nothing is signed in. Its schedules stop until it signs in again."""
        auth = self.auth  # type: ignore[attr-defined]
        auth.sign_out()
        app_settings.save({"active_account": NO_ACCOUNT})
        self._forget_account_reads()
        return self.accounts_list()

    def _forget_account_reads(self) -> None:
        """What the engine read for the last account: its tables and Monitor's Fabric pipeline runs."""
        self._tables = None
        forget = getattr(self, "forget_fabric_pipeline_runs", None)
        if callable(forget):
            forget()

    def _carry_organization(self, old: str, new: str) -> None:
        """Switch organization is per account: keep the old account's choice, and put back the new one's."""
        current = app_settings.load()["sign_in_tenant"]
        if current["source"] == "policy":
            return  # IT fixed it for every account
        tenants = _tenants(self.root)
        if old and old != NO_ACCOUNT:
            tenants[old] = str(current["value"] or "") if current["source"] == "user" else ""
        try:
            jsonfile.write_json(self.root / TENANTS_FILE, tenants)
        except OSError as exc:
            _log.warning("Couldn't keep this account's organization: %s", describe(exc))
        app_settings.save({"sign_in_tenant": tenants.get(new, "")})
