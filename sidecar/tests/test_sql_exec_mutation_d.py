"""Mutation batch 882: sql_exec.py's platform runs (start_platform and the code that runs, stops and
reports them, WR-1091). Each test kills a mutant that test_platform_sql and the earlier sql_exec files
left alive. See docs/quality/mutation/batch-882.md. The runner is a stand-in; nothing reaches a network."""

from __future__ import annotations

import os
import time
from typing import Any

import pyarrow as pa
import pytest

from fabric_desktop import app_settings, sql_exec
from fabric_desktop.engines.contract import Unsupported


def limits(minutes: float = 10, by_policy: bool = False, **more: Any) -> Any:
    return lambda: {**{k: app_settings.DEFAULTS[k] for k in app_settings.SQL_RANGES}, "sql_temp_dir": "",
                    "sql_time_limit_minutes": minutes, "sql_time_limit_by_policy": by_policy, **more}


def runs_for(tmp_path: Any, **kw: Any) -> sql_exec.SqlExecutions:
    return sql_exec.SqlExecutions(tmp_path, token=lambda: "", limits=limits(**kw), command=["false"])


def wait(runs: sql_exec.SqlExecutions, run_id: str) -> dict[str, Any]:
    for _ in range(500):
        status = runs.status(run_id)
        if status["state"] not in ("queued", "running", "cancelling"):
            return status
        time.sleep(0.01)
    raise AssertionError("the run never finished")


def table_runner(table: pa.Table | None) -> Any:
    return lambda run: table


def test_a_runner_that_cant_be_called_is_refused(tmp_path: Any) -> None:
    runs = runs_for(tmp_path)
    with pytest.raises(ValueError, match="Platform queries aren't available here"):
        runs.start_platform("SELECT 1", "databricks", {}, None)  # type: ignore[arg-type]
    assert runs.recent() == []


def test_the_first_platform_run_clears_an_earlier_sessions_folders(tmp_path: Any) -> None:
    runs = runs_for(tmp_path)
    old = runs.base() / "0123456789ab"
    (old / "spill").mkdir(parents=True)
    (old / "spill" / "x.tmp").write_bytes(b"x")
    long_ago = time.time() - 30 * 24 * 3600
    for path in (old / "spill" / "x.tmp", old / "spill", old):
        os.utime(path, (long_ago, long_ago))
    status = runs.start_platform("SELECT 1", "databricks", {}, table_runner(pa.table({"v": [1]})))
    assert wait(runs, status["id"])["state"] == "completed"
    assert not old.exists()


def test_a_statement_with_no_rows_completes_with_an_empty_result(tmp_path: Any) -> None:
    runs = runs_for(tmp_path)
    status = wait(runs, runs.start_platform("SELECT 1", "snowflake", {}, table_runner(None))["id"])
    assert status["state"] == "completed" and status["rows"] == 0 and status["columns"] == []


def test_a_big_result_pages_across_its_batches(tmp_path: Any) -> None:
    n = sql_exec.LOCAL_BATCH_ROWS + 10
    runs = runs_for(tmp_path)
    status = wait(runs, runs.start_platform("SELECT 1", "databricks", {}, table_runner(pa.table({"v": list(range(n))})))["id"])
    assert status["state"] == "completed" and status["rows"] == n
    page = runs.page(status["id"], offset=sql_exec.LOCAL_BATCH_ROWS + 5, limit=3)
    assert page["rows"] == [[sql_exec.LOCAL_BATCH_ROWS + 5], [sql_exec.LOCAL_BATCH_ROWS + 6], [sql_exec.LOCAL_BATCH_ROWS + 7]]
    assert runs.page(status["id"], offset=0, limit=2)["rows"] == [[0], [1]]


def test_a_refusal_marks_the_run_refused(tmp_path: Any) -> None:
    def refuse(run: Any) -> Any:
        raise Unsupported("DROP isn't sent: this session only reads.")
    runs = runs_for(tmp_path)
    status = wait(runs, runs.start_platform("DROP TABLE t", "databricks", {}, refuse)["id"])
    assert status["state"] == "failed" and status["error_kind"] == "permission" and status["permission"] == "refused"
    assert status["error"] == "DROP isn't sent: this session only reads."


def test_a_long_warehouse_error_is_cut_at_4000_characters(tmp_path: Any) -> None:
    def boom(run: Any) -> Any:
        raise RuntimeError("x" * 5000)
    runs = runs_for(tmp_path)
    status = wait(runs, runs.start_platform("SELECT 1", "databricks", {}, boom)["id"])
    assert status["state"] == "failed" and status["error"] == "x" * 4000


def test_no_time_limit_sets_no_timer(tmp_path: Any) -> None:
    runs = runs_for(tmp_path, minutes=0)
    status = wait(runs, runs.start_platform("SELECT 1", "databricks", {}, table_runner(pa.table({"v": [1]})))["id"])
    assert status["state"] == "completed" and status["time_limit_minutes"] == 0
    assert runs._runs[status["id"]].timer is None


def _slow(run: Any) -> Any:
    for _ in range(500):
        if run.stop_reason:
            return None
        time.sleep(0.01)
    return pa.table({"v": [1]})


@pytest.mark.parametrize(("by_policy", "words"), [(False, "Settings › SQL"), (True, "your organization's time limit")])
def test_the_time_limit_says_where_it_came_from(tmp_path: Any, by_policy: bool, words: str) -> None:
    runs = runs_for(tmp_path, minutes=0.003, by_policy=by_policy)  # about 0.18 s
    status = wait(runs, runs.start_platform("SELECT 1", "databricks", {}, _slow)["id"])
    assert status["state"] == "timed_out" and status["error_kind"] == "timeout"
    run = runs._runs[status["id"]]
    assert run.time_limit_s == pytest.approx(0.18) and run.time_limit_from == ("policy" if by_policy else "sql")
    assert words in status["error"] and "0.003 minutes" in status["error"]


def test_a_run_keeps_its_runner_and_session_out_of_its_repr(tmp_path: Any) -> None:
    run = sql_exec.Execution(id="0123456789ab", query="SELECT 1", dialect="databricks", lakehouse={}, allow=("read_only",),
                             folder=tmp_path, target="platform", runner=lambda r: None)
    run.session = "a-session-object"
    assert " runner=" not in repr(run) and " session=" not in repr(run) and "a-session-object" not in repr(run)


def test_a_platform_runs_folder_is_swept_by_a_later_session(tmp_path: Any) -> None:
    first = runs_for(tmp_path)
    done = wait(first, first.start_platform("SELECT 1", "databricks", {}, table_runner(pa.table({"v": [1]})))["id"])
    folder = first._runs[done["id"]].folder
    assert folder.is_dir() and len(folder.name) == 12
    long_ago = time.time() - 30 * 24 * 3600
    for path in [*folder.rglob("*"), folder]:
        os.utime(path, (long_ago, long_ago))
    later = runs_for(tmp_path)  # the app opened again
    wait(later, later.start_platform("SELECT 2", "databricks", {}, table_runner(pa.table({"v": [2]})))["id"])
    assert not folder.exists()


def test_a_platform_runs_thread_never_keeps_the_app_open(tmp_path: Any) -> None:
    import threading
    seen: list[bool] = []

    def runner(run: Any) -> Any:
        seen.append(threading.current_thread().daemon)
        return pa.table({"v": [1]})
    runs = runs_for(tmp_path)
    assert wait(runs, runs.start_platform("SELECT 1", "databricks", {}, runner)["id"])["state"] == "completed"
    assert seen == [True]
