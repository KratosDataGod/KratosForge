"""A dry run of the central platform's live check (PB-052), end to end, with Fabric faked.

The live check (docs/product/platform-live-check-plan.md) makes the platform in the test workspace and
uses it from two PCs: the central team's admin sets it up, a team joins it, keys are issued, requests are
asked for and decided, and Fabric's domains are imported. This file runs those same steps through the
app's own code (Service, central/setup.py, core.py), so the live run only meets what Fabric itself does:

- Fabric's REST API is one in-memory tenant both PCs share. It refuses an item definition the way
  Fabric did on earlier live runs (tests/fabric_refusals.py) and answers 403 to someone who isn't a
  Fabric administrator on the admin API.
- UDF_Platform is core.py over a SQLite file per (workspace, functions item), as LocalPlatform runs it.
  The caller is the person whose token the call carries, as in Fabric; what the real FabricPlatform adds
  (camelCase names, the HTTP call, retries) is tested on its own in test_platform.py and test_udf*.py.

Nothing here reaches a tenant.
"""

from __future__ import annotations

import base64
import itertools
from pathlib import Path

import pytest

from fabric_desktop import platformtest
from fabric_desktop.central import core
from fabric_desktop.central import service as central_service
from fabric_desktop.central import setup as setup_mod
from fabric_desktop.central.client import LocalPlatform
from fabric_desktop.fabric_api import FabricError, lakehouse_name_problem
from fabric_desktop.service import Service

from fabric_refusals import check_item

ADMIN = "chris@contoso.com"  # the central team's admin, and a Fabric administrator
TEAM = "ana@contoso.com"  # a team member: no admin anywhere
ENVS = ("dev", "test", "prod")


