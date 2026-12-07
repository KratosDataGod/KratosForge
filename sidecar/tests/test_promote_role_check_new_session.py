"""WR-439: in a new session, promote's role check found no one, so an Admin was told
"Couldn't find you". The sign-in is built by the first Fabric call; who you are is read after it."""

from __future__ import annotations

import pytest

from fabric_desktop.service import Service

ME = "11111111-1111-1111-1111-111111111111"


def assignment(pid, role, kind="User", upn=""):
    return {"principal": {"id": pid, "displayName": pid, "type": kind, "userDetails": {"userPrincipalName": upn}},
            "role": role}


class _Auth:
    def signed_in_object_id(self):
        return ME

    def signed_in_user(self):
        return "pat@contoso.com"


class _Fabric:
    def __init__(self, svc, assignments):
        self.svc, self.assignments = svc, assignments

    def list_role_assignments(self, workspace_id):
        return self.assignments


@pytest.fixture
def svc(tmp_path, monkeypatch):
    s = Service(root=tmp_path / "app")
    s.meta_init(str(tmp_path / "crm"), "3")
    project = s._project()
    envs = {k: dict(v) for k, v in project.environments.items()}
    envs["test"] = {"target": "onelake", "workspace_id": "ws-test", "workspace_name": "kf_tenant_test"}
    s._write_environments(project, envs)

    def fabric(self):  # as Service.fabric: the first Fabric call is what builds the sign-in
        self._auth = self._auth or _Auth()
        return self._fabric_fake

    monkeypatch.setattr(Service, "fabric", property(fabric))
    s._auth = None  # a new session: nothing has called Fabric yet
    return s


def test_an_admin_is_found_on_the_first_fabric_call_of_a_session(svc):
    svc._fabric_fake = _Fabric(svc, [assignment(ME, "Admin")])
    assert svc._duties_gate(svc._project(), "dev", "test") == ([], [])


def test_someone_not_on_the_list_is_still_told(svc):
    svc._fabric_fake = _Fabric(svc, [assignment("22222222-2222-2222-2222-222222222222", "Admin")])
    errors, notes = svc._duties_gate(svc._project(), "dev", "test")
    assert errors == [] and len(notes) == 1 and notes[0].startswith("Couldn't find you in Test workspace kf_tenant_test")


def test_a_viewer_found_on_the_first_call_is_blocked(svc):
    svc._fabric_fake = _Fabric(svc, [assignment(ME, "Viewer")])
    errors, _ = svc._duties_gate(svc._project(), "dev", "test")
    assert errors and errors[0].startswith("You're a Viewer in Test workspace kf_tenant_test")


class _NoOne:
    def signed_in_object_id(self):
        return None

    def signed_in_user(self):
        return None


def test_no_one_signed_in_blocks_rather_than_noting(svc):
    svc._fabric_fake = _Fabric(svc, [assignment(ME, "Admin")])
    svc._auth = _NoOne()
    errors, notes = svc._duties_gate(svc._project(), "dev", "test")
    assert errors == [("Couldn't tell who is signed in, so KratosForge can't check your role in "
                       "Test workspace kf_tenant_test. Sign in again.")]
    assert notes == []


def test_an_identity_that_cant_be_read_blocks_too(svc):
    class _Broken(_Auth):
        def signed_in_user(self):
            raise RuntimeError("cache locked")

    svc._fabric_fake = _Fabric(svc, [assignment(ME, "Admin")])
    svc._auth = _Broken()
    errors, _ = svc._duties_gate(svc._project(), "dev", "test")
    assert errors and errors[0].startswith("Couldn't tell who is signed in")

