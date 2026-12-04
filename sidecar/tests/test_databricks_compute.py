"""Databricks compute (DBX-005, read only) against a fake of the Clusters and SQL Warehouses list APIs:
nothing reaches a workspace, every request is a GET, lists page with their token up to a cap, and the
Databricks Connect verdict comes from dbconnect.py's own rule, never a guess."""

from __future__ import annotations

import json

import pytest

from fabric_desktop.engines import databricks_auth as dba
from fabric_desktop.engines import databricks_compute as comp
from fabric_desktop.engines import databricks_sql as dbsql
from fabric_desktop.engines import dbconnect

HOST = "https://adb-1234567890123456.7.azuredatabricks.net"
TOKEN = "eyJ" + "hbGciOiJSUzI1NiJ9" + ".eyJ" + "zdWIiOiIxIn0" + "." + "c2lnbmF0dXJl" * 3


def cluster(i, state="RUNNING", version="16.4.x-scala2.12", **kw):
    return {"cluster_id": f"c-{i}", "cluster_name": f"cluster {i}", "state": state, "spark_version": version,
            "data_security_mode": "SINGLE_USER", "autotermination_minutes": 30, "cluster_source": "UI",
            "node_type_id": "Standard_DS3_v2", "driver_node_type_id": "Standard_DS4_v2", "num_workers": 2} | kw


def warehouse(i, state="RUNNING", **kw):
    return {"id": f"wh-{i}", "name": f"warehouse {i}", "state": state, "cluster_size": "Small", "auto_stop_mins": 10,
            "warehouse_type": "PRO", "channel": {"name": "CHANNEL_NAME_CURRENT"}} | kw


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.content = json.dumps(self._body).encode()

    def json(self):
        return self._body


class FakeWorkspace:
    """Answers the two list GETs, ``per_page`` items to a page; ``refuse`` maps a path to an HTTP status."""

    def __init__(self, clusters=(), warehouses=(), per_page=1000, refuse=None, loop_token=False):
        self.calls = []
        self.data = {comp.CLUSTERS: ("clusters", list(clusters)), comp.WAREHOUSES: ("warehouses", list(warehouses))}
        self.per_page = per_page
        self.refuse = refuse or {}
        self.loop_token = loop_token

    def request(self, method, url, headers=None, timeout=None, json=None, params=None):
        path = url[len(HOST):]
        self.calls.append((method, path, dict(params or {})))
        assert headers["Authorization"] == f"Bearer {TOKEN}"
        if path in self.refuse:
            status, code = self.refuse[path]
            return Resp(status, {"error_code": code, "message": f"{code} for token {TOKEN}"})
        if path not in self.data:
            return Resp(404, {"message": "no such path"})
        key, items = self.data[path]
        start = int((params or {}).get("page_token", "p0")[1:])
        body = {key: items[start:start + self.per_page]}
        if self.loop_token:
            body["next_page_token"] = "p0"
        elif start + self.per_page < len(items):
            body["next_page_token"] = f"p{start + self.per_page}"
        return Resp(body=body)


def tokens(sign_in_again=""):
    return dba.TokenProvider(HOST, lambda: (TOKEN, None), "test", sign_in_again=sign_in_again)


def run(ws, **kw):
    return comp.Compute(dbsql.Client(tokens(), ws, sleep=lambda s: None), **kw).run()


# --- read only ---------------------------------------------------------------------------------

def test_every_request_is_a_get_on_a_list_path_so_nothing_starts_or_changes():
    ws = FakeWorkspace([cluster(1), cluster(2, "TERMINATED")], [warehouse(1), warehouse(2, "STOPPED")], per_page=1)
    result = run(ws)
    assert {m for m, _, _ in ws.calls} == {"GET"}
    assert {p for _, p, _ in ws.calls} == {comp.CLUSTERS, comp.WAREHOUSES}
    assert not any(word in p for _, p, _ in ws.calls for word in ("start", "stop", "edit", "delete", "create",
                                                                  "resize", "restart", "pin", "permanent"))
    assert result["started"] is False and result["signed_in"] and result["schema"] == comp.SCHEMA
    assert all(p["ok"] for p in result["parts"].values())