class Tenant:
    """Fabric as both PCs see it: workspaces, items, the admin API's domains, and every UDF_Platform."""

    def __init__(self, root: Path, fabric_admins=(ADMIN,)):
        self.root = root
        self.workspaces: list[dict] = []
        self.items: list[dict] = []
        self.domains: list[dict] = []
        self.domain_roles: dict[str, list[dict]] = {}
        self.fabric_admins = set(fabric_admins)
        self.calls: list[tuple[str, str]] = []  # (who, what), the writes only
        self._ids = itertools.count(1)
        self._udfs: dict[tuple[str, str], tuple[LocalPlatform, dict]] = {}

    def _id(self, prefix: str) -> str:
        return f"{prefix}-{next(self._ids)}"

    # ---- the REST calls setup, join and the live harness make

    def list_workspaces(self):
        return [dict(w) for w in self.workspaces]

    def create_workspace(self, name, capacity_id="", description=""):
        ws = {"id": self._id("ws"), "displayName": name, "capacityId": capacity_id, "description": description}
        self.workspaces.append(ws)
        self.calls.append(("create_workspace", name))
        return dict(ws)

    def get_workspace(self, workspace_id):
        found = next((w for w in self.workspaces if w["id"] == workspace_id), None)
        if found is None:
            raise FabricError("404 WorkspaceNotFound", "WorkspaceNotFound", 404)
        return dict(found)

    def list_items(self, workspace_id):
        self.get_workspace(workspace_id)
        return [dict(i) for i in self.items if i["workspaceId"] == workspace_id]

    def find_lakehouse(self, workspace_id, name):
        return next((i for i in self.list_items(workspace_id) if i["type"] == "Lakehouse" and i["displayName"] == name), None)

    def _add(self, workspace_id, item_type, name, definition=None):
        item = {"id": self._id(item_type.lower()), "workspaceId": workspace_id, "type": item_type,
                "displayName": name, "definition": definition}
        self.items.append(item)
        self.calls.append((f"create {item_type}", name))
        return item

    def create_lakehouse(self, workspace_id, name, description=""):
        problem = lakehouse_name_problem(name)
        if problem:
            raise ValueError(problem)
        item = self._add(workspace_id, "Lakehouse", name)
        self.items.append({"id": self._id("sqlendpoint"), "workspaceId": workspace_id, "type": "SQLEndpoint",
                           "displayName": name})  # Fabric makes one with every lakehouse
        return dict(item)

    def save_item(self, workspace_id, item_type, name, parts=None, description=""):
        check_item(item_type, parts)  # what Fabric refused on a live run, it refuses here
        found = next((i for i in self.items if i["workspaceId"] == workspace_id and i["type"] == item_type
                      and i["displayName"] == name), None)
        if found is None:
            return dict(self._add(workspace_id, item_type, name, parts)) | {"created": True}
        if parts:
            found["definition"] = parts
            self.calls.append((f"update {item_type}", name))
        return dict(found) | {"created": False}

    def get_item_definition(self, workspace_id, item_id, fmt=None):
        item = next(i for i in self.items if i["id"] == item_id)
        files = item.get("definition") or {}
        return {"definition": {"parts": [{"path": p, "payload": base64.b64encode(t.encode()).decode()}
                                         for p, t in files.items()]}}

    def save_variable_library(self, workspace_id, name, parts, description=""):
        return self.save_item(workspace_id, "VariableLibrary", name, parts, description)

    def delete_item(self, workspace_id, item_id):
        self.items = [i for i in self.items if i["id"] != item_id]
        self.calls.append(("delete", item_id))

    def delete_lakehouse(self, workspace_id, item_id):
        name = next(i["displayName"] for i in self.items if i["id"] == item_id)
        self.items = [i for i in self.items if i["id"] != item_id
                      and not (i["workspaceId"] == workspace_id and i["type"] == "SQLEndpoint" and i["displayName"] == name)]
        self.calls.append(("delete", item_id))

    # ---- the admin API (Tenant.Read.All): Fabric administrators only

    def admin_api(self, who: str) -> "AdminApi":
        return AdminApi(self, who)

    # ---- UDF_Platform: core.py over SQL_Platform, as the caller

    def udf(self, token: str, workspace_id: str, functions_id: str) -> "Udf":
        return Udf(self, token, workspace_id, functions_id)

    def _platform(self, workspace_id: str, functions_id: str) -> tuple[LocalPlatform, dict]:
        if not any(i["id"] == functions_id and i["workspaceId"] == workspace_id and i["type"] == setup_mod.UDF_TYPE
                   for i in self.items):
            raise FabricError("404 ItemNotFound: UDF_Platform isn't in this workspace", "ItemNotFound", 404)
        if (workspace_id, functions_id) not in self._udfs:
            caller = {"user": ""}  # made with no one calling, so no one is its admin until claim_admin
            path = self.root / f"udf-{workspace_id}-{functions_id}.sqlite"
            self._udfs[(workspace_id, functions_id)] = (LocalPlatform(path, lambda: caller["user"]), caller)
        return self._udfs[(workspace_id, functions_id)]


class AdminApi:
    """FabricClient's admin domain calls, as one person."""

    def __init__(self, tenant: Tenant, who: str):
        self.tenant, self.who = tenant, who

    def _check(self):
        if self.who not in self.tenant.fabric_admins:
            raise FabricError("403 Forbidden: the caller isn't a Fabric administrator", "Forbidden", 403)

    def list_admin_domains(self):
        self._check()
        return [dict(d) for d in self.tenant.domains]

    def list_admin_domain_role_assignments(self, domain_id):
        self._check()
        return [dict(r) for r in self.tenant.domain_roles.get(domain_id, [])]


class Udf:
    """FabricPlatform: each call runs core.py in the platform's SQL database, as the token's person."""

    kind = "fabric"

    def __init__(self, tenant: Tenant, token, workspace_id: str, functions_id: str):
        self.tenant, self.token, self.where = tenant, token, (workspace_id, functions_id)

    def call(self, op, **kwargs):
        platform, caller = self.tenant._platform(*self.where)
        caller["user"] = _user(self.token())
        return platform.call(op, **kwargs)


class Auth:
    """Signed in as one person; every token says who it is, as Fabric reads it."""

    def __init__(self, user):
        self.user = user

    def signed_in_user(self):
        return self.user

    def _token(self, scopes):
        return f"token:{self.user}"

    def fabric_token(self):
        return self._token(())

    def storage_token(self):
        return self._token(())


def _user(token: str) -> str:
    assert token.startswith("token:"), "a call to UDF_Platform without the caller's token"
    return token.removeprefix("token:")


