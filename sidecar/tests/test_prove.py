"""Prove this notebook (stage 2): controlled runs on this PC and in Fabric, verified and recorded.

The Fabric side is exercised by running the notebook exactly as it is published for a proof (the
shim, the proof runtime cell, the user's cells, the closing cell) in a separate Python process,
against the same local folders, with a stand-in for Fabric's notebookutils. That proves the code
Fabric would run; it doesn't prove Fabric itself (the job scheduler, the /lakehouse/default mount).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import polars as pl
import pyarrow as pa
import pytest
from deltalake import DeltaTable, write_deltalake

from fabric_desktop import lakehouse, proof, prove_service, verify
from fabric_desktop.notebook import Kernel
from fabric_desktop.proof_runtime import ProofRuntime, ReadOnlyTable
from fabric_desktop.receipts import receipt_id
from fabric_desktop.server import handle
from fabric_desktop.service import Service

LAKEHOUSE = {"workspace_id": "ws", "workspace_name": "Data", "lakehouse_id": "lh", "name": "LH_Proof"}

FAKE_NOTEBOOKUTILS = '''
class _Credentials:
    @staticmethod
    def getToken(audience):
        return "t"
credentials = _Credentials()
'''


class LocalTables:
    """The lakehouse's Tables/ folder on disk (schema-enabled): versions of every table."""

    def __init__(self, root: Path):
        self.root = root

    def versions(self):
        out = {}
        for d in sorted(self.root.glob("*/*")):
            if (d / "_delta_log").exists():
                out[f"{d.parent.name}.{d.name}"] = DeltaTable(str(d)).version()
        return out


class FakeFiles:
    """lakehouse.local_path's download, from the lakehouse folder on disk."""
    root: Path

    def __init__(self, token):
        pass

    def download(self, ws, lh, rel, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.root / rel, dest)
        return dest


class FakeAuth:
    def storage_token(self):
        return "t"

    def fabric_token(self):
        return "t"

    def signed_in_user(self):
        return "someone@contoso.com"

    def signed_in_tenant(self):
        return "tenant-1"


class FakeFabric:
    """Publishing saves the notebook; running it runs the published code in another process."""

    def __init__(self, svc, before_run=None, env=None, status="Completed"):
        self.svc, self.before_run, self.env, self.status = svc, before_run, env or {}, status
        self.saved: list[tuple[str, dict]] = []
        self.ran = None

    def save_notebook(self, ws, name, ipynb):
        self.saved.append((name, json.loads(ipynb)))
        return {"id": "nb-proof", "displayName": name}

    def get_lakehouse(self, ws, lh):
        return {"properties": {"defaultSchema": "dbo"}}

    def run_item_job(self, ws, item, job, execution_data=None):
        if self.before_run:
            self.before_run()
        name, nb = self.saved[-1]
        self.execution_data = execution_data
        self.ran = run_published(with_parameters(nb, (execution_data or {}).get("parameters")),
                                 self.svc.lh_root, self.svc.tmp, self.env)
        return "job1"

    def job_instance(self, ws, item, job):
        status = self.status if self.ran.returncode == 0 else "Failed"
        return {"status": status, "startTimeUtc": "2026-10-16T10:00:00Z", "endTimeUtc": "2026-10-16T10:01:30Z",
                "failureReason": None if status == "Completed" else {"message": self.ran.stderr[-300:]}}

    def cancel_job(self, ws, item, job):
        pass


def with_parameters(nb: dict, parameters: dict | None) -> dict:
    """The notebook as Fabric runs it with a job's parameters: a cell setting them after the
    parameter cell."""
    if not parameters:
        return nb
    at = next(i + 1 for i, c in enumerate(nb["cells"]) if "parameters" in c.get("metadata", {}).get("tags", []))
    cell = {"cell_type": "code", "metadata": {}, "source": [f"{k} = {v['value']!r}\n" for k, v in parameters.items()]}
    return nb | {"cells": nb["cells"][:at] + [cell] + nb["cells"][at:]}


def run_published(nb: dict, lh_root: Path, tmp: Path, env: dict) -> subprocess.CompletedProcess:
    """Run a published notebook's code cells in order, as Fabric's Python notebook would."""
    fake = tmp / "fake_fabric"
    fake.mkdir(exist_ok=True)
    (fake / "notebookutils.py").write_text(FAKE_NOTEBOOKUTILS, encoding="utf-8")
    code = "\n\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")
    # Fabric's lakehouse is abfss://... with a mount at /lakehouse/default; here both are the folder.
    code, n = re.subn(r"^_fabric_desktop_module\((.*)\)$",
                      lambda m: f"_fabric_desktop_module({m.group(1)}, root={str(lh_root)!r}, mount={str(lh_root)!r})",
                      code, flags=re.M)
    assert n == 1, "the shim's call wasn't found"
    script = tmp / "published.py"
    script.write_text(code, encoding="utf-8")
    environ = dict(os.environ, PYTHONPATH=str(fake), **env)
    out = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, env=environ, cwd=tmp, timeout=300)
    return out


# A Python with pyspark and delta-spark, to stand in for Fabric's Spark (opt-in: Spark and its
# Delta jars are a large download, so CI doesn't run it).
SPARK_PYTHON = os.environ.get("FD_SPARK_PYTHON")
SPARK_PRELUDE = """
import pyspark
from delta import configure_spark_with_delta_pip
_builder = (pyspark.sql.SparkSession.builder.master("local[1]").config("spark.ui.enabled", "false")
            .config("spark.sql.shuffle.partitions", "1")
            .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
            .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog"))
spark = configure_spark_with_delta_pip(_builder).getOrCreate()

def display(df):
    df.show()
"""


def run_published_spark(nb: dict, lh_root: Path, tmp: Path, env: dict) -> subprocess.CompletedProcess:
    """Run a published Spark notebook's code cells in order with a real local Spark and Delta.

    Its catalog has no lakehouse tables, so a name the proof didn't point at a path fails the run."""
    fake = tmp / "fake_fabric"
    fake.mkdir(exist_ok=True)
    (fake / "notebookutils.py").write_text(FAKE_NOTEBOOKUTILS, encoding="utf-8")
    code = "\n\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")
    code, n = re.subn(r"^_fd_spark_where = .*$", f"_fd_spark_where = ({str(lh_root)!r}, {str(lh_root)!r})", code, flags=re.M)
    assert n == 1, "the proof's Spark cell wasn't found"
    code = re.sub(r"^_fabric_desktop_module\((.*)\)$",
                  lambda m: f"_fabric_desktop_module({m.group(1)}, root={str(lh_root)!r}, mount={str(lh_root)!r})",
                  code, flags=re.M)
    script = tmp / "published_spark.py"
    script.write_text(SPARK_PRELUDE + code, encoding="utf-8")
    environ = dict(os.environ, PYTHONPATH=str(fake), PYSPARK_PYTHON=SPARK_PYTHON, **env)
    return subprocess.run([SPARK_PYTHON, str(script)], capture_output=True, text=True, env=environ, cwd=tmp, timeout=900)


