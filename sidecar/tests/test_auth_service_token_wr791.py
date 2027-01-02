"""WR-791: Microsoft's Fabric sign-in app (the default, no app registration) isn't pre-authorized for Azure SQL or
Kusto, so Entra refuses those tokens with AADSTS65002, which Windows sign-in reports as Status_IncorrectConfiguration
(live runs 2026-10-30 and 2026-12-07). With the default sign-in those two tokens now come from Microsoft's Azure CLI
app, for the same account. If that app is refused too, the refusal names the feature and the fix; the other
tokens and an own app are unchanged."""

from __future__ import annotations

import base64
import json

import pytest

from fabric_desktop import auth
from tests.fabric_refusals import WAM_REFUSED

BROKER = "broker_error: Status_IncorrectConfiguration, error code 3399614466"
OWN_APP = "11111111-2222-3333-4444-555555555555"
OID = "aaaaaaaa-0000-0000-0000-000000000001"
TID = "cccccccc-0000-0000-0000-000000000003"


def _jwt(**claims) -> str:
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"e30.{body}.sig"


def _sign_in(monkeypatch, refusal: str = "", oid: str | None = OID, asked: list | None = None, tid: str | None = TID,
             fabric: str | None = None):
    """Every Authenticator's _token stands in for Entra: the Fabric CLI app is refused Azure SQL and Kusto (as live);
    the Azure CLI app is refused them only when ``refusal`` is given."""
    def token(self, scopes, min_seconds=0):
        service = any("database.windows.net" in s or "kusto" in s for s in scopes)
        if asked is not None:
            asked.append((self.client_id, tuple(scopes)))
        if service and self.client_id == auth.MICROSOFT_CLIENT_ID:
            raise auth.SignInError("broker_error", WAM_REFUSED)
        if service and refusal:
            raise auth.sign_in_error({"error": "broker_error", "error_description": refusal}) \
                if refusal.startswith("AADSTS") else auth.SignInError("broker_error", refusal)
        if service:
            return _jwt(**{k: v for k, v in {"oid": oid, "tid": tid}.items() if v is not None})
        return FABRIC if fabric is None else fabric

    monkeypatch.setattr(auth.Authenticator, "_token", token)
    monkeypatch.setattr(auth.Authenticator, "signed_in_user", lambda self: "chris@contoso.com")


FABRIC = _jwt(oid=OID, tid=TID)
SQL = _jwt(oid=OID, tid=TID)


def _authenticator(tmp_path, client_id="", **kw):
    return auth.Authenticator(client_id, cache_path=tmp_path / "msal_cache.bin", **kw)


@pytest.mark.parametrize("method, resource", [("warehouse_token", "https://database.windows.net/"),
                                              ("kusto_token", "https://kusto.kusto.windows.net/")])
def test_the_default_sign_in_gets_sql_and_kusto_tokens_from_the_azure_cli_app(tmp_path, monkeypatch, method, resource):
    asked: list = []
    _sign_in(monkeypatch, asked=asked)
    a = _authenticator(tmp_path)
    assert getattr(a, method)() == SQL
    assert asked[0] == (auth.MICROSOFT_CLIENT_ID, tuple(auth.FABRIC_SCOPES))  # the Fabric sign-in, to compare with
    assert asked[1] == (auth.AZURE_CLI_CLIENT_ID, (resource + "user_impersonation",))  # never the refused app
    assert len(asked) == 2


def test_the_azure_cli_sign_in_shares_the_saved_sign_in_and_starts_with_the_signed_in_account(tmp_path, monkeypatch):
    _sign_in(monkeypatch)
    a = _authenticator(tmp_path, interactive=False)
    a.warehouse_token()
    companion = a._service_auth
    assert companion is not None and companion.client_id == auth.AZURE_CLI_CLIENT_ID
    assert companion.microsoft and companion.cache_path == a.cache_path and companion.interactive is False
    assert companion.login_hint == "chris@contoso.com"
    assert companion.scopes_for(auth.WAREHOUSE_SCOPES) == ["https://database.windows.net/.default"]
    a.kusto_token()
    assert a._service_auth is companion  # made once


def test_the_azure_cli_sign_in_goes_to_the_same_organization(tmp_path, monkeypatch):
    _sign_in(monkeypatch)
    monkeypatch.setattr("fabric_desktop.organizations.tenant_id_of", lambda tenant: "t-id")
    a = _authenticator(tmp_path, tenant="fabrikam.com")
    a.warehouse_token()
    assert a._service_auth.tenant == a.tenant == "fabrikam.com"


@pytest.mark.parametrize("claims", [{"oid": "bbbbbbbb-0000-0000-0000-000000000002"},  # another person
                                    {"tid": "dddddddd-0000-0000-0000-000000000004"},  # another organization
                                    {"oid": None}, {"tid": None}, {"oid": None, "tid": None}])  # can't tell: refused
