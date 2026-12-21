"""PB-146: a read-only grants review for a project's Unity Catalog and Snowflake objects, against stand-ins (no
live workspace or account). Only GETs and SHOW commands are sent; names are checked or matched before anything
goes out; each platform says which connection read it and as whom; an object that can't be read keeps its
reason and the rest are still read; and the grants worth a second look are flagged."""

from __future__ import annotations

from typing import Any

import pytest

from fabric_desktop import grants_review as gr
from fabric_desktop.engines import snowflake_objects as so
from fabric_desktop.engines.databricks_sql import DatabricksError

HOST = "adb-123.azuredatabricks.net"


class Workspace:
    """databricks_sql.Client's read side: ``get`` answers from ``grants`` by URL path, or raises ``errors``."""

    def __init__(self, grants: dict[str, Any], errors: dict[str, DatabricksError] | None = None):
        self.host, self.grants, self.errors, self.paths = HOST, grants, errors or {}, []

    def get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        self.paths.append(path)
        if path in self.errors:
            raise self.errors[path]
        return self.grants[path]


def perms(*assignments: tuple[str, list[str]]) -> dict[str, Any]:
    return {"privilege_assignments": [{"principal": p, "privileges": privs} for p, privs in assignments]}


def test_unity_catalog_grants_are_read_with_gets_only_and_flagged():
    ws = Workspace({
        f"{gr.PERMISSIONS}/table/main.sales.orders": perms(("data-engineers", ["SELECT", "MODIFY"]),
                                                           ("dana@contoso.com", ["MODIFY", "SELECT"]),
                                                           ("account users", ["SELECT"])),
        f"{gr.PERMISSIONS}/schema/main.sales": perms(("ops@contoso.com", ["ALL_PRIVILEGES"]),
                                                     ("6f1c8a2e-3b4d-4e5f-8a9b-0c1d2e3f4a5b", ["USE_SCHEMA"])),
    })
    part = gr.databricks(ws, [{"kind": "table", "name": "main.sales.orders"}, {"kind": "schema", "name": "main.sales"}],
                         connection="Contoso dev")
    assert part["read_as"] == f"the account signed in to {HOST}" and part["connection"] == "Contoso dev"
    out = gr.review([part])
    assert out["read_only"] is True and out["unread"] == []
    rows = {r["principal"]: r for r in out["people"]}
    assert rows["dana@contoso.com"]["kind"] == "user"
    assert rows["dana@contoso.com"]["flags"] == ["Can change main.sales.orders directly (MODIFY). Granting it to a group is easier to review."]
    assert rows["ops@contoso.com"]["flags"] == ["Can grant others access to main.sales (ALL_PRIVILEGES). Granting it to a group is easier to review."]
    assert rows["account users"]["kind"] == "everyone" and rows["account users"]["flags"] == [
        "Everyone in the account can use main.sales.orders (SELECT)"]
    assert rows["data-engineers"]["kind"] == "group" and rows["data-engineers"]["flags"] == []  # a group: as it should be
    assert rows["6f1c8a2e-3b4d-4e5f-8a9b-0c1d2e3f4a5b"]["kind"] == "app"
    assert out["flagged"] == 3 and all(r["flags"] for r in out["people"][:3])  # flagged rows first
    assert rows["dana@contoso.com"]["grants"] == [{"object": "main.sales.orders", "object_kind": "table",
                                                   "privileges": ["MODIFY", "SELECT"]}]


def test_a_unity_catalog_name_is_checked_and_encoded_before_anything_is_sent():
    ws = Workspace({f"{gr.PERMISSIONS}/table/main.%60odd%20name%60.t": perms()}, {})
    part = gr.databricks(ws, [{"kind": "table", "name": "main.sales"},           # two parts for a table
                              {"kind": "table", "name": "main.a/b.t"},           # a slash in a name
                              {"kind": "catalog", "name": "main.sales"}])        # two parts for a catalog
    assert ws.paths == []  # nothing was sent for any of them
    assert all(o["error"].startswith("Nothing was sent.") for o in part["objects"])
    ws = Workspace({f"{gr.PERMISSIONS}/table/main.%3Fx%26y.t": perms(("g", ["SELECT"]))})
    gr.databricks(ws, [{"kind": "table", "name": "main.`?x&y`.t"}])
    assert ws.paths == [f"{gr.PERMISSIONS}/table/main.%3Fx%26y.t"]  # each part encoded on its own: no query added


