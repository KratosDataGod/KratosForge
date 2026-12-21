"""Academy offline (audit D2, D3): a signed-in learner whose network is off, or drops traffic, keeps their own
profile. Readiness and the record made on a pass read the saved sign-in from its file and never wait on
Microsoft's sign-in."""

from __future__ import annotations

import time

import pytest
import requests

from fabric_desktop import progress, service
from fabric_desktop.academy import exercises

PACK = "dp-700"
USER = "learner@contoso.example"


@pytest.fixture
def offline(tmp_path, monkeypatch):
    built = []

    def no_network(*a, **k):
        built.append(1)
        time.sleep(0.5)    # a network that drops traffic: the build would hang until AUTH_WAIT_SECONDS
        raise requests.exceptions.ConnectTimeout("login.microsoftonline.com didn't answer")

    monkeypatch.setattr(service, "Authenticator", no_network)
    monkeypatch.setattr(service, "AUTH_WAIT_SECONDS", 5)
    monkeypatch.setattr(service.Service, "_saved_account", lambda self: {"username": USER, "home_account_id": "o.t"})
    svc = service.Service(client_id="x", root=tmp_path / "app")
    return svc, built


def test_offline_the_profile_is_the_signed_in_learners(offline):
    svc, built = offline
    assert svc._profile_path() == progress.path_for(svc.root, USER)
    assert svc.environment()["user"] == USER      # the same account the app shows
    assert not built                                # and Microsoft's sign-in was never asked


def test_offline_readiness_answers_at_once(offline):
    svc, built = offline
    start = time.monotonic()
    svc.academy_readiness(PACK)
    # wall clock: it checks that Readiness never waits on the sign-in network call
    assert time.monotonic() - start < 3 and not built


def test_offline_a_pass_is_recorded_in_the_learners_profile(offline):
    svc, built = offline
    svc.academy_start(PACK, "E37")
    out = svc.academy_validate(PACK, "E37", exercises.reference(PACK, "E37")["solution"])
    assert out["passed"] and out["recorded"]
    assert progress.path_for(svc.root, USER).exists()
    assert not progress.path_for(svc.root, None).exists()
    assert not built


def test_no_saved_sign_in_is_the_signed_out_profile(offline, monkeypatch):
    svc, built = offline
    monkeypatch.setattr(service.Service, "_saved_account", lambda self: {})
    assert svc._profile_path() == progress.path_for(svc.root, None) and not built


def test_once_signed_in_the_profile_still_follows_the_account_the_app_shows(offline):
    # The saved sign-in and the built client could name different accounts if the cache held two; the profile
    # follows the saved one, as the account button does, so rows never split between two profiles.
    svc, built = offline

    class Built:
        def signed_in_user(self):
            return "someone-else@contoso.example"
    svc._auth = Built()
    assert svc._profile_path() == progress.path_for(svc.root, USER)