def test_a_token_that_isnt_for_the_signed_in_account_is_refused(tmp_path, monkeypatch, claims):
    _sign_in(monkeypatch, **claims)
    with pytest.raises(auth.SignInError) as said:
        _authenticator(tmp_path).warehouse_token()
    assert said.value.code == "wrong_account" and "chris@contoso.com" in str(said.value)


@pytest.mark.parametrize("fabric", ["opaque", _jwt(tid=TID)])
def test_with_no_readable_fabric_sign_in_nothing_is_handed_out(tmp_path, monkeypatch, fabric):
    asked: list = []
    _sign_in(monkeypatch, fabric=fabric, asked=asked)
    with pytest.raises(auth.SignInError, match="Sign in to Fabric first"):
        _authenticator(tmp_path).warehouse_token()
    assert [c[0] for c in asked] == [auth.MICROSOFT_CLIENT_ID]  # the Azure CLI app is never asked


def test_a_guest_compares_the_host_organizations_ids(tmp_path, monkeypatch):
    host = {"oid": "eeeeeeee-0000-0000-0000-000000000005", "tid": "ffffffff-0000-0000-0000-000000000006"}
    _sign_in(monkeypatch, fabric=_jwt(**host), **host)
    assert _authenticator(tmp_path).warehouse_token() == _jwt(**host)


def test_the_azure_cli_sign_in_uses_only_the_signed_in_account(tmp_path, monkeypatch):
    _sign_in(monkeypatch)
    # Not MSAL's silent lookup for these stand-in accounts: with Windows sign-in it needs fields they don't have.
    monkeypatch.setattr(auth.Authenticator, "silent_token", lambda self, scopes: FABRIC)
    a = _authenticator(tmp_path)
    monkeypatch.setattr(a.app, "get_accounts", lambda: [{"home_account_id": "me.t"}, {"home_account_id": "stale.t"}])
    a.warehouse_token()
    companion = a._service_auth
    assert companion.account_home == "me.t"
    monkeypatch.setattr(companion.app, "get_accounts", lambda: [{"home_account_id": "stale.t"},
                                                               {"home_account_id": "me.t"}])
    assert companion._accounts() == [{"home_account_id": "me.t"}]
    companion.account_home = ""
    assert len(companion._accounts()) == 2


def test_an_own_app_registration_asks_for_itself(tmp_path, monkeypatch):
    asked: list = []
    _sign_in(monkeypatch, asked=asked)
    a = _authenticator(tmp_path, OWN_APP)
    assert a.warehouse_token() == SQL
    assert asked == [(OWN_APP, tuple(auth.WAREHOUSE_SCOPES))] and a._service_auth is None


@pytest.mark.parametrize("refusal", [WAM_REFUSED, BROKER])
@pytest.mark.parametrize("method, feature, api", [
    ("warehouse_token", "warehouse queries", "Azure SQL Database"),
    ("kusto_token", "warehouse Monitoring", "Azure Data Explorer"),
])
def test_a_refused_azure_cli_token_names_the_feature_and_the_fix(tmp_path, monkeypatch, refusal, method, feature, api):
    _sign_in(monkeypatch, refusal=refusal)
    with pytest.raises(auth.SignInError) as said:
        getattr(_authenticator(tmp_path), method)()
    assert said.value.code == "AADSTS65002"
    assert str(said.value).startswith(f"AADSTS65002: Your organization's own sign-in app is needed for {feature}.")
    assert f"{api} user_impersonation" in str(said.value) and "3399614466" not in str(said.value)
    assert said.value.error == "broker_error"
    assert said.value.__cause__ is not None  # the broker's own words stay on the chain, for the log


def test_a_policy_blocking_the_azure_cli_app_keeps_its_code_and_names_the_fix(tmp_path, monkeypatch):
    _sign_in(monkeypatch, refusal="AADSTS53003: Access has been blocked by Conditional Access policies.")
    with pytest.raises(auth.SignInError) as said:
        _authenticator(tmp_path).warehouse_token()
    assert said.value.code == "AADSTS53003" and "own sign-in app is needed for warehouse queries" in str(said.value)


def test_another_refusal_of_the_azure_cli_app_keeps_its_words(tmp_path, monkeypatch):
    _sign_in(monkeypatch, refusal="AADSTS50076: multi-factor needed")
    with pytest.raises(auth.SignInError) as said:
        _authenticator(tmp_path).warehouse_token()
    assert "AADSTS50076" in str(said.value) and "own sign-in app" not in str(said.value)