def test_the_module_never_calls_a_write():
    calls = []

    class NoWrites(dbsql.Client):
        def _call(self, method, path, repeatable=None, **kwargs):
            calls.append(method)
            assert method == "GET", f"{method} {path}"
            return super()._call(method, path, repeatable, **kwargs)

    comp.Compute(NoWrites(tokens(), FakeWorkspace([cluster(1)], [warehouse(1)]))).run()
    assert calls == ["GET", "GET"]


# --- paging and the cap -------------------------------------------------------------------------

def test_pages_are_followed_with_the_apis_token():
    ws = FakeWorkspace([cluster(i) for i in range(5)], [warehouse(i) for i in range(3)], per_page=2)
    result = run(ws)
    assert [c["id"] for c in result["parts"]["clusters"]["value"]] == [f"c-{i}" for i in range(5)]
    assert [w["id"] for w in result["parts"]["warehouses"]["value"]] == ["wh-0", "wh-1", "wh-2"]
    assert [q for _, p, q in ws.calls if p == comp.CLUSTERS] == [
        {"page_size": "100"}, {"page_size": "100", "page_token": "p2"}, {"page_size": "100", "page_token": "p4"}]
    assert [q for _, p, q in ws.calls if p == comp.WAREHOUSES] == [{}, {"page_token": "p2"}]
    assert not result["parts"]["clusters"]["truncated"] and result["parts"]["clusters"]["note"] == ""


def test_the_cap_stops_paging_and_says_the_list_was_cut():
    ws = FakeWorkspace([cluster(i) for i in range(10)], [warehouse(i) for i in range(3)], per_page=2)
    result = run(ws, cap=3)
    part = result["parts"]["clusters"]
    assert [c["id"] for c in part["value"]] == ["c-0", "c-1", "c-2"] and part["truncated"]
    assert "up to 3 of them" in part["note"]
    assert len([1 for _, p, _ in ws.calls if p == comp.CLUSTERS]) == 2, "no page is read past the cap"
    assert not result["parts"]["warehouses"]["truncated"] and len(result["parts"]["warehouses"]["value"]) == 3


def test_a_list_that_exactly_fills_the_cap_is_whole():
    result = run(FakeWorkspace([cluster(i) for i in range(4)], [], per_page=2), cap=4)
    assert len(result["parts"]["clusters"]["value"]) == 4 and not result["parts"]["clusters"]["truncated"]


def test_a_token_sent_twice_stops_paging_with_a_message():
    result = run(FakeWorkspace([cluster(1), cluster(2)], [warehouse(1)], per_page=1, loop_token=True))
    part = result["parts"]["clusters"]
    assert not part["ok"] and "same next page twice" in part["error"]


def test_a_cap_under_one_is_refused():
    with pytest.raises(ValueError):
        comp.Compute(dbsql.Client(tokens(), FakeWorkspace()), cap=0)


# --- each state ---------------------------------------------------------------------------------

@pytest.mark.parametrize("state", sorted(comp.CLUSTER_STATES))
def test_each_cluster_state_has_its_note(state):
    row = run(FakeWorkspace([cluster(1, state)]))["parts"]["clusters"]["value"][0]
    assert row["state"] == state and row["state_note"] == comp.CLUSTER_STATES[state]


@pytest.mark.parametrize("state", sorted(comp.WAREHOUSE_STATES))
def test_each_warehouse_state_has_its_note(state):
    row = run(FakeWorkspace([], [warehouse(1, state)]))["parts"]["warehouses"]["value"][0]
    assert row["state"] == state and row["state_note"] == comp.WAREHOUSE_STATES[state]


def test_a_stopped_state_says_starting_needs_a_confirm():
    assert "ask you first" in comp.CLUSTER_STATES["TERMINATED"] and "ask you first" in comp.WAREHOUSE_STATES["STOPPED"]


def test_an_undocumented_or_missing_state_is_shown_not_hidden():
    rows = run(FakeWorkspace([cluster(1, "HIBERNATING"), cluster(2, "")]))["parts"]["clusters"]["value"]
    assert rows[0]["state"] == "HIBERNATING" and "doesn't know (HIBERNATING)" in rows[0]["state_note"]
    assert "gave no state" in rows[1]["state_note"]


# --- the rows -----------------------------------------------------------------------------------

