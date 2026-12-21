"""A Fabric proof copy that stops at a failing cell (WR-186): its first cell sets the notebook's IPython to save
the error to stopped.json, the PC reads it and says it; and the Spark side works on Fabric Runtime 2.0 (Spark 4),
needing sqlglot only for SQL. pyspark, delta and IPython are stand-ins, so this runs without them."""

from __future__ import annotations

import json
import sys
import types

import pytest

from fabric_desktop import proof, proof_spark, redact
from fabric_desktop import prove_service as ps
from fabric_desktop.proof_runtime import ProofRuntime
from fabric_desktop.proof_spark import ProofRefused
from test_prove_service_cov3 import CONFIG, REF, WS, Svc, _fabric, _record
from test_prove_spark import ROOT
from test_prove_spark_install import spark  # noqa: F401 - the Spark 3 stand-ins

PROOF_ID = "20261207-141445-9b7617"


class Shell:
    """IPython's part the first cell uses: set_custom_exc and InteractiveTB.structured_traceback."""

    def __init__(self, tb_fails=False):
        self.handler, self.types, self.tb_fails = None, None, tb_fails
        shell = self

        class InteractiveTB:
            @staticmethod
            def structured_traceback(etype, value, tb, tb_offset=None):
                if shell.tb_fails:
                    raise RuntimeError("no traceback formatter")
                return ["formatted", f"{etype.__name__}: {value}"]
        self.InteractiveTB = InteractiveTB

    def set_custom_exc(self, exc_tuple, handler):
        self.types, self.handler = exc_tuple, handler

    def fail(self, exc):
        try:
            raise exc
        except type(exc) as e:
            return self.handler(self, type(e), e, e.__traceback__, tb_offset=None)


def first_cell(tmp_path, monkeypatch, shell):
    """Run a Python proof's first cell with ``shell`` as get_ipython() and tmp_path as /lakehouse/default."""
    first, _ = proof.fabric_cells({"id": PROOF_ID, "pins": {}, "flat": False}, ["m"])
    bound = []
    monkeypatch.setitem(sys.modules, "fabric_desktop.lakehouse",
                        types.SimpleNamespace(_bind_proof=lambda p: bound.append(p)))
    source = first["source"].replace("/lakehouse/default/", f"{tmp_path.as_posix()}/")
    names = {"get_ipython": lambda: shell} if shell is not None else {}
    exec(compile(source, "first", "exec"), names)  # noqa: S102 - the cell under test
    assert bound, "the first cell didn't bind the proof"
    return tmp_path / "Files" / "_fabric_desktop" / "proofs" / PROOF_ID / "fabric" / proof.STOPPED_FILE


def test_a_failing_cell_saves_its_error_and_still_shows_its_traceback(tmp_path, monkeypatch):
    shell = Shell()
    stopped = first_cell(tmp_path, monkeypatch, shell)
    assert shell.types == (Exception,) and not stopped.exists()
    shown = shell.fail(ValueError("no column 'k'"))
    assert shown == ["formatted", "ValueError: no column 'k'"]
    assert json.loads(stopped.read_text(encoding="utf-8")) == {
        "proof": PROOF_ID, "side": "fabric", "error": "ValueError: no column 'k'"}


def test_a_credential_in_the_error_is_masked_before_it_is_saved(tmp_path, monkeypatch):
    shell = Shell()
    stopped = first_cell(tmp_path, monkeypatch, shell)
    shell.fail(ValueError("login failed: Authorization: Bearer abcdefghijklmnop.qrstuvwxyz0123 and "
                          "Server=x;Password=hunter2pass;"))
    error = json.loads(stopped.read_text(encoding="utf-8"))["error"]
    assert "abcdefghijklmnop" not in error and "hunter2pass" not in error and "[removed]" in error
    assert error == redact.secrets("ValueError: login failed: Authorization: Bearer abcdefghijklmnop.qrstuvwxyz0123 "
                                   "and Server=x;Password=hunter2pass;")