class FakeSparkFabric(FakeFabric):
    def run_item_job(self, ws, item, job, execution_data=None):
        name, nb = self.saved[-1]
        self.ran = run_published_spark(nb, self.svc.lh_root, self.svc.tmp, self.env)
        return "job1"


class ProveService(Service):
    fake = None

    @property
    def auth(self):
        return FakeAuth()

    @property
    def fabric(self):
        return self.fake

    @property
    def fabric_jobs(self):
        return self.fake

    def _proof_location(self, ref):
        return str(self.lh_root), lambda: {}

    def _proof_tables(self, ref):
        return LocalTables(self.lh_root / "Tables")

    def _proof_read_file(self, ref, rel):
        p = self.lh_root / rel
        return p.read_bytes() if p.exists() else None

    def _proof_delete_folder(self, ref, rel):
        shutil.rmtree(self.lh_root / rel, ignore_errors=True)


@pytest.fixture
def svc(tmp_path, monkeypatch):
    lh_root = tmp_path / "onelake" / "lh"
    write_deltalake(str(lh_root / "Tables" / "dbo" / "orders"),
                    pa.table({"order_id": [1, 2, 3], "region": ["east", "west", "east"], "amount": [10.0, 20.5, 7.25]}))
    (lh_root / "Files" / "raw").mkdir(parents=True)
    (lh_root / "Files" / "raw" / "rates.csv").write_text("region,rate\neast,1.1\nwest,0.9\n", encoding="utf-8")
    FakeFiles.root = lh_root
    monkeypatch.setattr(lakehouse, "FileStore", FakeFiles)
    monkeypatch.setattr(prove_service, "POLL_SECONDS", 0)
    s = ProveService(root=tmp_path / "app")
    s.lh_root, s.tmp = lh_root, tmp_path
    s._schema_cache[LAKEHOUSE["lakehouse_id"]] = True
    return s


CELLS = [
    {"type": "markdown", "source": "# Order values"},
    {"type": "code", "source": "import os\nimport polars as pl\nfrom fabric_desktop import lakehouse"},
    {"type": "code", "source": "orders = lakehouse.read_table('dbo.orders')\nrates = lakehouse.read_csv('Files/raw/rates.csv')"},
    {"type": "code", "source": (
        "drift = 1e-12 if os.environ.get('FD_FAKE_FABRIC_DRIFT') else 0.0\n"
        "out = orders.join(rates, on='region').with_columns((pl.col('amount') * pl.col('rate') + drift).alias('value'))\n"
        "if os.environ.get('FD_FAKE_FABRIC_WRONG'):\n"
        "    out = out.with_columns(pl.when(pl.col('order_id') == 2).then(0.0).otherwise(pl.col('value')).alias('value'))\n"
        "lakehouse.write_table(out, 'dbo.order_values')")},
    {"type": "code", "source": "lakehouse.write_table(orders.head(2), 'dbo.orders', mode='append')\n"
                               "print(lakehouse.read_table('dbo.orders').height)"},
]


def payload(cells=CELLS, **extra):
    return {"name": "Order values", "cells": cells, "lakehouse_ref": LAKEHOUSE, "compute": "default",
            "workspace": None} | extra


def call(svc, method, **params):
    out = handle(svc, json.dumps({"id": 1, "method": method, "params": params}))
    assert "error" not in out, out["error"]
    return out["result"]


def run_cell(svc, code, **params):
    """Run a cell over the RPC the way the app does, start_cell then poll_cell, and return its result."""
    call(svc, "start_cell", code=code, **params)
    notebook = {"notebook": params["notebook"]} if "notebook" in params else {}
    version, deadline = -1, time.monotonic() + 600
    while time.monotonic() < deadline:
        # Passing the last version makes poll_cell wait (up to 2 s) for news instead of answering at once.
        out = call(svc, "poll_cell", version=version, wait=2, **notebook)
        if out["status"] != "running":
            return call(svc, "poll_cell", version=-1, **notebook)  # -1: all of the finished cell's outputs
        version = out["version"]
    raise AssertionError("the cell didn't finish")


def wait(svc, pid, seconds=240):
    """Wait for the proof to end. ``seconds`` only guards against a hang (the per-test limit is 300 s): a proof
    runs two Python processes, which took 4 s here but 63 s on a busy Windows runner."""
    for _ in range(seconds * 20):
        status = call(svc, "prove_status", id=pid)
        if status["state"] not in prove_service.RUNNING:
            # A finished proof already has its scorecard and receipt: the state changes last.
            assert status["receipt_id"] and status["scorecard"], status
            return status
        time.sleep(0.05)
    raise AssertionError("the proof didn't finish")


def shared_version(svc, table="orders"):
    return DeltaTable(str(svc.lh_root / "Tables" / "dbo" / table)).version()


# ---- end to end


