"""WR-1372: the account switcher's engine (Preview). KratosForge works as the account chosen in the account menu, by
its id, never by its place in the saved list; signing out of it leaves the other accounts; a schedule runs as the
account it was made under or not at all; no policy chooses the account."""

from __future__ import annotations

import ast
import base64
import json
from pathlib import Path

import pytest

from fabric_desktop import accounts_service, app_settings, auth, credentials
from fabric_desktop.local_schedules import LocalSchedules

A = "aaaaaaaa-0000-0000-0000-000000000001"
B = "bbbbbbbb-0000-0000-0000-000000000002"
TID = "cccccccc-0000-0000-0000-000000000003"
OTHER_TID = "dddddddd-0000-0000-0000-000000000004"
FABRIC = "https://api.fabric.microsoft.com/.default"


def _b64(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


def _jwt(**claims) -> str:
    return f"e30.{_b64(claims)}.sig"


def _save_tokens(cache, uid: str, tid: str = TID, client_id: str = auth.MICROSOFT_CLIENT_ID, scope: str = FABRIC) -> None:
    """A real MSAL cache entry set for ``uid``, as a sign-in leaves it."""
    claims = {"oid": uid, "tid": tid, "sub": uid, "iss": f"https://login.microsoftonline.com/{tid}/v2.0",
              "aud": client_id, "preferred_username": uid[:4] + "@contoso.com"}
    cache.add({"client_id": client_id, "scope": [scope],
               "token_endpoint": "https://login.microsoftonline.com/organizations/oauth2/v2.0/token",
               "response": {"access_token": _jwt(oid=uid, tid=tid), "refresh_token": f"rt-{uid[:4]}",
                            "id_token": f"e30.{_b64(claims)}.sig", "client_info": _b64({"uid": uid, "utid": tid}),
                            "expires_in": 3600, "token_type": "Bearer"}, "data": {}})


def _two_accounts(tmp_path: Path, first: str = A, **kw) -> auth.Authenticator:
    path = tmp_path / "msal_cache.bin"
    seed = auth.Authenticator(cache_path=path)
    for uid in ((A, B) if first == A else (B, A)):
        _save_tokens(seed.cache, uid, OTHER_TID if uid == B and kw.pop("b_elsewhere", False) else TID)
    return auth.Authenticator(cache_path=path, **kw)


def _oid(token: str | None) -> str:
    return auth._token_claims(token or "").get("oid", "")


# ---- Security condition 1: one saved file, every token path takes the chosen account

ALLOWED = {"_accounts", "saved_accounts", "_home_of", "_keep_chosen_account", "forget_account", "_sign_in",
           "_drop_other_accounts", "sign_out", "_same_account_token"}


def test_no_token_path_takes_the_first_saved_account():
    tree = ast.parse(Path(auth.__file__).read_text(encoding="utf-8"))
    users = set()
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for node in ast.walk(fn):
                if isinstance(node, ast.Attribute) and node.attr == "get_accounts":
                    users.add(fn.name)
                if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Call)
                        and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == "get_accounts"):
                    pytest.fail(f"{fn.name} takes get_accounts()[...]: take the chosen account through _accounts()")
    assert users <= ALLOWED, f"{sorted(users - ALLOWED)} read every saved account: take the chosen one through _accounts()"
    # Each allowed one lists accounts to manage them (add, drop, sign out) or to tell whose a window's tokens are.


@pytest.mark.parametrize("first", [A, B])
@pytest.mark.parametrize("chosen", [A, B])
def test_every_token_path_answers_for_the_chosen_account_whatever_the_order(tmp_path, first, chosen):
    a = _two_accounts(tmp_path, first, account=f"{chosen}.{TID}", interactive=False)
    assert _oid(a.silent_token([FABRIC])) == chosen
    assert _oid(a._token([FABRIC])) == chosen
    assert a.signed_in_object_id() == chosen
    assert a.signed_in_user() == chosen[:4] + "@contoso.com"
    assert a.home_tenant() == TID


