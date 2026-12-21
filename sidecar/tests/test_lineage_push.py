"""WR-695 (Preview): each run's OpenLineage event goes to the catalog address an environment sets, and only
there. Off until ``openlineage_url`` is set; HTTPS only, with no user name, password, query or fragment in the
address, and never this PC or a private address; sent only to a host this PC allowed (the app's Allow, an
agent's agent.lineage_hosts) unless IT's policy turns it off; the same event the Downloads export writes; and a
catalog that fails or is slow never fails or holds up a run. No network: posts go to a stand-in."""

from __future__ import annotations

import dataclasses
import json
import re
import threading
from types import SimpleNamespace

import pytest

from fabric_desktop import app_settings
from fabric_desktop.meta import lineage_push, mesh
from fabric_desktop.service import Service
from tests.test_agent import setup  # noqa: F401 - the agent.toml and sample project fixture
from tests.test_runtime_edges import stubbed  # noqa: F401 - a Runtime with its engine stubbed

URL = "https://lineage.example/api/v1/lineage"


class Catalog:
    """Takes posts as an HTTP session would; ``answer`` is a status code or an exception to raise."""

    def __init__(self, answer=200):
        self.answer, self.posts = answer, []

    def post(self, url, **kw):
        self.posts.append({"url": url, **kw})
        if isinstance(self.answer, BaseException):
            raise self.answer
        return type("Resp", (), {"status_code": self.answer})()


class ConnectTimeout(Exception):
    pass


class Odd(Exception):
    pass


@pytest.fixture(autouse=True)
def this_pc(tmp_path, monkeypatch):
    """This PC's settings and policy in tmp, with lineage.example allowed as the person would by Allow."""
    for var in ("LOCALAPPDATA", "HOME", "ProgramData"):
        monkeypatch.setenv(var, str(tmp_path / "pc" / var))
    app_settings.save({"lineage_hosts": ["lineage.example"]})


def set_policy(tmp_path, **settings):
    path = app_settings.policy_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings), encoding="utf-8")


@pytest.fixture
def svc(tmp_path):
    s = Service(root=tmp_path / "app")
    s.meta_init(str(tmp_path / "crm"), "3")
    return s


def set_url(svc, address, env="dev"):
    p = svc._project()
    f = p.root / "environments.toml"
    text = f.read_text(encoding="utf-8")
    line = f"openlineage_url = {json.dumps(address)}\n"
    f.write_text(re.sub(rf"(\[{env}\]\n)", lambda m: m.group(1) + line, text, count=1), encoding="utf-8")
    assert line in f.read_text(encoding="utf-8")


def run(svc, monkeypatch, catalog, names=None):
    from fabric_desktop import http_session
    monkeypatch.setattr(http_session, "session", lambda: catalog)
    return svc.meta_run(names, "dev")


@pytest.mark.parametrize("address, why", [
    ("http://lineage.example/api/v1/lineage", "must start with https://"),
    ("https://me:pw@lineage.example/x", "can't hold a user name or password"),  # pragma: allowlist secret (made-up)
    ("https://lineage.example/x?api_key=abc", "can't hold ?, ; or # parts"),  # pragma: allowlist secret (made-up)
    ("https://lineage.example/x#token", "can't hold ?, ; or # parts"),
    ("https://lineage.example/a;key=s3cret", "can't hold ?, ; or # parts"),  # pragma: allowlist secret (made-up)
    ("https://lineage.example/a;b/c", "can't hold ?, ; or # parts"),
    ("https://127.0.0.1/x", "can't be this PC or a private network address"),
    ("https://localhost:8443/x", "can't be this PC or a private network address"),
    ("https://catalog.localhost/x", "can't be this PC or a private network address"),
    ("https://[::1]/x", "can't be this PC or a private network address"),
    ("https://[::ffff:127.0.0.1]/x", "can't be this PC or a private network address"),
    ("https://10.1.2.3/x", "can't be this PC or a private network address"),
    ("https://192.168.1.5/x", "can't be this PC or a private network address"),
    ("https://169.254.169.254/latest", "can't be this PC or a private network address"),
    ("https://2130706433/x", "can't be this PC or a private network address"),  # 127.0.0.1 to the resolver
    ("https://127.1/x", "can't be this PC or a private network address"),
    ("https://0x7f.1/x", "can't be this PC or a private network address"),
    ("https://0.0.0.0/x", "can't be this PC or a private network address"),
    ("https://[fe80::1]/x", "can't be this PC or a private network address"),
    ("https://\u0430pple.com/x", "must give its host name in ASCII"),  # Cyrillic а
    ("https:///nohost", "must start with https://"),
    ("https://lineage.example:port/x", "isn't a web address"),
    (42, "must be an address in quotes"),
    ("https://lineage.example/" + "a" * 2000, "is longer than 2000 characters"),
])
def test_an_address_that_could_leak_or_isnt_https_is_refused_by_the_save_gate(svc, address, why):
    assert why in (lineage_push.check_url(address) or "")
    set_url(svc, address)
    errors = mesh.validate(svc._project())
    assert any(e.startswith("environments.toml: dev openlineage_url ") and why in e for e in errors), errors


