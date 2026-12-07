"""WR-187: on OneLake the meta store reads a table through delta-rs's pyarrow dataset (store.lazy), and Polars
pushed a filter down into it. A table that Polars' write_delta wrote keeps string_view in its Parquet files,
and once its files mix that with plain strings, pyarrow had no kernel to compare them: silver.orders failed
with "Function 'greater_equal' has no kernel matching input types (string, string_view)" on kf_tenant_test
(PC test round 4) while the same entity passed on this PC, where Polars reads the files itself.
"""
from __future__ import annotations

import polars as pl
import pyarrow as pa
import pytest
from deltalake import DeltaTable, write_deltalake

from fabric_desktop.meta import store


@pytest.fixture
def mixed(tmp_path):
    """A Delta table with one Parquet file of string_view (as Polars writes it) and one of plain strings."""
    path = str(tmp_path / "orders")
    pl.DataFrame({"status": ["open", "paid", "void"], "n": [1, 2, 3]}).write_delta(path)
    write_deltalake(path, pa.table({"status": ["returned"], "n": [4]}), mode="append")
    return path


@pytest.mark.parametrize(("where", "expected"), [
    (pl.col("status") >= "paid", [2, 3, 4]),
    (pl.col("status") == "paid", [2]),
    (pl.col("status").is_in(["open", "returned"]), [1, 4]),
    (pl.col("n") >= 3, [3, 4]),
])
def test_a_filter_over_files_of_string_view_and_string_reads_the_matching_rows(mixed, where, expected):
    # options given, as for OneLake: the pyarrow dataset path, not Polars' own Delta reader
    lf = store.lazy(DeltaTable(mixed), mixed, {})
    assert sorted(lf.filter(where).select("n").collect()["n"].to_list()) == expected


def test_the_local_path_reads_the_same_rows(mixed):
    lf = store.lazy(DeltaTable(mixed), mixed, None)
    assert sorted(lf.filter(pl.col("status") >= "paid").select("n").collect()["n"].to_list()) == [2, 3, 4]