def test_an_object_that_cant_be_read_keeps_its_reason_and_the_rest_are_read():
    ok = f"{gr.PERMISSIONS}/table/main.sales.orders"
    denied = f"{gr.PERMISSIONS}/table/main.hr.salaries"
    ws = Workspace({ok: perms(("g", ["SELECT"]))}, {denied: DatabricksError("Forbidden", status=403)})
    out = gr.review([gr.databricks(ws, [{"kind": "table", "name": "main.hr.salaries"},
                                        {"kind": "table", "name": "main.sales.orders"}])])
    assert [r["principal"] for r in out["people"]] == ["g"]
    [unread] = out["unread"]
    assert unread["name"] == "main.hr.salaries" and "can't read the grants on main.hr.salaries" in unread["error"]
    assert out["platforms"][0]["unread"] == 1 and out["platforms"][0]["objects"] == 2


def test_an_odd_answer_says_so():
    path = f"{gr.PERMISSIONS}/table/main.sales.orders"
    part = gr.databricks(Workspace({path: {"privilege_assignments": {"not": "a list"}}}),
                         [{"kind": "table", "name": "main.sales.orders"}])
    assert "shape KratosForge doesn't know" in part["objects"][0]["error"]


@pytest.mark.parametrize("objects, why", [
    ([], "at least one object"), ([{"kind": "cluster", "name": "x"}], "kind is one of"),
    ([{"kind": "table", "name": " "}], "name is empty"),
    ([{"kind": "table", "name": f"main.s.t{i}"} for i in range(gr.MAX_OBJECTS + 1)], f"at most {gr.MAX_OBJECTS}"),
])
def test_a_bad_list_of_objects_is_refused_before_anything_is_sent(objects, why):
    ws = Workspace({})
    with pytest.raises(ValueError, match=why):
        gr.databricks(ws, objects)
    assert ws.paths == []


# ---- Snowflake


def answer(columns: list[str], data: list[list[Any]]) -> dict[str, Any]:
    return {"resultSetMetaData": {"rowType": [{"name": c} for c in columns], "partitionInfo": [{}]}, "data": data}


GRANT_COLS = ["created_on", "privilege", "granted_on", "name", "granted_to", "grantee_name", "grant_option", "granted_by"]


class Account:
    """snowflake_remote.Client's statement side, answering by statement prefix; records the SQL and role."""

    def __init__(self, replies: dict[str, dict[str, Any]]):
        self.replies, self.sent = replies, []

    def statement(self, sql: str, *, role: str = "", **kw: Any) -> dict[str, Any]:
        assert not kw.get("warehouse")  # SHOW needs no warehouse, and none is sent
        self.sent.append((sql, role))
        for prefix in sorted(self.replies, key=len, reverse=True):
            if sql.startswith(prefix):
                return self.replies[prefix]
        raise AssertionError(sql)


def grant(priv: str, to: str, who: str, option: str = "false") -> list[str]:
    return ["2026-12-01", priv, "TABLE", "SALES.RAW.ORDERS", to, who, option, "SYSADMIN"]


def account(grants: list[list[str]]) -> Account:
    return Account({
        "SHOW DATABASES LIKE 'sales'": answer(["name"], [["SALES"]]),
        'SHOW SCHEMAS LIKE \'raw\' IN DATABASE "SALES"': answer(["name"], [["RAW"]]),
        'SHOW TABLES LIKE \'orders\' IN SCHEMA "SALES"."RAW"': answer(["name"], [["ORDERS"]]),
        'SHOW VIEWS LIKE \'orders\'': answer(["name"], []),
        'SHOW GRANTS ON TABLE "SALES"."RAW"."ORDERS"': answer(GRANT_COLS, grants),
    })