def test_no_account_chosen_uses_none_of_the_saved_ones(tmp_path):
    a = _two_accounts(tmp_path, account=auth.NO_ACCOUNT, interactive=False)
    assert a.silent_token([FABRIC]) is None
    assert a.signed_in_user() is None
    with pytest.raises(auth.SignInRequired):
        a._token([FABRIC])
    assert {r["id"] for r in a.saved_accounts()} == {f"{A}.{TID}", f"{B}.{TID}"}  # still listed in the menu


def test_signing_out_of_the_chosen_account_leaves_the_other(tmp_path):
    a = _two_accounts(tmp_path, account=f"{A}.{TID}")
    a.sign_out()
    fresh = auth.Authenticator(cache_path=tmp_path / "msal_cache.bin", account=f"{B}.{TID}", interactive=False)
    assert [r["id"] for r in fresh.saved_accounts()] == [f"{B}.{TID}"]
    assert _oid(fresh.silent_token([FABRIC])) == B
    rts = list(auth.msal.TokenCache.search(fresh.cache, fresh.cache.CredentialType.REFRESH_TOKEN))
    assert {rt["home_account_id"] for rt in rts} == {f"{B}.{TID}"}


def test_forgetting_one_account_keeps_the_others_tokens(tmp_path):
    a = _two_accounts(tmp_path)
    a.forget_account(f"{B}.{TID}")
    assert [r["id"] for r in a.saved_accounts()] == [f"{A}.{TID}"]
    assert not list(auth.msal.TokenCache.search(a.cache, a.cache.CredentialType.ACCESS_TOKEN,
                                                query={"home_account_id": f"{B}.{TID}"}))


def test_the_companion_takes_the_chosen_account_not_the_first(tmp_path):
    a = _two_accounts(tmp_path, A, account=f"{B}.{TID}")
    assert a._companion().account_home == f"{B}.{TID}"
    assert a._companion().login_hint == B[:4] + "@contoso.com"


# ---- sign-in windows

def _window(a: auth.Authenticator, monkeypatch, uid: str, tid: str = TID):
    """A sign-in window that brings ``uid``'s tokens (Windows sign-in can hand back any work account on the PC)."""
    def interactive(scopes, **kw):
        _save_tokens(a.cache, uid, tid)
        claims = {"oid": uid, "tid": tid, "preferred_username": uid[:4] + "@contoso.com"}
        return {"access_token": _jwt(oid=uid, tid=tid), "id_token_claims": claims, "kw": kw}
    monkeypatch.setattr(a.app, "acquire_token_interactive", interactive)


def test_a_window_that_brings_another_new_account_is_refused_and_leaves_nothing_of_it(tmp_path, monkeypatch):
    path = tmp_path / "msal_cache.bin"
    seed = auth.Authenticator(cache_path=path)
    _save_tokens(seed.cache, A)
    a = auth.Authenticator(cache_path=path, account=f"{A}.{TID}")
    _window(a, monkeypatch, B)
    with pytest.raises(auth.SignInError, match="different account"):
        a._sign_in([FABRIC], refused=_jwt(oid=A, tid=TID))
    assert [r["id"] for r in a.saved_accounts()] == [f"{A}.{TID}"]
    assert [r["id"] for r in auth.Authenticator(cache_path=path).saved_accounts()] == [f"{A}.{TID}"]  # on disk too


def test_a_window_starts_with_the_chosen_account(tmp_path, monkeypatch):
    a = _two_accounts(tmp_path, A, account=f"{B}.{TID}")
    seen = {}
    _window(a, monkeypatch, B)
    a._ended = lambda: True  # the saved sign-in is finished: a window opens
    seen.update(a._sign_in([FABRIC])["kw"])
    assert seen["login_hint"] == B[:4] + "@contoso.com"


