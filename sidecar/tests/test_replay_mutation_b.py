"""Mutation batch 558: replay.py, re-scored with --kinds all. A sample whose rows unpack to exactly the size
limit is still read; one byte under the limit, it is refused while it is read."""

from __future__ import annotations

import io
import zipfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fabric_desktop import replay


def _zip_with_sample():
    table = pa.table({"s": ["x" * 200] * 40})  # dictionary encoded: the footer counts far less than it unpacks to
    parquet = io.BytesIO()
    pq.write_table(table, parquet)
    data = parquet.getvalue()
    unpacked = sum(b.nbytes for b in pq.ParquetFile(io.BytesIO(data)).iter_batches(
        batch_size=replay.SAMPLE_BATCH, use_threads=False))
    meta = pq.ParquetFile(io.BytesIO(data)).metadata
    assert sum(meta.row_group(i).total_byte_size for i in range(meta.num_row_groups)) < unpacked
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        z.writestr("samples/1.parquet", data)
    return zipfile.ZipFile(io.BytesIO(raw.getvalue())), unpacked


def test_a_sample_that_unpacks_to_exactly_the_limit_is_read(monkeypatch):
    z, unpacked = _zip_with_sample()
    monkeypatch.setattr(replay, "MAX_SAMPLE_FILE", unpacked)
    assert replay.read_sample(z, "samples/1.parquet", "dbo.t").num_rows == 40


def test_a_sample_that_unpacks_past_the_limit_is_refused(monkeypatch):
    z, unpacked = _zip_with_sample()
    monkeypatch.setattr(replay, "MAX_SAMPLE_FILE", unpacked - 1)
    with pytest.raises(ValueError, match="holds more than a sample"):
        replay.read_sample(z, "samples/1.parquet", "dbo.t")