@pytest.fixture
def tenant(tmp_path, monkeypatch):
    t = Tenant(tmp_path / "fabric")
    t.root.mkdir()
    # Both PCs' REST calls go to the tenant; UDF_Platform calls run core.py there as the caller.
    monkeypatch.setattr(Service, "fabric", property(lambda self: t))
    make = lambda token, ws, fid: t.udf(token, ws, fid)  # noqa: E731 - FabricPlatform's signature
    monkeypatch.setattr(central_service, "FabricPlatform", make)
    monkeypatch.setattr(setup_mod, "FabricPlatform", make)
    monkeypatch.setattr(central_service, "FabricClient", lambda token: t.admin_api(_user(token())))
    return t


def _pc(tmp_path: Path, name: str, user: str) -> Service:
    svc = Service(root=tmp_path / name)
    svc._auth = Auth(user)
    return svc


@pytest.fixture
def admin(tmp_path, tenant):
    return _pc(tmp_path, "admin-pc", ADMIN)


@pytest.fixture
def team(tmp_path, tenant):
    return _pc(tmp_path, "team-pc", TEAM)


def _set_up(admin: Service) -> dict[str, dict]:
    """Step 1 of the plan: the admin sets up Dev, Test and Prod. Each environment's config, by env."""
    for env in ENVS:
        out = admin.platform_setup(env)
        assert out["ready"], out["steps"]
    return {env: admin._platform_config()[env] for env in ENVS}


def _details(out: dict) -> dict[str, str]:
    return {s["step"]: s["detail"] for s in out["steps"]}


# --------------------------------------------------------------------------- 1. setup

def test_setup_makes_each_environments_platform_and_the_admin_is_its_first_admin(admin, tenant):
    configs = _set_up(admin)
    names = sorted(w["displayName"] for w in tenant.workspaces)
    assert names == ["Fabric Desktop Platform - Dev", "Fabric Desktop Platform - Prod", "Fabric Desktop Platform - Test"]
    for env, cfg in configs.items():
        mine = {i["displayName"]: i["type"] for i in tenant.items if i["workspaceId"] == cfg["workspace_id"]
                and i["type"] != "SQLEndpoint"}
        assert mine == {"LH_Meta": "Lakehouse", "LH_Landing": "Lakehouse", "SQL_Platform": "SQLDatabase",
                        setup_mod.FUNCTIONS: "UserDataFunction", "VL_Platform": "VariableLibrary"}, env
        assert all(cfg.get(k) for k in ("meta_id", "landing_id", "sql_id", "functions_id", "varlib_id")), env
    me = admin.platform_whoami()
    assert me["user"] == ADMIN and me["admin"]
    assert [a["user_name"] for a in admin.platform_admins()] == [ADMIN]


def test_setup_again_keeps_every_item_and_only_refreshes_the_variables(admin, tenant):
    configs = _set_up(admin)
    before = [dict(i) for i in tenant.items]
    tenant.calls.clear()
    for env in ENVS:
        out = admin.platform_setup(env)
        assert out["ready"]
        details = _details(out)
        assert details["Platform workspace"].startswith("Kept ") and details["SQL_Platform"] == "Kept SQL_Platform"
        assert details["Platform tables"] == "Tables were already there"  # and no second admin claim
        assert admin._platform_config()[env] == configs[env]
    assert {i["id"] for i in tenant.items} == {i["id"] for i in before}
    assert not [c for c in tenant.calls if c[0].startswith("create")]
    # UDF_Platform isn't published again when its functions haven't changed (WR-675)
    assert sorted(c[0] for c in tenant.calls) == ["update VariableLibrary"] * 3


def test_setup_by_someone_else_after_the_admin_doesnt_make_them_an_admin(admin, team, tenant):
    configs = _set_up(admin)
    # The team member has the workspace's Contributor role and presses Finish or repair (a support case):
    # nothing is made twice and the platform keeps its one admin.
    team._save_platform("prod", configs["prod"])
    out = team.platform_setup("prod")
    assert out["ready"] and "first admin" not in _details(out)["Platform tables"]
    assert [a["user_name"] for a in admin.platform_admins()] == [ADMIN]
    assert not team.platform_whoami()["admin"]


# --------------------------------------------------------------------------- 2. join