def test_a_proof_runs_both_sides_from_pinned_inputs_without_touching_shared_tables(svc):
    svc.fake = FakeFabric(svc)
    before = shared_version(svc)
    started = call(svc, "prove_start", **payload())
    out = wait(svc, started["id"])
    assert svc.fake.ran.returncode == 0, svc.fake.ran.stderr
    assert out["state"] == "done", out["message"]
    assert out["verdict"]["verdict"] == "same", out["verdict"]
    # The lakehouse's tables are exactly as they were; the outputs are in the proof's folder.
    assert shared_version(svc) == before and not (svc.lh_root / "Tables" / "dbo" / "order_values").exists()
    assert out["shared"] == {"changed": [], "unchanged": True}
    proof_dir = svc.lh_root / "Files" / "_fabric_desktop" / "proofs" / out["id"]
    assert (proof_dir / "pc" / "tables" / "dbo" / "order_values" / "_delta_log").exists()
    assert (proof_dir / "fabric" / "tables" / "dbo" / "order_values" / "_delta_log").exists()
    # Every row compared; the append started from the pinned table on both sides (3 + 2 rows).
    by = {t["table"]: t for t in out["tables"]}
    assert set(by) == {"dbo.order_values", "dbo.orders"}
    assert by["dbo.orders"]["result"] == "match" and by["dbo.orders"]["pc"]["rows"] == 5
    assert by["dbo.order_values"]["level"] == "complete" and by["dbo.order_values"]["pc"]["rows"] == 3
    # Inputs: same table versions and the same file content on both sides.
    assert out["inputs"]["tables"] == out["inputs"]["tables_fabric"] == [{"name": "dbo.orders", "version": 0}]
    assert out["inputs"]["files"][0]["path"] == "Files/raw/rates.csv"
    assert out["inputs"]["files"][0]["sha256"] == out["inputs"]["files_fabric"][0]["sha256"]
    assert out["inputs"]["equivalent"] is True
    # Both environments recorded; Fabric's packages remembered for the dependency check.
    assert out["environment"]["fabric"]["packages"]["polars"] and out["environment"]["pc"]["python"]
    env = svc.notebook_environment(**payload())
    assert next(m for m in env["modules"] if m["module"] == "polars")["fabric"]["status"] == "observed"
    # Measured on this PC; Fabric times from the job; cost an estimate with its assumptions.
    assert out["pc"]["cpu_seconds"] is not None and out["pc"]["seconds"] > 0
    assert out["fabric"]["job_seconds"] == 90 and out["fabric"]["run_seconds"] is not None
    card = out["scorecard"]
    assert card["cost"]["fabric"]["kind"] == "estimated" and card["cost"]["fabric"]["assumptions"]
    # FinOps classification: the same measurements Optimize > Cost and savings uses.
    fm, pm = card["cost"]["fabric"]["measurement"], card["cost"]["pc"]["measurement"]
    assert card["cost"]["fabric"]["classification"] == fm["classification"] == "estimated"
    assert fm["value"] == card["cost"]["fabric"]["cu_seconds"] and fm["run_id"] == out["fabric"]["job_id"]
    assert pm["classification"] == "measured" and pm["value"] == 0 and card["cost"]["pc"]["kind"] == "not available"
    assert card["resources"]["fabric"]["kind"] == "not available"
    assert card["correctness"] == {"verdict": "same", "text": out["verdict"]["text"], "tables": 2, "matched": 2,
                                   "levels": {"complete": 2}}
    # The PC's cell output shows as usual.
    assert out["pc"]["cells"]["4"]["outputs"][0]["text"].strip() == "5"
    # The published notebook was a separate item; the user's own notebook file has no proof cells.
    name, published = svc.fake.saved[-1]
    assert name == "Order values_proof"
    sources = ["".join(c["source"]) for c in published["cells"]]
    assert sources[0].startswith("# Fabric Desktop setup") and "Fabric Desktop proof" in sources[1]
    assert not any("Fabric Desktop proof" in c["source"] for c in svc.notebooks.load("Order values")["cells"])
    # A valid receipt that names the code, inputs, environments and outputs.
    receipt = call(svc, "receipt_get", id=out["receipt_id"])["receipt"]
    assert receipt_id(receipt) == out["receipt_id"]
    assert receipt["kind"] == "proof" and receipt["verification"]["verdict"] == "same"
    assert receipt["identity"] == {"user": "someone@contoso.com", "tenant": "tenant-1"}
    assert [c["id"] for c in receipt["notebook"]["code"]["cells"]] == \
        [c["cell_id"] for c in svc.notebooks.load("Order values")["cells"]]
    assert call(svc, "prove_list", name="Order values")[0]["id"] == out["id"]


SPARK_CELLS = [
    {"type": "markdown", "source": "# Order changes"},
    {"type": "code", "source": (
        "changes = spark.createDataFrame([(2, 'west', 99.0), (4, 'north', 5.5)], 'order_id long, region string, amount double')\n"
        "changes.createOrReplaceTempView('changes')")},
    {"type": "code", "source": (
        "spark.sql(\"\"\"MERGE INTO dbo.orders AS t USING changes AS s ON t.order_id = s.order_id\n"
        "WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *\"\"\")")},
    {"type": "code", "source": "%%sql\nUPDATE dbo.orders SET amount = amount * 2 WHERE region = 'east'"},
    {"type": "code", "source": "spark.sql(\"DELETE FROM LH_Proof.dbo.orders WHERE order_id = 3\")"},
    {"type": "code", "source": (
        "totals = spark.sql('SELECT region, sum(amount) AS total, count(*) AS n FROM dbo.orders GROUP BY region')\n"
        "totals.write.mode('overwrite').saveAsTable('dbo.region_totals')\n"
        "print(spark.table('dbo.region_totals').count())")},
    {"type": "code", "source": (
        "from delta.tables import DeltaTable\n"
        "regions = DeltaTable.forName(spark, 'dbo.regions').toDF()\n"
        "assert spark.catalog.tableExists('dbo.region_totals')\n"
        "print(regions.join(spark.read.format('delta').load('Tables/dbo/regions'), 'region').count())")},
]


@pytest.mark.skipif(not SPARK_PYTHON, reason="set FD_SPARK_PYTHON to a Python with pyspark and delta-spark")
def test_a_spark_merge_update_and_delete_proof_compares_this_pc_with_spark(svc):
    """PB-015 criterion 4 with Fabric faked: the published copy runs on a real Spark with Delta."""
    svc.fake = FakeSparkFabric(svc)
    write_deltalake(str(svc.lh_root / "Tables" / "dbo" / "regions"), pa.table({"region": ["east", "west", "north"]}))
    before = shared_version(svc)
    started = call(svc, "prove_start", **payload(cells=SPARK_CELLS, name="Order changes"))
    status = wait(svc, started["id"], 900)  # Spark starts slowly
    ran = svc.fake.ran
    assert status["state"] == "done", (status["message"], status["pc"].get("cells"), ran.stdout[-3000:], ran.stderr[-3000:])
    assert status["fabric"]["engine"] == "spark" and status["fabric"]["status"] == "ok"
    # The copy Fabric runs: every %%sql cell is a spark.sql call the proof sees, and Spark is bound first.
    published = svc.fake.saved[-1][1]
    codes = ["".join(c["source"]) for c in published["cells"] if c["cell_type"] == "code"]
    assert not any(c.lstrip().startswith("%%sql") for c in codes) and "_fd_smod.bind(" in codes[0]
    rows = {t["table"]: t for t in status["tables"]}
    assert set(rows) == {"dbo.orders", "dbo.region_totals"}  # dbo.regions was only opened, on both sides
    assert all(r["result"] == "match" for r in rows.values()), rows
    assert status["verdict"]["verdict"] == "same" and status["shared"]["unchanged"]
    assert shared_version(svc) == before and shared_version(svc, "regions") == 0 and not (svc.lh_root / "Tables" / "dbo" / "region_totals").exists()
    out = pl.from_arrow(DeltaTable(str(svc.lh_root / f"Files/_fabric_desktop/proofs/{started['id']}/fabric/tables/dbo/orders"))
                        .to_pyarrow_table()).sort("order_id")
    assert out.to_dicts() == [{"order_id": 1, "region": "east", "amount": 20.0},
                              {"order_id": 2, "region": "west", "amount": 99.0},
                              {"order_id": 4, "region": "north", "amount": 5.5}]


