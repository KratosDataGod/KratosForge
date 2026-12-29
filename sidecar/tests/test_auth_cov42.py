"""Sign-in: the branches the other tests leave. A forced refresh that fails for a reason that isn't the end of
the sign-in keeps the token in hand, and the changes made inside another change (add, ending a refused
sign-in, sign-out) leave the writing to the outer one. MSAL is replaced; nothing signs in and every value
here is made up."""

from __future__ import annotations

import pytest

from fabric_desktop import auth, dpapi
from tests.test_auth_edges import FakeApp, authenticator


@pytest.fixture(autouse=True)
def no_dpapi(monkeypatch):
    monkeypatch.setattr(dpapi, "available", lambda: False)
    monkeypatch.setattr(auth, "_broker_available", lambda: False)


class LookupApp(FakeApp):
    """MSAL's acquire_token_silent_with_error: a short token, then what a forced refresh answers."""

    def __init__(self, refreshed, **kw):
        super().__init__(**kw)
        self.refreshed = refreshed

    def acquire_token_silent_with_error(self, scopes, account, force_refresh=False, **kw):
        self.calls.append(("lookup", force_refresh))
        return self.refreshed if force_refresh else {"access_token": "short-made-up", "expires_in": 60}


def test_a_refresh_that_fails_for_now_keeps_the_short_token_in_hand(tmp_path):
    (tmp_path / "msal_cache.bin").write_text("{}", encoding="utf-8")
    passing = {"error": "temporarily_unavailable", "error_description": "Entra is busy; try again"}
    a = authenticator(tmp_path, interactive=False)
    a.app = LookupApp(passing, accounts=[{"home_account_id": "oid.tid"}])
    assert a.storage_token() == "short-made-up"  # neither ended nor a sign-in asked for
    assert a.app.calls == [("lookup", False), ("lookup", True)]
    assert a._ended() is False and a._short_lived is False  # so the next call tries to refresh again
    assert a.storage_token() == "short-made-up"
    assert [c[1] for c in a.app.calls] == [False, True, False, True]


def test_a_refresh_entra_ends_drops_the_short_token(tmp_path):
    # The contrast: the same refresh ending the sign-in (an AADSTS code in ENDED_CODES) hands out nothing.
    (tmp_path / "msal_cache.bin").write_text("{}", encoding="utf-8")
    ended = {"error": "invalid_grant", "error_description": "AADSTS700082: The refresh token has expired."}
    a = authenticator(tmp_path, interactive=False)
    a.app = LookupApp(ended, accounts=[{"home_account_id": "oid.tid"}])
    with pytest.raises(auth.SignInRequired):
        a.storage_token()
    assert a._ended() is True


def test_an_add_inside_another_change_is_written_by_the_outer_one(tmp_path, monkeypatch):
    cache = auth.SharedTokenCache(tmp_path / "msal_cache.bin")
    added, written = [], []
    monkeypatch.setattr(auth.msal.SerializableTokenCache, "add", lambda self, event, **kw: added.append(event))
    monkeypatch.setattr(cache, "write_or_retry_later", lambda: written.append(True))
    with cache.locked():
        cache.add({"made": "up"})
        assert added == [{"made": "up"}] and written == []  # nested: not written here
    cache.add({"made": "again"})
    assert written == [True]  # on its own: written straight away


def test_ending_a_sign_in_inside_another_change_leaves_the_write_to_it(tmp_path, monkeypatch):
    (tmp_path / "msal_cache.bin").write_text("{}", encoding="utf-8")
    a = authenticator(tmp_path, FakeApp())
    written = []
    monkeypatch.setattr(a.cache, "write", lambda: written.append(True))
    with a.cache.locked():
        a._end({"home_account_id": "oid.tid"}, "AADSTS700082")
        assert written == []
    assert a._ended() is True  # still ended here, with the file unchanged
    a._ended_at = None
    a._end({"home_account_id": "oid.tid"}, "AADSTS700082")
    assert written == [True]


class SignedIn(FakeApp):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.removed = []

    def get_accounts(self):
        return list(self.accounts)  # a copy, as MSAL returns

    def remove_account(self, account):
        self.removed.append(account["home_account_id"])
        self.accounts.remove(account)


def test_a_sign_out_inside_another_change_leaves_the_write_to_it(tmp_path, monkeypatch):
    app = SignedIn(accounts=[{"home_account_id": "oid.tid"}, {"home_account_id": "oid2.tid"}])
    a = authenticator(tmp_path, app)
    written = []
    monkeypatch.setattr(a.cache, "write", lambda: written.append(True))
    with a.cache.locked():
        a.sign_out()
        assert written == []
    assert app.removed == ["oid.tid", "oid2.tid"] and app.accounts == []
    a.sign_out()  # on its own: written
    assert written == [True]