def test_a_team_joins_each_environment_by_workspace_id_and_sees_the_same_platform(admin, team):
    configs = _set_up(admin)
    for env in ENVS:
        status = team.platform_join(env, configs[env]["workspace_id"])
        joined = status["environments"][env]
        assert {k: joined[k] for k in configs[env] if k in joined} == {k: v for k, v in configs[env].items() if k in joined}
        assert joined["functions_id"] == configs[env]["functions_id"]
    me = team.platform_whoami()
    assert me["user"] == TEAM and not me["admin"] and not me["can_claim"]
    assert [a["user_name"] for a in team.platform_admins()] == [ADMIN]


def test_joining_a_workspace_that_isnt_a_platform_changes_nothing_on_the_pc(admin, team, tenant):
    _set_up(admin)
    other = tenant.create_workspace("Sales Dev")
    tenant._add(other["id"], "Lakehouse", "LH_Meta")
    with pytest.raises(LookupError, match="Sales Dev isn't a complete Platform workspace: LH_Landing, SQL_Platform, "):
        team.platform_join("dev", other["id"])
    with pytest.raises(FabricError, match="WorkspaceNotFound"):
        team.platform_join("dev", "ws-missing")
    assert team._platform_config().get("dev", {}) == {}


def test_a_team_member_cant_change_what_only_admins_may(admin, team):
    configs = _set_up(admin)
    team.platform_join("prod", configs["prod"]["workspace_id"])
    with pytest.raises(core.PlatformError, match="Only platform admins"):
        team.platform_save_domain({"name": "Finance"})
    with pytest.raises(core.PlatformError):
        team.platform_claim_admin()


# --------------------------------------------------------------------------- 3. keys and 4. requests

def _joined(admin: Service, team: Service) -> dict[str, dict]:
    configs = _set_up(admin)
    for env in ENVS:
        team.platform_join(env, configs[env]["workspace_id"])
    return configs


def test_a_key_table_is_asked_for_approved_and_then_issues_the_same_keys_on_both_pcs(admin, team):
    _joined(admin, team)
    asked = team.platform_request("key_table", "customer", "Customers from the CRM",
                                  {"business_key": "customer_code", "description": "CRM customers"}, project="sales")
    assert asked["status"] == "waiting" and asked["kind"] == "key_table"
    with pytest.raises(core.PlatformError, match="Only a platform admin can decide this request"):
        team.platform_decide(asked["id"], True)
    waiting = [r for r in admin.platform_requests("waiting") if r["id"] == asked["id"]]
    assert waiting and waiting[0]["can_decide"]
    decided = admin.platform_decide(asked["id"], True, "ok")
    assert decided["status"] == "approved" and not decided.get("problems")
    for env in ENVS:  # the catalog's environment made it, and the others got it too
        assert "customer" in [t["name"] for t in team.platform_key_tables(env)["key_tables"]], env

    first, inserted = team._platform_keys("dev").issue("customer", ["C-1", "C-2", "C-1"])
    assert inserted == 2 and sorted(first.values()) == [1, 2]
    again, inserted = admin._platform_keys("dev").issue("customer", ["C-2", "C-3"])
    assert inserted == 1 and again["C-2"] == first["C-2"] and again["C-3"] == 3
    assert admin._platform_keys("dev").lookup("customer", "C-1")["sk"] == first["C-1"]
    assert team._platform_keys("prod").issue("customer", ["C-9"])[0] == {"C-9": 1}  # each environment its own


def test_a_declined_and_a_withdrawn_request_issue_nothing(admin, team):
    _joined(admin, team)
    declined = team.platform_request("key_table", "supplier", "Suppliers", {"business_key": "code"}, project="sales")
    out = admin.platform_decide(declined["id"], False, "Use vendor instead")
    assert out["status"] == "declined"
    withdrawn = team.platform_request("key_table", "region", "Regions", {"business_key": "code"}, project="sales")
    assert team.platform_withdraw(withdrawn["id"])["status"] == "withdrawn"
    tables = [t["name"] for t in admin.platform_key_tables("prod")["key_tables"]]
    assert "supplier" not in tables and "region" not in tables
    with pytest.raises(core.PlatformError):
        admin.platform_decide(declined["id"], True)  # a closed request stays closed