def test_with_none_chosen_the_window_chooses_and_says_so(tmp_path, monkeypatch):
    a = auth.Authenticator(cache_path=tmp_path / "msal_cache.bin", account=auth.NO_ACCOUNT)
    heard = []
    a.chosen = heard.append
    _window(a, monkeypatch, B)
    a._sign_in([FABRIC])
    assert heard == [f"{B}.{TID}"] and a.account_home == f"{B}.{TID}"


def test_add_account_asks_to_pick_an_account_and_returns_it(tmp_path, monkeypatch):
    a = _two_accounts(tmp_path, account=f"{A}.{TID}")
    seen = {}

    def interactive(scopes, **kw):
        seen.update(kw)
        _save_tokens(a.cache, "eeeeeeee-0000-0000-0000-000000000005")
        return {"access_token": "x", "id_token_claims": {"oid": "eeeeeeee-0000-0000-0000-000000000005", "tid": TID}}
    monkeypatch.setattr(a.app, "acquire_token_interactive", interactive)
    assert a.add_account() == f"eeeeeeee-0000-0000-0000-000000000005.{TID}"
    assert seen["prompt"] == "select_account" and "login_hint" not in seen


def test_add_account_refuses_and_removes_an_account_whose_organization_isnt_allowed(tmp_path, monkeypatch):
    a = _two_accounts(tmp_path, account=f"{A}.{TID}")
    _window(a, monkeypatch, "eeeeeeee-0000-0000-0000-000000000005", OTHER_TID)
    monkeypatch.setattr(app_settings, "tenant_allowed", lambda t: t != OTHER_TID)
    with pytest.raises(RuntimeError, match="wasn't added"):
        a.add_account()
    assert {r["id"] for r in a.saved_accounts()} == {f"{A}.{TID}", f"{B}.{TID}"}


def test_an_organization_that_stops_being_allowed_signs_out_only_that_account(tmp_path, monkeypatch):
    a = _two_accounts(tmp_path, account=f"{B}.{TID}", b_elsewhere=True)
    a.account_home = f"{B}.{OTHER_TID}"
    monkeypatch.setattr(app_settings, "tenant_allowed", lambda t: t != OTHER_TID)
    assert a.silent_token([FABRIC]) is None  # checked on every token, not only at sign-in
    assert [r["id"] for r in a.saved_accounts()] == [f"{A}.{TID}"]


# ---- Security condition 2: only the person chooses the account

def test_no_policy_source_chooses_the_account(monkeypatch):
    monkeypatch.setattr(app_settings, "read_policy", lambda: ({"active_account": f"{B}.{TID}"}, None))
    monkeypatch.setattr(app_settings, "_read", lambda path, for_save=False: {})
    assert app_settings.load()["active_account"] == {"value": "", "source": "default"}
    assert "active_account" not in app_settings.POLICY_KEYS and "active_account" in app_settings.USER_KEYS


# ---- choosing on upgrade, and the engine's sign-in built per account

class _Auth:
    def __init__(self, saved):
        self._saved, self.account_home, self.chosen = saved, "", None

    def saved_accounts(self):
        return [{"id": s, "username": "", "tenant": TID} for s in self._saved]


def test_a_pc_that_never_chose_takes_its_one_saved_account(monkeypatch):
    saved = []
    monkeypatch.setattr(app_settings, "save", lambda changes: saved.append(changes))
    one = _Auth([f"{A}.{TID}"])
    accounts_service.settle(one, "")
    assert one.account_home == f"{A}.{TID}" and saved == [{"active_account": f"{A}.{TID}"}]
    two = _Auth([f"{A}.{TID}", f"{B}.{TID}"])
    accounts_service.settle(two, "")
    assert two.account_home == auth.NO_ACCOUNT and len(saved) == 1  # several: nobody picks one silently


