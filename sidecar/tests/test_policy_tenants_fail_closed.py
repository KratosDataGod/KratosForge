"""WR-459: allowed_tenants_fail_closed, an opt-in IT policy. Off (the default), a tenant list that can't be read
lets people sign in, as Chris chose on 2026-10-18. On, sign-in is refused while the list can't be read: the
policy file can't be read and no saved copy stands in, or Group Policy's key or its allowed_tenants subkey can't
be. The account isn't signed out, so it works again as soon as the list can be read."""

from __future__ import annotations

import pytest

from fabric_desktop import app_settings, registry_policy
from fabric_desktop.auth import Authenticator

from test_policy_loosening import gp, policy  # noqa: F401 - fixtures

DWORD = registry_policy.REG_DWORD
HOME = "11111111-2222-3333-4444-555555555555"
AWAY = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
DENIED = PermissionError(5, "Access is denied")
ON = {"allowed_tenants_fail_closed": (1, DWORD)}


class Signed:
    signed_out = False

    def sign_out(self):
        self.signed_out = True

    def signed_in_tenant(self):
        return HOME


def check(me=None):
    me = me or Signed()
    Authenticator._check_tenant(me, {"id_token_claims": {"tid": HOME}})
    return me


def test_off_by_default_and_a_restriction_only_it_can_set():
    assert app_settings.DEFAULTS["allowed_tenants_fail_closed"] is False
    assert "allowed_tenants_fail_closed" not in app_settings.USER_KEYS
    assert "allowed_tenants_fail_closed" not in app_settings.RESTRICTED  # an unreadable source never turns it on
    assert app_settings.policy_effect("allowed_tenants_fail_closed") == "restricts"
    from fabric_desktop import policy_schema
    assert "allowed_tenants_fail_closed" in {s.key for s in policy_schema.settings()}


def test_off_an_unreadable_tenant_subkey_still_lets_people_sign_in(policy, gp):  # noqa: F811
    gp(lists={"allowed_tenants": DENIED})
    assert not app_settings.tenant_list_unreadable()
    assert app_settings.tenant_allowed(HOME) and app_settings.tenant_allowed(AWAY)
    assert not check().signed_out
    assert any("may not apply" in p for p in app_settings.policy_problems())


def test_on_an_unreadable_tenant_subkey_refuses_sign_in_without_signing_out(policy, gp):  # noqa: F811
    gp(values=ON, lists={"allowed_tenants": DENIED})
    assert app_settings.tenant_list_unreadable()
    assert not app_settings.tenant_allowed(HOME) and not app_settings.tenant_allowed(AWAY)
    me = Signed()
    with pytest.raises(RuntimeError, match="^Your organization doesn't allow signing in while its list of allowed "
                                           "organizations can't be read, and this PC can't read it just now. Try "
                                           "again in a few minutes."):
        check(me)
    assert not me.signed_out  # kept, so it works again once the list can be read
    problems = app_settings.policy_problems()
    assert any("so sign-in is refused until it can be read, as IT chose with allowed_tenants_fail_closed." in p
               for p in problems)
    assert not any("may not apply" in p for p in problems)
    gp(values=ON, lists={"allowed_tenants": [HOME]})  # readable again: the list applies, nothing else to do
    assert not app_settings.tenant_list_unreadable()
    assert not check().signed_out
    with pytest.raises(RuntimeError, match="belongs to another organization"):
        Authenticator._check_tenant(Signed(), {"id_token_claims": {"tid": AWAY}})


def test_on_in_the_policy_file_an_unreadable_group_policy_key_refuses_sign_in(policy, monkeypatch):  # noqa: F811
    policy({"allowed_tenants_fail_closed": True})

    def unreadable():
        raise DENIED
    monkeypatch.setattr(registry_policy, "_reader", lambda: unreadable)
    monkeypatch.setattr(registry_policy, "_opener", lambda: None)
    assert app_settings.load()["allowed_tenants_fail_closed"] == {"value": True, "source": "policy"}
    assert not app_settings.tenant_allowed(HOME)
    [first, *_] = app_settings.policy_problems()
    assert "Sign-in is refused until it can be read" in first and "Sign-in still works" not in first


def test_off_an_unreadable_group_policy_key_still_lets_people_sign_in(policy, monkeypatch):  # noqa: F811
    def unreadable():
        raise DENIED
    monkeypatch.setattr(registry_policy, "_reader", lambda: unreadable)
    monkeypatch.setattr(registry_policy, "_opener", lambda: None)
    assert app_settings.load()["allowed_tenants_fail_closed"]["value"] is False  # not turned on by the key
    assert app_settings.tenant_allowed(HOME) and app_settings.tenant_allowed(AWAY)


def test_on_in_group_policy_an_unreadable_policy_file_refuses_sign_in(policy, gp):  # noqa: F811
    gp(values=ON)
    policy("{not json")
    assert app_settings.read_policy()[1]
    assert not app_settings.tenant_allowed(HOME)
    [first, *_] = app_settings.policy_problems()
    assert first.endswith("Sign-in is refused until it can be read, as IT chose with allowed_tenants_fail_closed. "
                          "Ask IT to fix or push the policy file again")


def test_off_an_unreadable_policy_file_still_lets_people_sign_in(policy, gp):  # noqa: F811
    gp()
    policy("{not json")
    assert app_settings.tenant_allowed(HOME) and app_settings.tenant_allowed(AWAY)
    assert "Sign-in still works" in app_settings.policy_problems()[0]


def test_on_a_saved_copy_that_stands_in_for_a_broken_file_is_read(policy, gp):  # noqa: F811
    gp(values=ON)
    policy({"allowed_tenants": [HOME]})
    assert app_settings.tenant_allowed(HOME)  # read once: a copy is kept
    policy('{"allowed_tenants": [')
    assert app_settings.read_policy()[1] is None  # the copy's list is known
    assert app_settings.tenant_allowed(HOME) and not app_settings.tenant_allowed(AWAY)


def test_on_a_readable_list_or_none_at_all_changes_nothing(policy, gp):  # noqa: F811
    gp(values=ON)
    assert app_settings.tenant_allowed(HOME) and app_settings.tenant_allowed(AWAY)  # no list: any tenant
    gp(values=ON, lists={"allowed_tenants": [HOME]})
    assert app_settings.tenant_allowed(HOME) and not app_settings.tenant_allowed(AWAY)


@pytest.mark.parametrize("raw", [(2, DWORD), ("1", registry_policy.REG_SZ)])
def test_a_group_policy_value_of_the_wrong_kind_turns_it_on(policy, gp, raw):  # noqa: F811
    gp(values={"allowed_tenants_fail_closed": raw}, lists={"allowed_tenants": DENIED})
    assert app_settings.load()["allowed_tenants_fail_closed"]["value"] is True
    assert not app_settings.tenant_allowed(HOME)


def test_a_policy_file_value_of_the_wrong_kind_turns_it_on(policy, gp):  # noqa: F811
    gp(lists={"allowed_tenants": DENIED})
    policy({"allowed_tenants_fail_closed": "yes"})
    assert app_settings.load()["allowed_tenants_fail_closed"] == {"value": True, "source": "policy"}
    assert not app_settings.tenant_allowed(HOME)


def test_the_person_cant_turn_it_off(policy, gp):  # noqa: F811
    gp(values=ON)
    with pytest.raises(ValueError, match="is not a setting you can change"):
        app_settings.save({"allowed_tenants_fail_closed": False})
