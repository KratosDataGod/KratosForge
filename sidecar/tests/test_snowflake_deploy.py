"""Snowflake plan and deploy (PB-143, WR-1100), against a fake of the SQL API client: a plan only reads (SHOW and
GET_DDL, no warehouse, as the connection's role) and changes nothing; a deploy re-plans and sends nothing when the
plan changed, when an object is blocked, without the typed target, or (for prod) when it can't be recorded first;
statements run in order, drops last, and a failure partway says what ran and what didn't."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from fabric_desktop.engines import snowflake_deploy as sd
from fabric_desktop.engines.snowflake_remote import SnowflakeError

CONN = {"platform": "snowflake", "account": "myorg-myaccount", "user": "jdoe", "role": "DEPLOYER",
        "database": "SALES", "schema": "RAW", "warehouse": "DEV_WH"}

SHOWS = {k.show: k for k in sd.KINDS}


def answer(columns: list[str], data: list[list[Any]]) -> dict[str, Any]:
    return {"resultSetMetaData": {"rowType": [{"name": c} for c in columns], "partitionInfo": [{"rowCount": len(data)}]},
            "data": data}


class FakeClient:
    """Snowflake's objects in one database and schema, keyed by (SHOW word, name), with GET_DDL's text. CREATE
    and DROP change them, so a second plan sees a deploy. ``fail`` makes a statement starting with it refuse."""

    def __init__(self, objects: dict[tuple[str, str], str] | None = None, fail: str = ""):
        self.objects = dict(objects or {})
        self.fail = fail
        self.calls: list[dict[str, Any]] = []

    def statement(self, sql: str, **kw: Any) -> dict[str, Any]:
        self.calls.append({"sql": sql, **kw})
        assert "warehouse" not in kw or not kw["warehouse"], "a plan or deploy never sends a warehouse"
        assert kw.get("role") == "DEPLOYER"
        if self.fail and sql.startswith(self.fail):
            raise SnowflakeError("Snowflake refused the request (HTTP 422, code 002003). SQL compilation error.")
        if sql.startswith("SHOW DATABASES LIKE"):
            return answer(["name"], [["SALES"]])
        if sql.startswith("SHOW SCHEMAS LIKE"):
            return answer(["name"], [["RAW"]])
        m = re.match(r"SHOW (.+?)(?: LIKE '((?:[^']|'')*)')? IN SCHEMA \"SALES\".\"RAW\" LIMIT \d+$", sql)
        if m:
            show, like = m[1], (m[2] or "").replace("''", "'")
            found = sorted(n for (s, n) in self.objects if s == show and (not like or n.lower() == like.lower()))
            return answer(["name", "is_dynamic"], [[n, "N"] for n in found])
        m = re.match(r"SELECT GET_DDL\('(\w+)', '\"SALES\".\"RAW\".\"((?:[^']|'')*)\"'\)$", sql)
        if m:
            name = m[2].replace("''", "'").replace('""', '"')
            ddl = next(v for (s, n), v in self.objects.items() if n == name and SHOWS[s].ddl == m[1])
            return answer(["GET_DDL"], [[ddl]])
        m = re.match(r"CREATE (?:OR REPLACE )?(.*)$", sql, re.S)
        if m:
            item = sd.parse(sql, "sent", "SALES", "RAW")
            self.objects[(item.kind.show, item.name)] = sql
            return answer(["status"], [["created"]])
        m = re.match(r"DROP (.+) \"SALES\".\"RAW\".\"(.+)\"$", sql)
        if m:
            show = next(k.show for k in sd.KINDS if " ".join(k.words) == m[1])
            del self.objects[(show, m[2].replace('""', '"'))]
            return answer(["status"], [["dropped"]])
        raise AssertionError(f"no reply for {sql}")

    def partition(self, handle: str, index: int) -> dict[str, Any]:
        raise AssertionError("one partition only")

    def sent(self) -> list[str]:
        return [c["sql"] for c in self.calls]

    def changes(self) -> list[str]:
        return [s for s in self.sent() if s.startswith(("CREATE", "DROP"))]


def project(tmp_path: Path, files: dict[str, str]) -> str:
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return str(tmp_path)


def plan(folder: str, fake: FakeClient, env: str = "test", **kw: Any) -> dict[str, Any]:
    return sd.plan(folder, CONN, "sales", "raw", env, client=fake, **kw)  # type: ignore[arg-type]


def deploy(folder: str, fake: FakeClient, seen: str, typed: str = "", env: str = "test", **kw: Any) -> dict[str, Any]:
    return sd.deploy(folder, CONN, "sales", "raw", env, seen, typed, client=fake, **kw)  # type: ignore[arg-type]


VIEW = "CREATE OR REPLACE VIEW v_orders AS SELECT id, amount FROM orders;"
TABLE = "CREATE TABLE IF NOT EXISTS orders (id INT, amount NUMBER(10, 2));"


def test_a_plan_only_reads_and_lists_new_objects_as_creates(tmp_path):
    folder = project(tmp_path, {"01_orders.sql": TABLE, "02_views.sql": VIEW})
    fake = FakeClient()
    found = plan(folder, fake)
    assert [(r["kind"], r["name"], r["action"]) for r in found["rows"]] == [
        ("table", "ORDERS", "create"), ("view", "V_ORDERS", "create")]
    assert fake.changes() == []
    assert all(s.startswith(("SHOW ", "SELECT GET_DDL")) for s in fake.sent())
    assert found["target"] == "SALES.RAW" and found["changes"] == 2 and not found["needs_typed_confirm"]
    assert found["label"].startswith("Preview")


def test_a_create_takes_out_if_not_exists_and_or_replace(tmp_path):
    folder = project(tmp_path, {"a.sql": TABLE, "b.sql": VIEW})
    rows = plan(folder, FakeClient())["rows"]
    assert rows[0]["statement"] == "CREATE TABLE orders (id INT, amount NUMBER(10, 2))"
    assert rows[1]["statement"] == "CREATE VIEW v_orders AS SELECT id, amount FROM orders"


def test_a_definition_that_matches_snowflakes_ignoring_case_spaces_and_comments_is_unchanged(tmp_path):
    folder = project(tmp_path, {"v.sql": "-- orders\ncreate view V_ORDERS as\n  select ID, AMOUNT from ORDERS;"})
    fake = FakeClient({("VIEWS", "V_ORDERS"): "create or replace view V_ORDERS as select id, amount from orders;"})
    found = plan(folder, fake)
    assert [r["action"] for r in found["rows"]] == ["unchanged"] and found["changes"] == 0
    result = deploy(folder, fake, found["digest"])
    assert result["ok"] and result["message"] == "Nothing to change." and fake.changes() == []


def test_a_changed_view_is_replaced_and_a_task_says_it_comes_back_suspended(tmp_path):
    folder = project(tmp_path, {"v.sql": VIEW, "t.sql": "CREATE TASK nightly SCHEDULE = '60 MINUTE' AS SELECT 2;"})
    fake = FakeClient({("VIEWS", "V_ORDERS"): "create view V_ORDERS as select id from orders;",
                       ("TASKS", "NIGHTLY"): "create task NIGHTLY schedule = '60 MINUTE' as select 1;"})
    rows = plan(folder, fake)["rows"]
    by = {r["name"]: r for r in rows}
    assert by["V_ORDERS"]["action"] == "replace"
    assert by["V_ORDERS"]["statement"].startswith("CREATE OR REPLACE VIEW v_orders")
    assert by["NIGHTLY"]["action"] == "replace" and "suspended" in by["NIGHTLY"]["note"]
    assert not any(r["destructive"] for r in rows)


def test_a_changed_table_or_sequence_is_blocked_and_deploy_sends_nothing(tmp_path):
    folder = project(tmp_path, {"t.sql": TABLE, "s.sql": "CREATE SEQUENCE ids START = 10;"})
    fake = FakeClient({("TABLES", "ORDERS"): "create or replace table ORDERS (id INT);",
                       ("SEQUENCES", "IDS"): "create or replace sequence IDS start = 1;"})
    found = plan(folder, fake)
    assert [r["action"] for r in found["rows"]] == ["blocked", "blocked"]
    by = {r["name"]: r["note"] for r in found["rows"]}
    assert "drops its rows" in by["ORDERS"] and "count again" in by["IDS"]
    result = deploy(folder, fake, found["digest"], "SALES.RAW")
    assert not result["ok"] and "ORDERS" in result["message"] and fake.changes() == []


def test_a_rebuild_needs_the_target_typed_back(tmp_path):
    folder = project(tmp_path, {"d.sql": "CREATE DYNAMIC TABLE daily TARGET_LAG = '1 hour' WAREHOUSE = WH AS "
                                         "SELECT 2 AS x;"})
    fake = FakeClient({("DYNAMIC TABLES", "DAILY"): "create dynamic table DAILY target_lag = '1 hour' "
                                                    "warehouse = WH as select 1 as x;"})
    found = plan(folder, fake)
    row = found["rows"][0]
    assert row["action"] == "rebuild" and row["destructive"] and "refreshes all its rows" in row["note"]
    assert found["needs_typed_confirm"]
    refused = deploy(folder, fake, found["digest"], "sales.raw")
    assert not refused["ok"] and refused["needs_typed_confirm"] and fake.changes() == []
    done = deploy(folder, fake, found["digest"], "SALES.RAW")
    assert done["ok"] and fake.changes() == [row["statement"]]


def test_drops_are_planned_only_when_asked_and_run_last(tmp_path):
    folder = project(tmp_path, {"v.sql": VIEW})
    fake = FakeClient({("VIEWS", 'OLD"ONE'): "create view x as select 1;"})
    assert [r["action"] for r in plan(folder, fake)["rows"]] == ["create"]
    found = plan(folder, fake, drop_missing=True)
    assert [r["action"] for r in found["rows"]] == ["create", "drop"]
    drop = found["rows"][1]
    assert drop["statement"] == 'DROP VIEW "SALES"."RAW"."OLD""ONE"' and found["needs_typed_confirm"]
    done = deploy(folder, fake, found["digest"], "SALES.RAW", drop_missing=True)
    assert done["ok"] and [c[:4] for c in fake.changes()] == ["CREA", "DROP"]
    assert [r["action"] for r in done["ran"]] == ["create", "drop"]


def test_a_plan_that_changed_since_it_was_seen_sends_nothing(tmp_path):
    folder = project(tmp_path, {"v.sql": VIEW})
    fake = FakeClient()
    seen = plan(folder, fake)["digest"]
    fake.objects[("VIEWS", "V_ORDERS")] = "create view V_ORDERS as select 1;"
    result = deploy(folder, fake, seen)
    assert not result["ok"] and result["changed"] and fake.changes() == []
    assert deploy(folder, fake, "")["changed"]


def test_prod_needs_the_typed_target_and_a_record_first(tmp_path):
    folder = project(tmp_path, {"v.sql": VIEW})
    fake = FakeClient()
    found = plan(folder, fake, env="prod")
    assert found["production"] and found["needs_typed_confirm"]
    assert deploy(folder, fake, found["digest"], env="prod")["needs_typed_confirm"]
    unrecorded = deploy(folder, fake, found["digest"], "SALES.RAW", env="prod")
    assert not unrecorded["ok"] and "recorded" in unrecorded["message"]

    def broken(entry: dict[str, Any]) -> None:
        raise OSError("disk full")
    failed = deploy(folder, fake, found["digest"], "SALES.RAW", env="prod", record=broken)
    assert not failed["ok"] and "OSError" in failed["message"] and fake.changes() == []

    seen: list[tuple[dict[str, Any], int]] = []
    done = deploy(folder, fake, found["digest"], "SALES.RAW", env="prod",
                  record=lambda e: seen.append((e, len(fake.changes()))))
    assert done["ok"] and len(seen) == 1 and seen[0][1] == 0
    entry = seen[0][0]
    assert entry["target"] == "SALES.RAW" and entry["digest"] == found["digest"]
    assert entry["changes"] == [["create", "view", "V_ORDERS"]]


def test_a_failure_partway_says_what_ran_failed_and_did_not_run(tmp_path):
    folder = project(tmp_path, {"1.sql": TABLE, "2.sql": VIEW, "3.sql": "CREATE VIEW v_two AS SELECT 2;"})
    fake = FakeClient(fail="CREATE VIEW v_orders")
    found = plan(folder, fake)
    result = deploy(folder, fake, found["digest"])
    assert not result["ok"]
    assert result["ran"] == [{"kind": "table", "name": "ORDERS", "action": "create"}]
    assert result["failed"]["name"] == "V_ORDERS" and "compilation error" in result["failed"]["message"]
    assert result["not_run"] == [{"kind": "view", "name": "V_TWO", "action": "create"}]
    assert "stays done" in result["message"]


def test_quoted_names_keep_their_case_and_are_escaped_in_show_and_get_ddl(tmp_path):
    folder = project(tmp_path, {"v.sql": "CREATE VIEW \"it's View\" AS SELECT 1;"})
    fake = FakeClient({("VIEWS", "it's View"): "create view \"it's View\" as select 1;"})
    found = plan(folder, fake)
    assert found["rows"][0]["name"] == "it's View" and found["rows"][0]["action"] == "unchanged"
    assert any("LIKE 'it''s View'" in s for s in fake.sent())
    assert any(s.startswith("SELECT GET_DDL('VIEW', '\"SALES\".\"RAW\".\"it''s View\"')") for s in fake.sent())


@pytest.mark.parametrize("name, ok", [("v", True), ("raw.v", True), ("sales.raw.v", True), ("other.v", False),
                                      ("other.raw.v", False), ('"raw".v', False)])
def test_a_qualified_name_must_be_the_target(name, ok):
    text = f"CREATE VIEW {name} AS SELECT 1"
    if ok:
        assert sd.parse(text, "f.sql", "SALES", "RAW").name == "V"
    else:
        with pytest.raises(sd.DeployError, match="outside the target SALES.RAW"):
            sd.parse(text, "f.sql", "SALES", "RAW")


@pytest.mark.parametrize("text, words", [
    ("SELECT 1", "isn't a CREATE statement"),
    ("CREATE TEMPORARY TABLE t (x INT)", "temporary object"),
    ("CREATE PROCEDURE p() RETURNS INT AS $$ 1 $$", "doesn't handle yet"),
    ("CREATE VIEW AS SELECT 1", "doesn't handle yet|no view name"),
    ("CREATE VIEW 'x' AS SELECT 1", "no view name"),
])
def test_statements_this_deploy_does_not_handle_are_refused_by_name(text, words):
    with pytest.raises(sd.DeployError, match=words):
        sd.parse(text, "f.sql", "SALES", "RAW")


def test_dynamic_table_and_secure_view_are_read_as_their_kind():
    dyn = sd.parse("CREATE OR REPLACE DYNAMIC TABLE d TARGET_LAG = '1 hour' WAREHOUSE = w AS SELECT 1", "f",
                   "SALES", "RAW")
    assert dyn.kind.key == "dynamic_table"
    view = sd.parse("CREATE OR REPLACE SECURE VIEW s AS SELECT 1", "f", "SALES", "RAW")
    assert view.kind.key == "view" and view.modifiers == ["SECURE"]
    assert sd._statement(view, replace=True) == "CREATE OR REPLACE SECURE VIEW s AS SELECT 1"


def test_the_folder_is_checked_before_anything_is_read(tmp_path):
    for folder in ("", "relative/path", str(tmp_path / "missing")):
        with pytest.raises(sd.DeployError, match="Pick the project folder"):
            sd.definitions(folder, "SALES", "RAW")
    with pytest.raises(sd.DeployError, match="no CREATE statements"):
        sd.definitions(project(tmp_path, {"readme.txt": "x"}), "SALES", "RAW")


def test_one_object_defined_twice_is_refused(tmp_path):
    folder = project(tmp_path, {"a.sql": VIEW, "sub/b.sql": "CREATE VIEW V_ORDERS AS SELECT 2;"})
    with pytest.raises(sd.DeployError, match=r"defined twice, in a.sql and sub/b.sql"):
        sd.definitions(folder, "SALES", "RAW")


def test_files_are_read_in_path_order_and_a_file_can_hold_several_statements(tmp_path):
    folder = project(tmp_path, {"b.sql": "CREATE VIEW b AS SELECT ';';\nCREATE VIEW c AS SELECT 3;", "a.sql": VIEW})
    found = sd.definitions(folder, "SALES", "RAW")
    assert [(d.name, d.where) for d in found] == [("V_ORDERS", "a.sql"), ("B", "b.sql (statement 1)"),
                                                   ("C", "b.sql (statement 2)")]


def test_unreadable_and_oversized_files_are_refused(tmp_path):
    (tmp_path / "bad.sql").write_bytes(b"CREATE VIEW v AS SELECT '\xff';")
    with pytest.raises(sd.DeployError, match="UTF-8"):
        sd.definitions(str(tmp_path), "SALES", "RAW")
    (tmp_path / "bad.sql").write_text("CREATE VIEW v AS SELECT 1; -- " + "x" * sd.MAX_FILE_BYTES)
    with pytest.raises(sd.DeployError, match="larger than 1 MB"):
        sd.definitions(str(tmp_path), "SALES", "RAW")
    (tmp_path / "bad.sql").write_text("CREATE VIEW v AS SELECT 'open;")
    with pytest.raises(sd.DeployError, match="unclosed quote"):
        sd.definitions(str(tmp_path), "SALES", "RAW")


def test_a_redeploy_after_a_deploy_plans_no_change(tmp_path):
    folder = project(tmp_path, {"a.sql": TABLE, "b.sql": VIEW})
    fake = FakeClient()
    assert deploy(folder, fake, plan(folder, fake)["digest"])["ok"]
    assert [r["action"] for r in plan(folder, fake)["rows"]] == ["unchanged", "unchanged"]