def test_a_long_error_keeps_its_end_and_a_missing_formatter_falls_back(tmp_path, monkeypatch):
    shell = Shell(tb_fails=True)
    stopped = first_cell(tmp_path, monkeypatch, shell)
    shown = shell.fail(RuntimeError("x" * 3000 + " the end"))
    assert shown[-1].startswith("RuntimeError: xxx") and any("Traceback" in line for line in shown)
    error = json.loads(stopped.read_text(encoding="utf-8"))["error"]
    assert len(error) == 2000 and error.endswith(" the end")


def test_an_error_that_cant_be_saved_still_shows(tmp_path, monkeypatch):
    shell = Shell()
    stopped = first_cell(tmp_path, monkeypatch, shell)
    stopped.parent.parent.mkdir(parents=True)
    stopped.parent.write_text("a file where the folder goes", encoding="utf-8")
    assert shell.fail(KeyError("k")) == ["formatted", "KeyError: 'k'"]


def test_without_ipython_the_first_cell_still_runs(tmp_path, monkeypatch):
    assert not first_cell(tmp_path, monkeypatch, None).exists()


def test_a_spark_copy_no_longer_needs_sqlglot_to_start():
    first, _ = proof.fabric_cells({"id": PROOF_ID}, ["m"], {"workspace_id": "ws", "lakehouse_id": "lh", "name": "LH"})
    assert "sqlglot" not in first["source"].split("_fd_spark_source = ")[0]
    assert first["source"].index("set_custom_exc") < first["source"].index("_fd_source = ")
    assert any("sqlglot" in x for x in proof.check([{"type": "code", "source": "spark.table('dbo.t')"}],
                                                    {"workspace_id": "ws", "lakehouse_id": "lh"})["limits"])


# ---------------------------------------------------------------- Spark 4 and sqlglot


@pytest.fixture
def spark4(monkeypatch, tmp_path):
    """Stand-in Spark 4 modules: pyspark.sql.DataFrame is abstract and pyspark.sql.classic's subclass has the
    methods, as in Fabric Runtime 2.0."""
    calls = []

    class Frame:
        def createOrReplaceTempView(self, name):  # noqa: N802 - Spark's names
            raise NotImplementedError

        def writeTo(self, table):  # noqa: N802
            raise NotImplementedError

        def mergeInto(self, table, condition):  # noqa: N802
            raise NotImplementedError

    class ClassicFrame(Frame):
        def createOrReplaceTempView(self, name):  # noqa: N802
            calls.append(("view", name))

        def writeTo(self, table):  # noqa: N802
            calls.append(("writeTo", table))

        def mergeInto(self, table, condition):  # noqa: N802
            calls.append(("mergeInto", table))

    class Plain:
        def __init__(self, *a, **k):
            pass

    for name in ("load", "save", "mode", "option", "options", "parquet", "csv", "json", "orc", "text"):
        setattr(Plain, name, lambda self, *a, **k: None)

    class Writer(Plain):
        pass

    class Catalog:
        def tableExists(self, tableName, dbName=None):  # noqa: N802, N803
            return False

    class Session:
        def sql(self, sqlQuery, args=None, **kwargs):  # noqa: N803
            calls.append(("sql", sqlQuery))

        def table(self, name):
            raise AssertionError

    def module(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, m)
    module("pyspark")
    module("pyspark.sql", DataFrame=Frame)
    module("pyspark.sql.classic")
    module("pyspark.sql.classic.dataframe", DataFrame=ClassicFrame)
    module("pyspark.sql.catalog", Catalog=Catalog)
    module("pyspark.sql.readwriter", DataFrameReader=type("Reader", (Plain,), {}), DataFrameWriter=Writer)
    module("pyspark.sql.streaming", DataStreamWriter=type("Stream", (), {}))
    monkeypatch.setitem(sys.modules, "delta.tables", None)  # no Delta Python API
    runtime = ProofRuntime({"id": "p1", "pins": {}, "flat": False}, "fabric")
    runtime.bind(ROOT, None, str(tmp_path))
    runtime.restore()
    ps_ = proof_spark.bind(runtime, Session(), "LH_Proof", True)
    return types.SimpleNamespace(ps=ps_, session=Session(), calls=calls, Frame=ClassicFrame)