def test_an_own_app_registrations_refusal_keeps_entras_words(tmp_path, monkeypatch):
    def refused(self, scopes, min_seconds=0):
        raise auth.SignInError("broker_error", WAM_REFUSED)
    monkeypatch.setattr(auth.Authenticator, "_token", refused)
    with pytest.raises(auth.SignInError) as said:
        _authenticator(tmp_path, OWN_APP).warehouse_token()
    assert str(said.value) == f"broker_error: {WAM_REFUSED}"


def test_a_sign_in_window_starts_with_the_hinted_account(tmp_path):
    calls: list = []

    class App:
        def get_accounts(self):
            return []

        def acquire_token_interactive(self, scopes, **kw):
            calls.append(kw)
            return {"access_token": "t"}

    a = _authenticator(tmp_path, auth.AZURE_CLI_CLIENT_ID)
    a.app, a.broker, a.login_hint = App(), False, "chris@contoso.com"
    a._sign_in(["https://database.windows.net/.default"])
    assert calls[0]["login_hint"] == "chris@contoso.com"
    a.login_hint = ""
    a._sign_in(["https://database.windows.net/.default"])
    assert "login_hint" not in calls[1]


@pytest.mark.parametrize("token", ["", "opaque", "a.!!!.c", "a.bnVsbA.c"])
def test_a_token_that_isnt_a_jwt_has_no_claims(token):
    assert auth._token_claims(token) == {}


def _b64(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


def _save_tokens(cache, client_id: str, uid: str, scope: str) -> None:
    """A real MSAL cache entry set for user ``uid`` in TID, as a sign-in by ``client_id`` leaves it."""
    id_token = f"e30.{_b64({'oid': uid, 'tid': TID, 'sub': uid, 'iss': f'https://login.microsoftonline.com/{TID}/v2.0', 'aud': client_id, 'preferred_username': uid + '@contoso.com'})}.sig"
    cache.add({"client_id": client_id, "scope": [scope],
               "token_endpoint": f"https://login.microsoftonline.com/{TID}/oauth2/v2.0/token",
               "response": {"access_token": _jwt(oid=uid, tid=TID), "refresh_token": f"rt-{client_id[:4]}-{uid[:4]}",
                            "id_token": id_token, "client_info": _b64({"uid": uid, "utid": TID}),
                            "expires_in": 3600, "token_type": "Bearer"}, "data": {}})


@pytest.mark.parametrize("b_was_there", [False, True])
def test_a_wrong_account_leaves_no_token_of_it_in_the_saved_sign_in(tmp_path, monkeypatch, b_was_there):
    A, B = OID, "bbbbbbbb-0000-0000-0000-000000000002"
    a = _authenticator(tmp_path)
    a._check_tenant = lambda result: None
    _save_tokens(a.cache, auth.MICROSOFT_CLIENT_ID, A, "https://api.fabric.microsoft.com/.default")
    if b_was_there:
        _save_tokens(a.cache, auth.MICROSOFT_CLIENT_ID, B, "https://api.fabric.microsoft.com/.default")
    monkeypatch.setattr(auth.Authenticator, "silent_token", lambda self, scopes: _jwt(oid=A, tid=TID))
    accounts = a.app.get_accounts
    monkeypatch.setattr(a.app, "get_accounts", lambda: sorted(accounts(), key=lambda x: x["home_account_id"] != f"{A}.{TID}"))

    def window(self, scopes, min_seconds=0):  # Windows sign-in hands back the other account
        _save_tokens(self.cache, auth.AZURE_CLI_CLIENT_ID, B, "https://database.windows.net/.default")
        return _jwt(oid=B, tid=TID)

    monkeypatch.setattr(auth.Authenticator, "_token", window)
    with pytest.raises(auth.SignInError, match="same account"):
        a.warehouse_token()
    homes = {x["home_account_id"] for x in a.app.get_accounts()}
    assert f"{A}.{TID}" in homes and (f"{B}.{TID}" in homes) == b_was_there
    rts = list(auth.msal.TokenCache.search(a.cache, a.cache.CredentialType.REFRESH_TOKEN))
    assert not [rt for rt in rts if rt["client_id"] == auth.AZURE_CLI_CLIENT_ID]  # none of B's from this app
    assert any(rt["home_account_id"] == f"{A}.{TID}" for rt in rts)  # A's sign-in untouched
    fresh = _authenticator(tmp_path)  # and on disk
    assert f"{A}.{TID}" in {x["home_account_id"] for x in fresh.app.get_accounts()}
    on_disk = list(auth.msal.TokenCache.search(fresh.cache, fresh.cache.CredentialType.REFRESH_TOKEN))
    assert not [rt for rt in on_disk if rt["client_id"] == auth.AZURE_CLI_CLIENT_ID]