def test_a_matching_proof_earns_proof_forged_once(svc):
    svc.fake = FakeFabric(svc)
    out = wait(svc, call(svc, "prove_start", **payload())["id"])
    assert out["verdict"]["verdict"] == "same", out
    assert out["earned"] == [{"id": "proof-forged", "name": "Proof Forged", "xp": 150, "first": True}]
    row = call(svc, "profile_get")["evidence"][0]
    assert row["type"] == "prove.match" and row["ref"]["id"] == out["receipt_id"]


def test_both_runs_use_the_parameters_bar_values(svc):
    # With the code's own factor (1) on this PC and the bar's (3) in Fabric, the results would differ.
    cells = [dict(c) for c in CELLS]
    cells.insert(2, {"type": "code", "source": "factor = 1", "meta": {"tags": ["parameters"]}})
    cells[4] = cells[4] | {"source": cells[4]["source"].replace("pl.col('rate')", "pl.col('rate') * factor")}
    cells = [c | {"cell_id": f"c{i}"} for i, c in enumerate(cells)]
    svc.fake = FakeFabric(svc)
    call(svc, "save_notebook", name="Order values", cells=cells, lakehouse_ref=LAKEHOUSE)
    call(svc, "notebook_inputs_set", name="Order values", cells=cells, values={"parameters": {"factor": "3"}})
    out = wait(svc, call(svc, "prove_start", **payload(cells))["id"])
    assert out["verdict"]["verdict"] == "same", out
    assert svc.fake.execution_data == {"parameters": {"factor": {"value": 3, "type": "int"}}}
    assert out["parameters"] == {"factor": {"value": 3, "type": "int"}} and "_suffixes" not in out
    assert call(svc, "receipt_get", id=out["receipt_id"])["receipt"]["notebook"]["parameters"] == out["parameters"]
    # A value the bar shows in red stops the proof before either run starts.
    call(svc, "notebook_inputs_set", name="Order values", cells=cells, values={"parameters": {"factor": "three"}})
    refused = handle(svc, json.dumps({"id": 1, "method": "prove_start", "params": payload(cells)}))
    assert "Type a whole number" in refused["error"]


def test_tiny_floating_point_drift_passes_the_default_tolerance(svc):
    svc.fake = FakeFabric(svc, env={"FD_FAKE_FABRIC_DRIFT": "1"})
    out = wait(svc, call(svc, "prove_start", **payload())["id"])
    assert out["verdict"]["verdict"] == "same", out
    exact = call(svc, "prove_verify", id=out["id"], table="dbo.order_values", rules={"keys": ["order_id"], "rel": 0})
    assert exact["result"] == "differs" and exact["column_diffs"]["value"]["rows"] == 3


def test_a_wrong_value_is_found_by_key_with_both_values(svc):
    svc.fake = FakeFabric(svc, env={"FD_FAKE_FABRIC_WRONG": "1"})
    rules = {"tables": {"dbo.order_values": {"keys": ["order_id"]}}}
    out = wait(svc, call(svc, "prove_start", **payload(rules=rules))["id"])
    assert out["verdict"]["verdict"] == "differs" and out["verdict"]["text"] == "Results differ in 1 of 2 tables."
    t = next(t for t in out["tables"] if t["table"] == "dbo.order_values")
    assert t["method"] == "keyed" and t["counts"] == {"only_pc": 0, "only_fabric": 0, "changed": 1}
    assert t["examples"] == [{"key": {"order_id": 2}, "status": "changed",
                              "columns": {"value": {"pc": pytest.approx(18.45), "fabric": 0.0}}}]
    assert t["column_diffs"]["value"]["max_abs"] == pytest.approx(18.45)
    # Ignoring the column makes it match; saved as its own receipt pointing at the proof's.
    again = call(svc, "prove_verify", id=out["id"], table="dbo.order_values",
                 rules={"keys": ["order_id"], "ignore": ["value"]}, save=True)
    assert again["result"] == "match"
    saved = call(svc, "receipt_get", id=again["receipt_id"])["receipt"]
    assert saved["kind"] == "verification" and saved["proof"]["receipt"] == out["receipt_id"]


def test_a_write_to_an_input_during_the_proof_makes_it_inconclusive(svc):
    def other_writer():
        write_deltalake(str(svc.lh_root / "Tables" / "dbo" / "orders"),
                        pa.table({"order_id": [9], "region": ["east"], "amount": [1.0]}), mode="append")
    svc.fake = FakeFabric(svc, before_run=other_writer)
    out = wait(svc, call(svc, "prove_start", **payload())["id"])
    assert out["verdict"]["verdict"] == "inconclusive" and "dbo.orders" in out["verdict"]["text"]
    assert out["shared"]["changed"] == ["dbo.orders"]
    # Pinned: Fabric still read version 0, so the outputs themselves agree.
    assert out["inputs"]["tables_fabric"] == [{"name": "dbo.orders", "version": 0}]
    assert all(t["result"] == "match" for t in out["tables"])


def test_a_file_changed_between_the_runs_makes_it_inconclusive(svc):
    def change_file():
        (svc.lh_root / "Files" / "raw" / "rates.csv").write_text("region,rate\neast,2\nwest,0.9\n", encoding="utf-8")
    svc.fake = FakeFabric(svc, before_run=change_file)
    out = wait(svc, call(svc, "prove_start", **payload())["id"])
    assert out["verdict"]["verdict"] == "inconclusive" and "Files/raw/rates.csv" in out["verdict"]["text"]
    assert out["inputs"]["equivalent"] is False


def test_a_failing_cell_on_this_pc_is_reported_and_still_gets_a_receipt(svc):
    svc.fake = FakeFabric(svc)
    cells = CELLS[:3] + [{"type": "code", "source": "1 / 0"}]
    out = wait(svc, call(svc, "prove_start", **payload(cells))["id"])
    assert out["pc"]["status"] == "failed" and out["pc"]["failed_cell"] == 4
    assert out["fabric"]["status"] == "failed" and "log_problem" in out["fabric"]
    assert out["verdict"]["verdict"] == "failed"
    assert call(svc, "receipt_get", id=out["receipt_id"])["receipt"]["runs"]["pc"]["status"] == "failed"


