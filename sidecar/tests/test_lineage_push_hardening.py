"""WR-950: the OpenLineage push's failure paths, its off-until-set default, and the fields it sends.

Whatever the catalog does (no such host, a timeout, a TLS failure, any status that isn't 2xx, a
response that can't be read), the run's results stand and the run returns. With no address set,
nothing is built or sent and no HTTP session is opened. Each post carries one OpenLineage RunEvent with
only the documented fields: names, schemas, column lineage and the run's id, state and time. Never row
values, run messages, the address's path, or any header but Content-Type. No network: posts go to a
stand-in."""

from __future__ import annotations

import json
from datetime import datetime

import polars as pl
import pytest

from fabric_desktop import app_settings, http_session
from fabric_desktop.meta import lineage_push
from tests.test_lineage_push import URL, Catalog, run, set_url, svc, this_pc  # noqa: F401 - shared fixtures


def gone(name):
    """An exception class named like the requests one the push treats as an unreachable catalog."""
    return type(name, (Exception,), {})


class Answer:
    def __init__(self, status):
        self.status_code = status


class Weird:
    """A response whose status can't be read."""

    @property
    def status_code(self):
        raise ValueError("no status")


class Returns:
    """A catalog stand-in that returns ``value`` from each post."""

    def __init__(self, value):
        self.value, self.posts = value, []

    def post(self, url, **kw):
        self.posts.append({"url": url, **kw})
        return self.value


# ---------------------------------------------------------------- off until set


def test_with_no_address_no_session_is_opened_and_results_say_nothing(svc, monkeypatch):  # noqa: F811
    def no_session():
        raise AssertionError("an HTTP session was opened with no address set")

    monkeypatch.setattr(http_session, "session", no_session)
    results = svc.meta_run(None, "dev")
    assert results and all(r["status"] == "ok" for r in results)
    assert not any(k.startswith("lineage") for r in results for k in r)


@pytest.mark.parametrize("address", ["", "   "])
def test_an_empty_address_is_off(svc, monkeypatch, address):  # noqa: F811
    set_url(svc, address)
    catalog = Catalog()
    results = run(svc, monkeypatch, catalog)
    assert catalog.posts == [] and not any("lineage" in r for r in results)


def test_only_finished_tables_are_sent(svc):  # noqa: F811
    set_url(svc, URL)
    catalog = Catalog()
    results = [{"run_id": "r1", "entity": "a", "status": s} for s in ("skipped", "needs_decision", "stopped", None)]
    lineage_push.send(svc._project(), "dev", None, results, http=catalog)
    assert catalog.posts == [] and not any("lineage" in r for r in results)


# ---------------------------------------------------------------- the catalog fails


@pytest.mark.parametrize("name", ["ConnectionError", "ConnectTimeout", "ReadTimeout", "Timeout", "SSLError", "ProxyError"])
def test_an_unreachable_catalog_is_tried_once_and_the_run_stands(svc, monkeypatch, name):  # noqa: F811
    set_url(svc, URL)
    catalog = Catalog(gone(name)("lineage.example: no such host"))
    results = run(svc, monkeypatch, catalog)
    assert len(results) > 1 and all(r["status"] == "ok" for r in results)
    assert len(catalog.posts) == 1  # the rest of the run's events aren't tried
    assert {r["lineage"] for r in results} == {"not sent"}
    assert {r["lineage_message"] for r in results} == {
        f"lineage.example couldn't be reached ({name}), so the lineage event wasn't sent."}


@pytest.mark.parametrize("status", [100, 199, 301, 302, 307, 308, 400, 401, 403, 404, 413, 429, 500, 502, 503])
def test_any_status_outside_2xx_is_not_sent_and_each_table_is_still_tried(svc, monkeypatch, status):  # noqa: F811
    set_url(svc, URL)
    catalog = Catalog(status)
    results = run(svc, monkeypatch, catalog)
    assert all(r["status"] == "ok" and r["lineage"] == "not sent" for r in results)
    assert len(catalog.posts) == len(results)
    assert {r["lineage_message"] for r in results} == {
        f"lineage.example answered {status}, so the lineage event wasn't accepted."}


