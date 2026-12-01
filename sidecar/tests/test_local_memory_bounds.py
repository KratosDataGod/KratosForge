"""WR-152: local runs are held to the memory this PC has free and spill outside OneDrive.

Every DuckDB connection the engine opens for a local run (a local data project, the notebook's Spark
session, a metadata comparison) gets a memory_limit from free memory (free_memory.local_duckdb_mb) and a
temp_directory under known_folders.spill_folder, never DuckDB's default ``.tmp`` in the current folder.
A query bigger than the limit spills there and still gives the right answer. The metadata engine's
Polars read of landing Parquet files, which can't spill, stops by name before it starts when the files'
footers say it won't fit in free memory.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_meta import DAY1, Repo, write

from fabric_desktop import notebook as _notebook  # noqa: F401 - sets MPLBACKEND at import, before any test runs
from fabric_desktop import free_memory, known_folders, side_by_side, spark_local
from fabric_desktop.localdata import LocalData
from fabric_desktop.meta import preflight

GB = 1 << 30
# 3,000,000 distinct 32-character strings: far more than 64 MB in a hash table, so it spills.
SPILL = "SELECT count(*) AS n FROM (SELECT DISTINCT md5(i::VARCHAR) FROM range(3000000) t(i))"


@pytest.fixture
def temp(tmp_path, monkeypatch):
    """This PC's temp folder, in tmp_path."""
    folder = tmp_path / "temp"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(folder))
    return folder


# ---- the limit and the folder


def test_the_local_limit_is_half_of_three_quarters_of_what_is_free_on_a_busy_pc(monkeypatch):
    monkeypatch.setattr(side_by_side, "_memory_gb", lambda: 16.0)
    assert free_memory.local_duckdb_mb(4 * GB) == 1536  # 75% of 4 GB is 3 GB; DuckDB gets half
    assert free_memory.local_duckdb_mb(64 * GB) == int(16 * 1024 * 0.8) // 2  # an idle PC: 80% of all, halved
    assert free_memory.local_duckdb_mb(None) == int(16 * 1024 * 0.8) // 2  # free unknown: the share alone
    assert free_memory.local_duckdb_mb(1 << 20) == free_memory.MIN_MB  # almost nothing free: still a working limit


def test_spill_folders_are_in_this_pcs_temp_folder_unless_that_is_in_onedrive(temp, tmp_path, monkeypatch):
    assert known_folders.spill_folder("a", "tmp") == temp / "kratosforge-local" / "a" / "tmp"
    monkeypatch.setattr(known_folders, "in_onedrive", lambda p: Path(p) == temp)
    monkeypatch.setattr(known_folders, "local_folder", lambda: tmp_path / "home" / "KratosForge")
    assert known_folders.spill_folder("a") == tmp_path / "home" / "KratosForge" / "Temp" / "kratosforge-local" / "a"


def test_each_connection_gets_a_folder_of_its_own_and_a_killed_processs_folder_is_removed(temp):
    base = known_folders.spill_folder()
    dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True,
                          check=True)
    left = base / f"spark-{int(dead.stdout)}-0"
    left.mkdir(parents=True)
    (left / "duckdb_temp_storage-0.tmp").write_bytes(b"x" * 100)
    mine = base / f"spark-{os.getpid()}-99"
    mine.mkdir()
    other = base / f"meta-{int(dead.stdout)}-0"
    other.mkdir()
    a, b = free_memory.new_spill_folder("spark"), free_memory.new_spill_folder("spark")
    assert a != b and a.parent == b.parent == base and a.name.startswith(f"spark-{os.getpid()}-")
    assert not left.exists() and mine.exists() and other.exists()  # only its own kind, only of ended processes


def test_a_leftover_with_an_impossible_pid_or_a_check_that_fails_never_stops_a_new_folder(temp, monkeypatch):
    base = known_folders.spill_folder()
    odd = [base / "meta-99999999999999999999-1", base / f"meta-{2**32}-1", base / "meta-x-1", base / "meta-1-x"]
    for folder in odd:
        folder.mkdir(parents=True)
    assert free_memory.new_spill_folder("meta").parent == base
    assert all(folder.exists() for folder in odd)  # not a <kind>-<pid>-<n> a process can have: left alone

    from fabric_desktop import local_writes_service
    wide = base / f"meta-{2**32 - 1}-0"  # a Windows pid can be this big; os.kill on Linux can't take it
    wide.mkdir()
    assert free_memory.new_spill_folder("meta").parent == base
    # Windows checks it (no such process: removed); Linux can't (OverflowError: kept), and nothing escapes
    assert wide.exists() is (os.name != "nt")

    held = base / "meta-12345-0"
    held.mkdir()

    def refuses(pid):
        raise OSError("can't check")

    monkeypatch.setattr(local_writes_service, "pid_running", refuses)
    assert free_memory.new_spill_folder("meta").parent == base and held.exists()


