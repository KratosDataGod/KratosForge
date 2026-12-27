"""Mutation batch 687: the Snowflake PARSE_IP and DECOMPRESS functions on this PC. The full OBJECT
PARSE_IP gives, which check stops a value first, method names with levels, the Snappy length varint, the
64 MiB limits, and how the functions are registered. No file, network or account is read."""

from __future__ import annotations

import json

import duckdb
import pyarrow as pa
import pytest

from fabric_desktop import snowflake_udf as udf

_IP = "couldn't read the value as an INET address"
_ZONE = "doesn't read an IPv6 zone"


def _error(text: str) -> str:
    return json.loads(udf.parse_ip(text, 1))["error"]


def test_parse_ip_of_ipv4_is_the_whole_object_in_snowflakes_key_order():
    text = udf.parse_ip("10.0.0.1/24", 0)
    assert json.loads(text) == {"family": 4, "host": "10.0.0.1", "ip_fields": [167772161, 0, 0, 0], "ip_type": "inet",
                                "ipv4": 167772161, "ipv4_range_end": 167772415, "ipv4_range_start": 167772160,
                                "netmask_prefix_length": 24, "snowflake$type": "ip_address"}
    assert list(json.loads(text)) == sorted(json.loads(text))
    assert text.startswith('{"family":4,"host":"10.0.0.1","ip_fields":[167772161,0,0,0],')


def test_parse_ip_of_ipv6_splits_it_into_four_32_bit_fields():
    out = json.loads(udf.parse_ip("1:2:3:4:5:6:7:8", 0))
    assert out["ip_fields"] == [0x00010002, 0x00030004, 0x00050006, 0x00070008]
    assert out["hex_ipv6"] == "00010002000300040005000600070008"
    full = json.loads(udf.parse_ip("ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff", 0))
    assert full["ip_fields"] == [0xFFFFFFFF] * 4


@pytest.mark.parametrize("text, says", [
    ("fe80::1%\x01", _IP),     # a control character stops it before the zone is looked at
    ("fe80::1%\x1f", _IP),
    ("fe80::1%\x7f", _IP),     # DEL
    ("fe80::1% x", _ZONE),     # a space isn't a control character
    ("fe80::1%\x80", _ZONE),   # nor is the character after DEL
    ("fe80::1%" + "e" * 92, _ZONE),   # 100 characters are read
    ("fe80::1%" + "e" * 93, _IP),     # 101 aren't
])
def test_which_check_stops_a_value_first(text, says):
    assert says in _error(text)
    with pytest.raises(ValueError, match=says):
        udf.parse_ip(text, 0)


@pytest.mark.parametrize("method", ["snappy", " Snappy ", "SNAPPY(3)", " snappy ( 12 ) "])
def test_any_case_and_level_of_snappy_runs(method):
    assert udf.method_runs(method)


@pytest.mark.parametrize("data", [b"ab", b"Snowflake", b"x" * 200, bytes(range(256)) * 3])
def test_decompress_reads_lengths_of_any_size_and_parity(data):
    block = pa.Codec("snappy").compress(data, asbytes=True).hex()
    assert udf.decompress(block, "SNAPPY", False) == data.hex()


def test_a_length_varint_is_at_most_five_bytes():
    assert udf.decompress("8080808000", "SNAPPY", False) == ""   # five bytes: a length of 0
    with pytest.raises(ValueError, match="aren't SNAPPY data"):
        udf.decompress("808080808000", "SNAPPY", False)          # six aren't read


def test_the_largest_32_bit_length_is_read_and_one_more_isnt():
    with pytest.raises(ValueError, match="more than 64 MiB"):
        udf.decompress("FFFFFFFF0F", "SNAPPY", False)            # 4294967295: read, then too big
    with pytest.raises(ValueError, match="aren't SNAPPY data"):
        udf.decompress("8080808010", "SNAPPY", False)            # 4294967296: past 32 bits


def test_both_limits_are_the_64_mib_the_message_names():
    assert udf._COMPRESSED_MOST == udf._DECOMPRESSED_MOST == 64 * 1024 * 1024
    assert "64 MiB" in udf._SIZE_ERROR


SNOWFLAKE = "0920536E6F77666C616B65"  # pragma: allowlist secret (COMPRESS('Snowflake', 'SNAPPY'), 11 bytes; compressed text, not a secret)


def test_the_input_limit_counts_two_hex_digits_a_byte_and_allows_exactly_the_limit(monkeypatch):
    monkeypatch.setattr(udf, "_COMPRESSED_MOST", 11)
    assert udf.decompress(SNOWFLAKE, "SNAPPY", True) == "Snowflake"
    monkeypatch.setattr(udf, "_COMPRESSED_MOST", 10)
    with pytest.raises(ValueError, match="more than 64 MiB"):
        udf.decompress(SNOWFLAKE, "SNAPPY", True)


def test_the_functions_are_registered_without_side_effects():
    con = duckdb.connect()
    udf.register(con)
    rows = con.execute("SELECT function_name, has_side_effects FROM duckdb_functions() "
                       "WHERE function_name LIKE '__kf_sf_%' ORDER BY 1").fetchall()
    assert rows == [("__kf_sf_decompress", False), ("__kf_sf_parse_ip", False)]


class _Codec:
    """pyarrow's Codec as a stand-in: records the declared size and gives ``out`` (or raises)."""

    def __init__(self, out, seen):
        self.out, self.seen = out, seen

    def decompress(self, data, decompressed_size, asbytes):
        self.seen.append(decompressed_size)
        if isinstance(self.out, Exception):
            raise self.out
        return self.out


def _fake_pyarrow(monkeypatch, out):
    import sys
    import types
    seen: list[int] = []
    monkeypatch.setitem(sys.modules, "pyarrow", types.SimpleNamespace(
        Codec=lambda name: _Codec(out, seen), ArrowException=RuntimeError))
    return seen


def _varint(n: int) -> bytes:
    out = bytearray()
    while n >= 0x80:
        out.append(n & 0x7F | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def test_a_block_declaring_exactly_64_mib_is_decompressed(monkeypatch):
    seen = _fake_pyarrow(monkeypatch, ValueError("not snappy"))
    with pytest.raises(ValueError, match="aren't SNAPPY data"):
        udf.decompress((_varint(64 << 20) + b"\x00a").hex(), "SNAPPY", False)
    assert seen == [64 << 20]


def test_output_of_another_length_than_declared_stops(monkeypatch):
    _fake_pyarrow(monkeypatch, b"abc")
    with pytest.raises(ValueError, match="aren't SNAPPY data"):
        udf.decompress((_varint(4) + b"\x0cabcd").hex(), "SNAPPY", False)