def test_cancel_during_the_pc_run(svc):
    svc.fake = FakeFabric(svc)
    cells = CELLS[:2] + [{"type": "code", "source": "import time\nfor _ in range(400):\n    time.sleep(0.05)"}] + CELLS[3:]
    started = call(svc, "prove_start", **payload(cells))
    for _ in range(200):
        if call(svc, "prove_status", id=started["id"])["pc"].get("cell") == 2:
            break
        time.sleep(0.05)
    assert call(svc, "prove_cancel", id=started["id"]) == {"cancelled": True}
    out = wait(svc, started["id"])
    assert out["state"] == "cancelled" and svc.fake.saved == []
    assert lakehouse.proof is None  # the engine's lakehouse module is back to normal
    assert out["receipt_id"]


def test_cancel_that_lands_while_a_cell_is_starting_stops_it(svc, monkeypatch):
    # Windows CI: Cancel landed after the proof moved to the next cell but before that cell's
    # thread ran, and interrupt failed on the thread's missing id (TypeError), or found the last
    # cell already done and the long cell then ran to its end.
    # The patch goes in before the proof starts: patched after, the proof's thread could reach the
    # long cell first (Windows CI, #728), so nothing cancelled it and it ran to its end.
    # The proof's thread can also reach the long cell before prove_start has returned its id (#748),
    # so the patch waits for the id rather than reading it straight away.
    svc.fake = FakeFabric(svc)
    cells = CELLS[:2] + [{"type": "code", "source": "import time\nfor _ in range(400):\n    time.sleep(0.05)"}] + CELLS[3:]
    start, started, cancelled, has_id = Kernel.start, {}, [], threading.Event()

    def cancel_first(self, code, *args, **kwargs):
        if "range(400)" in code:
            assert has_id.wait(10), "prove_start never returned"
            cancelled.append(call(svc, "prove_cancel", id=started["id"]))
        return start(self, code, *args, **kwargs)

    monkeypatch.setattr(Kernel, "start", cancel_first)
    began = time.monotonic()
    started.update(call(svc, "prove_start", **payload(cells)))
    has_id.set()
    out = wait(svc, started["id"])
    assert cancelled == [{"cancelled": True}]
    # wall clock: waits on the kernel
    assert out["state"] == "cancelled" and time.monotonic() - began < 15, out["pc"]  # the cell alone takes 20 s
    assert out["pc"]["cells"]["2"]["status"] != "ok" and svc.fake.saved == []


def test_interrupt_waits_for_a_cell_thread_that_hasnt_started_yet():
    import threading
    k = Kernel()
    answers = []

    class SlowStart(threading.Thread):
        def start(self):
            if self.name.startswith("cell-"):  # interrupt arrives between the thread's creation and its start
                threading.Thread(target=lambda: answers.append(k.interrupt())).start()
                time.sleep(0.3)
            super().start()

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(threading, "Thread", SlowStart)
        k.start("import time\nfor _ in range(400):\n    time.sleep(0.05)")
    deadline = time.monotonic() + 10
    while not answers and time.monotonic() < deadline:
        time.sleep(0.05)
    assert answers == [{"interrupted": True, "stopped": True}]
    assert k.poll(-1, 0.0)["status"] == "cancelled"



def test_interrupt_before_the_cell_reaches_its_handlers_still_cancels_it():
    # Windows CI: the interrupt was raised as soon as the thread had an id, which can be before
    # _execute's handlers. The thread then died there, the run never finished and Prove waited on it.
    import threading
    k = Kernel()
    execute, entered = Kernel._execute, threading.Event()

    def late(self, *args, **kwargs):
        entered.set()
        time.sleep(0.5)  # the thread runs, but isn't in _execute yet
        return execute(self, *args, **kwargs)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Kernel, "_execute", late)
        k.start("import time\nfor _ in range(400):\n    time.sleep(0.05)")
        assert entered.wait(5)
        assert k.interrupt() == {"interrupted": True, "stopped": True}
        snap = k.poll(-1, 0.0)
        assert snap["status"] == "cancelled" and any("Cancelled" in o.get("text", "") for o in snap["outputs"])
    assert k.run("x = 1")["status"] == "ok"  # the kernel takes the next cell


def test_interrupt_while_a_cell_is_finishing_lets_it_finish(monkeypatch):
    # An interrupt raised in _execute's finally (before run.finish) would end the thread with the run
    # never finished, the same hang as an interrupt before its handlers.
    import threading
    from fabric_desktop import notebook
    k = Kernel()
    finish, entered = notebook._Run.finish, threading.Event()

    def slow_finish(self, status):
        entered.set()
        time.sleep(0.5)  # in the finally: Cancel must not raise here
        return finish(self, status)

    monkeypatch.setattr(notebook._Run, "finish", slow_finish)
    k.start("x = 1")
    assert entered.wait(5)
    assert k.interrupt() == {"interrupted": True, "stopped": True}
    assert k.poll(-1, 0.0)["status"] == "ok"


def test_interrupt_is_sent_while_holding_the_cancel_lock(monkeypatch):
    # Sent after the lock was released, the cell could disarm in between and get the interrupt in its finally.
    import ctypes
    from fabric_desktop import notebook
    k = Kernel()
    k.start("import time\nfor _ in range(400):\n    time.sleep(0.05)")
    run = k._current
    deadline = time.monotonic() + 5
    while not run.armed and time.monotonic() < deadline:
        time.sleep(0.01)
    send, held = ctypes.pythonapi.PyThreadState_SetAsyncExc, []

    def recording(ident, exc):
        held.append(run.cancel_lock.locked())
        return send(ident, exc)

    monkeypatch.setattr(notebook.ctypes.pythonapi, "PyThreadState_SetAsyncExc", recording)
    assert k.interrupt() == {"interrupted": True, "stopped": True}
    # Usually one send; another only if the first was lost (see the tests below). Each under the lock.
    assert held and all(held) and k.poll(-1, 0.0)["status"] == "cancelled"


def _armed_cell(k, code="import time\nfor _ in range(400):\n    time.sleep(0.05)"):
    k.start(code)
    run = k._current
    deadline = time.monotonic() + 30
    while not run.armed and time.monotonic() < deadline:
        time.sleep(0.01)
    assert run.armed
    return run


def test_an_interrupt_that_is_lost_is_sent_again(monkeypatch):
    # Python drops an exception raised in a callback, such as a weakref's that garbage collection runs on
    # the cell's thread ("Exception ignored in ... KeyboardInterrupt"), so the cell ran on and Cancel
    # didn't stop it. Seen once in a loaded full-suite run.
    from fabric_desktop import notebook
    k = Kernel()
    run = _armed_cell(k)
    send, sends = notebook.ctypes.pythonapi.PyThreadState_SetAsyncExc, []

    def lose_the_first(ident, exc):
        sends.append(run.cancel_lock.locked())
        return 1 if len(sends) == 1 else send(ident, exc)

    monkeypatch.setattr(notebook.ctypes.pythonapi, "PyThreadState_SetAsyncExc", lose_the_first)
    assert k.interrupt() == {"interrupted": True, "stopped": True}
    assert sends == [True, True]
    snap = k.poll(-1, 0.0)
    assert snap["status"] == "cancelled" and any("Cancelled" in o.get("text", "") for o in snap["outputs"])


