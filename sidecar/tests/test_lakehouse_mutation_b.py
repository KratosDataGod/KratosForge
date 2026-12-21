"""The attached lakehouse's reads, writes and replay records (mutation batch 653, a re-score of batches 2 and 205,
docs/quality/mutation/batch-653.md): backtick names, OneLake paths of the attached lakehouse only, the plain
message for a missing table, DESCRIBE HISTORY's times and JSON, what a replay records once, retries of a write
whose token expired, the history line's seconds, a cell's write timing, and the skip of an unchanged overwrite."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import duckdb
import pyarrow as pa
import pytest
from deltalake import DeltaTable
from deltalake.exceptions import TableNotFoundError

from fabric_desktop import delta_history
from fabric_desktop import lakehouse, write_queue
from tests.module_time import own_time
from tests.test_spark_writer import lake  # noqa: F401 - a fixture


@pytest.fixture
def cell(lake, monkeypatch):  # noqa: F811
    """The lake, with this thread's reads and writes counted as a cell's own for a replay."""
    monkeypatch.setattr(lakehouse, "proof_exempt_thread", None)
    lakehouse.reads_reset()
    yield lake
    lakehouse.reads_reset()


# ---- names and paths


def test_a_lakehouse_attached_without_saying_has_schemas(tmp_path):
    lakehouse.attach(lakehouse.Attached("ws1", "lh1", "Sales", lambda: "tok", tmp_path))
    try:
        assert lakehouse.has_schemas() is True
        ref = lakehouse.table_ref("orders")
        assert (ref.schema, ref.table, ref.flat) == ("dbo", "orders", False)
    finally:
        lakehouse.attach(None)


def test_an_attached_lakehouse_cant_be_changed_in_place(tmp_path):
    import dataclasses
    lh = lakehouse.Attached("ws1", "lh1", "Sales", lambda: "tok", tmp_path)
    with pytest.raises(dataclasses.FrozenInstanceError):
        lh.name = "Other"  # type: ignore[misc]


def test_two_backticks_inside_a_quoted_name_are_one_backtick():
    assert lakehouse.name_parts("`a``b`") == ["a`b"]
    assert lakehouse.name_parts("`dbo`.`x``y`") == ["dbo", "x`y"]


def test_a_backtick_left_open_is_refused():
    with pytest.raises(ValueError, match="a backtick isn't closed"):
        lakehouse.name_parts("dbo.`sales")


def test_only_an_abfss_onelake_path_is_read_as_one(lake):  # noqa: F811
    assert lakehouse.relative_path("Files/onelake.backup.csv") == "Files/onelake.backup.csv"
    assert lakehouse.relative_path("abfss://c@acct.dfs.core.windows.net/Files/x.csv") is None


def test_a_onelake_path_to_another_lakehouse_in_the_same_workspace_is_refused(lake):  # noqa: F811
    assert lakehouse.relative_path("abfss://ws1@onelake.dfs.fabric.microsoft.com/Sales.Lakehouse/Files/x.csv") \
        == "Files/x.csv"
    with pytest.raises(ValueError, match="is in another lakehouse"):
        lakehouse.relative_path("abfss://ws1@onelake.dfs.fabric.microsoft.com/Other.Lakehouse/Files/x.csv")
    with pytest.raises(ValueError, match="is in another lakehouse"):
        lakehouse.relative_path("abfss://ws2@onelake.dfs.fabric.microsoft.com/lh1/Files/x.csv")


# ---- reads


def test_a_missing_table_says_where_it_looked_without_delta_rs_words(lake):  # noqa: F811
    with pytest.raises(TableNotFoundError) as got:
        lakehouse.open_table("dbo.missing")
    text = str(got.value)
    assert "there's no Delta table at Tables/dbo/missing. Check the name" in text
    assert "(" not in text


def test_a_version_the_table_hasnt_got_is_a_plain_message(lake):  # noqa: F811
    with pytest.raises(ValueError, match=r"dbo\.sales has no version 9 to read: .*DESCRIBE HISTORY dbo\.sales"):
        lakehouse.open_table("dbo.sales", version=9)


def test_describe_history_gives_the_commit_time_in_utc_and_its_parameters_as_json(lake):  # noqa: F811
    [raw] = delta_history.history(DeltaTable(str(lake / "dbo" / "sales")))
    [row] = lakehouse.table_history("dbo.sales").to_dicts()
    when = datetime.fromtimestamp(raw["timestamp"] / 1000, timezone.utc).replace(tzinfo=None)
    assert row["timestamp"] == when
    assert json.loads(row["operationParameters"]) == json.loads(json.dumps(raw["operationParameters"], default=str))


def test_a_proof_missing_the_table_says_it_isnt_there(lake, monkeypatch):  # noqa: F811
    from fabric_desktop.proof_runtime import ProofTableMissing

    class Proof:
        def open(self, schema, table, make):
            raise ProofTableMissing(f"{schema}.{table} didn't exist when this proof started")
    monkeypatch.setattr(lakehouse, "proof_exempt_thread", None)
    monkeypatch.setattr(lakehouse, "proof", Proof())
    with pytest.raises(TableNotFoundError, match="didn't exist when this proof started"):
        lakehouse.open_table("dbo.sales")


def test_a_read_waits_for_the_cells_writes_still_uploading(lake, monkeypatch):  # noqa: F811
    waited = []

    class Queue:
        def wait(self):
            waited.append(True)
    monkeypatch.setattr(write_queue.cell_writes, "queue", Queue(), raising=False)
    assert lakehouse.open_table("dbo.sales").version() == 0
    assert waited == [True]


# ---- replay records


def test_a_read_is_recorded_once_with_the_lakehouse_it_was_in(cell):
    lakehouse.open_table("dbo.sales")
    assert lakehouse.reads["tables"]["lh1/dbo.sales"] == {
        "table": "dbo.sales", "version": 0, "first": "read", "workspace_id": "ws1", "lakehouse_id": "lh1",
        "lakehouse": "Sales"}
    lakehouse.write_table(pa.table({"id": [4], "region": ["US"]}), "dbo.sales", mode="append")
    lakehouse.open_table("dbo.sales")
    assert lakehouse.reads["tables"]["lh1/dbo.sales"]["version"] == 0  # the first read stays


def test_reads_from_the_exempt_thread_arent_recorded(lake, monkeypatch):  # noqa: F811
    import threading
    monkeypatch.setattr(lakehouse, "proof_exempt_thread", threading.current_thread())
    lakehouse.reads_reset()
    lakehouse.open_table("dbo.sales")
    assert lakehouse.reads["tables"] == {}


# ---- writes


def test_a_duckdb_relation_is_written_whole(lake):  # noqa: F811
    done = lakehouse.write_table(duckdb.sql("select 1 as id union all select 2"), "dbo.ducks")
    assert done.rows == 2
    assert DeltaTable(str(lake / "dbo" / "ducks")).to_pyarrow_table().num_rows == 2


def test_a_duckdb_result_with_to_arrow_table_is_read_with_it(lake):  # noqa: F811
    """DuckDB 2's relations (module duckdb._relation) come this way; 1.5's (module _duckdb) go through pa.table."""
    class Result:
        def to_arrow_table(self):
            return pa.table({"id": [1, 2, 3]})

        def arrow(self):  # a reader in DuckDB 1.4 and later, not a table
            return pa.table({"id": [1, 2, 3]}).to_reader()
    Result.__module__ = "duckdb._relation"
    assert lakehouse.write_table(Result(), "dbo.ducks2").rows == 3


def test_an_object_that_reads_as_batches_is_a_stream(lake):  # noqa: F811
    class Cursor:
        """Has read_next_batch and the Arrow stream; iterating it gives nothing (its rows were never fetched)."""

        def __init__(self, table):
            self._reader = table.to_reader()

        def read_next_batch(self):
            return self._reader.read_next_batch()

        def __arrow_c_stream__(self, requested_schema=None):
            return self._reader.__arrow_c_stream__(requested_schema)

        def __iter__(self):
            return iter(())
    done = lakehouse.write_table(Cursor(pa.table({"id": [1, 2, 3, 4]})), "dbo.streamed")
    assert done.rows == 4


def test_an_overwrite_of_other_rows_isnt_skipped_but_the_same_rows_are(lake):  # noqa: F811
    first = lakehouse.write_table(pa.table({"id": [1]}), "dbo.fp", skip_unchanged=True)
    other = lakehouse.write_table(pa.table({"id": [2]}), "dbo.fp", skip_unchanged=True)
    again = lakehouse.write_table(pa.table({"id": [2]}), "dbo.fp", skip_unchanged=True)
    assert (first.skipped, other.skipped, again.skipped) == (False, False, True)
    assert DeltaTable(str(lake / "dbo" / "fp")).to_pyarrow_table().to_pylist() == [{"id": 2}]


def test_an_unreadable_skip_setting_keeps_skipping_unchanged_overwrites(lake, monkeypatch):  # noqa: F811
    from fabric_desktop import app_settings

    def broken(key):
        raise OSError("settings file is damaged")
    monkeypatch.setattr(app_settings, "value", broken)
    lakehouse.write_table(pa.table({"id": [1]}), "dbo.same")
    assert lakehouse.write_table(pa.table({"id": [1]}), "dbo.same").skipped is True


def test_a_skipped_overwrite_counts_no_rows_in_the_cells_timing(lake, monkeypatch):  # noqa: F811
    stats = write_queue.Stats()
    monkeypatch.setattr(write_queue.cell_writes, "stats", stats, raising=False)
    lakehouse.write_table(pa.table({"id": [1, 2, 3]}), "dbo.timed", skip_unchanged=True)
    lakehouse.write_table(pa.table({"id": [1, 2, 3]}), "dbo.timed", skip_unchanged=True)
    assert (stats.tables, stats.rows, stats.skipped) == (2, 3, 1)


def test_a_write_whose_token_expired_is_tried_three_times(lake, monkeypatch):  # noqa: F811
    calls = []

    def expired(*args, **kwargs):
        calls.append(True)
        raise lakehouse.WriteTokenExpired("token expired")
    monkeypatch.setattr(lakehouse, "publish", expired)
    with pytest.raises(lakehouse.WriteTokenExpired):
        lakehouse.write_table(pa.table({"id": [1]}), "dbo.tok")
    assert len(calls) == 3


def test_a_write_whose_token_expired_once_goes_in_the_second_time(lake, monkeypatch):  # noqa: F811
    real, calls = lakehouse.publish, []

    def once(*args, **kwargs):
        calls.append(True)
        if len(calls) == 1:
            raise lakehouse.WriteTokenExpired("token expired")
        return real(*args, **kwargs)
    monkeypatch.setattr(lakehouse, "publish", once)
    assert lakehouse.write_table(pa.table({"id": [1]}), "dbo.tok").delta_version == 0
    assert len(calls) == 2


def test_the_history_line_gives_the_seconds_to_a_hundredth(lake, monkeypatch, tmp_path):  # noqa: F811
    history = tmp_path / "history.jsonl"
    lakehouse.attach(lakehouse.Attached("ws1", "lh1", "Sales", lambda: "tok", tmp_path, history_file=history))
    clock = iter([100.0])
    own_time(monkeypatch, lakehouse).monotonic = lambda: next(clock, 101.23456)
    lakehouse.write_table(pa.table({"id": [1]}), "dbo.timed")
    [line] = history.read_text(encoding="utf-8").splitlines()
    assert json.loads(line)["seconds"] == 1.23


# ---- during a proof


class _Proof:
    def __init__(self, root):
        self.root, self.files = root, []

    def options(self):
        return {}

    def write_location(self, schema, table, mode, seed, **kwargs):
        return (self.root / schema / table).as_posix()

    def open(self, schema, table, make):
        from fabric_desktop.proof_runtime import ProofTableMissing
        raise ProofTableMissing(f"{schema}.{table} didn't exist when this proof started")

    def file_read(self, rel, got):
        self.files.append((rel, got))


def test_a_stream_written_in_a_proof_keeps_its_rows(lake, monkeypatch, tmp_path):  # noqa: F811
    proof = _Proof(tmp_path / "proof")
    monkeypatch.setattr(lakehouse, "proof_exempt_thread", None)
    monkeypatch.setattr(lakehouse, "proof", proof)
    done = lakehouse.write_table(pa.table({"id": [1, 2, 3]}).to_reader(), "dbo.proved")
    assert done.rows == 3
    assert DeltaTable(str(tmp_path / "proof" / "dbo" / "proved")).to_pyarrow_table().num_rows == 3


def test_a_file_read_in_a_proof_is_told_to_the_proof(lake, monkeypatch, tmp_path):  # noqa: F811
    class Store:
        def __init__(self, token):
            pass

        def download(self, workspace, lakehouse_id, rel, dest):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"id\n1\n")
            return dest
    proof = _Proof(tmp_path / "proof")
    monkeypatch.setattr(lakehouse, "FileStore", Store)
    monkeypatch.setattr(lakehouse, "proof_exempt_thread", None)
    monkeypatch.setattr(lakehouse, "proof", proof)
    got = lakehouse.local_path("Files/a.csv")
    assert proof.files == [("Files/a.csv", got)]


def test_a_proof_tells_a_partition_overwrite_to_keep_rows(lake, monkeypatch, tmp_path):  # noqa: F811
    asked = []

    class Proof(_Proof):
        def write_location(self, schema, table, mode, seed, **kwargs):
            asked.append(kwargs)
            return super().write_location(schema, table, mode, seed)
    monkeypatch.setattr(lakehouse, "proof_exempt_thread", None)
    monkeypatch.setattr(lakehouse, "proof", Proof(tmp_path / "proof"))
    lakehouse.write_table(pa.table({"id": [1], "region": ["EU"]}), "dbo.sales", predicate="region = 'EU'")
    lakehouse.write_table(pa.table({"id": [2], "region": ["US"]}), "dbo.other")
    assert asked == [{"keeps_rows": True}, {}]


def test_a_partition_overwrite_of_a_table_new_to_the_proof_writes_it_whole(lake, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(lakehouse, "proof_exempt_thread", None)
    monkeypatch.setattr(lakehouse, "proof", _Proof(tmp_path / "proof"))
    done = lakehouse.write_table(pa.table({"id": [1, 2], "region": ["EU", "EU"]}), "dbo.newer", predicate="region = 'EU'")
    assert done.delta_version == 0
    assert DeltaTable(str(tmp_path / "proof" / "dbo" / "newer")).to_pyarrow_table().num_rows == 2


# ---- maintenance


@pytest.fixture
def guarded(lake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(lakehouse, "maintenance_guard", lambda op, ws, table: None)
    return lake


def test_in_a_proof_optimize_does_nothing_and_restore_is_refused(guarded, monkeypatch, tmp_path):
    monkeypatch.setattr(lakehouse, "proof_exempt_thread", None)
    monkeypatch.setattr(lakehouse, "proof", _Proof(tmp_path / "proof"))
    done = lakehouse.maintain_table("dbo.sales", "optimize")
    assert done.delta_version == -1 and "in a proof it does nothing" in done.note
    with pytest.raises(ValueError, match="RESTORE isn't run in a proof"):
        lakehouse.maintain_table("dbo.sales", "restore", version=0)


def test_a_vacuum_failing_for_another_reason_keeps_its_own_words(guarded, monkeypatch):
    def failing(*args, **kwargs):
        raise OSError("the disk is full")
    monkeypatch.setattr(lakehouse, "local_commit", failing)
    with pytest.raises(OSError, match="the disk is full"):
        lakehouse.maintain_table("dbo.sales", "vacuum", dry_run=True)


# ---- Prod


def test_an_app_change_on_a_thread_with_no_cell_asks_without_a_notebook(tmp_path, monkeypatch):
    asked = []

    def guard(operation, workspace_id, workspace_name, table, notebook):
        asked.append(notebook)
        return "type the workspace's name"
    monkeypatch.setattr(lakehouse, "prod_guard", guard)
    monkeypatch.setattr(lakehouse, "in_kernel_process", False)
    lh = lakehouse.Attached("ws1", "lh1", "Sales", lambda: "tok", tmp_path)
    assert lakehouse.prod_refusal("delete", lh, "dbo.sales") == "type the workspace's name"
    assert asked == [""]


def test_a_partition_overwrite_in_a_proof_keeps_the_copys_other_rows(lake, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(lakehouse, "proof_exempt_thread", None)
    monkeypatch.setattr(lakehouse, "proof", _Proof(tmp_path / "proof"))
    lakehouse.write_table(pa.table({"id": [1, 2], "region": ["EU", "US"]}), "dbo.parts")
    lakehouse.write_table(pa.table({"id": [3], "region": ["EU"]}), "dbo.parts", predicate="region = 'EU'")
    got = DeltaTable(str(tmp_path / "proof" / "dbo" / "parts")).to_pyarrow_table().to_pylist()
    assert sorted(r["id"] for r in got) == [2, 3]