# --------------------------------------------------------------------------- 5. domain import

def _fabric_domains(tenant: Tenant) -> None:
    tenant.domains = [
        {"id": "fd-fin", "displayName": "Finance", "description": "Money"},
        {"id": "fd-ap", "displayName": "Payables", "parentDomainId": "fd-fin"},
        {"id": "fd-deep", "displayName": "Too deep", "parentDomainId": "fd-ap"},  # Fabric doesn't allow this
        {"id": "fd-ops", "displayName": "Operations"},
    ]
    tenant.domain_roles = {"fd-fin": [{"principal": {"displayName": "Dana", "type": "User"}, "role": "Admins"},
                                      {"principal": {"displayName": "Eve", "type": "User"}, "role": "Contributors"}]}


def test_the_admin_imports_fabrics_domains_and_the_team_sees_them(admin, team, tenant):
    _joined(admin, team)
    admin.platform_save_domain({"name": "Operations", "owners": ADMIN})  # made by hand before the import
    _fabric_domains(tenant)
    out = admin.platform_import_fabric_domains()
    assert out["fabric"] == 4 and out["owners_unread"] == []
    result = out["result"]
    assert result["added"] == ["finance", "payables"] and result["linked"] == ["operations"]
    assert result["skipped"] == ["Too deep"] and result["gone"] == []
    seen = {d["id"]: d for d in team.platform_domains()}
    assert seen["payables"]["parent_id"] == "finance" and seen["operations"]["owners"] == ADMIN
    assert seen["finance"]["fabric_owners"] == '[{"name": "Dana", "type": "User"}]'

    again = admin.platform_import_fabric_domains()["result"]
    assert sorted(again["unchanged"]) == ["finance", "operations", "payables"] and not again["added"]
    tenant.domains = [d for d in tenant.domains if d["id"] != "fd-ops"]
    assert admin.platform_import_fabric_domains()["result"]["gone"] == ["operations"]  # said, never deleted
    assert "operations" in {d["id"] for d in team.platform_domains()}


def test_only_a_fabric_administrator_who_is_a_platform_admin_can_import(admin, team, tenant):
    _joined(admin, team)
    _fabric_domains(tenant)
    with pytest.raises(PermissionError, match="Only a Fabric administrator can read Fabric's domains"):
        team.platform_import_fabric_domains()
    tenant.fabric_admins.add(TEAM)  # a Fabric administrator, but not a platform admin
    with pytest.raises(core.PlatformError, match="Only platform admins can import domains"):
        team.platform_import_fabric_domains()
    assert team.platform_domains() == []


# --------------------------------------------------------------------------- the live harness on the real setup

def test_the_live_harness_runs_on_the_real_setup_and_leaves_the_test_workspace_as_it_was(tenant, tmp_path):
    """platformtest's own tests stand in for setup.py; here the harness drives the real one, so flows
    11-15 meet what the live run will: setup's real steps, Fabric's refusals and core.py's answers."""
    ws = tenant.create_workspace("KF tenant test", description="fabric-desktop-live-test")
    tenant._add(ws["id"], "Notebook", "Someone's notebook")
    before = {i["id"] for i in tenant.items}
    test = platformtest.PlatformTest(ws["id"], tenant, lambda: f"token:{ADMIN}", tmp_path / "out",
                                     client=lambda w, f: tenant.udf(lambda: f"token:{ADMIN}", w, f),
                                     user=lambda: ADMIN, run_id="dry1")  # no domains: flow 19 is skipped
    result = test.run()
    checks = {c["id"]: c for c in result["checks"]}
    assert result["outcome"] == "passed", result
    assert [checks[i]["status"] for i in ("platform.finish_empty", "platform.repair", "platform.product",
                                          "platform.keys", "platform.exception")] == ["passed"] * 5
    assert checks["platform.restrict"]["status"] == "skipped"
    assert checks["platform.finish_empty"]["detail"].startswith(f"Ready, schema version {core.SCHEMA_VERSION}, called as c***@contoso.com (its admin). ")
    assert "4 issues of 200 keys at once all got the same keys." in checks["platform.keys"]["detail"]
    assert checks["platform.join"]["status"] == "passed"
    assert checks["platform.domains"]["status"] == "skipped"  # no admin API given
    assert {i["id"] for i in tenant.items} == before and result["left_behind"] == []
    assert sorted(e["name"] for e in result["ledger"]) == sorted(platformtest.ITEMS)