@pytest.mark.parametrize("address", [None, "", URL, "https://catalog.contoso.local:8443/api/v1/lineage",
                                     "https://8.8.8.8/api/v1/lineage"])
def test_no_address_or_a_plain_https_one_passes(address):
    assert lineage_push.check_url(address) is None


def test_off_until_an_address_is_set_nothing_is_posted_or_said(svc, monkeypatch):
    catalog = Catalog()
    results = run(svc, monkeypatch, catalog)
    assert results and all(r["status"] == "ok" for r in results)
    assert catalog.posts == [] and not any("lineage" in r for r in results)


def test_each_finished_table_posts_the_export_s_event_and_only_to_the_address(svc, monkeypatch):
    set_url(svc, URL)
    catalog = Catalog()
    results = run(svc, monkeypatch, catalog)
    assert [r["lineage"] for r in results] == ["sent"] * len(results)
    assert {r["lineage_message"] for r in results} == {"Lineage event sent to lineage.example."}
    assert {p["url"] for p in catalog.posts} == {URL} and len(catalog.posts) == len(results)
    for p in catalog.posts:
        assert p["allow_redirects"] is False and p["timeout"] == lineage_push.TIMEOUT
        assert p["headers"] == {"Content-Type": "application/json"}
    events = [json.loads(p["data"]) for p in catalog.posts]
    assert {e["job"]["name"] for e in events} == {r["entity"] for r in results}
    # The same events the Downloads export makes for these runs, and nothing else: no rows, no files.
    exported = {e["job"]["name"]: e for e in svc._openlineage("dev")[1]["events"]}
    assert all(e == exported[e["job"]["name"]] for e in events)
    assert all(set(e) == {"eventType", "eventTime", "run", "job", "inputs", "outputs", "producer", "schemaURL"}
               for e in events)


def test_a_catalog_that_refuses_is_said_and_the_next_table_is_still_tried(svc, monkeypatch):
    set_url(svc, URL)
    catalog = Catalog(500)
    results = run(svc, monkeypatch, catalog)
    assert all(r["status"] == "ok" and r["lineage"] == "not sent" for r in results)
    assert results[0]["lineage_message"] == "lineage.example answered 500, so the lineage event wasn't accepted."
    assert len(catalog.posts) == len(results)


def test_a_catalog_that_can_t_be_reached_stops_trying_and_the_run_still_succeeds(svc, monkeypatch):
    set_url(svc, URL)
    catalog = Catalog(ConnectTimeout("no route"))
    results = run(svc, monkeypatch, catalog)
    assert all(r["status"] == "ok" for r in results) and len(catalog.posts) == 1  # one short wait, not one per table
    assert {r["lineage_message"] for r in results} == {
        "lineage.example couldn't be reached (ConnectTimeout), so the lineage event wasn't sent."}