def test_snowflake_grants_are_read_with_show_only_as_the_connections_role_and_flagged():
    acct = account([grant("SELECT", "ROLE", "ANALYST"), grant("INSERT", "ROLE", "LOADER", "true"),
                    grant("SELECT", "ROLE", "PUBLIC"), grant("SELECT", "SHARE", "PARTNER_SHARE"),
                    grant("OWNERSHIP", "ROLE", "SYSADMIN")])
    browser = so.Browser({"role": "SECURITYADMIN"}, client=acct)
    part = gr.snowflake(browser, [{"kind": "table", "name": "sales.raw.orders"}], connection="Contoso prod")
    assert part["read_as"] == "role SECURITYADMIN" and part["connection"] == "Contoso prod"
    assert all(sql.startswith("SHOW ") for sql, _ in acct.sent) and {r for _, r in acct.sent} == {"SECURITYADMIN"}
    out = gr.review([part])
    rows = {r["principal"]: r for r in out["people"]}
    assert rows["LOADER"]["flags"] == ["Can pass on INSERT on SALES.RAW.ORDERS to other roles (WITH GRANT OPTION)"]
    assert rows["LOADER"]["grants"][0]["grant_option"] == ["INSERT"]
    assert rows["PUBLIC"]["kind"] == "everyone" and rows["PUBLIC"]["flags"] == [
        "Every role in the account (PUBLIC) can use SALES.RAW.ORDERS (SELECT)"]
    assert rows["PARTNER_SHARE"]["flags"] == ["SALES.RAW.ORDERS is shared outside the account through this share"]
    assert rows["ANALYST"]["flags"] == [] and rows["SYSADMIN"]["flags"] == []
    assert out["flagged"] == 3


def test_a_snowflake_object_the_role_cant_see_keeps_its_reason():
    acct = account([])
    acct.replies['SHOW TABLES LIKE \'missing\' IN SCHEMA "SALES"."RAW"'] = answer(["name"], [])
    part = gr.snowflake(so.Browser({}, client=acct), [{"kind": "table", "name": "sales.raw.missing"},
                                                      {"kind": "table", "name": "sales.raw.orders"},
                                                      {"kind": "table", "name": "sales.orders"}])
    first, second, third = part["objects"]
    assert "doesn't exist in SALES.RAW, or your default role can't see it" in first["error"]
    assert "error" not in second and second["name"] == "SALES.RAW.ORDERS"
    assert third["error"].startswith("Nothing was sent.")
    assert not any("sales.orders" in sql.lower() and "GRANTS" in sql for sql, _ in acct.sent)


def test_both_platforms_review_side_by_side():
    ws = Workspace({f"{gr.PERMISSIONS}/table/main.sales.orders": perms(("ANALYST", ["SELECT"]))})
    out = gr.review([gr.databricks(ws, [{"kind": "table", "name": "main.sales.orders"}]),
                     gr.snowflake(so.Browser({}, client=account([grant("SELECT", "ROLE", "ANALYST")])),
                                  [{"kind": "table", "name": "sales.raw.orders"}])])
    assert [(r["platform"], r["principal"]) for r in out["people"]] == [("databricks", "ANALYST"), ("snowflake", "ANALYST")]
    assert [p["platform"] for p in out["platforms"]] == ["databricks", "snowflake"]  # one row per platform, never merged


# ---- the call behind OneLake > Access > Databricks and Snowflake


class Svc:
    """engines_service.EnginesMixin's access_platform_grants, with one connection of each platform and stand-ins."""

    from fabric_desktop.engines_service import EnginesMixin as _M
    access_platform_grants = _M.access_platform_grants
    _snowflake_connection = _M._snowflake_connection

    def __init__(self, ws: Any = None, acct: Any = None, ws_error: Exception | None = None):
        self.ws, self.acct, self.ws_error = ws, acct, ws_error

    def _connection(self, key: str):
        if key == "dbx":
            return {"platform": "databricks", "name": "Contoso dev", "host": HOST}, {}, "Team"
        return {"platform": "snowflake", "name": "Contoso prod", "account": "contoso", "role": "SECURITYADMIN"}, {}, "Team"

    def _discovery_client(self, connection):
        if self.ws_error:
            raise self.ws_error
        return self.ws

    def _snowflake_client(self, connection):
        return self.acct


