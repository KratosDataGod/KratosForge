"""PB-152 (WR-1144): the SQL page's Profile tab for a run on a Databricks or Snowflake warehouse, against
fakes. Read only when asked, for a run that finished, by the statement id the warehouse gave the run:
Snowflake with GET_QUERY_OPERATOR_STATS on the same warehouse, Databricks from query history (a GET)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from fabric_desktop.engines import platform_profile as pp
from tests.test_databricks_sql import FakeWorkspace, Resp
from tests.test_platform_sql import DBX_CONN, Svc, posts, sf_fake, wait
from tests.test_snowflake_objects import answer
from tests.test_snowflake_screens_rpc import CONN as SF_CONN

OP_COLUMNS = ["OPERATOR_ID", "OPERATOR_TYPE", "OPERATOR_STATISTICS", "EXECUTION_TIME_BREAKDOWN", "OPERATOR_ATTRIBUTES"]


def op(n: int, kind: str, share: float, rows: int, stats: dict[str, Any] | None = None,
       attrs: dict[str, Any] | None = None) -> list[Any]:
    return [str(n), kind, json.dumps({"output_rows": rows, **(stats or {})}),
            json.dumps({"overall_percentage": share}), json.dumps(attrs or {})]


SCAN = op(1, "TableScan", 0.62, 1204118,
          {"pruning": {"partitions_scanned": 12, "partitions_total": 340}, "io": {"bytes_scanned": 48_200_000}},
          {"table_name": "ANALYTICS.SALES.ORDERS"})
STEPS = answer(OP_COLUMNS, [op(0, "Result", 0.08, 4), SCAN, op(2, "Aggregate", 0.21, 4, attrs={"grouping_keys": ["REGION"]}),
                            op(3, "Sort", 0.09, 4)])


def sf_run(tmp_path: Any, profile_reply: Any = STEPS) -> tuple[Svc, Any, str]:
    fake = sf_fake()
    fake.replies["SELECT operator_id"] = profile_reply
    svc = Svc(tmp_path, SF_CONN, sf=fake)
    out = svc.platform_sql_start("profile:team:analytics", "SELECT REGION, REVENUE FROM SALES.RAW.ORDERS", confirmed=True)
    assert wait(svc, out["run"]["id"])["state"] == "completed"
    return svc, fake, out["run"]["id"]


def test_snowflake_reads_operator_stats_on_the_same_warehouse_only_when_asked(tmp_path: Any) -> None:
    svc, fake, run_id = sf_run(tmp_path)
    run_handle = svc.sql_runs._runs[run_id].platform["statement"]
    assert run_handle and not any("GET_QUERY_OPERATOR_STATS" in s for s in fake.statements()), "nothing read before the tab opens"
    out = svc.platform_sql_profile(run_id, confirmed=True)
    asked = [c["body"] for c in fake.calls if c["method"] == "POST" and "GET_QUERY_OPERATOR_STATS" in c["body"]["statement"]]
    assert len(asked) == 1 and f"GET_QUERY_OPERATOR_STATS('{run_handle}')" in asked[0]["statement"]
    assert asked[0]["warehouse"] == "DEV_WH" and asked[0]["role"] == "ANALYST"
    assert out["ok"] and out["platform"] == "snowflake" and out["statement"] == run_handle
    assert [s["name"] for s in out["steps"]] == ["TableScan ANALYTICS.SALES.ORDERS", "Aggregate", "Sort", "Result"], "most time first"
    assert [s["share"] for s in out["steps"]] == [62, 21, 9, 8]
    assert out["steps"][0]["note"] == "12 of 340 partitions read (96% pruned)" and out["steps"][0]["rows"] == 1204118
    assert out["steps"][1]["note"] == "REGION"
    tiles = {t["label"]: t for t in out["tiles"]}
    assert tiles["Bytes scanned"]["bytes"] == 48_200_000 and tiles["Partitions read"]["text"] == "12 of 340"
    assert tiles["Spilled"]["text"] == "None" and tiles["Total"]["seconds"] is not None
    assert out["source"].startswith("Read with GET_QUERY_OPERATOR_STATS, one more SELECT on DEV_WH")
    assert out["link"] == f"https://app.snowflake.com/myorg/myaccount/#/compute/history/queries/{run_handle}/detail"


def test_snowflake_shares_given_as_percents_are_kept(tmp_path: Any) -> None:
    svc, _, run_id = sf_run(tmp_path, answer(OP_COLUMNS, [op(1, "TableScan", 70, 10), op(0, "Result", 30, 10)]))
    assert [s["share"] for s in svc.platform_sql_profile(run_id, confirmed=True)["steps"]] == [70, 30]


def test_snowflake_with_no_steps_says_the_result_cache_may_have_answered(tmp_path: Any) -> None:
    svc, _, run_id = sf_run(tmp_path, answer(OP_COLUMNS, []))
    out = svc.platform_sql_profile(run_id, confirmed=True)
    assert not out["ok"] and out["error"].startswith("No profile for this run.") and "result cache" in out["error"]


def test_snowflake_role_that_cant_read_the_profile_is_told_what_it_needs(tmp_path: Any) -> None:
    svc, _, run_id = sf_run(tmp_path, {"refused": "Insufficient privileges to operate on query"})
    out = svc.platform_sql_profile(run_id, confirmed=True)
    assert not out["ok"]
    assert out["error"] == ("Role ANALYST can't read this query's profile. To see it, the role needs MONITOR on DEV_WH "
                            "or must own the query. Ask your Snowflake admin. The results are unaffected.")


def test_a_policy_that_now_forbids_remote_compute_reads_nothing(tmp_path: Any) -> None:
    svc, fake, run_id = sf_run(tmp_path)
    svc.policy = {"remote_compute": "never"}
    before = len(fake.calls)
    out = svc.platform_sql_profile(run_id, confirmed=True)
    assert not out["ok"] and out.get("refused") and len(fake.calls) == before
    ws = HistoryWorkspace({"s1": METRICS})
    svc, run_id = dbx_run(tmp_path / "dbx", ws)
    svc.policy = {"remote_compute": "never"}
    out = svc.platform_sql_profile(run_id, confirmed=True)
    assert not out["ok"] and out.get("refused") and not [c for c in ws.calls if c[1] == "/api/2.0/sql/history/queries"]


def test_snowflake_reads_nothing_until_read_profile_is_clicked(tmp_path: Any) -> None:
    # The SELECT can resume a suspended warehouse: the run's own go-ahead doesn't cover it.
    svc, fake, run_id = sf_run(tmp_path)
    before = len(fake.calls)
    out = svc.platform_sql_profile(run_id)
    assert out == {"run": run_id, "platform": "snowflake", "ok": False, "needs_confirm": True, "warehouse": "DEV_WH"}
    assert len(fake.calls) == before
    svc.policy = {"remote_compute": "policy", "allowed_remote_engines": ["snowflake-sql"]}
    assert svc.platform_sql_profile(run_id)["ok"], "a policy that allows the engine needs no click"


class HistoryWorkspace(FakeWorkspace):
    """FakeWorkspace that also answers query history, listing ``history`` (statement id -> metrics)."""

    def __init__(self, history: dict[str, Any] | None = None, refuse_history: int = 0, **kw: Any) -> None:
        super().__init__(**kw)
        self.history, self.refuse_history = history, refuse_history

    def request(self, method, url, headers=None, timeout=None, json=None, params=None):
        if url.endswith("/api/2.0/sql/history/queries"):
            self.calls.append((method, "/api/2.0/sql/history/queries", headers, json, params))
            if self.refuse_history:
                return Resp(self.refuse_history, {"error_code": "PERMISSION_DENIED", "message": "no CAN VIEW"})
            listed = self.history if self.history is not None else {}
            sid = (params or {}).get("filter_by.statement_ids")
            return Resp(200, {"res": [{"query_id": sid, "metrics": listed[sid]}] if sid in listed else []})
        return super().request(method, url, headers=headers, timeout=timeout, json=json, params=params)


METRICS = {"total_time_ms": 2400, "compilation_time_ms": 300, "execution_time_ms": 2100, "rows_read_count": 1204118,
           "read_bytes": 51_000_000, "read_files_count": 14, "pruned_files_count": 212, "spill_to_disk_bytes": 0,
           "photon_total_time_ms": 980, "task_total_time_ms": 1000, "result_from_cache": False}


def dbx_run(tmp_path: Any, ws: HistoryWorkspace) -> tuple[Svc, str]:
    svc = Svc(tmp_path, DBX_CONN, ws=ws)
    out = svc.platform_sql_start("profile:team:dev", "SELECT id, name FROM main.sales.orders", confirmed=True)
    assert wait(svc, out["run"]["id"])["state"] == "completed"
    return svc, out["run"]["id"]


def test_databricks_reads_query_history_with_a_get_and_no_statement(tmp_path: Any) -> None:
    ws = HistoryWorkspace({"s1": METRICS})
    svc, run_id = dbx_run(tmp_path, ws)
    assert not [c for c in ws.calls if c[1] == "/api/2.0/sql/history/queries"], "nothing read before the tab opens"
    out = svc.platform_sql_profile(run_id)
    history = [c for c in ws.calls if c[1] == "/api/2.0/sql/history/queries"]
    assert [c[0] for c in history] == ["GET"] and history[0][4]["filter_by.statement_ids"] == "s1"
    assert history[0][4]["include_metrics"] == "true"
    assert posts(ws) == ["SELECT id, name FROM main.sales.orders"], "no statement sent for the profile"
    assert out["ok"] and out["platform"] == "databricks" and out["steps"] == []
    tiles = {t["label"]: t for t in out["tiles"]}
    assert tiles["Total"]["seconds"] == 2.4 and tiles["Optimizing"]["seconds"] == 0.3 and tiles["Executing"]["seconds"] == 2.1
    assert tiles["Rows read"]["count"] == 1204118 and tiles["Bytes read"]["bytes"] == 51_000_000
    facts = {f["label"]: f for f in out["facts"]}
    assert facts["Files read"]["text"] == "14 (pruned 212)" and facts["Spilled to disk"]["text"] == "None"
    assert facts["Photon"]["text"] == "98% of task time" and facts["From result cache"]["text"] == "No"
    assert out["source"] == "Read from Databricks query history (a GET request that uses no compute)"
    assert out["link"] == "https://adb-1234567890123456.7.azuredatabricks.net/sql/history?queryId=s1"


def test_databricks_query_not_listed_yet_says_try_again(tmp_path: Any) -> None:
    svc, run_id = dbx_run(tmp_path, HistoryWorkspace({}))
    out = svc.platform_sql_profile(run_id)
    assert not out["ok"] and out["error"].endswith("can take a few seconds to show up. Try again.")


def test_databricks_history_refused_says_what_the_sign_in_needs(tmp_path: Any) -> None:
    svc, run_id = dbx_run(tmp_path, HistoryWorkspace(refuse_history=403))
    out = svc.platform_sql_profile(run_id)
    assert not out["ok"] and "CAN VIEW on the SQL warehouse" in out["error"] and "unaffected" in out["error"]


def test_only_a_finished_platform_run_with_a_statement_has_a_profile(tmp_path: Any) -> None:
    svc, run_id = dbx_run(tmp_path, HistoryWorkspace({"s1": METRICS}))
    run = svc.sql_runs._runs[run_id]
    run.platform["statement"] = ""
    with pytest.raises(ValueError, match="no statement id"):
        svc.platform_sql_profile(run_id)
    run.platform["statement"], run.state = "s1", "failed"
    with pytest.raises(ValueError, match="finished"):
        svc.platform_sql_profile(run_id)
    run.state, run.target = "completed", "lakehouse"
    with pytest.raises(ValueError, match="Databricks or Snowflake"):
        svc.platform_sql_profile(run_id)


@pytest.mark.parametrize("bad", ["s1'); DROP TABLE t; --", "a/b", "", "x" * 65, "-lead", "s1?x=1"])
def test_only_letters_digits_and_hyphens_ever_reach_the_sql_or_the_address(bad: str) -> None:
    with pytest.raises(ValueError):
        pp.checked_id(bad)


def test_the_answer_holds_no_token_and_no_query_text(tmp_path: Any) -> None:
    svc, _, run_id = sf_run(tmp_path)
    text = json.dumps(svc.platform_sql_profile(run_id))
    assert "SALES.RAW.ORDERS" not in text and "REVENUE" not in text
