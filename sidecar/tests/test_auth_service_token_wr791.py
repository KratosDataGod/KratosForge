"""WR-791: Microsoft's Fabric sign-in app (the default, no app registration) isn't pre-authorized for Azure SQL or
Kusto, so Entra refuses those tokens with AADSTS65002, which Windows sign-in reports as Status_IncorrectConfiguration
(live runs 2 and 12-07). The refusal names the feature and the fix; the other tokens and an own app are unchanged."""

from __future__ import annotations

import pytest

from fabric_desktop import auth
from tests.fabric_refusals import WAM_REFUSED

BROKER = "broker_error: Status_IncorrectConfiguration, error code 3399614466"


def _authenticator(tmp_path, client_id, refusal):
    a = auth.Authenticator(client_id, cache_path=tmp_path / "msal_cache.bin")

    def token(scopes, min_seconds=0):
        if any("database.windows.net" in s or "kusto" in s for s in scopes):
            raise auth.SignInError("broker_error", refusal)
        return "fabric-token"

    a._token = token  # type: ignore[method-assign]
    return a


@pytest.mark.parametrize("refusal", [WAM_REFUSED, BROKER])
@pytest.mark.parametrize("method, feature, api", [
    ("warehouse_token", "warehouse queries", "Azure SQL Database"),
    ("kusto_token", "warehouse Monitoring", "Azure Data Explorer"),
])
def test_a_refused_service_token_names_the_feature_and_the_fix(tmp_path, refusal, method, feature, api):
    a = _authenticator(tmp_path, "", refusal)
    with pytest.raises(auth.SignInError) as said:
        getattr(a, method)()
    assert said.value.code == "AADSTS65002"
    assert str(said.value).startswith(f"AADSTS65002: Your organization's own sign-in app is needed for {feature}.")
    assert f"{api} user_impersonation" in str(said.value) and "3399614466" not in str(said.value)
    assert said.value.error == "broker_error"
    assert said.value.__cause__ is not None  # the broker's own words stay on the chain, for the log


def test_the_fabric_token_is_unchanged(tmp_path):
    assert _authenticator(tmp_path, "", BROKER).fabric_token() == "fabric-token"


def test_an_own_app_registrations_refusal_keeps_entras_words(tmp_path):
    a = _authenticator(tmp_path, "11111111-2222-3333-4444-555555555555", WAM_REFUSED)
    with pytest.raises(auth.SignInError) as said:
        a.warehouse_token()
    assert str(said.value) == f"broker_error: {WAM_REFUSED}"


def test_another_refusal_on_the_default_app_keeps_its_words(tmp_path):
    a = _authenticator(tmp_path, "", "AADSTS50076: multi-factor needed")
    with pytest.raises(auth.SignInError) as said:
        a.warehouse_token()
    assert "AADSTS50076" in str(said.value) and "own sign-in app" not in str(said.value)
