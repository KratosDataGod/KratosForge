"""organizations_service: the edges the first tests left open (mutation batch 684)."""

import logging

import pytest

from fabric_desktop import app_settings, auth, dpapi, organizations
from fabric_desktop.organizations_service import OrganizationsMixin

HOST = "aaaaaaaa-1111-2222-3333-444444444444"
HOME = "bbbbbbbb-1111-2222-3333-444444444444"
OID = "cccccccc-1111-2222-3333-444444444444"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(dpapi, "available", lambda: False)
    monkeypatch.setattr(auth, "_broker_available", lambda: False)
    organizations.reset_cache()
    yield
    organizations.reset_cache()


class _Auth:
    def __init__(self, guest, user="chris@contoso.com"):
        self.guest, self.user = guest, user

    def signed_in_user(self):
        return self.user

    def home_tenant(self):
        return HOME

    def signed_in_tenant(self):
        return HOST if self.guest else HOME

    def is_guest(self):
        return self.guest


class _Svc(OrganizationsMixin):
    def __init__(self, root, the_auth=None, saved=None):
        self.root, self._the_auth, self._saved = root, the_auth, saved
        self._tables = None
        if the_auth is not None:
            self._auth = the_auth

    @property
    def auth(self):
        if self._the_auth is None:
            raise RuntimeError("not signed in")
        return self._the_auth

    def _saved_account(self):
        return self._saved

    def sign_in(self):
        return {}


# ---------- the Guest tag ----------

def test_the_guest_tag_is_empty_unless_the_account_is_a_guest(tmp_path):
    app_settings.save({"sign_in_tenant": "northwind.com"})
    assert _Svc(tmp_path, _Auth(guest=False))._guest_label() == ""
    assert _Svc(tmp_path)._guest_label() == ""
    assert _Svc(tmp_path, _Auth(guest=True))._guest_label() == "northwind.com"


def test_a_sign_in_that_cannot_say_whether_it_is_a_guest_is_not_one(tmp_path):
    app_settings.save({"sign_in_tenant": "northwind.com"})
    svc = _Svc(tmp_path)
    svc._auth = object()  # no is_guest
    assert svc._guest_label() == ""


# ---------- the organization the setting names ----------

def test_a_recent_organization_is_found_by_its_tenant_id_even_when_its_domain_differs(tmp_path):
    organizations.remember(tmp_path, {"tenant_id": HOST, "domain": "northwind.com"})
    svc = _Svc(tmp_path)
    assert svc._organization_of(HOST)["domain"] == "northwind.com"
    assert svc._organization_of(" NorthWind.com ")["tenant_id"] == HOST
    assert svc._organization_of("fabrikam.com") == {"tenant_id": "", "domain": "fabrikam.com", "name": "fabrikam.com"}


# ---------- status ----------

def test_offline_the_account_comes_from_the_saved_sign_in(tmp_path):
    organizations.remember(tmp_path, {"tenant_id": HOME, "domain": "contoso.com"})
    organizations.remember(tmp_path, {"tenant_id": HOST, "domain": "northwind.com"})
    status = _Svc(tmp_path, saved={"username": "chris@Contoso.com", "home_account_id": f"{OID}.{HOME}"}).organization_status()
    assert (status["user"], status["home_tenant"], status["home_domain"]) == ("chris@Contoso.com", HOME, "contoso.com")
    assert status["guest"] is False and status["tenant"] is None
    assert [r["tenant_id"] for r in status["recent"]] == [HOST]  # the account's own organization isn't offered


def test_offline_with_an_odd_or_no_saved_sign_in_shows_no_account(tmp_path):
    status = _Svc(tmp_path, saved={"username": "chris", "home_account_id": "no-dot-here"}).organization_status()
    assert (status["user"], status["home_tenant"], status["home_domain"]) == ("chris", None, "")
    status = _Svc(tmp_path, saved=None).organization_status()
    assert (status["user"], status["home_tenant"], status["home_domain"], status["guest"]) == (None, None, "", False)


def test_signed_in_the_account_s_own_organization_is_left_out_of_recent(tmp_path):
    organizations.remember(tmp_path, {"tenant_id": HOME, "domain": "contoso.com"})
    status = _Svc(tmp_path, _Auth(guest=False)).organization_status()
    assert status["recent"] == [] and status["home_domain"] == "contoso.com"


# ---------- switching ----------

def test_the_log_says_which_organization_the_switch_signed_in_to(tmp_path, caplog):
    with caplog.at_level(logging.INFO, logger="fabric_desktop.organizations_service"):
        _Svc(tmp_path, _Auth(guest=False)).organization_switch("")
    assert "Signed in to the account's own organization" in caplog.text
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="fabric_desktop.organizations_service"):
        _Svc(tmp_path, _Auth(guest=True)).organization_switch("")
    assert "Signed in to another organization" in caplog.text
