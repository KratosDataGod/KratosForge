"""The calls behind Workspaces > Snowflake (SF-004), Monitor > Snowflake (SF-005) and Optimize > Cost's
Snowflake credits (SF-006), against a fake of the SQL API: the object calls send no warehouse; history and
credits send nothing but SHOW WAREHOUSES until the person confirms (or the profile's policy allows the
Snowflake SQL engine), refuse under a "never" policy, and never carry the token."""

from __future__ import annotations

import json
from typing import Any

import pytest
from test_snowflake_history import COLUMNS as HISTORY_COLUMNS
from test_snowflake_history import query
from test_snowflake_objects import TOKEN, FakeSnowflake, answer, show

from fabric_desktop import audit, server
from fabric_desktop import engines_service as es
from fabric_desktop.engines import snowflake_auth as sa
from fabric_desktop.engines import snowflake_remote as sr

CONN = {"platform": "snowflake", "id": "analytics", "account": "myorg-myaccount", "user": "jdoe", "role": "ANALYST",
        "database": "SALES", "schema": "RAW", "warehouse": "DEV_WH", "credential": {"method": "pat", "secret": "env:X"}}  # pragma: allowlist secret
TABLE_COLUMNS = ["created_on", "name", "database_name", "schema_name", "kind", "comment", "cluster_by", "rows", "bytes", "owner"]
VIEW_COLUMNS = ["created_on", "name", "database_name", "schema_name", "owner", "comment", "text", "is_secure", "is_materialized"]
COLUMN_COLUMNS = ["table_name", "schema_name", "column_name", "data_type", "null?", "default", "kind", "comment"]
WAREHOUSE = answer(["name", "state", "size", "auto_suspend"], [["DEV_WH", "SUSPENDED", "X-Small", "600"]])
CREDIT_COLUMNS = ["USAGE_DAY", "WAREHOUSE_NAME", "CREDITS_COMPUTE", "CREDITS_CLOUD_SERVICES", "CREDITS_USED"]


def objects_fake() -> FakeSnowflake:
    return FakeSnowflake({
        "SHOW DATABASES": show(["FINANCE", "SALES"]),
        "SHOW SCHEMAS": show(["PUBLIC", "RAW"]),
        "SHOW TABLES LIKE": answer(TABLE_COLUMNS, [["2025-03-14 10:00:00", "ORDERS", "SALES", "RAW", "TABLE", "", "LINEAR(ORDER_DATE)",
                                                    "48213904", "3328599654", "SYSADMIN"]]),
        "SHOW TABLES IN": answer(TABLE_COLUMNS, [["2025-03-14 10:00:00", "ORDERS", "SALES", "RAW", "TABLE", "", "LINEAR(ORDER_DATE)",
                                                  "48213904", "3328599654", "SYSADMIN"]]),
        "SHOW VIEWS": answer(VIEW_COLUMNS, [["2025-03-14", "V_DAILY", "SALES", "RAW", "ANALYST", "",
                                             "CREATE VIEW V_DAILY AS SELECT 1 -- PASSWORD = 'Hunter2-not-real'", "false", "false"]]),  # pragma: allowlist secret
        "SHOW COLUMNS": answer(COLUMN_COLUMNS, [["ORDERS", "RAW", "ORDER_ID", json.dumps({"type": "FIXED", "precision": 38, "scale": 0, "nullable": False}),
                                                "NOT_NULL", "", "COLUMN", ""]]),
        "SHOW WAREHOUSES": WAREHOUSE,
        "SELECT": answer(HISTORY_COLUMNS, [query("q1")]),
    })