@pytest.mark.parametrize("limit", ["1GB'; SET threads = 1; --", "lots", "1 GB x"])
def test_bound_refuses_a_limit_that_isnt_one(tmp_path, limit):
    import duckdb
    con = duckdb.connect()
    with pytest.raises(ValueError, match="not a memory limit"):
        free_memory.bound(con, tmp_path / "s", limit)
    con.close()


def test_bound_sets_the_limit_and_the_folder_and_makes_the_folders_parent(tmp_path, monkeypatch):
    import duckdb
    monkeypatch.setattr(free_memory, "local_duckdb_mb", lambda free: 300)
    con = duckdb.connect()
    folder = tmp_path / "a" / "it's here"
    assert free_memory.bound(con, folder) == "300MB"
    assert folder.parent.is_dir() and not folder.exists()  # DuckDB makes the last folder when it spills
    limit, where = con.execute("SELECT current_setting('memory_limit'), current_setting('temp_directory')").fetchone()
    assert where == str(folder) and limit.replace(" ", "") in ("300.0MiB", "286.1MiB")
    assert free_memory.bound(con, folder, "1GB") == "1GB"  # a limit of the caller's own wins
    con.close()


# ---- spilling: a query bigger than the limit finishes, in the spill folder, with the right answer


def test_a_query_bigger_than_the_limit_spills_to_the_folder_and_gives_the_right_answer(tmp_path, monkeypatch):
    import duckdb
    monkeypatch.setattr(free_memory, "local_duckdb_mb", lambda free: 64)
    con = duckdb.connect()
    folder = tmp_path / "spill" / "run"
    free_memory.bound(con, folder)
    con.execute("SET threads = 2")
    # A temporary table bigger than the limit is held in temp files while it lives, so its spill can be seen.
    con.execute("CREATE TEMP TABLE big AS SELECT i, md5(i::VARCHAR) AS h FROM range(2000000) t(i)")
    spilled = con.execute("SELECT path, size FROM duckdb_temporary_files()").fetchall()
    assert spilled and all(Path(p).parent == folder for p, _ in spilled), spilled
    assert sum(size for _, size in spilled) > 0
    assert con.execute("SELECT count(DISTINCT h), sum(i) FROM big").fetchone() == (2_000_000, 1_999_999_000_000)
    assert con.execute(SPILL).fetchone() == (3_000_000,)
    con.close()
    assert not folder.exists()  # DuckDB made it, so DuckDB removed it


def test_a_local_data_project_without_a_limit_of_its_own_spills_under_the_free_memory_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(free_memory, "local_duckdb_mb", lambda free: 64)
    local = LocalData(tmp_path / "app" / "local-data")
    try:
        pid = local.create("Spill")["id"]
        local.set_settings(pid, {"threads": 2})
        e = local.engine(pid)
        assert e.execute("SELECT current_setting('memory_limit') AS m")["rows"][0][0].replace(" ", "") in (
            "64.0MiB", "61.0MiB")
        assert e.execute("SELECT current_setting('temp_directory') AS t")["rows"][0][0] == str(e.project.temp_dir)
        totals = e.explain(SPILL, analyze=True)["totals"]
        assert totals["spilled_bytes"] > 0, totals
        assert e.execute(SPILL)["rows"] == [[3_000_000]]
    finally:
        local.close_all()


def test_a_projects_own_limit_still_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(free_memory, "local_duckdb_mb", lambda free: 64)
    local = LocalData(tmp_path / "app" / "local-data")
    try:
        pid = local.create("Own")["id"]
        local.set_settings(pid, {"memory_limit": "1GB"})
        got = local.engine(pid).execute("SELECT current_setting('memory_limit') AS m")["rows"][0][0]
        assert got.replace(" ", "") in ("1.0GiB", "953.6MiB")
    finally:
        local.close_all()