def test_on_spark_4_writeto_is_refused_and_temp_views_are_tracked(spark4):
    with pytest.raises(ProofRefused, match="writeTo isn't supported"):
        spark4.Frame().writeTo("dbo.orders")
    with pytest.raises(ProofRefused, match="DataFrame.mergeInto isn't supported"):
        spark4.Frame().mergeInto("dbo.orders", "s.id = t.id")
    spark4.Frame().createOrReplaceTempView("Recent")
    assert spark4.calls == [("view", "Recent")] and "recent" in spark4.ps.views


def test_before_spark_4_there_is_no_mergeinto_to_refuse(spark):
    assert not hasattr(spark.Frame, "mergeInto")


def test_without_sqlglot_only_sql_is_refused(spark4, monkeypatch):
    monkeypatch.setitem(sys.modules, "sqlglot", None)
    with pytest.raises(ProofRefused, match="sqlglot, which this Fabric runtime doesn't have"):
        spark4.session.sql("SELECT * FROM dbo.orders")
    spark4.Frame().createOrReplaceTempView("v")  # the rest of the proof still works
    assert ("sql", "SELECT * FROM dbo.orders") not in spark4.calls


# ---------------------------------------------------------------- the PC reads it


def _stopped_run(tmp_path, monkeypatch, files):
    svc = Svc(tmp_path)
    _fabric(svc, monkeypatch, [{"status": "Failed", "failureReason": {
        "message": "System_Cancelled_Session_Statements_Failed"}}])
    read = []

    def read_file(ref, path):
        read.append(path)
        return files.get(path.rsplit("/", 1)[-1])
    monkeypatch.setattr(svc, "_proof_read_file", read_file, raising=False)
    record = _record(id=PROOF_ID)
    assert svc._proof_fabric(record, [{"type": "code", "source": "x = 1"}], REF, WS, CONFIG | {"id": PROOF_ID}, []) is None
    return record, read


def test_the_saved_error_is_what_the_result_says(tmp_path, monkeypatch):
    error = "ProofRefused: A proof reads the notebook's SQL with sqlglot, which this Fabric runtime doesn't have."
    record, read = _stopped_run(tmp_path, monkeypatch, {"stopped.json": json.dumps(
        {"proof": PROOF_ID, "side": "fabric", "error": error})})
    f = record["fabric"]
    assert read == [f"Files/_fabric_desktop/proofs/{PROOF_ID}/fabric/log.json",
                    f"Files/_fabric_desktop/proofs/{PROOF_ID}/fabric/stopped.json"]
    assert f["status"] == "failed" and f["stopped"] == error and f["log_problem"].endswith(f"The error: {error}")
    verdict = ps._verdict(record, [], [])
    assert verdict["verdict"] == "failed" and verdict["text"] == (
        "The run failed on Fabric, so the results can't be compared. In Fabric, a cell failed with: " + error)


@pytest.mark.parametrize("saved", [
    None, "not json", json.dumps(["list"]), json.dumps({"proof": "another", "error": "x"}),
    json.dumps({"proof": PROOF_ID, "error": 5}), json.dumps({"proof": PROOF_ID, "error": "  "}),
    json.dumps({"proof": PROOF_ID, "error": "x" * 70_000}), "[" * 100_000,
])
def test_a_missing_or_changed_stopped_file_keeps_the_plain_message(tmp_path, monkeypatch, saved):
    record, _ = _stopped_run(tmp_path, monkeypatch, {"stopped.json": saved})
    assert record["fabric"]["log_problem"] == "The Fabric run didn't save its log (it stops at a failing cell)."
    assert "stopped" not in record["fabric"]
    assert ps._verdict(record, [], [])["text"] == "The run failed on Fabric, so the results can't be compared."