def test_a_cluster_row_has_size_auto_termination_and_runtime():
    rows = run(FakeWorkspace([cluster(1), cluster(2, autoscale={"min_workers": 1, "max_workers": 8},
                                                   num_workers=None, autotermination_minutes=0),
                              cluster(3, cluster_source="JOB")]))["parts"]["clusters"]["value"]
    assert [r["id"] for r in rows] == ["c-1", "c-2"], "job clusters are left out, as discovery does"
    one, two = rows
    assert one["kind"] == "cluster" and one["node_type"] == "Standard_DS3_v2" and one["driver_node_type"] == "Standard_DS4_v2"
    assert one["workers"] == "2" and one["auto_stop_mins"] == 30 and one["spark_version"] == "16.4.x-scala2.12"
    assert one["access_mode"] == "Dedicated" and one["notes"] == [] and one["access_ok"] is True
    assert two["workers"] == "1 to 8" and two["auto_stop_mins"] == 0
    assert any("No auto-termination" in n for n in two["notes"])


def test_a_warehouse_row_has_size_auto_stop_and_its_channel_and_connect_doesnt_apply():
    row = run(FakeWorkspace([], [warehouse(1, auto_stop_mins=0,
                                           channel={"name": "CHANNEL_NAME_CUSTOM", "dbsql_version": "2026.35"})]))
    row = row["parts"]["warehouses"]["value"][0]
    assert row["kind"] == "warehouse" and row["size"] == "Small" and row["auto_stop_mins"] == 0
    assert row["channel"] == "CHANNEL_NAME_CUSTOM" and row["dbsql_version"] == "2026.35" and row["spark_version"] == ""
    assert row["connect"]["verdict"] == comp.NOT_APPLICABLE and row["connect"]["minimum_runtime"] == ""
    assert any("No auto-stop" in n for n in row["notes"])


def test_an_access_mode_without_unity_catalog_is_a_note_with_a_next_step():
    row = comp.compute_cluster(cluster(1, data_security_mode="NONE"))
    assert row["connect"]["verdict"] == comp.COMPATIBLE, "the verdict is about the runtime"
    assert row["access_ok"] is False, "so the Compute view can say the access mode rules it out"
    assert any("Dedicated or Standard" in n and "pick another cluster" in n for n in row["notes"])


# --- runtime versions and verdicts ------------------------------------------------------------

def test_the_rule_is_dbconnects_own_runtime_lines():
    assert dbconnect.supported_lines() == ["16.4", "17.3"], "update the cases below with the lines"


@pytest.mark.parametrize("version", ["16.4.x-scala2.12", "16.4.x-photon-scala2.12", "16.4.x-cpu-ml-scala2.12",
                                     "16.4.x-gpu-ml-scala2.12", "17.3.x-scala2.13", "17.3.x-cpu-ml-scala2.13"])
def test_a_supported_line_is_compatible(version):
    assert comp.connect_verdict(version) == {"verdict": comp.COMPATIBLE, "minimum_runtime": "", "reason": ""}


@pytest.mark.parametrize(("version", "minimum"), [
    ("15.4.x-photon-scala2.12", "16.4"), ("15.4.x-scala2.12", "16.4"), ("14.3.x-cpu-ml-scala2.12", "16.4"),
    ("13.3.x-scala2.12", "16.4"), ("16.2.x-scala2.12", "16.4"), ("17.0.x-scala2.13", "17.3"),
    ("3.3.x-scala2.11", "16.4")])
def test_an_older_line_needs_a_newer_runtime_and_names_the_minimum(version, minimum):
    v = comp.connect_verdict(version)
    assert v["verdict"] == comp.NEEDS_NEWER and v["minimum_runtime"] == minimum
    assert f"Move the cluster to {minimum} or later" in v["reason"]


@pytest.mark.parametrize("version", ["custom:my-image", "apache-spark-2.4.x-scala2.11", "ml-runtime-latest",
                                     "16.4", "dlt:16.4.x", "  "])
def test_a_custom_or_unreadable_image_is_unknown_not_guessed(version):
    v = comp.connect_verdict(version)
    assert v["verdict"] == comp.UNKNOWN and v["minimum_runtime"] == ""
    assert "doesn't guess" in v["reason"] and "Check the cluster's runtime" in v["reason"]


