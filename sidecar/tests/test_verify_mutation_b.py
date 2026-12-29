"""Mutation batch 607: verify.py, comparing two outputs of the same table (docs/quality/mutation/batch-607.md).
The largest difference shown for a decimal-number column, a relative tolerance below 1e-15 on a whole-number
column, and the size of the batches an export is handed."""

from __future__ import annotations

import pyarrow as pa
import pytest

from fabric_desktop import verify


@pytest.fixture(autouse=True)
def _own_home(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


def test_a_changed_decimal_number_column_shows_its_largest_difference():
    a = pa.table({"id": [1, 2], "v": [1.0, 4.0]})
    b = pa.table({"id": [1, 2], "v": [2.0, 4.0]})
    out = verify.compare(a, b, {"keys": ["id"]})
    assert out["column_diffs"]["v"] == {"rows": 1, "max_abs": 1.0, "max_rel": 0.5}


def test_a_relative_tolerance_below_1e_15_on_whole_numbers_is_taken_as_none():
    a = pa.table({"id": [1], "v": pa.array([10 ** 17], pa.int64())})
    b = pa.table({"id": [1], "v": pa.array([10 ** 17 + 5], pa.int64())})
    out = verify.compare(a, b, {"keys": ["id"], "columns": {"v": {"rel": 1e-16}}})
    assert out["counts"]["changed"] == 1 and out["result"] == "differs"
    # 1e-15 itself is kept: 5 in 10^17 is within it.
    ok = verify.compare(a, b, {"keys": ["id"], "columns": {"v": {"rel": 1e-15}}})
    assert ok["counts"]["changed"] == 0 and ok["result"] == "match"


def test_an_export_is_handed_batches_of_at_most_65536_rows():
    n = 70_000
    a = pa.table({"x": pa.array(range(n), pa.int64())})
    b = pa.table({"x": pa.array([], pa.int64())})
    sizes = []

    def export(reader):
        sizes.extend(batch.num_rows for batch in reader)

    out = verify.compare(a, b, None, export=export)
    assert out["counts"] == {"only_pc": n, "only_fabric": 0}
    assert sum(sizes) == n and max(sizes) == 65_536


def test_a_key_spelled_in_another_case_on_one_side_is_still_only_the_key():
    a = pa.table({"ID": [1, 2], "v": [1, 2]})
    b = pa.table({"id": [1, 2], "v": [1, 3]})
    out = verify.compare(a, b, {"keys": ["id"]})
    assert out["column_diffs"] == {"v": {"rows": 1}}
    assert out["examples"] == [{"key": {"id": 2}, "status": "changed", "columns": {"v": {"pc": 2, "fabric": 3}}}]


def test_whole_rows_count_the_distinct_rows_each_side_has_more_of():
    a = pa.table({"x": [1, 2, 2, 3]})
    b = pa.table({"x": [1, 4]})
    assert verify.compare(a, b, None)["distinct"] == {"only_pc": 2, "only_fabric": 1}


def test_a_column_that_is_text_on_one_side_and_numbers_on_the_other_is_compared_as_text():
    a = pa.table({"id": [1, 2], "v": ["abc", "2"]})
    b = pa.table({"id": [1, 2], "v": [1, 2]})
    out = verify.compare(a, b, {"keys": ["id"]})
    assert out["counts"] == {"only_pc": 0, "only_fabric": 0, "changed": 1}
    assert out["examples"] == [{"key": {"id": 1}, "status": "changed", "columns": {"v": {"pc": "abc", "fabric": 1}}}]
