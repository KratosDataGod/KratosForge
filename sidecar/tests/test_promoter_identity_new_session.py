"""WR-442: in a new session nothing may have called Fabric yet, so the signed-in account wasn't set up
when the separate-promoter check and the release and rollback records read it."""

from __future__ import annotations

import pytest

from fabric_desktop import duties, meta_service
from fabric_desktop.service import Service

ME = "11111111-1111-1111-1111-111111111111"


class _Auth:
    def signed_in_object_id(self):
        return ME

    def signed_in_user(self):
        return "pat@contoso.com"


class _NoOne:
    def signed_in_object_id(self):
        return None

    def signed_in_user(self):
        return None


def _set_up_as(monkeypatch, made, built=None):
    def auth(self):  # as Service.auth: built from the sign-in cache, no window
        if built is not None:
            built.append(1)
        if isinstance(made, Exception):
            raise made
        self._auth = self._auth or made
        return self._auth

    monkeypatch.setattr(Service, "auth", property(auth))


@pytest.fixture
def svc(tmp_path, monkeypatch):
    s = Service(root=tmp_path / "app")
    s.meta_init(str(tmp_path / "crm"), "3")
    assert [r["status"] for r in s.meta_run()] == ["ok"] * 6
    s.meta_set_environment("test", target="local")
    s.meta_set_environment("prod", target="local")
    project = s._project()
    envs = {k: dict(v) for k, v in project.environments.items()}
    envs["prod"]["separate_promoter"] = True
    s._write_environments(project, envs)
    monkeypatch.setattr(duties, "current_user", lambda: "pat")
    monkeypatch.setattr("fabric_desktop.meta.release._user", lambda: "pat")
    s._auth = None  # a new session: nothing has called Fabric
    return s


def test_the_release_record_names_the_account_in_a_new_session(svc, monkeypatch):
    _set_up_as(monkeypatch, _Auth())
    svc.meta_promote("dev", "test")
    row = svc._store(svc._project(), "test").meta("deployments").row(-1, named=True)
    assert duties.recorded_object_id(row["receipt"]) == ME


def test_separate_promoter_finds_the_same_person_on_another_pc_login(svc, monkeypatch):
    _set_up_as(monkeypatch, _Auth())
    svc.meta_promote("dev", "test")
    svc._auth = None  # a new session, on another PC login
    monkeypatch.setattr(duties, "current_user", lambda: "ann")
    built = []
    _set_up_as(monkeypatch, _Auth(), built)
    errors, _ = svc._duties_gate(svc._project(), "test", "prod")
    assert built and any("You promoted metadata" in e for e in errors)


@pytest.mark.parametrize("made", [_NoOne(), OSError("offline")])
def test_separate_promoter_blocks_when_no_one_can_be_read(svc, monkeypatch, made):
    _set_up_as(monkeypatch, _Auth())
    svc.meta_promote("dev", "test")
    svc._auth = None
    monkeypatch.setattr(duties, "current_user", lambda: "ann")
    _set_up_as(monkeypatch, made)
    errors, notes = svc._duties_gate(svc._project(), "test", "prod")
    version = svc._project().version
    assert errors == [(f"Prod needs someone other than whoever promoted metadata {version} to Test, and "
                       "KratosForge couldn't tell who is signed in to check. Sign in again.")]
    assert not any("compare PC login names" in n for n in notes)


def test_an_old_record_without_an_id_still_compares_login_names(svc, monkeypatch):
    _set_up_as(monkeypatch, _NoOne())
    svc.meta_promote("dev", "test")  # no account in the record
    built = []
    _set_up_as(monkeypatch, _Auth(), built)
    svc._auth = None
    errors, notes = svc._duties_gate(svc._project(), "test", "prod")
    assert not built  # nothing to compare an account with, so no sign-in is set up for it
    assert any("You promoted metadata" in e for e in errors)
    assert any("no Microsoft Entra id" in n for n in notes)


def test_the_rollback_record_names_the_account_in_a_new_session(svc, monkeypatch):
    seen = []

    def rollback(project, store, version, by, object_id):
        seen.append(object_id)
        raise LookupError("past the record's identity")

    monkeypatch.setattr(meta_service, "rollback", rollback)
    _set_up_as(monkeypatch, _Auth())
    with pytest.raises(LookupError, match="past the record"):
        svc.meta_rollback("test", "1")
    assert seen == [ME]