def test_a_scheduled_runs_sign_in_never_saves_a_choice(monkeypatch):
    monkeypatch.setattr(app_settings, "save", lambda changes: pytest.fail("a scheduled run chose for the person"))
    run = _Auth([f"{A}.{TID}"])
    accounts_service.settle(run, f"{B}.{TID}", pinned=True)
    assert run.chosen is None


def test_another_choice_needs_another_sign_in():
    built = _Auth([])
    built.requested_account, built.account_home = f"{A}.{TID}", f"{A}.{TID}"
    assert accounts_service.same_account(built, f"{A}.{TID}")
    assert not accounts_service.same_account(built, f"{B}.{TID}")
    picked = _Auth([])
    picked.requested_account, picked.account_home = auth.NO_ACCOUNT, f"{B}.{TID}"  # its window chose B since
    assert accounts_service.same_account(picked, f"{B}.{TID}")


def test_an_agent_with_several_accounts_and_none_named_takes_none(monkeypatch):
    monkeypatch.setattr(auth, "cached_accounts", lambda path=None: [{"id": f"{A}.{TID}", "username": ""},
                                                                    {"id": f"{B}.{TID}", "username": ""}])
    built = {}
    monkeypatch.setattr(auth, "Authenticator", lambda *a, **kw: built.update(kw) or object())
    credentials.from_config({"type": "user"})
    assert built["account"] == auth.NO_ACCOUNT
    credentials.from_config({"type": "user", "account": f"{B}.{TID}"})
    assert built["account"] == f"{B}.{TID}"


# ---- Security condition 4: schedules run as their own account

class _Scheduler:
    available = True

    def register(self, *a, **kw):
        pass

    def results(self):
        return {}


def _schedules(tmp_path, n=2):
    s = LocalSchedules(tmp_path, scheduler=_Scheduler(), executable="python")
    data = {"engine": "", "schedules": [{"id": f"s{i}", "target": {"kind": "notebook", "name": "nb"},
                                         "config": {}, "enabled": True} for i in range(n)]}
    s._save(data)
    return s


def test_old_schedules_run_as_the_one_account_saved_at_upgrade(tmp_path):
    s = _schedules(tmp_path)
    s.pin_accounts([f"{A}.{TID}"])
    assert [x.get("account") for x in s._load()["schedules"]] == [f"{A}.{TID}"] * 2
    s.pin_accounts([f"{B}.{TID}"])  # once only
    assert [x.get("account") for x in s._load()["schedules"]] == [f"{A}.{TID}"] * 2


def test_old_schedules_need_an_account_when_several_were_saved(tmp_path):
    s = _schedules(tmp_path)
    s.pin_accounts([f"{A}.{TID}", f"{B}.{TID}"])
    assert all(x["needs_account"] and "account" not in x for x in s._load()["schedules"])
    s.set_account("s0", f"{B}.{TID}")
    first = s._load()["schedules"][0]
    assert first["account"] == f"{B}.{TID}" and "needs_account" not in first


def test_a_schedule_never_runs_as_another_account(monkeypatch):
    from fabric_desktop import schedule_service
    monkeypatch.setattr(schedule_service, "cached_accounts", lambda: [{"id": f"{B}.{TID}", "username": "b"}])
    mixin = schedule_service.ScheduleMixin()
    assert "Needs an account" in mixin._schedule_account_refusal({"needs_account": True})
    assert "isn't signed in" in mixin._schedule_account_refusal({"account": f"{A}.{TID}"})  # A gone, B saved: no run
    assert mixin._schedule_account_refusal({"account": f"{B}.{TID}"}) == ""
    assert mixin._schedule_account_refusal({}) == ""  # made with nobody signed in: runs with no account's tokens