def test_the_call_reads_both_platforms_and_is_read_only_in_the_audit_trail():
    from fabric_desktop import audit, server
    ws = Workspace({f"{gr.PERMISSIONS}/table/main.sales.orders": perms(("dana@contoso.com", ["MODIFY"]))})
    out = Svc(ws, account([grant("SELECT", "ROLE", "PUBLIC")])).access_platform_grants(
        "dbx", [{"kind": "table", "name": "main.sales.orders"}], "sf", [{"kind": "table", "name": "sales.raw.orders"}])
    assert [(p["platform"], p["connection"], p["read_as"]) for p in out["platforms"]] == [
        ("databricks", "Contoso dev", f"the account signed in to {HOST}"), ("snowflake", "Contoso prod", "role SECURITYADMIN")]
    assert out["flagged"] == 2 and out["not_signed_in"] == []
    assert "access_platform_grants" in server.METHODS and "access_platform_grants" in audit.READ_ONLY


def test_a_platform_not_signed_in_says_so_and_the_other_is_still_read():
    from fabric_desktop.engines.databricks_auth import DatabricksAuthError
    out = Svc(acct=account([grant("SELECT", "ROLE", "ANALYST")]), ws_error=DatabricksAuthError("Sign in to Databricks first.")
              ).access_platform_grants("dbx", [{"kind": "table", "name": "main.sales.orders"}],
                                       "sf", [{"kind": "table", "name": "sales.raw.orders"}])
    assert out["not_signed_in"] == [{"platform": "databricks", "connection": "Contoso dev",
                                     "error": "Sign in to Databricks first."}]
    assert [p["platform"] for p in out["platforms"]] == ["snowflake"]


def test_nothing_to_review_is_refused():
    with pytest.raises(ValueError, match="Choose a Databricks or Snowflake connection"):
        Svc().access_platform_grants("dbx", [], "", [])


# ---- review fixes (Second on #4092)


def test_a_snowflake_user_and_a_role_with_one_name_are_two_rows_and_the_user_is_flagged():
    acct = account([grant("SELECT", "ROLE", "ANALYST"), grant("DELETE", "USER", "ANALYST")])
    out = gr.review([gr.snowflake(so.Browser({}, client=acct), [{"kind": "table", "name": "sales.raw.orders"}])])
    assert [(r["kind"], r["principal"], r["flags"]) for r in out["people"]] == [
        ("user", "ANALYST", ["A user, not a role, can change SALES.RAW.ORDERS (DELETE)"]), ("role", "ANALYST", [])]


@pytest.mark.parametrize("to, kind", [("DATABASE_ROLE", "role"), ("APPLICATION", "app"), ("APPLICATION_ROLE", "app"),
                                      ("SHARE", "share"), ("USER", "user"), ("ROLE", "role")])
def test_snowflake_grantee_kinds(to, kind):
    acct = account([grant("SELECT", to, "X")])
    [row] = gr.snowflake(so.Browser({}, client=acct), [{"kind": "table", "name": "sales.raw.orders"}])["objects"]
    assert row["grants"][0]["kind"] == kind


def test_rows_without_a_grantee_or_privilege_are_skipped():
    acct = account([grant("SELECT", "ROLE", ""), grant("", "ROLE", "ANALYST"), grant("SELECT", "ROLE", "LOADER")])
    [row] = gr.snowflake(so.Browser({}, client=acct), [{"kind": "table", "name": "sales.raw.orders"}])["objects"]
    assert [g["principal"] for g in row["grants"]] == ["LOADER"]


def test_more_snowflake_grants_than_the_cap_says_so(monkeypatch):
    monkeypatch.setattr(gr, "SHOW_CAP", 2)
    acct = account([grant("SELECT", "ROLE", f"R{i}") for i in range(3)])
    [row] = gr.snowflake(so.Browser({}, client=acct), [{"kind": "table", "name": "sales.raw.orders"}])["objects"]
    assert len(row["grants"]) == 2 and "more than 2 grants, so only the first 2 are listed" in row["error"]


def test_an_odd_snowflake_row_stops_only_its_object():
    class OddFirst(so.Browser):
        odd = True

        def _show(self, sql, cap):
            if "GRANTS" in sql and self.odd:
                self.odd = False
                return ["not a row"]
            return super()._show(sql, cap)
    browser = OddFirst({}, client=account([grant("SELECT", "ROLE", "ANALYST")]))
    first, second = gr.snowflake(browser, [{"kind": "table", "name": "sales.raw.orders"},
                                           {"kind": "table", "name": "sales.raw.orders"}])["objects"]
    assert "shape KratosForge doesn't know" in first["error"] and second["grants"][0]["principal"] == "ANALYST"


