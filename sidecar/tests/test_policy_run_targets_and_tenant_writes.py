"""WR-457 (persona audit PF-13): IT can stop changes made for the whole organization with Fabric's admin
API (allow_tenant_admin_writes) and allow runs only in listed workspaces (allowed_run_workspaces) and on
listed capacities (allowed_capacities). Each is checked before anything is sent; a list that is set and
can't be checked against refuses. Unset, everything works as before. No request reaches Fabric."""

from __future__ import annotations

import pytest

from fabric_desktop import app_settings
from fabric_desktop.engines import authorization as auth
from fabric_desktop.engines.contract import SessionConfig
from fabric_desktop.engines.fabric_spark import FabricSparkAdapter
from fabric_desktop.fabric_api import API, POLICY_BLOCKED, FabricError
from test_fabric_api import Resp
from test_fabric_api_jobs import client
from test_policy_loosening import gp, policy  # noqa: F401 - fixtures

WS = "11111111-1111-1111-1111-111111111111"
OTHER_WS = "22222222-2222-2222-2222-222222222222"
CAP = "33333333-3333-3333-3333-333333333333"
OTHER_CAP = "44444444-4444-4444-4444-444444444444"
# Ids with letters, so a comparison that isn't case-insensitive shows (the ones above are digits only).
WS_AB = "abcdef01-2345-6789-abcd-ef0123456789"
CAP_AB = "fedcba98-7654-3210-fedc-ba9876543210"
STARTED = Resp(202, headers={"Location": f"{API}/workspaces/{WS}/items/nb1/jobs/instances/job-1"})


@pytest.fixture
def settings(monkeypatch):
    held = {"allow_fabric_runs": True, "allow_tenant_admin_writes": True,
            "allowed_run_workspaces": [], "allowed_capacities": []}
    monkeypatch.setattr(app_settings, "value", lambda key: held.get(key))
    monkeypatch.setattr(app_settings, "policy_source", lambda key: "the policy file")
    return held


STARTS = [
    lambda c, ws: c.run_item_job(ws, "nb1", "RunNotebook"),
    lambda c, ws: c.run_item_execute(ws, "cj1", "CopyJob"),
    lambda c, ws: c.run_table_maintenance(ws, "lh1", "orders"),
    lambda c, ws: c.create_schedule(ws, "nb1", "RunNotebook", {"type": "Daily"}),
    lambda c, ws: c.update_schedule(ws, "nb1", "RunNotebook", "s1", True, {"type": "Daily"}),
]


@pytest.mark.parametrize("start", STARTS)
def test_a_workspace_not_listed_is_refused_before_any_request(settings, start):
    settings["allowed_run_workspaces"] = [WS]
    c, s, _ = client([])
    with pytest.raises(FabricError) as exc:
        start(c, OTHER_WS)
    assert exc.value.code == POLICY_BLOCKED and s.calls == []
    assert "only in the workspaces it lists" in str(exc.value) and "allowed_run_workspaces" in str(exc.value)


def test_a_listed_workspace_runs_whatever_the_case_of_its_id(settings):
    settings["allowed_run_workspaces"] = [WS.upper()]
    c, s, _ = client([STARTED])
    assert c.run_item_job(WS, "nb1", "RunNotebook") == "job-1"
    assert [call["method"] for call in s.calls] == ["POST"]  # no capacity read: that list isn't set


def test_with_no_lists_nothing_extra_is_read(settings):
    c, s, _ = client([STARTED])
    assert c.run_item_job(OTHER_WS, "nb1", "RunNotebook") == "job-1"
    assert len(s.calls) == 1


def test_a_listed_capacity_is_read_from_the_workspace_then_the_run_starts(settings):
    settings["allowed_capacities"] = [CAP]
    c, s, _ = client([Resp(200, {"id": WS, "capacityId": CAP.upper()}), STARTED])
    assert c.run_item_job(WS, "nb1", "RunNotebook") == "job-1"
    assert [(call["method"], call["url"]) for call in s.calls][0] == ("GET", f"{API}/workspaces/{WS}")


@pytest.mark.parametrize(("answer", "why"), [
    (Resp(200, {"id": WS, "capacityId": OTHER_CAP}), "this workspace is on another capacity"),
    (Resp(200, {"id": WS}), "couldn't read which capacity this workspace is on"),       # no capacity
    (Resp(403, {"errorCode": "Forbidden"}), "couldn't read which capacity this workspace is on"),
])
def test_another_or_an_unknown_capacity_is_refused_and_nothing_starts(settings, answer, why):
    settings["allowed_capacities"] = [CAP]
    c, s, _ = client([answer])
    with pytest.raises(FabricError) as exc:
        c.run_item_job(WS, "nb1", "RunNotebook")
    assert exc.value.code == POLICY_BLOCKED and why in str(exc.value)
    assert all(call["method"] == "GET" for call in s.calls)


def test_turning_a_schedule_off_is_still_allowed(settings):
    settings["allowed_run_workspaces"] = [WS]
    c, s, _ = client([Resp(200, {"id": "s1"})])
    assert c.update_schedule(OTHER_WS, "nb1", "RunNotebook", "s1", False, {})["id"] == "s1"