def test_a_new_schedule_takes_the_chosen_account(monkeypatch):
    from fabric_desktop import schedule_service
    saved = [{"id": f"{A}.{TID}", "username": "a"}, {"id": f"{B}.{TID}", "username": "b"}]
    monkeypatch.setattr(schedule_service, "cached_accounts", lambda: saved)
    mixin = schedule_service.ScheduleMixin()
    monkeypatch.setattr(app_settings, "value", lambda key: f"{B}.{TID}")
    assert mixin._schedule_account() == f"{B}.{TID}"
    monkeypatch.setattr(app_settings, "value", lambda key: auth.NO_ACCOUNT)
    with pytest.raises(ValueError, match="choose an account"):
        mixin._schedule_account()


def test_a_switch_add_or_sign_out_forgets_what_was_read_for_the_last_account(monkeypatch, tmp_path):
    saved = [{"id": f"{A}.{TID}", "username": "a", "tenant": TID}, {"id": f"{B}.{TID}", "username": "b", "tenant": TID}]

    class Auth(_Auth):
        def __init__(self):
            super().__init__([])
            self.account_home = f"{A}.{TID}"

        def saved_accounts(self):
            return saved

        def add_account(self):
            return f"{B}.{TID}"

        def sign_out(self):
            pass

    class Svc(accounts_service.AccountsMixin):
        root = tmp_path
        auth = Auth()
        forgotten = 0

        def forget_fabric_pipeline_runs(self):
            self.forgotten += 1

    monkeypatch.setattr(app_settings, "save", lambda changes: None)
    svc = Svc()
    for call in (lambda: svc.account_switch(f"{B}.{TID}"), svc.account_add, svc.account_sign_out):
        svc._tables = {"t": 1}
        call()
        assert svc._tables is None
    assert svc.forgotten == 3  # Monitor's Fabric pipeline runs read for the last account


# ---- guards Second's mutants found untested

def test_a_scheduled_run_takes_its_own_account_not_the_chosen_one(monkeypatch, tmp_path):
    from fabric_desktop import schedule_service
    monkeypatch.setattr(schedule_service, "cached_accounts", lambda: [{"id": f"{A}.{TID}", "username": "a"},
                                                                       {"id": f"{B}.{TID}", "username": "b"}])
    monkeypatch.setattr(schedule_service.audit, "fails_closed", lambda *a, **kw: False)
    logged = []

    class Schedules:
        allow_signed_out = True

        def __init__(self, account):
            self.s = {"id": "s1", "target": {"kind": "notebook", "name": "nb"}, "config": {}, "account": account}

        def get(self, schedule_id):
            return self.s

        def log_run(self, row):
            logged.append(row)

    class Run(schedule_service.ScheduleMixin):
        pinned_account = ""
        seen = None

        def __init__(self, account):
            self._schedules = Schedules(account)

        @property
        def pc_schedules(self):
            return self._schedules

        def _lock(self, schedule_id, info):
            return tmp_path / f"{schedule_id}.lock"

        def _run_notebook_here(self, name):
            self.seen = self.pinned_account  # the account Service.auth builds this run's sign-in for
            return {"status": "ok"}

        def _send_schedule_alerts(self, row):
            return None

    monkeypatch.setattr(app_settings, "value", lambda key: f"{A}.{TID}")  # A chosen in the app
    run = Run(f"{B}.{TID}")
    assert run.run_schedule("s1")["status"] == "ok" and run.seen == f"{B}.{TID}"
    local = Run("")  # made with nobody signed in: no account's tokens at all
    local._schedules.s.pop("account")
    local.run_schedule("s1")
    assert local.seen == auth.NO_ACCOUNT


def test_a_pc_that_never_chose_with_several_accounts_doesnt_pick_one_for_a_new_schedule(monkeypatch):
    from fabric_desktop import schedule_service
    monkeypatch.setattr(schedule_service, "cached_accounts", lambda: [{"id": f"{A}.{TID}", "username": "a"},
                                                                       {"id": f"{B}.{TID}", "username": "b"}])
    monkeypatch.setattr(app_settings, "value", lambda key: "")
    with pytest.raises(ValueError, match="choose an account"):
        schedule_service.ScheduleMixin()._schedule_account()


