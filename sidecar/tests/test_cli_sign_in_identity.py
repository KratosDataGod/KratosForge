"""A command line run names the account and tenant it signs in as, once, before its first Fabric call
(cli._say_identity through auth.announce): Windows sign-in can sign in with no window at all. The
app's own processes and the runs no one watches say nothing. MSAL is a stand-in; nothing signs in."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from fabric_desktop import auth, cli, dpapi

OWN_APP = "11111111-2222-3333-4444-555555555555"
HOME = "22222222-0000-0000-0000-000000000001"
HOST = "33333333-0000-0000-0000-000000000002"


@pytest.fixture(autouse=True)
def no_dpapi(monkeypatch):
    monkeypatch.setattr(dpapi, "available", lambda: False)
    monkeypatch.setattr(auth, "_broker_available", lambda: False)


class FakeApp:
    def __init__(self, username="ana@contoso.com", home=HOME):
        self.account = {"username": username, "home_account_id": f"oid.{home}"}
        self.silent = 0

    def get_accounts(self):
        return [self.account]

    def acquire_token_silent(self, scopes, account, force_refresh=False, **kw):
        self.silent += 1
        return {"access_token": f"t{self.silent}", "expires_in": 3600}


def signed_in(tmp_path, broker=False, tenant="", **app):
    a = auth.Authenticator(OWN_APP, cache_path=tmp_path / "msal_cache.bin")
    a.app, a.broker = FakeApp(**app), broker
    if tenant:
        a.tenant, a.tenant_id = tenant, tenant
    a._check_tenant = lambda result: None
    return a


def test_the_first_token_names_the_windows_account_and_tenant_once(tmp_path, capsys):
    auth.announce = cli._say_identity
    a = signed_in(tmp_path, broker=True)
    assert a.fabric_token() == "t1"
    assert a.storage_token() and a.fabric_token()
    out = capsys.readouterr()
    assert out.err == f"Using your Windows sign-in: ana@contoso.com (tenant {HOME})\n"
    assert out.out == "", "stdout stays the command's own output, e.g. its JSON"


def test_a_browser_sign_in_and_a_guest_say_so(tmp_path, capsys):
    auth.announce = cli._say_identity
    signed_in(tmp_path, tenant=HOST).fabric_token()
    assert capsys.readouterr().err == f"Using your sign-in: ana@contoso.com (a guest in tenant {HOST})\n"


def test_an_account_with_no_name_or_tenant_is_still_one_plain_line(tmp_path, capsys):
    auth.announce = cli._say_identity
    a = signed_in(tmp_path, username=None)
    a.app.account["home_account_id"] = ""
    a.fabric_token()
    assert capsys.readouterr().err == "Using your sign-in: an account with no user name (tenant not known)\n"


def test_without_an_announcement_nothing_is_printed(tmp_path, capsys):
    assert auth.announce is None
    signed_in(tmp_path, broker=True).fabric_token()
    assert capsys.readouterr().err == ""


def test_an_announcement_that_fails_never_stops_the_call(tmp_path, caplog):
    def broken(credential):
        raise OSError("stderr closed")
    auth.announce = broken
    assert signed_in(tmp_path).fabric_token() == "t1"
    assert "Couldn't say which account is signed in" in caplog.text


class Stop(Exception):
    pass


class StopAtDataCheck:
    """In place of DATA_COMMANDS: main asks it right after deciding on the announcement, so it stops there."""
    def __contains__(self, command):
        raise Stop()


@pytest.mark.parametrize("command", sorted(cli.QUIET_SIGN_IN))
def test_the_apps_own_processes_and_unwatched_runs_say_nothing(monkeypatch, command):
    monkeypatch.setattr(cli.argparse.ArgumentParser, "parse_args", lambda self, argv=None: SimpleNamespace(command=command))
    monkeypatch.setattr(cli, "DATA_COMMANDS", StopAtDataCheck())
    with pytest.raises(Stop):
        cli.main([])
    assert auth.announce is None


def test_a_command_someone_runs_says_whose_sign_in_it_uses(monkeypatch):
    monkeypatch.setattr(cli, "_env_drift", lambda args: 0)
    with pytest.raises(SystemExit):
        cli.main(["env-drift", "--workspace", "w", "--environment", "e"])
    assert auth.announce is cli._say_identity