def test_tenant_admin_writes_off_stops_creating_a_domain_before_any_request(settings):
    settings["allow_tenant_admin_writes"] = False
    c, s, _ = client([])
    with pytest.raises(FabricError) as exc:
        c.create_admin_domain("Finance")
    assert exc.value.code == POLICY_BLOCKED and s.calls == []
    assert "creating a domain in Fabric" in str(exc.value) and "allow_tenant_admin_writes" in str(exc.value)


def test_tenant_admin_writes_off_leaves_reads_alone(settings):
    settings["allow_tenant_admin_writes"] = False
    c, s, _ = client([Resp(200, {"domains": [{"id": "d1", "displayName": "Finance"}]})])
    assert c.list_admin_domains()[0]["id"] == "d1"


def test_tenant_admin_writes_on_creates_the_domain(settings):
    c, s, _ = client([Resp(201, {"id": "d1", "displayName": "Finance"})])
    assert c.create_admin_domain("Finance")["id"] == "d1"
    assert s.calls[0]["method"] == "POST"


def test_a_spark_session_in_a_workspace_not_listed_is_refused_before_it_opens(settings):
    settings["allowed_run_workspaces"] = [WS]
    opened = []
    adapter = FabricSparkAdapter(client_for=lambda ws, lh: opened.append(ws))
    config = SessionConfig("nb", options={"workspace_id": OTHER_WS, "lakehouse_id": CAP})
    with pytest.raises(FabricError) as exc:
        adapter.open_session(config, authorization=_authorized(adapter, config))
    assert exc.value.code == POLICY_BLOCKED and opened == []


def test_a_spark_session_with_capacities_listed_and_no_sign_in_is_refused(settings):
    settings["allowed_capacities"] = [CAP]
    adapter = FabricSparkAdapter(client_for=lambda ws, lh: None)
    config = SessionConfig("nb", options={"workspace_id": WS, "lakehouse_id": CAP})
    with pytest.raises(FabricError, match="couldn't read which capacity"):
        adapter.open_session(config, authorization=_authorized(adapter, config))


def test_a_run_in_a_listed_workspace_starts_whatever_the_case_of_the_runs_id(settings):
    settings["allowed_run_workspaces"] = [WS_AB]
    started = Resp(202, headers={"Location": f"{API}/workspaces/{WS_AB}/items/nb1/jobs/instances/job-1"})
    c, s, _ = client([started])
    assert c.run_item_job(WS_AB.upper(), "nb1", "RunNotebook") == "job-1"


def test_a_capacity_fabric_names_in_upper_case_still_matches_the_list(settings):
    settings["allowed_capacities"] = [CAP_AB]
    c, s, _ = client([Resp(200, {"id": WS, "capacityId": CAP_AB.upper()}), STARTED])
    assert c.run_item_job(WS, "nb1", "RunNotebook") == "job-1"


def test_a_signed_in_spark_session_on_a_listed_capacity_opens(settings, monkeypatch):
    from fabric_desktop.fabric_api import FabricClient
    settings["allowed_capacities"] = [CAP_AB]
    asked = []
    monkeypatch.setattr(FabricClient, "workspace_capacity", lambda self, ws: asked.append(ws) or CAP_AB.upper())
    opened = []

    class Opening(Exception):
        """The policy check passed and the Livy client was asked for: as far as this test goes."""

    def client_for(ws, lh):
        opened.append(ws)
        raise Opening
    adapter = FabricSparkAdapter(token=lambda: "tok", client_for=client_for)
    config = SessionConfig("nb", options={"workspace_id": WS, "lakehouse_id": CAP})
    with pytest.raises(Opening):
        adapter.open_session(config, authorization=_authorized(adapter, config))
    assert asked == [WS] and opened == [WS]


def _authorized(adapter, config):
    return auth.confirmed("fabric-spark", f"{config.options['workspace_id']}/{config.options['lakehouse_id']}", "chris")


# ---------------------------------------------------------------- the policy itself


def test_defaults_change_nothing_and_the_restricted_baseline_allows_nothing():
    assert app_settings.DEFAULTS["allow_tenant_admin_writes"] is True
    assert app_settings.DEFAULTS["allowed_run_workspaces"] == app_settings.DEFAULTS["allowed_capacities"] == []
    assert app_settings.RESTRICTED["allow_tenant_admin_writes"] is False
    assert app_settings.RESTRICTED["allowed_run_workspaces"] == [app_settings.NO_TENANT]
    assert app_settings.policy_effect("allowed_capacities") == "restricts"


def test_a_policy_file_with_items_that_arent_text_allows_no_runs(policy):  # noqa: F811
    policy({"allowed_run_workspaces": [WS, 7]})
    assert app_settings.load()["allowed_run_workspaces"]["value"] == [app_settings.NO_TENANT]


def test_names_instead_of_ids_are_flagged_for_it(policy):  # noqa: F811
    policy({"allowed_run_workspaces": ["Sales"], "allowed_capacities": [CAP]})
    problems = " ".join(app_settings.policy_problems())
    assert "allowed_run_workspaces must list workspace ids" in problems
    assert "allowed_capacities must" not in problems


def test_a_group_policy_list_written_as_one_value_allows_no_runs(policy, gp):  # noqa: F811
    from fabric_desktop import registry_policy
    gp(values={"allowed_run_workspaces": (WS, registry_policy.REG_SZ)})
    assert app_settings.load()["allowed_run_workspaces"]["value"] == [app_settings.NO_TENANT]