def _menu(monkeypatch, tmp_path, allowed=lambda t: True):
    """An AccountsMixin over two saved accounts (B in OTHER_TID), with app settings kept in a dict."""
    store = {"active_account": f"{A}.{TID}", "sign_in_tenant": ""}
    monkeypatch.setattr(app_settings, "save", lambda changes: store.update(changes))
    monkeypatch.setattr(app_settings, "load", lambda: {k: {"value": v, "source": "user" if v else "default"}
                                                       for k, v in store.items()})
    monkeypatch.setattr(app_settings, "tenant_allowed", allowed)
    saved = [{"id": f"{A}.{TID}", "username": "a@contoso.com", "tenant": TID},
             {"id": f"{B}.{OTHER_TID}", "username": "b@fabrikam.com", "tenant": OTHER_TID}]

    class Auth(_Auth):
        def __init__(self):
            super().__init__([])
            self.account_home = f"{A}.{TID}"

        def saved_accounts(self):
            return saved

    class Svc(accounts_service.AccountsMixin):
        root = tmp_path
        auth = Auth()
    return Svc(), store


def test_switching_to_an_account_whose_organization_isnt_allowed_is_refused(monkeypatch, tmp_path):
    svc, store = _menu(monkeypatch, tmp_path, allowed=lambda t: t != OTHER_TID)
    with pytest.raises(PermissionError, match="only allows"):
        svc.account_switch(f"{B}.{OTHER_TID}")
    assert store["active_account"] == f"{A}.{TID}"


def test_the_menu_doesnt_list_an_account_whose_organization_isnt_allowed(monkeypatch, tmp_path):
    svc, _ = _menu(monkeypatch, tmp_path, allowed=lambda t: t != OTHER_TID)
    assert [a["id"] for a in svc.accounts_list()["accounts"]] == [f"{A}.{TID}"]


def test_each_account_keeps_its_own_switch_organization(monkeypatch, tmp_path):
    svc, store = _menu(monkeypatch, tmp_path)
    store["sign_in_tenant"] = "eeeeeeee-0000-0000-0000-000000000005"  # A is a guest there
    svc.account_switch(f"{B}.{OTHER_TID}")
    assert store["sign_in_tenant"] == ""  # B's own
    svc.auth.account_home = f"{B}.{OTHER_TID}"
    svc.account_switch(f"{A}.{TID}")
    assert store["sign_in_tenant"] == "eeeeeeee-0000-0000-0000-000000000005"  # A's choice back


def test_a_window_that_brings_another_already_saved_account_leaves_that_account_saved(tmp_path, monkeypatch):
    a = _two_accounts(tmp_path, account=f"{A}.{TID}")
    _window(a, monkeypatch, B)
    a._ended = lambda: True
    with pytest.raises(auth.SignInError, match="different account"):
        a._sign_in([FABRIC])
    assert {r["id"] for r in a.saved_accounts()} == {f"{A}.{TID}", f"{B}.{TID}"}  # B was the person's already


def test_signing_out_leaves_no_account_chosen(monkeypatch):
    from fabric_desktop.service import Service
    store = {"active_account": f"{A}.{TID}"}
    monkeypatch.setattr(app_settings, "save", lambda changes: store.update(changes))
    monkeypatch.setattr(app_settings, "load", lambda: {"active_account": {"value": store["active_account"], "source": "user"}})

    class Auth:
        def sign_out(self):
            pass
    svc = Service.__new__(Service)
    svc._auth, svc._tables = Auth(), {}
    monkeypatch.setattr(Service, "auth", property(lambda self: self._auth))
    svc.forget_fabric_pipeline_runs = lambda: None
    svc.sign_out()
    assert store["active_account"] == auth.NO_ACCOUNT
