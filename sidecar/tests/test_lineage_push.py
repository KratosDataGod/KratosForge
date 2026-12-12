"""WR-695 (Preview): each run's OpenLineage event goes to the catalog address an environment sets, and only
there. Off until ``openlineage_url`` is set; HTTPS only, with no user name, password, query or fragment in the
address; the same event the Downloads export writes; and a catalog that fails never fails or holds up a run.
No network: posts go to a stand-in."""

from __future__ import annotations

import json
import re

import pytest

from fabric_desktop.meta import lineage_push, mesh
from fabric_desktop.service import Service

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
    ("https://lineage.example/x?api_key=abc", "can't hold ? or # parts"),  # pragma: allowlist secret (made-up)
    ("https://lineage.example/x#token", "can't hold ? or # parts"),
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


@pytest.mark.parametrize("address", [None, "", URL, "https://catalog.contoso.local:8443/api/v1/lineage"])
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
