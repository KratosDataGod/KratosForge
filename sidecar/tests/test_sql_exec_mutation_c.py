"""Mutation batch 748, a re-score of sql_exec.py (batches 263 and 538): the mutants its other tests leave
alive. See docs/quality/mutation/batch-748.md."""

from __future__ import annotations

import pytest

from fabric_desktop import sql_exec


def test_an_export_cancelled_once_its_rows_are_written_is_stopped_not_completed(tmp_path):
    out = tmp_path / "result.csv"
    out.write_bytes(b"")  # the empty file that reserved the name
    partial = tmp_path / "result.csv.partial"
    partial.write_bytes(b"a\n1\n")
    export = sql_exec.Export(id="e1", execution="r1", format="csv", path=out)
    export.cancel.set()
    with pytest.raises(sql_exec._Stopped):
        sql_exec.SqlExecutions._done(export, partial)
    assert export.state == "running"
    assert out.read_bytes() == b""


def test_an_export_not_cancelled_takes_the_finished_file(tmp_path):
    out = tmp_path / "result.csv"
    out.write_bytes(b"")
    partial = tmp_path / "result.csv.partial"
    partial.write_bytes(b"a\n1\n")
    export = sql_exec.Export(id="e1", execution="r1", format="csv", path=out)
    sql_exec.SqlExecutions._done(export, partial)
    assert export.state == "completed"
    assert out.read_bytes() == b"a\n1\n" and not partial.exists()


class _Worker:
    """A stand-in worker process: what it wrote to stdout, and its exit code."""

    def __init__(self, events: list[dict], code: int = 0):
        import io
        import json
        self.stdout = io.StringIO("".join(json.dumps(e) + "\n" for e in events))
        self.stdin = io.StringIO()
        self.code = code

    def wait(self, timeout=None):
        return self.code


def _script_run(tmp_path, manager, events, code=0, stop_reason=""):
    run = sql_exec.Execution(id="abcdef123456", query="SELECT 1; SELECT 2", dialect="spark", lakehouse={}, allow=(),
                             folder=tmp_path / "run", target="lakehouse")
    run.units = ["SELECT 1", "SELECT 2"]
    run.stop_reason = stop_reason
    manager._runs[run.id] = run
    manager._read(run, _Worker(events, code))
    return run


@pytest.fixture
def manager(tmp_path):
    from tests.test_sql_exec import limits
    m = sql_exec.SqlExecutions(tmp_path / "data", token=lambda: "x", limits=limits(),
                               downloads=lambda: tmp_path, test_lake=tmp_path / "lake")
    yield m
    m.shutdown()


def test_a_stopped_script_names_no_failed_statement(tmp_path, manager):
    run = _script_run(tmp_path, manager, [{"event": "statement", "statement": 2}], code=1, stop_reason="cancel")
    assert run.state == "cancelled"
    assert run.failed_statement == 0


def test_a_script_whose_process_stops_before_its_first_statement_names_no_failed_statement(tmp_path, manager):
    run = _script_run(tmp_path, manager, [], code=3)
    assert run.state == "failed" and run.error_kind == "engine"
    assert run.failed_statement == 0


def test_a_failed_script_names_the_statement_that_failed(tmp_path, manager):
    run = _script_run(tmp_path, manager, [{"event": "statement", "statement": 1},
                                          {"event": "error", "kind": "sql", "message": "no", "statement": 2}], code=1)
    assert run.state == "failed" and run.failed_statement == 2
    run = _script_run(tmp_path, manager, [{"event": "statement", "statement": 2}], code=3)
    assert run.failed_statement == 2


def test_a_warehouse_changes_precondition_keeps_only_the_keys_it_gives(tmp_path, monkeypatch):
    from fabric_desktop import app_settings
    from tests.test_sql_exec import limits
    real = app_settings.load()
    monkeypatch.setattr(app_settings, "load", lambda: real | {"sql_warehouse_writes": {"value": True, "source": "user"}})

    def not_found(ref):
        raise LookupError("not found")

    m = sql_exec.SqlExecutions(tmp_path / "data", token=lambda: "x", limits=limits(), downloads=lambda: tmp_path,
                               resolve_warehouse=not_found)
    try:
        status = m.start("DELETE FROM dbo.sales", dialect="tsql", target="warehouse", allow=["warehouse_write"],
                         warehouse_ref={"workspace_id": "ws", "item_id": "wh", "kind": "warehouse"}, confirm=True,
                         confirm_name="WH", precondition={"kind": "table", "schema": "dbo", "name": "sales",
                                                          "exists": False, "note": "not a key"})
        assert m._runs[status["id"]].precondition == {"kind": "table", "schema": "dbo", "name": "sales", "exists": False}
    finally:
        m.shutdown()


def test_a_finished_run_just_past_an_hours_retention_loses_its_result(tmp_path):
    import time

    from tests.test_sql_exec import limits
    m = sql_exec.SqlExecutions(tmp_path / "data", token=lambda: "x", limits=limits(sql_result_retention_hours=1),
                               downloads=lambda: tmp_path)
    try:
        runs = {}
        for name, age in (("old", 3600.5), ("new", 3599.0)):
            folder = tmp_path / name
            folder.mkdir()
            run = sql_exec.Execution(id=name, query="SELECT 1", dialect="spark", lakehouse={}, allow=(),
                                     folder=folder, target="lakehouse")
            run.state, run.ended = "completed", time.time() - age
            m._runs[name] = runs[name] = run
        m.cleanup()
        assert not (tmp_path / "old").exists()
        assert (tmp_path / "new").exists()
    finally:
        m.shutdown()


def test_a_comment_right_after_a_star_hides_what_is_inside_it():
    """``2*/* ... */``: the comment starts at its own ``/*``; the ``*/`` the star makes with it doesn't end it."""
    assert sql_exec._outside_command("SELECT 2*/* ; EXPORT DATABASE 'x' */ 3") == ""
    assert sql_exec._outside_command("SELECT 2 /* c */; EXPORT DATABASE 'x'") == "EXPORT"


def test_a_run_takes_up_to_max_statements_statements(tmp_path):
    from tests.test_sql_exec import limits
    m = sql_exec.SqlExecutions(tmp_path / "data", token=lambda: "x", limits=limits(), downloads=lambda: tmp_path)
    ref = {"workspace_id": "ws", "item_id": "wh", "kind": "warehouse"}
    try:
        n = sql_exec.MAX_STATEMENTS
        plan = m.start(None, dialect="tsql", target="warehouse", warehouse_ref=ref, dry_run=True,
                       statements=[f"SELECT {i}" for i in range(n)])
        assert len(plan["statements"]) == n
        with pytest.raises(ValueError, match=f"statements must be 1 to {n} statements"):
            m.start(None, dialect="tsql", target="warehouse", warehouse_ref=ref, dry_run=True,
                    statements=[f"SELECT {i}" for i in range(n + 1)])
    finally:
        m.shutdown()


def test_reading_goes_on_after_a_comments_end():
    """A quote just before a comment's ``*/`` is part of the comment, so the ``;`` after it ends the statement."""
    assert sql_exec._outside_command("SELECT 1 /* c'*/; EXPORT DATABASE 'x'") == "EXPORT"