@pytest.mark.parametrize("status", [200, 201, 202, 204, 299])
def test_any_2xx_status_is_sent(svc, monkeypatch, status):  # noqa: F811
    set_url(svc, URL)
    results = run(svc, monkeypatch, Catalog(status))
    assert {r["lineage"] for r in results} == {"sent"}


@pytest.mark.parametrize("answer", [Weird(), None, Answer("200"), Answer(None)])
def test_a_response_that_can_t_be_read_never_fails_the_run(svc, monkeypatch, answer):  # noqa: F811
    set_url(svc, URL)
    results = run(svc, monkeypatch, Returns(answer))
    assert results and all(r["status"] == "ok" for r in results)
    assert {r["lineage"] for r in results} == {"not sent"}


def test_redirects_are_never_followed(svc, monkeypatch):  # noqa: F811
    set_url(svc, URL)
    catalog = Catalog(302)
    run(svc, monkeypatch, catalog)
    assert catalog.posts and all(p["allow_redirects"] is False for p in catalog.posts)


def test_a_host_this_pc_hasn_t_allowed_gets_no_connection_at_all(svc, monkeypatch):  # noqa: F811
    app_settings.save({"lineage_hosts": []})
    set_url(svc, URL)

    def no_session():
        raise AssertionError("a session was opened for a host this PC hasn't allowed")

    monkeypatch.setattr(http_session, "session", no_session)
    results = svc.meta_run(None, "dev")
    assert {r["lineage"] for r in results} == {"not sent"}


# ---------------------------------------------------------------- what is sent


TOP = {"eventType", "eventTime", "producer", "schemaURL", "run", "job", "inputs", "outputs"}
FACET = {"_producer", "_schemaURL"}


def _check_facet(facet, *fields):
    assert set(facet) <= FACET | set(fields), sorted(set(facet) - FACET - set(fields))


def _check_event(e):
    """Every key the event has is one the push documents: nothing else can carry data."""
    assert set(e) == TOP
    assert e["eventType"] in ("COMPLETE", "FAIL")
    assert set(e["run"]) == {"runId", "facets"} and set(e["run"]["facets"]) == {"processing_engine"}
    _check_facet(e["run"]["facets"]["processing_engine"], "version", "name", "openlineageAdapterVersion")
    assert set(e["job"]) == {"namespace", "name", "facets"} and set(e["job"]["facets"]) == {"jobType"}
    _check_facet(e["job"]["facets"]["jobType"], "processingType", "integration", "jobType")
    for ds in e["inputs"] + e["outputs"]:
        assert set(ds) == {"namespace", "name", "facets"}
        assert set(ds["facets"]) <= {"schema", "columnLineage"}
        _check_facet(ds["facets"]["schema"], "fields")
        for f in ds["facets"]["schema"]["fields"]:
            assert set(f) <= {"name", "type"}
        for col in ds["facets"].get("columnLineage", {}).get("fields", {}).values():
            assert set(col) == {"inputFields"}
            for src in col["inputFields"]:
                assert set(src) == {"namespace", "name", "field", "transformations"}
                for t in src["transformations"]:
                    assert set(t) <= {"type", "subtype", "description", "masking"}
    assert all("columnLineage" not in ds["facets"] for ds in e["inputs"])


def test_each_post_holds_only_the_documented_fields(svc, monkeypatch):  # noqa: F811
    set_url(svc, URL)
    catalog = Catalog()
    run(svc, monkeypatch, catalog)
    assert catalog.posts
    for p in catalog.posts:
        assert set(p) == {"url", "data", "headers", "timeout", "allow_redirects"}
        assert p["headers"] == {"Content-Type": "application/json"}  # no key, cookie or anything else
        assert isinstance(p["data"], str) and p["data"] == json.dumps(json.loads(p["data"]), separators=(",", ":"))
        _check_event(json.loads(p["data"]))