def _harness(tenant, tmp_path, user=ADMIN, caller=ADMIN, **kw):
    ws = tenant.create_workspace("KF tenant test", description="fabric-desktop-live-test")
    return platformtest.PlatformTest(ws["id"], tenant, lambda: f"token:{caller}", tmp_path / "out",
                                     client=lambda w, f: tenant.udf(lambda: f"token:{caller}", w, f),
                                     user=lambda: user, run_id="dry2", **kw)


def test_the_live_harness_imports_fabrics_domains_as_a_fabric_administrator(tenant, tmp_path):
    _fabric_domains(tenant)
    result = _harness(tenant, tmp_path, domains=tenant.admin_api(ADMIN).list_admin_domains).run()
    domains = next(c for c in result["checks"] if c["id"] == "platform.domains")
    assert result["outcome"] == "passed" and domains["status"] == "passed"
    assert domains["detail"] == "Fabric has 4 domains; 3 imported, 1 skipped, and importing again changed nothing."


def test_the_live_harness_skips_domain_import_for_someone_who_isnt_a_fabric_administrator(tenant, tmp_path):
    _fabric_domains(tenant)
    result = _harness(tenant, tmp_path, domains=tenant.admin_api(TEAM).list_admin_domains).run()
    domains = next(c for c in result["checks"] if c["id"] == "platform.domains")
    assert domains["status"] == "skipped" and "isn't a Fabric administrator" in domains["detail"]
    assert result["outcome"] == "passed"


def test_the_live_harness_fails_when_the_udf_names_someone_else_as_the_caller(tenant, tmp_path):
    result = _harness(tenant, tmp_path, user=TEAM).run()  # signed in as one person, UDF_Platform called as another
    first = next(c for c in result["checks"] if c["id"] == "platform.finish_empty")
    assert first["status"] == "failed" and "UDF_Platform says c***@contoso.com called it, but a***@contoso.com is signed in" in first["detail"]
    assert result["outcome"] == "failed" and result["left_behind"] == []


def test_the_live_harness_fails_when_it_doesnt_know_who_is_signed_in(tenant, tmp_path):
    result = _harness(tenant, tmp_path, user="").run()
    first = next(c for c in result["checks"] if c["id"] == "platform.finish_empty")
    assert first["status"] == "failed" and "The signed-in person isn't known" in first["detail"]


def test_flow_19_sends_only_ids_names_and_parents_to_the_platform(tenant, tmp_path, monkeypatch):
    _fabric_domains(tenant)
    tenant.domains[0]["admins"] = [{"name": "Dana", "type": "User"}]
    sent = []
    real = Udf.call

    def spy(self, op, **kw):
        if op == "import_fabric_domains":
            sent.append(kw["domains"])
        return real(self, op, **kw)
    monkeypatch.setattr(Udf, "call", spy)
    _harness(tenant, tmp_path, domains=tenant.admin_api(ADMIN).list_admin_domains).run()
    assert sent and all(set(d) <= {"id", "displayName", "parentDomainId"} for d in sent[0])
    assert sent[0][0] == {"id": "fd-fin", "displayName": "Finance"}  # no description, no admins


def test_the_live_harness_fails_when_keys_issued_at_once_differ(tenant, tmp_path, monkeypatch):
    real = Udf.call
    calls = {"n": 0}

    def racy(self, op, **kw):
        out = real(self, op, **kw)
        if op == "issue_keys" and len(kw["businessKeys" if "businessKeys" in kw else "business_keys"]) == 200:
            calls["n"] += 1
            if calls["n"] == 2:  # what a race on the identity column would give one of the runs
                out = dict(out, keys={k: v + 1000 for k, v in out["keys"].items()})
        return out
    monkeypatch.setattr(Udf, "call", racy)
    result = _harness(tenant, tmp_path).run()
    keys = next(c for c in result["checks"] if c["id"] == "platform.keys")
    assert keys["status"] == "failed" and "gave different keys to different runs" in keys["detail"]
