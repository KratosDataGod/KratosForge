"""Mutation tests for fabric_desktop/meta/lineage_push.py (docs/quality/mutation/batch-856.md).

Each test pins a check the module's other tests left loose: an address with only a user name or only a
password is refused, the 2000-character limit is inclusive, a 3xx answer is not "sent", the run's 30-second
budget is "more than", each post runs on a daemon thread with a (3, 5) socket timeout, and an audit line keeps
at most 5 reasons. No network: posts go to a stand-in."""

from __future__ import annotations

import threading

import pytest

from fabric_desktop.meta import lineage_push
from tests.module_time import own_time
from tests.test_lineage_push import URL, Catalog, this_pc  # noqa: F401  # this_pc: settings in tmp, lineage.example allowed


class Project:
    def __init__(self, address=URL):
        self.environments = {"dev": {"openlineage_url": address}}


class Trail:
    def __init__(self):
        self.lines = []

    def record(self, action, outcome, seconds, params=None, reason=""):
        self.lines.append((action, outcome, params, reason))


def finished(n=1):
    return [{"run_id": f"r{i}", "entity": f"bronze.t{i}", "status": "ok"} for i in range(n)]


@pytest.fixture
def events(monkeypatch):
    """Every finished table has an event, without a store."""
    monkeypatch.setattr(lineage_push, "_events", lambda project, env, store, done: {r["entity"]: {"run": r["run_id"]} for r in done})


@pytest.mark.parametrize("address", [
    "https://someone@lineage.example/api/v1/lineage",  # a user name alone
    "https://:hunter2@lineage.example/api/v1/lineage",  # pragma: allowlist secret (test value) - a password alone
])
def test_an_address_with_only_a_user_name_or_only_a_password_is_refused(address):
    assert lineage_push.check_url(address) == (
        "can't hold a user name or password, because the project's files aren't a safe place for them")
    assert lineage_push.url_for(Project(address), "dev") == ""


def test_an_address_of_exactly_2000_characters_is_allowed_and_one_more_is_not():
    head = "https://lineage.example/"
    at_limit = head + "a" * (2000 - len(head))
    assert len(at_limit) == 2000 and lineage_push.check_url(at_limit) is None
    assert lineage_push.check_url(at_limit + "a") == "is longer than 2000 characters"


@pytest.mark.parametrize("status", [199, 300])
def test_an_answer_just_outside_2xx_is_not_sent(status, events):
    results = finished()
    lineage_push.send(Project(), "dev", None, results, http=Catalog(status))
    assert results[0]["lineage"] == "not sent"
    assert results[0]["lineage_message"] == f"lineage.example answered {status}, so the lineage event wasn't accepted."


def test_a_run_at_exactly_its_budget_still_sends(monkeypatch, events):
    ticks = iter([0.0])
    monkeypatch.setattr(own_time(monkeypatch, lineage_push), "monotonic",
                        lambda: next(ticks, lineage_push.RUN_SECONDS))
    results = finished(2)
    catalog = Catalog()
    lineage_push.send(Project(), "dev", None, results, http=catalog)
    assert [r["lineage"] for r in results] == ["sent", "sent"] and len(catalog.posts) == 2


def test_a_run_past_its_budget_stops_sending(monkeypatch, events):
    ticks = iter([0.0])
    monkeypatch.setattr(own_time(monkeypatch, lineage_push), "monotonic",
                        lambda: next(ticks, lineage_push.RUN_SECONDS + 0.001))
    results = finished(1)
    catalog = Catalog()
    lineage_push.send(Project(), "dev", None, results, http=catalog)
    assert catalog.posts == [] and results[0]["lineage_message"].startswith("Sending stopped after 30 seconds")


class Watching(Catalog):
    """Notes the thread each post runs on."""

    def post(self, url, **kw):
        self.thread = threading.current_thread()
        return super().post(url, **kw)


def test_each_post_runs_on_a_daemon_thread_with_short_socket_timeouts(events):
    catalog = Watching()
    results = finished()
    lineage_push.send(Project(), "dev", None, results, http=catalog)
    assert results[0]["lineage"] == "sent"
    assert catalog.thread is not threading.main_thread() and catalog.thread.name == "lineage-post"
    assert catalog.thread.daemon  # a post that hangs never keeps the app or agent from closing
    [post] = catalog.posts
    assert post["timeout"] == (3, 5)  # connect, read: seconds, each well inside the 10-second whole-post limit
    assert post["allow_redirects"] is False


def test_an_audit_line_keeps_at_most_five_reasons():
    trail = Trail()
    results = [{"lineage": "not sent", "lineage_message": f"reason {i}"} for i in range(7)]
    lineage_push._record(trail, Project(), "dev", results)
    [(action, outcome, params, reason)] = trail.lines
    assert params["reasons"] == [f"reason {i}" for i in range(5)]
    assert params["not_sent"] == 7 and (outcome, reason) == ("error", "failed")