def test_a_missing_version_is_unknown():
    v = comp.connect_verdict("")
    assert v["verdict"] == comp.UNKNOWN and "no runtime version" in v["reason"]
    row = run(FakeWorkspace([cluster(1, version=None)]))["parts"]["clusters"]["value"][0]
    assert row["spark_version"] == "" and row["connect"]["verdict"] == comp.UNKNOWN


def test_a_line_newer_than_known_is_unknown():
    v = comp.connect_verdict("18.0.x-scala2.13")
    assert v["verdict"] == comp.UNKNOWN and "newer than this version" in v["reason"] and "Update KratosForge" in v["reason"]


def test_no_pinned_client_at_all_is_unknown(monkeypatch):
    monkeypatch.setattr(dbconnect, "supported_lines", lambda: [])
    assert comp.connect_verdict("16.4.x-scala2.12")["verdict"] == comp.UNKNOWN


def test_the_verdict_doesnt_depend_on_this_pcs_python(monkeypatch):
    monkeypatch.setattr(dbconnect.sys, "version_info", (3, 9, 0))
    assert comp.connect_verdict("16.4.x-scala2.12")["verdict"] == comp.COMPATIBLE


def test_verdicts_have_no_colon_or_semicolon_reveals():
    for version in ("", "custom:x", "15.4.x-scala2.12", "18.0.x-scala2.13"):
        reason = comp.connect_verdict(version)["reason"].replace("custom:x", "")
        assert ":" not in reason and ";" not in reason, reason


# --- refusals -----------------------------------------------------------------------------------

def test_a_401_names_the_refusal_and_a_next_step_and_stops_without_the_token():
    ws = FakeWorkspace([cluster(1)], [warehouse(1)], refuse={comp.CLUSTERS: (401, "UNAUTHENTICATED")})
    result = run(ws)
    clusters, whs = result["parts"]["clusters"], result["parts"]["warehouses"]
    assert not result["signed_in"] and not clusters["ok"] and clusters["status"] == 401
    assert "HTTP 401" in clusters["error"] and "Sign in again." in clusters["error"]
    assert whs["skipped"] and comp.WAREHOUSES not in [p for _, p, _ in ws.calls], "a refused sign-in isn't sent again"
    assert TOKEN not in json.dumps(result)


def test_a_401_with_the_profiles_own_sign_in_step():
    ws = FakeWorkspace([cluster(1)], [warehouse(1)], refuse={comp.CLUSTERS: (401, "UNAUTHENTICATED")})
    result = comp.Compute(dbsql.Client(tokens("Run databricks auth login --profile dev."), ws)).run()
    assert "databricks auth login --profile dev" in result["parts"]["clusters"]["error"]
    assert TOKEN not in json.dumps(result)


def test_a_403_names_the_native_reason_and_a_next_step_and_the_other_list_still_comes_back():
    ws = FakeWorkspace([cluster(1)], [warehouse(1)], refuse={comp.WAREHOUSES: (403, "PERMISSION_DENIED")})
    result = run(ws)
    whs = result["parts"]["warehouses"]
    assert result["signed_in"] and result["parts"]["clusters"]["ok"] and not whs["ok"] and whs["status"] == 403
    assert whs["error"].startswith("Couldn't list the SQL warehouses. Databricks refused the request (HTTP 403).")
    assert "PERMISSION_DENIED" in whs["error"] and "Ask for CAN USE" in whs["error"]
    assert TOKEN not in json.dumps(result)


def test_a_failed_sign_in_stops_at_the_first_list():
    calls = []

    def fail():
        calls.append(1)
        raise dba.DatabricksAuthError("Sign in with databricks auth login first.")

    ws = FakeWorkspace([cluster(1)], [warehouse(1)])
    result = comp.Compute(dbsql.Client(dba.TokenProvider(HOST, fail, "test"), ws)).run()
    assert not result["signed_in"] and ws.calls == [] and len(calls) == 1
    assert result["parts"]["warehouses"]["skipped"]


@pytest.mark.parametrize("body", [[1, 2], {"clusters": {"a": 1}}, {"clusters": ["not an object"]},
                                  {"clusters": [cluster(1, autotermination_minutes="soon")]}])