def test_an_empty_name_part_sends_nothing_to_snowflake():
    acct = account([])
    [row] = gr.snowflake(so.Browser({}, client=acct), [{"kind": "table", "name": "sales..orders"}])["objects"]
    assert row["error"].startswith("Nothing was sent.") and acct.sent == []


def test_unity_catalog_pages_are_followed_and_too_many_say_so(monkeypatch):
    path = f"{gr.PERMISSIONS}/table/main.sales.orders"

    class Paged(Workspace):
        def get(self, p, params=None):
            self.paths.append((p, dict(params or {})))
            n = int((params or {}).get("page_token") or 0)
            return {"privilege_assignments": [{"principal": f"g{n}", "privileges": ["SELECT"]}],
                    **({"next_page_token": str(n + 1)} if n < 2 else {})}
    ws = Paged({})
    [row] = gr.databricks(ws, [{"kind": "table", "name": "main.sales.orders"}])["objects"]
    assert [g["principal"] for g in row["grants"]] == ["g0", "g1", "g2"] and "error" not in row
    assert ws.paths == [(path, {}), (path, {"page_token": "1"}), (path, {"page_token": "2"})]
    monkeypatch.setattr(gr, "UC_PAGES", 2)
    [row] = gr.databricks(Paged({}), [{"kind": "table", "name": "main.sales.orders"}])["objects"]
    assert len(row["grants"]) == 2 and "Only the first 2 pages of grants" in row["error"]


@pytest.mark.parametrize("name, kind", [("users", "everyone"), ("Account Users", "everyone"),
                                        ("team 6f1c8a2e-3b4d-4e5f-8a9b-0c1d2e3f4a5b", "group"),
                                        ("6f1c8a2e-3b4d-4e5f-8a9b-0c1d2e3f4a5b", "app"), ("a@b.c", "user")])
def test_unity_catalog_principal_kinds(name, kind):
    assert gr.principal_kind(name) == kind


def test_an_odd_unity_catalog_assignment_says_so():
    path = f"{gr.PERMISSIONS}/table/main.sales.orders"
    [row] = gr.databricks(Workspace({path: {"privilege_assignments": [{"principal": "g", "privileges": 5}]}}),
                          [{"kind": "table", "name": "main.sales.orders"}])["objects"]
    assert "shape KratosForge doesn't know" in row["error"]


def test_users_come_before_groups_among_flagged_and_unflagged_rows():
    ws = Workspace({f"{gr.PERMISSIONS}/table/main.sales.orders": perms(("a-group", ["SELECT"]), ("z@contoso.com", ["SELECT"]))})
    out = gr.review([gr.databricks(ws, [{"kind": "table", "name": "main.sales.orders"}])])
    assert [r["principal"] for r in out["people"]] == ["z@contoso.com", "a-group"]


def test_long_principal_names_are_cut_and_control_characters_folded():
    ws = Workspace({f"{gr.PERMISSIONS}/table/main.sales.orders": perms(("x\x1b[31m" + "a" * 400, ["SELECT"]))})
    [row] = gr.databricks(ws, [{"kind": "table", "name": "main.sales.orders"}])["objects"]
    who = row["grants"][0]["principal"]
    assert len(who) == gr._TEXT_MAX and who.endswith("…") and "\x1b" not in who


def test_a_databricks_connection_with_no_host_doesnt_stop_snowflake():
    class NoHost(Svc):
        def _connection(self, key):
            if key == "dbx":
                return {"platform": "databricks", "name": "Broken"}, {}, "Team"
            return super()._connection(key)
    out = NoHost(acct=account([grant("SELECT", "ROLE", "ANALYST")])).access_platform_grants(
        "dbx", [{"kind": "table", "name": "main.sales.orders"}], "sf", [{"kind": "table", "name": "sales.raw.orders"}])
    assert out["not_signed_in"][0]["connection"] == "Broken"
    assert "isn't a Databricks workspace connection" in out["not_signed_in"][0]["error"]
    assert [p["platform"] for p in out["platforms"]] == ["snowflake"]