ROW_VALUES = ("ada lovelace", "ada@example.com", "bo diddley", "bo@example.com", "austin", "boston", "50.00")


def _texts(node, key=None):
    """Every key and every string or number value in a parsed event, lower-cased.

    ``eventTime`` is left out once it parses as a timestamp: its digits can spell a row value by
    chance (18:13:50.001247 holds "50.00"), and a value that parses as a time carries nothing else."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield k.lower()
            yield from _texts(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from _texts(v, key)
    elif key == "eventTime":
        datetime.fromisoformat(node.replace("Z", "+00:00"))
    elif isinstance(node, (str, int, float)) and not isinstance(node, bool):
        yield str(node).lower()


def _leaked(events):
    return sorted({v for e in events for t in _texts(e) for v in ROW_VALUES if v in t})


def test_no_row_value_from_the_source_files_is_ever_sent(svc, monkeypatch):  # noqa: F811
    set_url(svc, URL)
    catalog = Catalog()
    run(svc, monkeypatch, catalog)
    assert catalog.posts
    assert _leaked([json.loads(p["data"]) for p in catalog.posts]) == []


def test_the_row_value_check_still_finds_a_value_anywhere_but_the_event_time():
    event = {"eventTime": "2026-12-20T18:13:50.001247+00:00", "run": {"runId": "x"}}
    assert _leaked([event]) == []
    for where in ({"job": {"name": "Boston"}}, {"job": {"description": "paid 50.00 for it"}},
                  {"run": {"facets": {"Ada@Example.com": {}}}}, {"inputs": [{"name": "x", "amount": "50.00"}]}):
        assert _leaked([{**event, **where}]), where
    with pytest.raises(ValueError):
        _leaked([{"eventTime": "Ada Lovelace"}])


class Store:
    """A store whose run log row carries a message with something secret in it."""

    def meta_where(self, table, predicate):
        return pl.DataFrame({"run_id": ["r1"], "entity": ["bronze.customers"], "status": ["failed"],
                             "started_at": ["2026-12-13T10:00:00+00:00"], "seconds": [1.0],
                             "message": ["login failed for password=hunter2 at Ada Lovelace"]})  # pragma: allowlist secret (made-up)


def test_a_failed_run_s_message_is_never_sent(svc):  # noqa: F811
    set_url(svc, URL)
    catalog = Catalog()
    results = [{"run_id": "r1", "entity": "bronze.customers", "status": "failed",
                "message": "login failed for password=hunter2"}]  # pragma: allowlist secret (made-up)
    lineage_push.send(svc._project(), "dev", Store(), results, http=catalog)
    assert results[0]["lineage"] == "sent" and len(catalog.posts) == 1
    event = json.loads(catalog.posts[0]["data"])
    assert event["eventType"] == "FAIL"
    _check_event(event)
    assert "hunter2" not in catalog.posts[0]["data"] and "lovelace" not in catalog.posts[0]["data"].lower()


def test_messages_name_the_host_and_never_the_address_s_path(svc, monkeypatch):  # noqa: F811
    set_url(svc, "https://lineage.example/tenant-7f3a/private-collector/v1")
    for answer in (Catalog(500), Catalog(gone("ConnectTimeout")("x")), Catalog()):
        results = run(svc, monkeypatch, answer)
        for r in results:
            assert "lineage.example" in r["lineage_message"]
            assert "tenant-7f3a" not in r["lineage_message"] and "private-collector" not in r["lineage_message"]


def test_the_shared_session_carries_no_credential_and_keeps_no_cookies():
    s = http_session.session()
    assert not any(h.lower() in ("authorization", "cookie", "x-api-key") for h in s.headers)
    assert s.auth is None
    s.cookies.set("sid", "abc")
    assert len(s.cookies) == 0
