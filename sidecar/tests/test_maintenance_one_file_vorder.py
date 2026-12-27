"""WR-677 (META-12/NB-23, found live): Fabric's OPTIMIZE has nothing to compact in a one-file table, so it
rewrites nothing and commits nothing, and "No V-Order since the last write" could never clear. A one-file table
is V-Ordered when its file's footer says so, and isn't advised V-Order when it isn't, since Optimize can't do it."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from deltalake import DeltaTable, write_deltalake

from fabric_desktop import maintenance

V_ORDER = "No V-Order since the last write"


def _one_file(tmp_path, v_ordered: bool) -> str:
    uri = str(tmp_path / "t")
    write_deltalake(uri, pa.table({"a": [1, 2]}))
    if v_ordered:  # as Fabric stamps the files it writes with V-Order on
        (name,) = DeltaTable(uri).file_uris()
        path = Path(name.removeprefix("file://"))
        pq.write_table(pq.read_table(path).replace_schema_metadata({maintenance.VORDER_KEY: b"true"}), path)
    return uri


def test_a_one_file_table_written_with_v_order_is_v_ordered_and_healthy(tmp_path):
    h = maintenance.health(_one_file(tmp_path, True))
    assert h["files"] == 1 and h["v_ordered"] is True and h["advice"] == [] and h["status"] == "healthy"


def test_a_one_file_table_without_v_order_isnt_advised_what_optimize_cant_do(tmp_path):
    h = maintenance.health(_one_file(tmp_path, False))
    assert h["files"] == 1 and h["v_ordered"] is False
    assert not any(V_ORDER in a for a in h["advice"])


def test_two_files_without_v_order_are_still_advised_it(tmp_path):
    uri = _one_file(tmp_path, False)
    write_deltalake(uri, pa.table({"a": [3]}), mode="append")
    assert any(V_ORDER in a for a in maintenance.health(uri)["advice"])


def test_a_footer_that_cant_be_read_says_not_v_ordered_and_advises_nothing(tmp_path, monkeypatch, caplog):
    def unreadable(*a, **k):
        raise OSError("gone")

    monkeypatch.setattr(maintenance, "vorder_files", unreadable)
    h = maintenance.health(_one_file(tmp_path, True))
    assert h["v_ordered"] is False and not any(V_ORDER in a for a in h["advice"])
    assert "Couldn't read the V-Order of" in caplog.text


@pytest.mark.parametrize("files", [1, 2])
def test_a_table_on_this_pc_reads_no_footer(tmp_path, monkeypatch, files):
    uri = _one_file(tmp_path, True)
    if files == 2:
        write_deltalake(uri, pa.table({"a": [3]}), mode="append")
    monkeypatch.setattr(maintenance, "vorder_files", lambda *a, **k: pytest.fail("read a footer"))
    assert maintenance.health(uri, local=True)["v_ordered"] is False  # V-Order matters only to Fabric's readers
