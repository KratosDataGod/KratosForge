"""The log of jobs started in Fabric (cloud_service.py) keeps whose they were: after Sign out, another
sign-in or Switch organization, Monitor and the activity tray list only the account signed in now, and
another account's job can't be stopped from here. Fabric is never called: sign-in is stood in."""

from __future__ import annotations

import pytest

from fabric_desktop.service import Service


class Account:
    def __init__(self, user, tenant):
        self.user, self.tenant = user, tenant

    def signed_in_user(self):
        return self.user

    def signed_in_tenant(self):
        return self.tenant

    def silent_token(self, scopes):
        raise RuntimeError("no token here: Fabric isn't asked")


class Jobs:
    def __init__(self):
        self.cancelled = []

    def cancel_job(self, workspace_id, item_id, job_id):
        self.cancelled.append(job_id)


@pytest.fixture
def svc(tmp_path, monkeypatch):
    jobs = Jobs()
    signed_in = [Account(None, None)]
    monkeypatch.setattr(Service, "fabric_jobs", property(lambda self: jobs))
    monkeypatch.setattr(Service, "auth", property(lambda self: signed_in[0]))
    s = Service(root=tmp_path / "app")
    s.sign_in_as = lambda user, tenant: signed_in.__setitem__(0, Account(user, tenant))
    s.jobs = jobs
    return s


def _run(svc, job_id):
    return svc._log_fabric_run({"kind": "Notebook run", "name": job_id, "workspace_id": "w", "item_id": "i",
                                "job_id": job_id, "status": "Running"})


def test_each_account_sees_only_the_runs_it_started(svc):
    svc.sign_in_as("ana@contoso.com", "T1")
    _run(svc, "a1")
    svc.sign_in_as("ben@fabrikam.com", "t2")
    _run(svc, "b1")
    assert [r["job_id"] for r in svc.fabric_runs()] == ["b1"]
    svc.sign_in_as("ANA@contoso.com", "t1")  # the same account, however it's written
    assert [r["job_id"] for r in svc.fabric_runs()] == ["a1"]
    svc.sign_in_as(None, None)  # signed out: no one's runs
    assert svc.fabric_runs() == []
    assert len(svc._read_fabric_runs()) == 2  # kept in the log, for when that account signs in again


def test_the_same_person_in_another_organization_is_another_account(svc):
    svc.sign_in_as("ana@contoso.com", "t1")
    _run(svc, "a1")
    svc.sign_in_as("ana@contoso.com", "t9")  # Switch organization
    assert svc.fabric_runs() == []


def test_runs_logged_before_runs_carried_an_account_still_show(svc):
    svc._write_fabric_runs([{"kind": "Notebook run", "name": "old", "workspace_id": "w", "item_id": "i",
                             "job_id": "old", "status": "Completed"}])
    svc.sign_in_as("ana@contoso.com", "t1")
    assert [r["job_id"] for r in svc.fabric_runs()] == ["old"]


def test_another_accounts_job_is_not_cancelled(svc):
    svc.sign_in_as("ana@contoso.com", "t1")
    _run(svc, "a1")
    svc.sign_in_as("ben@fabrikam.com", "t2")
    with pytest.raises(ValueError, match="started by another account"):
        svc.cancel_fabric_run("w", "i", "a1")
    assert svc.jobs.cancelled == []
    svc.sign_in_as("ana@contoso.com", "t1")
    assert svc.cancel_fabric_run("w", "i", "a1") == {"cancelled": "a1"}