def test_a_credential_saved_unmasked_is_masked_on_the_pc(tmp_path, monkeypatch):
    record, _ = _stopped_run(tmp_path, monkeypatch, {"stopped.json": json.dumps(
        {"proof": PROOF_ID, "error": "KeyError: token ghp_" + "a" * 36})})
    assert record["fabric"]["stopped"] == "KeyError: token [removed]"
    assert "ghp_" not in ps._verdict(record, [], [])["text"] and "ghp_" not in record["fabric"]["log_problem"]


def test_a_saved_error_is_shown_as_plain_text(tmp_path, monkeypatch):
    record, _ = _stopped_run(tmp_path, monkeypatch, {"stopped.json": json.dumps(
        {"proof": PROOF_ID, "error": "bad\x1b[31m red\u202e\nnext line"})})
    assert record["fabric"]["stopped"] == "bad [31m red \nnext line"


def test_a_stopped_file_that_cant_be_read_keeps_the_plain_message(tmp_path, monkeypatch):
    svc = Svc(tmp_path)

    def read_file(ref, path):
        if path.endswith("stopped.json"):
            raise OSError("403")
        return None
    monkeypatch.setattr(svc, "_proof_read_file", read_file, raising=False)
    assert svc._fabric_stopped(REF, PROOF_ID) is None


def test_a_log_that_couldnt_be_read_isnt_replaced_by_the_stopped_error(tmp_path, monkeypatch):
    svc = Svc(tmp_path)
    _fabric(svc, monkeypatch, [{"status": "Failed"}])

    def read_file(ref, path):
        if path.endswith("log.json"):
            raise OSError("403")
        pytest.fail("read stopped.json after the log failed to read")
    monkeypatch.setattr(svc, "_proof_read_file", read_file, raising=False)
    record = _record(id=PROOF_ID)
    svc._proof_fabric(record, [{"type": "code", "source": "x = 1"}], REF, WS, CONFIG, [])
    assert record["fabric"]["log_problem"] == "The Fabric run's log couldn't be read: 403"


def test_a_long_saved_error_is_cut_to_its_last_2000_characters(tmp_path, monkeypatch):
    record, _ = _stopped_run(tmp_path, monkeypatch, {"stopped.json": json.dumps(
        {"proof": PROOF_ID, "error": "x" * 60_000 + " the end"})})
    stopped = record["fabric"]["stopped"]
    assert len(stopped) == 2000 and stopped.endswith(" the end")


def test_the_verdict_shows_only_the_last_500_characters():
    record = _record(id=PROOF_ID, fabric={"status": "failed", "stopped": "a" * 1000 + "b" * 500})
    assert ps._verdict(record, [], [])["text"].endswith(": " + "b" * 500)


def test_a_failure_on_the_pc_only_doesnt_show_a_fabric_error():
    record = _record(id=PROOF_ID, pc={"cells": {}, "status": "failed"}, fabric={"status": "ok", "stopped": "boom"})
    assert ps._verdict(record, [], [])["text"] == "The run failed on this PC, so the results can't be compared."


def test_deeply_nested_json_within_the_size_cap_is_refused():
    assert ps._stopped_error(("[" * 60_000).encode(), PROOF_ID) is None


def test_a_credential_in_fabrics_failure_message_is_masked(tmp_path, monkeypatch):
    svc = Svc(tmp_path)
    _fabric(svc, monkeypatch, [{"status": "Failed", "failureReason": {"message": "denied: Bearer abcdefghijklmnopqrstu"}}])
    monkeypatch.setattr(svc, "_proof_read_file", lambda ref, path: None, raising=False)
    record = _record(id=PROOF_ID)
    svc._proof_fabric(record, [{"type": "code", "source": "x = 1"}], REF, WS, CONFIG, [])
    assert record["fabric"]["message"] == "denied: Bearer [removed]"


