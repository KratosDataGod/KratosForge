"""Databricks SQL's byte functions (databricks_bytes.py), mutation batch 701 (docs/quality/mutation/batch-701.md):
a re-score after zstd_compress and zstd_decompress came in. The 64 MiB limit on one decompressed value, written
out in bytes rather than read from the module, and the functions registered as pure, so DuckDB works out a call
on constants once, not once a row."""

from __future__ import annotations

import duckdb
import pyarrow as pa
import pytest

from fabric_desktop import databricks_bytes

MIB64 = 64 * 1024 * 1024


def test_a_value_one_byte_past_64_mib_stops():
    bomb = bytes(pa.Codec("zstd", 19).compress(b"\0" * (MIB64 + 1), asbytes=True)).hex()
    with pytest.raises(ValueError, match="more than 64 MiB"):
        databricks_bytes.zstd("decompress", bomb, 3, False)


def test_the_functions_are_pure_so_a_call_on_constants_runs_once(monkeypatch):
    calls = []
    real = databricks_bytes.hmac

    def counted(key_hex: str | None, message_hex: str | None, algorithm: str | None) -> str | None:
        calls.append(algorithm)
        return real(key_hex, message_hex, algorithm)

    monkeypatch.setattr(databricks_bytes, "hmac", counted)
    con = duckdb.connect()
    databricks_bytes.register(con)
    got = con.sql("SELECT __kf_hmac('6b6579', '6d657373616765', 'SHA256') FROM range(2000)").fetchall()
    assert len(got) == 2000 and len(set(got)) == 1
    assert len(calls) < 10, len(calls)