class Svc(es.EnginesMixin):
    """The engine's mixin with one connection, its profile's execution policy and a fake SQL API."""

    def __init__(self, fake: FakeSnowflake, conn: dict[str, Any] | None = None, policy: dict[str, Any] | None = None) -> None:
        self.fake, self.conn, self.policy = fake, conn or CONN, policy or {}

    def _connection(self, key: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        return self.conn, self.policy, "Team"

    def _snowflake_client(self, connection: dict[str, Any]) -> Any:
        return sr.Client(sa.TokenProvider("myorg-myaccount", "pat", lambda: (TOKEN, None)), http=self.fake, sleep=lambda s: None)


def submitted(fake: FakeSnowflake) -> list[dict[str, Any]]:
    return [c["body"] for c in fake.calls if c["method"] == "POST"]


# --- objects (SF-004) ---------------------------------------------------------------------------------

def test_object_pages_are_shown_as_the_role_without_a_warehouse() -> None:
    fake = objects_fake()
    svc = Svc(fake)
    dbs = svc.snowflake_objects("profile:team:analytics")
    assert dbs["ok"] and [d["name"] for d in dbs["items"]] == ["FINANCE", "SALES"] and dbs["role"] == "ANALYST"
    tables = svc.snowflake_objects("profile:team:analytics", "tables", "SALES", "RAW", prefix="OR")
    assert tables["ok"] and tables["items"][0]["name"] == "ORDERS" and tables["items"][0]["cluster_by"] == "LINEAR(ORDER_DATE)"
    assert all(not b.get("warehouse") and b["role"] == "ANALYST" for b in submitted(fake))


def test_a_tables_detail_is_its_show_row_and_its_columns() -> None:
    out = Svc(objects_fake()).snowflake_object("profile:team:analytics", "SALES", "RAW", "ORDERS")
    assert out["ok"] and out["kind"] == "table"
    assert out["object"]["rows"] == 48213904 and out["object"]["owner"] == "SYSADMIN"
    assert out["object"]["created_on"].startswith("2025-03-14")
    assert [c["name"] for c in out["columns"]["items"]] == ["ORDER_ID"] and out["columns"]["total"] == 1


def test_a_views_definition_comes_back_without_a_credential() -> None:
    out = Svc(objects_fake()).snowflake_object("profile:team:analytics", "SALES", "RAW", "V_DAILY", view=True)
    assert out["ok"] and out["kind"] == "view" and out["object"]["text"].startswith("CREATE VIEW V_DAILY")
    assert "Hunter2" not in json.dumps(out)


def test_a_views_definition_is_cleaned_on_its_own_not_only_by_the_answer_walk() -> None:
    # The screen shows a view's SQL, so the browser cleans it before the answer's own redact pass.
    from fabric_desktop.engines import snowflake_objects as so
    text = so._definition("CREATE VIEW V AS SELECT 1 -- PASSWORD = 'Hunter2-not-real'\x1b[2J\x00\nFROM T\tWHERE 1")  # pragma: allowlist secret
    assert "Hunter2" not in text and "\x1b" not in text and "\x00" not in text
    assert text.startswith("CREATE VIEW V AS SELECT 1") and text.endswith("\nFROM T\tWHERE 1")
    fake = objects_fake()
    views = so.Browser(CONN, Svc(fake)._snowflake_client(CONN)).views("SALES", "RAW", "", "", so.MAX_PAGE)
    assert [v["name"] for v in views["items"]] == ["V_DAILY"] and "Hunter2" not in views["items"][0]["text"]
    assert so._definition(None) == "" and so._definition(7) == "7"


def test_a_views_definition_is_cut_at_4000_characters() -> None:
    from fabric_desktop.engines import snowflake_objects as so
    assert so.DEFINITION_MAX == 4000
    exact = "x" * so.DEFINITION_MAX
    assert so._definition(exact) == exact
    cut = so._definition("SELECT " + "y" * 5000)
    assert len(cut) == so.DEFINITION_MAX and cut.endswith("y…") and cut.startswith("SELECT ")
    assert so._definition("a" * (so.DEFINITION_MAX - 2) + "  b") == "a" * (so.DEFINITION_MAX - 2) + "…"


def test_the_object_row_is_the_one_named_not_the_first_on_the_page() -> None:
    fake = objects_fake()
    near = ["2025-03-15 09:00:00", "ORDERS2", "SALES", "RAW", "TABLE", "near name", "", "1", "2", "SYSADMIN"]
    orders = ["2025-03-14 10:00:00", "ORDERS", "SALES", "RAW", "TABLE", "", "LINEAR(ORDER_DATE)", "48213904", "3328599654", "SYSADMIN"]
    for key in ("SHOW TABLES LIKE", "SHOW TABLES IN"):
        fake.replies[key] = answer(TABLE_COLUMNS, [near, orders])
    out = Svc(fake).snowflake_object("profile:team:analytics", "SALES", "RAW", "ORDERS")
    assert out["ok"] and out["object"]["name"] == "ORDERS" and out["object"]["created_on"].startswith("2025-03-14")


def test_a_database_the_role_cant_see_says_what_to_ask_for() -> None:
    out = Svc(objects_fake()).snowflake_objects("profile:team:analytics", "schemas", "NOPE")
    assert not out["ok"] and "ask for USAGE on the database" in out["error"] and out["items"] == []


def test_a_refused_token_is_an_answer_without_the_token() -> None:
    out = Svc(FakeSnowflake(status=401)).snowflake_objects("profile:team:analytics")
    assert not out["ok"] and TOKEN not in json.dumps(out)


def test_only_snowflake_connections_and_known_kinds() -> None:
    with pytest.raises(ValueError, match="isn't a Snowflake connection"):
        Svc(objects_fake(), {"platform": "databricks"}).snowflake_objects("profile:team:dev")
    with pytest.raises(ValueError, match="databases, schemas, tables or views"):
        Svc(objects_fake()).snowflake_objects("profile:team:analytics", "stages")


# --- history (SF-005) and credits (SF-006): the confirm step ------------------------------------------

def test_history_without_a_confirm_sends_only_show_warehouses_and_names_what_would_run() -> None:
    fake = objects_fake()
    out = Svc(fake).snowflake_history("profile:team:analytics")
    assert out["needs_confirm"] and out["account"] == "myorg-myaccount" and out["role"] == "ANALYST" and out["database"] == "SALES"
    assert out["warehouse"] == {"name": "DEV_WH", "state": "suspended", "size": "X-Small", "auto_suspend": 600}
    sent = submitted(fake)
    assert [b["statement"] for b in sent] == ["SHOW WAREHOUSES LIKE 'DEV_WH'"] and not sent[0].get("warehouse")


@pytest.mark.parametrize(("rows", "state"), [([["DEV_WH", "STARTED", "X-Small", "600"]], "started"),
                                             ([["DEV_WH", "SUSPENDED", "X-Small", "600"]], "suspended"),
                                             ([], None)])
def test_the_unconfirmed_answer_carries_the_warehouses_state_for_dont_ask_again(rows, state) -> None:
    # Monitor > Snowflake skips the confirm for a remembered warehouse only when this state is "started"
    # (or "resizing"); suspended, or no state because SHOW WAREHOUSES didn't find it, always asks.
    fake = objects_fake()
    fake.replies["SHOW WAREHOUSES"] = answer(["name", "state", "size", "auto_suspend"], rows)
    out = Svc(fake).snowflake_history("profile:team:analytics")
    assert out["needs_confirm"] and out["warehouse"].get("state") == state
    if state is None:
        assert out["warehouse"]["error"].startswith("Warehouse DEV_WH doesn't exist")
    assert [b["statement"] for b in submitted(fake)] == ["SHOW WAREHOUSES LIKE 'DEV_WH'"]


def test_history_after_the_confirm_runs_on_the_connections_warehouse() -> None:
    fake = objects_fake()
    out = Svc(fake).snowflake_history("profile:team:analytics", hours=24, confirmed=True)
    assert out["ok"] and [q["query_id"] for q in out["queries"]] == ["q1"] and out["read_at"].endswith("Z")
    run = submitted(fake)[-1]
    assert run["warehouse"] == "DEV_WH" and "QUERY_HISTORY_BY_USER" in run["statement"]


@pytest.mark.parametrize(("remembered", "by"), [(False, "this PC's user"), (True, "this PC's user (remembered choice)")])
def test_the_audit_line_says_when_the_confirm_was_a_remembered_choice(monkeypatch: pytest.MonkeyPatch, remembered: bool, by: str) -> None:
    # A ticked "Don't ask again" skips the dialog, so the authorization mustn't read like a fresh click.
    from fabric_desktop.engines import snowflake_history
    seen: list[Any] = []
    monkeypatch.setattr(snowflake_history, "query_history", lambda conn, authorization, **kw: seen.append(authorization) or {"queries": []})
    out = Svc(objects_fake()).snowflake_history("profile:team:analytics", confirmed=True, remembered=remembered)
    assert out["ok"] and [(a.reason, a.by) for a in seen] == [("confirmed", by)]


def test_a_never_policy_refuses_before_anything_is_sent() -> None:
    fake = objects_fake()
    out = Svc(fake, policy={"remote_compute": "never"}).snowflake_history("profile:team:analytics", confirmed=True)
    assert out["refused"] and not out["ok"] and fake.calls == []


def test_a_policy_that_allows_the_snowflake_engine_runs_without_asking() -> None:
    fake = objects_fake()
    out = Svc(fake, policy={"remote_compute": "policy", "allowed_remote_engines": ["snowflake-sql"]}).snowflake_history("profile:team:analytics")
    assert out["ok"] and "needs_confirm" not in out


def test_a_connection_with_no_warehouse_says_so_and_sends_nothing() -> None:
    fake = objects_fake()
    out = Svc(fake, CONN | {"warehouse": ""}).snowflake_credits("profile:team:analytics", confirmed=True)
    assert not out["ok"] and "no warehouse" in out["error"] and fake.calls == []


def test_credits_after_the_confirm_are_credits_only() -> None:
    fake = FakeSnowflake({"SELECT": answer(CREDIT_COLUMNS, [["2026-11-22", "DEV_WH", "4.1", "0.31", "4.41"]]), "SHOW WAREHOUSES": WAREHOUSE})
    out = Svc(fake).snowflake_credits("profile:team:analytics", days=30, confirmed=True)
    assert out["ok"] and out["unit"] == "snowflake_credits" and out["rows"][0]["credits"] == 4.41
    assert "WAREHOUSE_METERING_HISTORY" in submitted(fake)[-1]["statement"]
    text = json.dumps(out).lower()
    for money in ("$", "usd", "price", "saving", "cost"):
        assert money not in text, money


def test_credits_days_are_bounded_before_anything_is_sent() -> None:
    fake = objects_fake()
    with pytest.raises(ValueError):
        Svc(fake).snowflake_credits("profile:team:analytics", days=90)
    assert fake.calls == []


def test_the_rpc_lists_reads_are_unaudited_and_runs_are_audited() -> None:
    for name in ("snowflake_objects", "snowflake_object", "snowflake_history", "snowflake_credits"):
        assert name in server.METHODS and name in es.METHODS and name not in server.QUICK
    assert "snowflake_objects" in audit.READ_ONLY and "snowflake_object" in audit.READ_ONLY
    # History and credits run a query on a warehouse that uses credits, so they are recorded.
    assert audit.audited("snowflake_history") and audit.audited("snowflake_credits")