def test_an_odd_reply_is_a_message_not_a_crash(body):
    class Odd(FakeWorkspace):
        def request(self, method, url, **kw):
            if url.endswith(comp.CLUSTERS):
                self.calls.append((method, url, {}))
                return Resp(body=body)
            return super().request(method, url, **kw)

    result = run(Odd([], [warehouse(1)]))
    assert not result["parts"]["clusters"]["ok"] and "shape KratosForge doesn't know" in result["parts"]["clusters"]["error"]
    assert result["parts"]["warehouses"]["ok"]


def test_an_unknown_state_is_cut_in_its_note():
    rows = run(FakeWorkspace([cluster(1, "Z" * 5000)]))["parts"]["clusters"]["value"]
    assert f"({'Z' * 64})" in rows[0]["state_note"] and len(rows[0]["state_note"]) < 200


def test_job_clusters_do_not_count_toward_the_cap():
    found = [cluster(i, cluster_source="JOB") for i in range(5)] + [cluster(i) for i in range(5, 8)]
    part = run(FakeWorkspace(found, [], per_page=2), cap=3)["parts"]["clusters"]
    assert [c["id"] for c in part["value"]] == ["c-5", "c-6", "c-7"] and not part["truncated"]


def test_a_list_of_mostly_job_clusters_stops_after_the_page_limit_and_says_it_was_cut(monkeypatch):
    monkeypatch.setattr(comp, "MAX_LIST_PAGES", 3)
    ws = FakeWorkspace([cluster(i, cluster_source="JOB") for i in range(20)] + [cluster(99)], [], per_page=2)
    part = run(ws)["parts"]["clusters"]
    assert part["value"] == [] and part["truncated"] and "at most 3 pages" in part["note"]
    assert len([1 for _, p, _ in ws.calls if p == comp.CLUSTERS]) == 3


# --- the RPC behind Workspaces > Databricks > Compute -------------------------------------------

def _svc(ws, conn=None):
    from fabric_desktop import engines_service as es

    class Svc(es.EnginesMixin):
        def _connection(self, key):
            return conn or {"platform": "databricks", "id": "dev", "host": HOST, "method": "cli-profile"}, {}, "Team"

        def _discovery_client(self, connection):
            return dbsql.Client(tokens(), ws, sleep=lambda s: None)
    return Svc()


def test_the_rpc_reads_both_lists_with_gets_and_never_returns_the_token():
    ws = FakeWorkspace([cluster(1)], [warehouse(1)], refuse={comp.WAREHOUSES: (403, "PERMISSION_DENIED")})
    out = _svc(ws).databricks_compute("cli:dev")
    assert out["schema"] == comp.SCHEMA and out["started"] is False and out["signed_in"]
    assert out["parts"]["clusters"]["value"][0]["id"] == "c-1" and out["parts"]["warehouses"]["status"] == 403
    assert {m for m, _, _ in ws.calls} == {"GET"}
    assert TOKEN not in json.dumps(out)


def test_the_rpc_refuses_a_connection_that_isnt_a_workspace_and_sends_nothing():
    ws = FakeWorkspace()
    with pytest.raises(ValueError, match="isn't a Databricks workspace connection"):
        _svc(ws, {"platform": "snowflake", "id": "sf"}).databricks_compute("profile:x:sf")
    assert ws.calls == []


def test_a_failed_sign_in_is_an_answer_not_an_error():
    from fabric_desktop import engines_service as es

    class Svc(es.EnginesMixin):
        def _connection(self, key):
            return {"platform": "databricks", "id": "dev", "host": HOST}, {}, "Team"

        def _discovery_client(self, connection):
            raise dba.DatabricksAuthError(f"Sign in again: databricks auth login. token {TOKEN}")
    out = Svc().databricks_compute("cli:dev")
    assert out["signed_in"] is False and out["parts"] == {} and out["started"] is False
    assert "Sign in again" in out["error"] and TOKEN not in out["error"]


def test_the_rpc_is_listed_and_an_unaudited_read():
    from fabric_desktop import audit, server
    from fabric_desktop import engines_service as es
    assert "databricks_compute" in es.METHODS and "databricks_compute" in server.METHODS
    assert "databricks_compute" not in server.QUICK and "databricks_compute" in audit.READ_ONLY


def test_the_runtime_lines_read_as_a_list_in_the_reason():
    assert "works with Databricks Runtime 16.4 and 17.3, not 15.4." in comp.connect_verdict("15.4.x-scala2.12")["reason"]