def test_the_spark_session_is_bounded_and_spills_outside_the_notebooks_folder(temp, monkeypatch):
    monkeypatch.setattr(free_memory, "local_duckdb_mb", lambda free: 64)
    spark = spark_local.LocalSparkSession()
    try:
        assert spark.memory_limit == "64MB"
        where = spark.conn.execute("SELECT current_setting('temp_directory')").fetchone()[0]
        assert Path(where).parent == temp / "kratosforge-local" and Path(where).name.startswith(f"spark-{os.getpid()}-")
        spark.conn.execute("SET threads = 2")
        assert spark.sql(SPILL).collect()[0][0] == 3_000_000
        spark.conn.execute("CREATE TEMP TABLE big AS SELECT i, md5(i::VARCHAR) AS h FROM range(2000000) t(i)")
        spilled = spark.conn.execute("SELECT path FROM duckdb_temporary_files()").fetchall()
        assert spilled and all(Path(p).parent == Path(where) for (p,) in spilled)
    finally:
        spark.conn.close()
    assert not Path(where).exists()


def test_a_metadata_comparison_is_bounded(temp, monkeypatch):
    import pyarrow.dataset as pads

    from fabric_desktop.meta import compare
    seen = []
    real = free_memory.bound
    monkeypatch.setattr(free_memory, "bound", lambda con, folder, limit="": seen.append(folder) or real(con, folder, limit))
    data = pads.dataset(pa.table({"id": [1, 2, 3], "amount": [1.5, 2.5, 3.0]}))
    got = compare._summary(data, ["id", "amount"], {"amount"}, ["amount"])
    assert got["rows"] == 3 and got["totals"] == [7.0]
    assert len(seen) == 1 and seen[0].parent == temp / "kratosforge-local" and seen[0].name.startswith("meta-")


# ---- Polars can't spill: landing Parquet files that won't fit stop before they are read


def _parquet(path: Path, rows: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"order_id": list(range(rows)), "freight": [float(i) for i in range(rows)]}), path)


def test_a_parquet_estimate_comes_from_the_footers_and_csv_isnt_guessed(tmp_path):
    a, b, c = tmp_path / "a.parquet", tmp_path / "b.PARQUET", tmp_path / "c.csv"
    _parquet(a, 1000)
    _parquet(b, 500)
    c.write_text("order_id\n1\n")
    est = preflight.parquet_estimate([a, b, c])
    assert est is not None and (est.files, est.files_total, est.rows) == (2, 3, 1500)
    assert est.memory_bytes >= 1500 * 16 and est.bytes_on_disk == a.stat().st_size + b.stat().st_size
    assert preflight.parquet_estimate([c]) is None
    assert preflight.files_too_big(est, None) == ""
    assert preflight.files_too_big(est, int(est.memory_bytes * preflight.HEADROOM)) == ""
    why = preflight.files_too_big(est, int(est.memory_bytes * preflight.HEADROOM) - 1)
    assert "1,500 rows from 2 Parquet files" in why and "can't spill to disk" in why and "memory_guard = false" in why


SHIPMENTS = """
    name = "bronze.shipments"
    owner = "Chris"
    [source]
    files = "landing/shipments/*.parquet"
    [load]
    {load}
    [contract]
    keys = ["order_id"]
    [contract.columns]
    order_id = "int64"
    freight = "float64"
"""


@pytest.mark.parametrize("guard", [True, False])
def test_landing_parquet_files_that_wont_fit_stop_the_entity_by_name_before_reading(tmp_path, guard):
    r = Repo(tmp_path / "project")
    _parquet(r.root / ".local" / "dev" / "LH_Bronze" / "Files" / "landing" / "shipments" / "s.parquet", 20_000)
    write(r.root, "metadata/entities/bronze.shipments.toml",
          SHIPMENTS.format(load="" if guard else "memory_guard = false"))
    r.reload()
    engine = r.engine(DAY1)
    engine.available_memory = lambda: 100_000  # 100 KB free: 20,000 rows of two 8-byte columns don't fit
    res = engine.run("bronze.shipments")
    if guard:
        assert res.entity == "bronze.shipments" and res.status == "failed"
        assert "20,000 rows from 1 Parquet file" in res.message and "can't spill to disk" in res.message, res.message
        assert "read" not in {st.name for st in res.steps} and res.rows_written == 0
    else:
        assert res.status == "ok", res.message
        assert res.rows_written == 20_000
