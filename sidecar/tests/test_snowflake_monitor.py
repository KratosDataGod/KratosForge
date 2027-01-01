"""Monitor > Snowflake > Tasks, Dynamic tables and Loads (Preview), against a fake of the documented SQL API:
the lists are one SHOW each with the role and no warehouse, every history is one SELECT on the approved
warehouse and nothing is sent without an authorization, no task or table SQL is read, and error text is
redacted before it is cut."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from fabric_desktop.engines import authorization as auth
from fabric_desktop.engines import snowflake_auth as sa
from fabric_desktop.engines import snowflake_monitor as sm
from fabric_desktop.engines import snowflake_remote as sr
from fabric_desktop.engines import snowflake_warehouse as sw
from fabric_desktop.engines.authorization import RemoteNotAuthorized
from fabric_desktop.engines.contract import Unsupported

HOST = "https://myorg-myaccount.snowflakecomputing.com"
TOKEN = "tok-" + "abc123" * 4
CONN = {"platform": "snowflake", "account": "myorg-myaccount", "user": "jdoe", "role": "ANALYST",
        "database": "SALES", "schema": "RAW", "warehouse": "DEV_WH", "credential": {"method": "pat", "secret": "env:X"}}  # pragma: allowlist secret
TARGET = "myorg-myaccount/DEV_WH"
SECRET = "CREATE USER x PASSWORD = '" + "Hunter2" + "-not-real'"


class Resp:
    def __init__(self, status: int, body: Any = None):
        self.status_code = status
        self._body = body
        self.content = b"" if body is None else json.dumps(body).encode()
        self.headers: dict[str, str] = {}

    def json(self) -> Any:
        return self._body


class Fake:
    """One answer per statement: a list of row dicts, all with the same columns."""

    def __init__(self, found: list[dict[str, Any]] | None = None, status: int = 0):
        self.found = found or []
        self.status = status
        self.calls: list[dict[str, Any]] = []

    def request(self, method: str, url: str, headers: dict[str, str], timeout: float, data: str | None = None, **_: Any):
        assert url.startswith(HOST)
        path = url[len(HOST):]
        self.calls.append({"method": method, "path": path, "body": json.loads(data) if data else None})
        if self.status:
            return Resp(self.status, {"code": "390144", "message": "Token is invalid: " + TOKEN, "sqlState": "08001"})
        if method == "POST":
            return Resp(202, {"statementHandle": "01b2-0001"})
        assert re.fullmatch(r"/api/v2/statements/[0-9a-f-]+", path), path
        cols = list(self.found[0]) if self.found else ["name"]
        return Resp(200, {"resultSetMetaData": {"rowType": [{"name": c.upper()} for c in cols], "partitionInfo": [{}]},
                          "data": [[r.get(c) for c in cols] for r in self.found], "statementHandle": "01b2-0001"})

    def submitted(self) -> list[dict[str, Any]]:
        return [c["body"] for c in self.calls if c["method"] == "POST"]


def client(fake: Fake) -> sr.Client:
    return sr.Client(sa.TokenProvider("myorg-myaccount", "pat", lambda: (TOKEN, None)), http=fake, sleep=lambda s: None)


def ok(target: str = TARGET) -> auth.RemoteAuthorization:
    return auth.confirmed(sw.SNOWFLAKE_SQL.id, target, "me")


def task(name: str, **kw: Any) -> dict[str, Any]:
    return {"created_on": "1700000000.0", "name": name, "database_name": "SALES", "schema_name": "ETL", "owner": "SYSADMIN",
            "warehouse": "LOAD_WH", "schedule": "USING CRON 0 * * * * UTC", "predecessors": "[]", "state": "started",
            "definition": "INSERT INTO t SELECT 1", "condition": None} | kw


def test_tasks_are_one_show_with_the_role_and_no_warehouse_and_never_their_sql():
    fake = Fake([task("NIGHTLY"), task("after_nightly", predecessors='[\n  "SALES.ETL.NIGHTLY"\n]', schedule=None,
                                       state="suspended", warehouse=None), task("A_FIRST", database_name="ADMIN")])
    out = sm.tasks(CONN, client(fake))
    [body] = fake.submitted()
    assert body["statement"] == "SHOW TASKS IN ACCOUNT" and body["role"] == "ANALYST"
    assert "warehouse" not in body and "database" not in body
    assert [t["name"] for t in out["items"]] == ["A_FIRST", "after_nightly", "NIGHTLY"]
    after = out["items"][1]
    assert after == {"database": "SALES", "schema": "ETL", "name": "after_nightly", "schedule": "", "state": "suspended",
                     "warehouse": "", "after": ["SALES.ETL.NIGHTLY"], "owner": "SYSADMIN"}
    assert "INSERT" not in json.dumps(out)


def test_dynamic_tables_are_one_show_with_no_warehouse_and_never_their_query():
    fake = Fake([{"name": "DAILY_REVENUE", "database_name": "SALES", "schema_name": "MART", "target_lag": "1 hour",
                  "refresh_mode": "INCREMENTAL", "scheduling_state": "RUNNING", "warehouse": "TRANSFORM_WH",
                  "data_timestamp": "1700000000.500", "rows": "1200", "owner": "SYSADMIN", "text": "SELECT secret FROM x"}])
    out = sm.dynamic_tables(CONN, client(fake))
    [body] = fake.submitted()
    assert body["statement"] == "SHOW DYNAMIC TABLES IN ACCOUNT" and "warehouse" not in body
    [t] = out["items"]
    assert t["refresh_mode"] == "Incremental" and t["scheduling_state"] == "running" and t["rows"] == 1200
    assert t["data_timestamp"] == "2023-11-14T22:13:20.500Z"
    assert "secret" not in json.dumps(out)


@pytest.mark.parametrize("read", [lambda a, c: sm.task_runs(CONN, a, c), lambda a, c: sm.refreshes(CONN, a, c),
                                  lambda a, c: sm.loads(CONN, a, "sales.raw.orders", c)])
def test_no_history_is_read_without_an_authorization_for_this_account_and_warehouse(read):
    fake = Fake()
    for wrong in (None, ok("myorg-myaccount/OTHER_WH"), ok("other-account/DEV_WH")):
        with pytest.raises(RemoteNotAuthorized):
            read(wrong, client(fake))
    assert fake.calls == []


def test_task_runs_are_one_select_on_the_approved_warehouse_with_errors_redacted():
    fake = Fake([{"name": "NIGHTLY", "database_name": "SALES", "schema_name": "ETL", "state": "FAILED", "error_code": "100038",
                  "error_message": "Numeric value 'n/a' is not recognized. " + SECRET, "scheduled_time": "1700000000.0",
                  "query_start_time": "1700000001.0", "completed_time": "1700000002.0"}])
    out = sm.task_runs(CONN, ok(), client(fake), hours=12)
    [body] = fake.submitted()
    assert body["warehouse"] == "DEV_WH" and body["database"] == "SALES" and body["role"] == "ANALYST"
    assert body["statement"].startswith("SELECT ") and "INFORMATION_SCHEMA.TASK_HISTORY(" in body["statement"]
    assert "DATEADD('hour', -12," in body["statement"] and "LEFT(error_message, 4000)" in body["statement"]
    [run] = out["runs"]
    assert run["state"] == "failed" and run["error_code"] == "100038" and run["scheduled"] == "2023-11-14T22:13:20.000Z"
    assert run["error"].startswith("Numeric value 'n/a' is not recognized.") and "Hunter2" not in run["error"]
    assert out["warehouse"] == "DEV_WH" and out["hours"] == 12


def test_refreshes_read_dynamic_table_refresh_history():
    fake = Fake([{"name": "DAILY_REVENUE", "database_name": "SALES", "schema_name": "MART", "state": "FAILED", "state_code": "UPSTREAM_FAILED",
                  "state_message": "Upstream SALES.RAW.ORDERS failed.", "data_timestamp": "1700000000", "refresh_start_time": None,
                  "refresh_end_time": None}])
    out = sm.refreshes(CONN, ok(), client(fake))
    assert "DYNAMIC_TABLE_REFRESH_HISTORY(DATA_TIMESTAMP_START => DATEADD('hour', -24," in fake.submitted()[0]["statement"]
    assert out["runs"][0]["error_code"] == "UPSTREAM_FAILED" and out["runs"][0]["started"] == ""


def test_loads_name_one_table_as_snowflake_resolves_it():
    fake = Fake([{"file_name": "s3://landing/orders/2024-01-01.csv", "last_load_time": "1700000000", "row_count": "990",
                  "row_parsed": "1000", "error_count": "10", "status": "Partially loaded",
                  "first_error_message": "Numeric value 'abc' is not recognized", "first_error_line_number": "17",
                  "first_error_column_name": '"ORDERS"["AMOUNT":3]'}])
    out = sm.loads(CONN, ok(), 'sales.raw."Order lines"', client(fake), hours=48)
    statement = fake.submitted()[0]["statement"]
    assert "COPY_HISTORY(TABLE_NAME => '\"SALES\".\"RAW\".\"Order lines\"'" in statement
    assert "DATEADD('hour', -48," in statement and statement.endswith("LIMIT 1000")
    [f] = out["files"]
    assert (f["rows"], f["parsed"], f["errors"], f["error_line"]) == (990, 1000, 10, 17)
    assert out["table"] == 'sales.raw."Order lines"'


@pytest.mark.parametrize("table", ["orders", "raw.orders", "a.b.c.d", "a.b.c; DROP TABLE x", "a.b.'c'", 'a.b."c', ""])
def test_a_table_name_that_isnt_database_schema_table_is_refused_before_anything_is_sent(table):
    fake = Fake()
    with pytest.raises(ValueError, match="DATABASE.SCHEMA.TABLE"):
        sm.loads(CONN, ok(), table, client(fake))
    assert fake.calls == []


def test_a_quote_in_a_quoted_name_stays_inside_the_literal():
    assert sm.table_literal('a.b."it""s o\'k"') == "'\"A\".\"B\".\"it\"\"s o''k\"'"


@pytest.mark.parametrize("hours", [0, sm.MAX_HOURS + 1, True, "24"])
def test_the_window_is_bounded_before_any_request(hours):
    fake = Fake()
    with pytest.raises(ValueError, match="time window"):
        sm.task_runs(CONN, ok(), client(fake), hours=hours)
    assert fake.calls == []


def test_a_connection_without_a_warehouse_or_database_says_what_to_set():
    with pytest.raises(Unsupported, match="Pick a warehouse"):
        sm.task_runs(CONN | {"warehouse": ""}, ok(), client(Fake()))
    with pytest.raises(Unsupported, match="Set a database"):
        sm.refreshes(CONN | {"database": ""}, ok(), client(Fake()))


def test_a_refused_request_never_carries_the_token():
    with pytest.raises(sr.SnowflakeError) as caught:
        sm.tasks(CONN, client(Fake(status=401)))
    assert TOKEN not in str(caught.value)


def test_the_lists_are_capped():
    fake = Fake([task(f"T{i:04d}") for i in range(sm.MAX_ITEMS + 5)])
    out = sm.tasks(CONN, client(fake))
    assert len(out["items"]) == sm.MAX_ITEMS and out["more"] is True


def test_every_statement_it_can_send_only_reads():
    for sql in (sm._TASK_RUNS, sm._REFRESHES, sm._LOADS):
        assert sql.startswith("SELECT ") and ";" not in sql
        for verb in ("EXECUTE", "ALTER", "RESUME", "SUSPEND", "INSERT", "CALL"):
            assert verb not in sql.upper(), verb