def test_an_odd_failure_of_one_post_doesn_t_stop_the_rest(svc, monkeypatch):
    set_url(svc, URL)
    catalog = Catalog(Odd())
    results = run(svc, monkeypatch, catalog)
    assert len(catalog.posts) == len(results) and all(r["lineage"] == "not sent" for r in results)


def test_a_failure_making_the_events_never_fails_the_run(svc, monkeypatch):
    set_url(svc, URL)
    from fabric_desktop.meta import openlineage
    monkeypatch.setattr(openlineage, "run_events", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    catalog = Catalog()
    results = run(svc, monkeypatch, catalog)
    assert all(r["status"] == "ok" for r in results) and catalog.posts == []
    assert {r["lineage_message"] for r in results} == {"Couldn't make the lineage event (RuntimeError)."}


def test_a_failure_anywhere_in_sending_is_caught(monkeypatch):
    results = [{"run_id": "r1", "entity": "a", "status": "ok"}, {"run_id": "r1", "entity": "b", "status": "skipped"}]
    monkeypatch.setattr(lineage_push, "_send", lambda *a, **k: (_ for _ in ()).throw(KeyError("x")))
    lineage_push.send(object(), "dev", object(), results)
    assert results[0]["lineage"] == "not sent" and "lineage" not in results[1]


def test_an_address_the_gate_refuses_is_never_posted_to(svc, monkeypatch):
    set_url(svc, "http://lineage.example/api/v1/lineage")
    assert lineage_push.url_for(svc._project(), "dev") == ""
    results = [{"run_id": "r1", "entity": "bronze.customers", "status": "ok"}]
    catalog = Catalog()
    lineage_push.send(svc._project(), "dev", None, results, http=catalog)
    assert catalog.posts == [] and "lineage" not in results[0]


def test_another_environment_s_address_isn_t_used(svc, monkeypatch):
    set_url(svc, URL, env="test")
    catalog = Catalog()
    results = run(svc, monkeypatch, catalog)
    assert catalog.posts == [] and not any("lineage" in r for r in results)


class Slow:
    """A catalog that never finishes answering (a byte every few seconds), until ``done`` is set."""

    def __init__(self):
        self.done, self.posts = threading.Event(), []

    def post(self, url, **kw):
        self.posts.append(url)
        self.done.wait(30)
        return type("Resp", (), {"status_code": 200})()


def test_a_host_this_pc_hasn_t_allowed_is_never_posted_to_and_the_app_offers_allow(svc, monkeypatch):
    app_settings.save({"lineage_hosts": ["other.example"]})
    set_url(svc, URL)
    catalog = Catalog()
    results = run(svc, monkeypatch, catalog)
    assert catalog.posts == [] and all(r["status"] == "ok" for r in results)
    assert {r["lineage_message"] for r in results} == {
        "lineage.example isn't one of this PC's lineage hosts, so nothing was sent. Choose Allow to send there from now on."}
    assert {r["lineage_host"] for r in results} == {"lineage.example"}


def test_allow_keeps_the_host_in_this_pc_s_settings_and_the_next_run_sends(svc, monkeypatch):
    app_settings.save({"lineage_hosts": []})
    set_url(svc, URL)
    envs = svc._project().root / "environments.toml"
    before = envs.read_text(encoding="utf-8")
    assert svc.meta_allow_lineage_host("Lineage.Example.") == {"host": "lineage.example", "hosts": ["lineage.example"]}
    assert app_settings.value("lineage_hosts") == ["lineage.example"]
    assert envs.read_text(encoding="utf-8") == before  # kept on this PC, never in the project's files
    assert svc.meta_allow_lineage_host("lineage.example")["hosts"] == ["lineage.example"]  # not added twice
    results = run(svc, monkeypatch, Catalog())
    assert {r["lineage"] for r in results} == {"sent"}


@pytest.mark.parametrize("host", ["", "https://lineage.example", "lineage.example/x", "me@lineage.example", "127.0.0.1",
                                  "localhost", "10.0.0.1", "lineage.example:443", "\u0430pple.com", None])
def test_allow_refuses_anything_but_a_public_host_name(host):
    with pytest.raises(ValueError):
        lineage_push.allow_host(host)
    assert app_settings.value("lineage_hosts") == ["lineage.example"]


def test_it_s_policy_turns_sending_off_and_allow_with_it(svc, monkeypatch, tmp_path):
    set_policy(tmp_path, allow_lineage_send=False)
    set_url(svc, URL)
    catalog = Catalog()
    results = run(svc, monkeypatch, catalog)
    assert catalog.posts == [] and all(r["status"] == "ok" for r in results)
    assert {r["lineage_message"] for r in results} == {lineage_push.OFF_BY_POLICY}
    assert not any("lineage_host" in r for r in results)
    with pytest.raises(ValueError, match="policy turns off sending lineage"):
        lineage_push.allow_host("new.example")


def test_a_policy_value_of_the_wrong_kind_turns_sending_off(svc, monkeypatch, tmp_path):
    set_policy(tmp_path, allow_lineage_send="false")
    set_url(svc, URL)
    catalog = Catalog()
    run(svc, monkeypatch, catalog)
    assert catalog.posts == []


def test_an_agent_sends_only_to_the_hosts_agent_toml_lists_not_this_pc_s(svc):
    set_url(svc, URL)
    results = [{"run_id": "r1", "entity": "bronze.customers", "status": "ok"}]
    catalog = Catalog()
    lineage_push.send(svc._project(), "dev", None, results, http=catalog, agent_hosts=[])
    assert catalog.posts == []
    assert results[0]["lineage_message"] == "lineage.example isn't in agent.lineage_hosts in agent.toml, so nothing was sent. Add it there to send lineage to it."
    assert "lineage_host" not in results[0]  # an agent has no one to press Allow


def test_the_agent_passes_its_agent_toml_hosts(stubbed, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(stubbed, "_after_run", lambda *a: None)
    monkeypatch.setattr(lineage_push, "send", lambda *a, **k: seen.append(k))
    stubbed.config = dataclasses.replace(stubbed.config, lineage_hosts=["lineage.contoso.com"])
    stubbed.lineage_audit = trail = object()
    stubbed.run_environment("dev", ["silver.orders"])
    assert seen == [{"agent_hosts": ["lineage.contoso.com"], "audit": trail}]  # and its audit trail (WR-450)


def test_agent_toml_reads_lineage_hosts_as_lower_case_names(tmp_path):
    from fabric_desktop import agent_config
    (tmp_path / "layers.toml").write_text("", encoding="utf-8")
    raw = {"agent": {"name": "a1", "project": str(tmp_path), "environments": ["dev"]}, "auth": {"type": "user"}}
    assert agent_config.parse(raw).lineage_hosts == []
    raw["agent"]["lineage_hosts"] = [" Lineage.Contoso.com "]
    assert agent_config.parse(raw).lineage_hosts == ["lineage.contoso.com"]


def test_a_catalog_that_answers_too_slowly_is_given_up_on_and_the_run_returns(svc, monkeypatch):
    set_url(svc, URL)
    monkeypatch.setattr(lineage_push, "POST_SECONDS", 0.2)
    catalog = Slow()
    try:
        results = run(svc, monkeypatch, catalog)
    finally:
        catalog.done.set()
    assert all(r["status"] == "ok" for r in results) and len(catalog.posts) == 1  # the rest aren't tried
    assert {r["lineage_message"] for r in results} == {
        "lineage.example didn't answer within 0.2 seconds, so the lineage event wasn't sent."}


def test_a_run_s_sends_together_stop_after_the_run_s_time(svc, monkeypatch):
    set_url(svc, URL)
    clock = iter(range(0, 1000, 20))  # each look at the clock is 20 s later
    monkeypatch.setattr(lineage_push, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    catalog = Catalog(500)
    results = run(svc, monkeypatch, catalog)
    assert len(results) > 2 and len(catalog.posts) == 1  # starts at 0 s; 20 s: still in; 40 s: over 30
    assert results[-1]["lineage_message"] == "Sending stopped after 30 seconds, so this table's lineage event wasn't sent."