def test_no_interrupt_is_sent_once_the_cell_has_disarmed(monkeypatch):
    # Every send is lost here, and the cell finishes on its own while Cancel waits; its finish is slowed
    # so the time between disarming and being done is long. A send then would raise in the cell's
    # finally and skip run.finish, so none may come once it has disarmed.
    from fabric_desktop import notebook
    k = Kernel()
    finish = notebook._Run.finish

    def slow_finish(self, status):
        time.sleep(1.0)
        return finish(self, status)

    run = _armed_cell(k, "import time\nfor _ in range(10):\n    time.sleep(0.05)")
    armed_at_send = []
    monkeypatch.setattr(notebook._Run, "finish", slow_finish)
    monkeypatch.setattr(notebook.ctypes.pythonapi, "PyThreadState_SetAsyncExc",
                        lambda ident, exc: armed_at_send.append(run.armed) or 1)
    assert k.interrupt() == {"interrupted": True, "stopped": True}
    assert armed_at_send and all(armed_at_send), armed_at_send
    assert k.poll(-1, 0.0)["status"] == "ok"


def test_an_interrupt_the_cell_caught_is_not_sent_again(monkeypatch):
    # Once the cell has its interrupt, it may take a while to wind down (here, adding its output slowly):
    # a second interrupt then would land in that handling.
    from fabric_desktop import notebook
    k = Kernel()
    run = _armed_cell(k)
    send, sends = notebook.ctypes.pythonapi.PyThreadState_SetAsyncExc, []
    add = run.add

    def slow_add(item):
        if "Cancelled" in item.get("text", ""):
            time.sleep(1.2)
        return add(item)

    def recording(ident, exc):
        sends.append(exc)
        return send(ident, exc)

    monkeypatch.setattr(run, "add", slow_add)
    monkeypatch.setattr(notebook.ctypes.pythonapi, "PyThreadState_SetAsyncExc", recording)
    assert k.interrupt() == {"interrupted": True, "stopped": True}
    assert len(sends) == 1
    assert k.poll(-1, 0.0)["status"] == "cancelled"


def test_a_cancel_caught_by_a_watch_counts_as_caught():
    # A watch that Cancel stops reports the rest as skipped; Cancel mustn't send another into that.
    k = Kernel()
    k.start("x = 1", watches=["[__import__('time').sleep(0.05) for _ in range(600)]", "x"])
    run = k._current
    time.sleep(0.5)  # "x = 1" is done; the first watch is sleeping
    assert run.armed and not run.done.is_set()
    assert k.interrupt() == {"interrupted": True, "stopped": True}
    assert run.interrupted and [w.get("skipped") for w in run.watches] == [True, True]


def test_a_cell_that_catches_cancel_itself_is_sent_it_again(monkeypatch):
    # Code in the cell that catches KeyboardInterrupt and carries on would otherwise run on after Cancel.
    k = Kernel()
    _armed_cell(k, "import time\ntry:\n    inside = True\n    for _ in range(400):\n        time.sleep(0.05)\n"
                   "except KeyboardInterrupt:\n    caught = True\n"
                   "for _ in range(400):\n    time.sleep(0.05)")
    # Armed is before the cell's own code runs: wait until it is inside its try, so the first interrupt
    # lands where the cell catches it (Windows CI sent it before the cell got there).
    deadline = time.monotonic() + 30
    while not k.namespace.get("inside") and time.monotonic() < deadline:
        time.sleep(0.01)
    assert k.namespace.get("inside")
    assert k.interrupt() == {"interrupted": True, "stopped": True}
    snap = k.poll(-1, 0.0)
    assert snap["status"] == "cancelled" and k.namespace.get("caught") is True

def test_the_kernel_refuses_cells_while_a_proof_runs_and_one_proof_at_a_time(svc):
    svc.fake = FakeFabric(svc)
    cells = CELLS[:2] + [{"type": "code", "source": "import time\ntime.sleep(1.5)"}]
    started = call(svc, "prove_start", **payload(cells))
    out = handle(svc, json.dumps({"id": 1, "method": "start_cell", "params": {"code": "1"}}))
    assert "proof is running" in out["error"]
    out = handle(svc, json.dumps({"id": 1, "method": "prove_start", "params": payload(cells)}))
    assert "already running" in out["error"]
    wait(svc, started["id"])


def test_delete_outputs_removes_the_proof_folder_only(svc):
    svc.fake = FakeFabric(svc)
    out = wait(svc, call(svc, "prove_start", **payload())["id"])
    folder = svc.lh_root / "Files" / "_fabric_desktop" / "proofs" / out["id"]
    assert folder.exists()
    call(svc, "prove_delete_outputs", id=out["id"])
    assert not folder.exists() and (svc.lh_root / "Tables" / "dbo" / "orders").exists()
    assert call(svc, "prove_status", id=out["id"])["outputs_deleted_at"]


def test_proof_records_saved_at_once_from_two_threads_all_land(svc):
    """A proof's own thread saves its record as it ends while a request (Delete outputs) may save too.
    On Windows, two writers of one fixed temporary file failed with PermissionError (seen in CI)."""
    import threading
    errors, start = [], threading.Barrier(8)

    def save(n):
        start.wait()
        try:
            for i in range(25):
                svc._proof_save({"id": f"p{n}-{i}", "state": "done", "pc": {}})
        except Exception as exc:  # noqa: BLE001 - collected for the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=save, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert errors == []
    assert len(svc._proofs_saved()) == 200, "every save kept the rows the others wrote (the newest 200)"


# ---- what can be proven


def test_check_blocks_what_a_proof_cant_contain():
    base = CELLS[:2]
    spark = proof.check(base + [{"type": "code", "source": "df = spark.read.table('dbo.x')"}], LAKEHOUSE)
    assert spark["ok"] and spark["engine"] == "spark"  # its Fabric side runs through proof_spark
    drop = proof.check(base + [{"type": "code", "source": "spark.sql('DROP TABLE dbo.x')"}], LAKEHOUSE)
    assert "drops" in drop["blockers"][0]["text"] and drop["blockers"][0]["cell"] == 3
    direct = proof.check(base + [{"type": "code", "cell_id": "c9", "source": "from deltalake import DeltaTable\nt = DeltaTable('abfss://x')"}], LAKEHOUSE)
    assert direct["blockers"][0]["cell_id"] == "c9" and direct["blockers"][0]["line"] == 2
    fs = proof.check(base + [{"type": "code", "source": "notebookutils.fs.put('Files/x', 'y')"}], LAKEHOUSE)
    assert "notebookutils.fs" in fs["blockers"][0]["text"]
    sql = proof.check(base + [{"type": "code", "source": "%%sql\nCREATE TABLE t AS SELECT 1"}], LAKEHOUSE)
    assert "SQL that creates or changes" in sql["blockers"][0]["text"]
    assert not proof.check(base, None)["ok"]
    assert "doesn't use" in proof.check([{"type": "code", "source": "x = 1"}], LAKEHOUSE)["blockers"][0]["text"]