def test_masking_happens_before_the_cut_so_a_token_across_it_is_still_masked(tmp_path, monkeypatch):
    token = "ghp_" + "a" * 36
    error = "x" * 3000 + " " + token + " " + "y" * 1990
    record, _ = _stopped_run(tmp_path, monkeypatch, {"stopped.json": json.dumps({"proof": PROOF_ID, "error": error})})
    assert "aaaaaa" not in record["fabric"]["stopped"] and "[removed]" in record["fabric"]["stopped"]


# ---------------------------------------------------------------- the check before a proof (WR-820)


@pytest.mark.parametrize("cells, at", [
    ([{"type": "code", "source": "df = spark.range(3)"}], None),
    ([{"type": "code", "source": "df = spark.range(3)"}, {"type": "code", "source": "%%sql\nSELECT 1"}], 2),
    ([{"type": "code", "source": "spark.sql('SELECT 1')"}], 1),
    ([{"type": "code", "source": "x = 1  # spark.sql('SELECT 1')"}], None),
    ([{"type": "markdown", "source": "spark.sql('x')"}, {"type": "code", "source": "%sql SELECT 1"}], 2),
    ([{"type": "code", "source": "   "}, {"type": "code", "source": "spark.sql (q)"}], 2),
])
def test_the_first_cell_whose_sql_needs_sqlglot(cells, at):
    assert proof.first_sql_cell(cells) == at


def test_prove_check_warns_when_fabric_isnt_known_to_have_sqlglot(tmp_path):
    cells = [{"type": "code", "source": "df = spark.range(3)", "cell_id": "a"},
             {"type": "code", "source": "spark.sql('SELECT * FROM dbo.orders').show()", "cell_id": "b"}]
    svc = Svc(tmp_path)
    svc._checks = lambda name: {}
    svc._publish_workspace = lambda name, ref, ws: {"workspace_id": "ws-1", "workspace_name": "Dev"}
    out = svc.prove_check("nb", cells, REF)
    warned = [w for w in out["check"]["warnings"] if "sqlglot" in w["text"]]
    assert out["check"]["ok"] and len(warned) == 1 and warned[0]["cell"] == 2 and warned[0]["cell_id"] == "b"
    # Once a proof's Fabric log has shown sqlglot there, the check says nothing more.
    svc._remember_fabric_environment({"packages": {"sqlglot": "30.27.0"}, "python": "3.13"}, ["sqlglot"])
    assert not any("sqlglot" in w["text"] for w in svc.prove_check("nb", cells, REF)["check"]["warnings"])
    # A Spark notebook without SQL isn't warned, nor is a Python one with SQL.
    fresh = _with(svc, tmp_path / "c")
    assert not any("sqlglot" in w["text"] for w in fresh.prove_check("nb", cells[:1], REF)["check"]["warnings"])
    python = [{"type": "code", "source": "from fabric_desktop import lakehouse"}, {"type": "code", "source": "%%sql\nSELECT 1"}]
    assert not any("sqlglot" in w["text"] for w in fresh.prove_check("nb", python, REF)["check"]["warnings"])


def _with(svc, root):
    other = Svc(root)
    other._checks, other._publish_workspace = svc._checks, svc._publish_workspace
    return other


def test_a_spark_sql_proof_asks_its_fabric_log_for_sqlglot(tmp_path, monkeypatch):
    svc = Svc(tmp_path)
    _fabric(svc, monkeypatch, [{"status": "Completed"}])
    monkeypatch.setattr(svc, "_proof_read_file", lambda ref, path: None, raising=False)
    cells = [{"type": "code", "source": "spark.sql('SELECT 1')"}]
    record = _record(id=PROOF_ID)
    seen = []
    monkeypatch.setattr(proof, "fabric_cells", lambda config, modules, spark=None: seen.append(modules) or (
        {"type": "code", "source": "pass"}, {"type": "code", "source": "pass"}))
    svc._proof_fabric(record, cells, REF, WS, CONFIG, ["pyspark"])
    svc._proof_fabric(_record(id=PROOF_ID), [{"type": "code", "source": "spark.range(1)"}], REF, WS, CONFIG, ["pyspark"])
    assert seen == [["pyspark", "sqlglot"], ["pyspark"]]