def test_check_warns_about_what_it_cant_contain_or_repeat():
    out = proof.check(CELLS[:2] + [
        {"type": "code", "source": "import requests\nrequests.post('https://example.com', json={})"},
        {"type": "code", "source": "import datetime\nstamp = datetime.datetime.now()"},
        {"type": "code", "source": "open('notes.txt', 'w').write('x')"},
        {"type": "code", "source": "notebookutils.credentials.getSecret('https://kv', 'pw')"}], LAKEHOUSE)
    texts = [w["text"] for w in out["warnings"]]
    assert out["ok"] and any("network" in t for t in texts) and any("clock" in t for t in texts)
    assert any("files on the machine" in t for t in texts) and "credentials" in out["notes"][0]["text"]


def test_bad_rules_are_refused_before_anything_runs(svc):
    svc.fake = FakeFabric(svc)
    out = handle(svc, json.dumps({"id": 1, "method": "prove_start", "params": payload(rules={"default": {"tolerance": 1}})}))
    assert "Unknown comparison rule" in out["error"] and svc.fake.saved == []


def test_a_proof_uses_the_repository_location_without_saving_it_into_the_notebook(svc):
    # A notebook in a notebooks repository with no lakehouse of its own (publishPayload's location_ref).
    svc.fake = FakeFabric(svc)
    given = payload(lakehouse_ref=None, location_ref=LAKEHOUSE)
    assert call(svc, "prove_check", **given)["check"]["ok"]
    out = wait(svc, call(svc, "prove_start", **given)["id"])
    assert out["state"] == "done", out["message"]
    assert out["lakehouse"]["lakehouse_id"] == LAKEHOUSE["lakehouse_id"]
    assert svc.notebooks.load("Order values").get("lakehouse") is None  # it keeps following the environment


def test_prove_check_describes_the_plan(svc):
    plan = call(svc, "prove_check", **payload())
    assert plan["check"]["ok"] and "Order values_proof" in plan["plan"]["fabric"]
    assert any(m["module"] == "polars" for m in plan["environment"]["modules"])


# ---- the runtime's rules


def test_pinned_tables_are_read_only_and_unknown_tables_dont_exist(tmp_path):
    write_deltalake(str(tmp_path / "Tables" / "dbo" / "t"), pa.table({"a": [1]}))
    rt = ProofRuntime({"id": "p1", "pins": {"dbo.t": 0}}, "pc").bind(tmp_path)
    try:
        t = rt.open("dbo", "T", lambda uri, v: DeltaTable(uri, version=v))
        assert isinstance(t, ReadOnlyTable) and t.to_pyarrow_table().num_rows == 1
        with pytest.raises(PermissionError, match="doesn't change shared tables"):
            t.delete()
        with pytest.raises(LookupError, match="didn't exist when this proof started"):
            rt.read_location("dbo", "new_table")
        assert rt.log["reads"] == {"dbo.t": 0} and rt.log["seeded"][0] == "random"
    finally:
        rt.restore()


def test_the_lakehouse_module_follows_the_proof_only_off_the_rpc_thread(svc, monkeypatch):
    svc._attach(LAKEHOUSE)
    rt = ProofRuntime({"id": "p2", "pins": {"dbo.orders": 0}}, "pc").bind(svc.lh_root)
    lakehouse.proof = rt
    try:
        # The app's own requests (previews) run on the main thread and see the real lakehouse.
        monkeypatch.setattr(lakehouse, "open_table", lakehouse.open_table)
        assert lakehouse._proof() is None
        monkeypatch.setattr(lakehouse, "proof_exempt_thread", None)
        lakehouse.write_table(pl.DataFrame({"x": [1]}), "dbo.scratch")
        assert (svc.lh_root / "Files" / "_fabric_desktop" / "proofs" / "p2" / "pc" / "tables" / "dbo" / "scratch").exists()
        assert not (svc.lh_root / "Tables" / "dbo" / "scratch").exists()
        assert lakehouse.read_table("dbo.scratch")["x"].to_list() == [1]
    finally:
        lakehouse.proof = None
        rt.restore()


@pytest.mark.parametrize("rules", [{}, {"keys": ["k"]}, {"limit_rows": 1}], ids=["whole rows", "keyed", "checksum"])
def test_whole_numbers_on_one_side_and_decimals_on_the_other_compare_as_numbers(rules):
    pc = pa.table({"k": [1, 2], "n": pa.array([1, 2], pa.int64())})
    out = verify.compare(pc, pa.table({"k": [1, 2], "n": [1.0, 2.0]}), rules)
    assert out["result"] == "match" and out["columns"]["widened"] == ["n (integer vs number)"]
    assert any("compared as numbers" in x for x in out["limitations"]), "the person sees the types differ"
    assert verify.compare(pc, pa.table({"k": [1, 2], "n": [1.0, 2.5]}), rules)["result"] == "differs"
    assert verify.compare(pc, pa.table({"k": [1, 2], "n": ["1", "2"]}), rules)["result"] == "differs"


@pytest.mark.parametrize("keys", [[], ["k"]], ids=["whole rows", "keyed"])
def test_with_no_tolerance_decimals_are_compared_exactly_not_as_doubles(keys):
    # Both values are the same DOUBLE, so rel 0 called them equal: a complete "match" that wasn't.
    from decimal import Decimal as D
    pc = pa.table({"k": [1, 2, 3], "n": pa.array([D("12345678901234567.0000000001"), D("1.5"), D("15")], pa.decimal128(38, 10))})
    fabric = pa.table({"k": [1, 2, 3], "n": pa.array([D("12345678901234567.0000000002"), D("1.50"), D("15")], pa.decimal128(30, 12))})
    out = verify.compare(pc, fabric, {"keys": keys, "rel": 0})
    assert out["result"] == "differs" and out["level"] == "complete", out
    if keys:
        assert out["counts"]["changed"] == 1 and out["examples"][0]["key"] == {"k": 1}
        # The difference is below what a DOUBLE shows, so no "largest 0" is reported for it.
        assert out["column_diffs"]["n"] == {"rows": 1}
    else:
        assert out["counts"] == {"only_pc": 1, "only_fabric": 1}
    # The default tolerance still allows it, and 1.5 = 1.50, 15 = 15.0 and an integer = its decimal exactly.
    assert verify.compare(pc, fabric, {"keys": keys})["result"] == "match"
    whole = pa.table({"k": [1, 2], "n": pa.array([12345678901234567, 15], pa.int64())})
    dec = pa.table({"k": [1, 2], "n": pa.array([D("12345678901234567.00"), D("15.0")], pa.decimal128(20, 2))})
    assert verify.compare(whole, dec, {"keys": keys, "rel": 0})["result"] == "match"
    off = pa.table({"k": [1, 2], "n": pa.array([D("12345678901234567.01"), D("15.0")], pa.decimal128(20, 2))})
    assert verify.compare(whole, off, {"keys": keys, "rel": 0})["result"] == "differs"


def test_keys_of_different_types_are_matched_as_text_instead_of_failing():
    # DuckDB refused to COALESCE a text key with a number key, so the comparison failed outright.
    out = verify.compare(pa.table({"k": ["1", "2"], "v": [1, 2]}), pa.table({"k": [1, 3], "v": [1, 2]}), {"keys": ["k"]})
    assert out["result"] == "differs" and out["columns"]["types"] == ["k (string vs integer)"]
    assert out["counts"] == {"only_pc": 1, "only_fabric": 1, "changed": 0}
    assert [e["key"] for e in out["examples"]] == [{"k": "2"}, {"k": "3"}]


@pytest.mark.parametrize("given, says", [
    ({"examples": -1}, "examples is a whole number"), ({"limit_rows": "abc"}, "limit_rows is a whole number"),
    ({"limit_rows": True}, "limit_rows is a whole number"), ({"abs": "abc"}, "abs is a number"),
    ({"rel": float("nan")}, "rel is a number 0 or more"), ({"rel": -1}, "rel is a number 0 or more"),
    ({"keys": [1]}, "keys is a list of column names"), ({"ignore": {"a": 1}}, "ignore is a list of column names"),
    ({"columns": [1]}, "columns gives tolerances per column"), ({"columns": {"a": {"tol": 1}}}, "The tolerance for a is abs"),
    ({"columns": {"a": {"abs": -1}}}, "abs for a is a number 0 or more"), (["k"], "Comparison rules are a set"),
])
def test_bad_rules_are_refused_with_a_message_not_a_database_error(given, says):
    with pytest.raises(ValueError, match=says):
        verify.rules(given)
    with pytest.raises(ValueError, match="offset is a whole number"):
        verify.compare(pa.table({"k": [1]}), pa.table({"k": [1]}), None, offset=-1)


def test_rules_given_as_text_or_one_name_are_read_as_meant():
    r = verify.rules({"keys": "id", "ignore": " loaded_at ", "examples": "10", "limit_rows": 1e6, "abs": "0.01",
                      "columns": {"amount": {"rel": "1e-6"}}})
    assert (r["keys"], r["ignore"], r["examples"], r["limit_rows"], r["abs"]) == (["id"], ["loaded_at"], 10, 1_000_000, 0.01)
    assert r["columns"] == {"amount": {"rel": 1e-6}} and verify.DEFAULTS["columns"] == {}


NAN, INF = float("nan"), float("inf")


@pytest.mark.parametrize("rules", [{}, {"keys": ["k"]}, {"limit_rows": 1}], ids=["whole rows", "keyed", "checksum"])
@pytest.mark.parametrize("pc,fabric,result", [
    ([1.0], [NAN], "differs"), ([1], [NAN], "differs"), ([1], [INF], "differs"), ([1.0], [-INF], "differs"),
    ([INF], [-INF], "differs"), ([0], [None], "differs"), ([None], [0.0], "differs"),
    ([NAN], [NAN], "match"), ([INF], [INF], "match"), ([None], [None], "match"), ([0], [-0.0], "match")])
def test_nan_infinity_and_null_are_never_within_a_tolerance(rules, pc, fabric, result):
    a = pa.table({"k": [1], "n": pa.array(pc, pa.int64() if isinstance(pc[0], int) else pa.float64())})
    assert verify.compare(a, pa.table({"k": [1], "n": pa.array(fabric, pa.float64())}), rules)["result"] == result


def test_verify_whole_rows_counts_duplicates_and_reports_levels():
    a = pa.table({"k": [1, 1, 2], "v": [1.0, 1.0, 2.0]})
    b = pa.table({"k": [1, 2, 2], "v": [1.0, 2.0, 2.0]})
    out = verify.compare(a, b)
    assert out["method"] == "whole rows" and out["counts"] == {"only_pc": 1, "only_fabric": 1}
    keyed = verify.compare(a, b, {"keys": ["k"]})
    assert keyed["method"] == "whole rows" and keyed["duplicates"] == {"pc": 1, "fabric": 1}
    big = verify.compare(a, a, {"limit_rows": 2})
    assert big["level"] == "fingerprint" and big["result"] == "match" and big["limitations"]
    schema = verify.compare(pa.table({"k": [1]}), pa.table({"k": [1], "extra": [2]}))
    assert schema["result"] == "differs" and schema["columns"]["only_fabric"] == ["extra"]
    ts = verify.compare(pa.table({"t": pa.array([1_000_000_123], pa.timestamp("us"))}),
                        pa.table({"t": pa.array([1_000_000_999], pa.timestamp("us"))}), {"timestamps": "ms"})
    assert ts["result"] == "match"


def test_a_proof_uses_its_own_notebooks_kernel_not_the_open_one(svc):
    # A kernel per notebook (as with notebooks in their own process), in the engine to keep it quick.
    svc.sessions.in_process, svc.sessions._make = True, lambda _process: Kernel()
    svc.sessions.active = "Other"
    other = svc.sessions.kernel("Other")
    other.run("y = 1")
    svc.fake = FakeFabric(svc)
    cells = CELLS[:2] + [{"type": "code", "source": "import time\nfor _ in range(400):\n    time.sleep(0.05)"}] + CELLS[3:]
    started = call(svc, "prove_start", **payload(cells))
    for _ in range(200):
        if call(svc, "prove_status", id=started["id"])["pc"].get("cell") == 2:
            break
        time.sleep(0.05)
    assert call(svc, "prove_cancel", id=started["id"]) == {"cancelled": True}
    assert wait(svc, started["id"])["state"] == "cancelled"
    assert svc.sessions.kernel("Order values").notebook_name == "Order values"
    assert other.run("print(y)")["outputs"][0]["text"] == "1\n"  # the open notebook kept its variables
