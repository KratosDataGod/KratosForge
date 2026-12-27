"""WR-333: the Snowflake functions a Snowflake SQL cell can't write in DuckDB SQL alone, as DuckDB functions
(``register``). snowflake_sql rewrites PARSE_IP(x, 'INET' [, permissive]) to __kf_sf_parse_ip and
DECOMPRESS_BINARY / DECOMPRESS_STRING(x, 'SNAPPY') to __kf_sf_decompress.

Only what Snowflake's pages show exactly runs: PARSE_IP of INET (CIDR has no example) and SNAPPY, whose bytes the
pages give (ZLIB, ZSTD and BZ2 framing isn't documented; snowflake_sql refuses them by name, and a method read from
a column stops here). Nothing here reads a file, the network or another process. Every error is fixed text: no
input, method or library message is repeated in it. A value past the limits below stops before any work is done.
"""

from __future__ import annotations

import ipaddress
import json
import re
from typing import Any

_IP_MOST = 100  # characters of PARSE_IP input read
_DECOMPRESSED_MOST = 64 << 20  # bytes one decompressed value may take here (as zstd_decompress in Databricks)
_COMPRESSED_MOST = 64 << 20  # bytes of compressed input read

_IP_ERROR = "PARSE_IP couldn't read the value as an INET address (an IPv4 or IPv6 address, with an optional /prefix)."
_ZONE_ERROR = ("PARSE_IP doesn't read an IPv6 zone (the % part, as in fe80::1%eth0) on this PC: Snowflake's page shows "
               "none. Run the cell in Snowflake.")
_METHOD_ERROR = ("DECOMPRESS runs only the SNAPPY method on this PC: Snowflake doesn't document the bytes of ZLIB, ZSTD "
                 "or BZ2, and other names aren't COMPRESS methods. Run the cell in Snowflake.")
_SNAPPY_ERROR = "DECOMPRESS got bytes that aren't SNAPPY data."
_SIZE_ERROR = "DECOMPRESS stopped: the value is or decompresses to more than 64 MiB, more than this PC reads into one value."
_TEXT_ERROR = "DECOMPRESS_STRING got bytes that aren't UTF-8 text; DECOMPRESS_BINARY gives them as BINARY."

_METHOD = re.compile(r"\s*([A-Za-z0-9]+)\s*(?:\(\s*\d{1,9}\s*\))?\s*")  # a level, as in zlib(1), is ignored
_PREFIX = re.compile(r"[0-9]{1,3}")


def parse_ip(text: str, permissive: int) -> str:
    """PARSE_IP(text, 'INET', permissive)'s OBJECT, as JSON with Snowflake's keys in Snowflake's (sorted) order."""
    try:
        return json.dumps(_inet(text), sort_keys=True, separators=(",", ":"))
    except ValueError as exc:
        if permissive == 1:
            return json.dumps({"error": str(exc)})
        raise


def _inet(text: str) -> dict[str, Any]:
    if len(text) > _IP_MOST or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise ValueError(_IP_ERROR)
    if "%" in text:
        raise ValueError(_ZONE_ERROR)
    host, slash, prefix_text = text.partition("/")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        raise ValueError(_IP_ERROR) from None  # ipaddress repeats the input in its message
    out: dict[str, Any] = {"family": address.version, "host": host, "ip_type": "inet", "snowflake$type": "ip_address"}
    number = int(address)
    if address.version == 4:
        out["ip_fields"] = [number, 0, 0, 0]
        out["ipv4"] = number
    else:
        out["ip_fields"] = [(number >> shift) & 0xFFFFFFFF for shift in (96, 64, 32, 0)]
        out["hex_ipv6"] = f"{number:032X}"
    if slash:
        if not _PREFIX.fullmatch(prefix_text) or int(prefix_text) > address.max_prefixlen:
            raise ValueError(_IP_ERROR)
        length = int(prefix_text)
        network = ipaddress.ip_network(f"{address}/{length}", strict=False)
        out["netmask_prefix_length"] = length
        first, last = int(network.network_address), int(network.broadcast_address)
        if address.version == 4:
            out["ipv4_range_start"], out["ipv4_range_end"] = first, last
        else:
            out["hex_ipv6_range_start"], out["hex_ipv6_range_end"] = f"{first:032X}", f"{last:032X}"
    return out


def method_runs(method: str) -> bool:
    """Whether a DECOMPRESS method (any case, any level) is SNAPPY, the one this PC runs."""
    found = _METHOD.fullmatch(method)
    return found is not None and found.group(1).upper() == "SNAPPY"


def decompress(hex_value: str, method: str, as_text: bool) -> str:
    """DECOMPRESS_BINARY's bytes as hex (as_text false) or DECOMPRESS_STRING's text (as_text true)."""
    if not method_runs(method):
        raise ValueError(_METHOD_ERROR)
    if len(hex_value) > 2 * _COMPRESSED_MOST:
        raise ValueError(_SIZE_ERROR)
    data = bytes.fromhex(hex_value)
    size = _snappy_length(data)
    if size > _DECOMPRESSED_MOST:
        raise ValueError(_SIZE_ERROR)
    import pyarrow as pa
    try:
        out = pa.Codec("snappy").decompress(data, decompressed_size=size, asbytes=True)
    except (pa.ArrowException, OSError, ValueError):
        raise ValueError(_SNAPPY_ERROR) from None  # pyarrow's text isn't passed on
    if len(out) != size:
        raise ValueError(_SNAPPY_ERROR)
    if not as_text:
        return bytes(out).hex()
    try:
        return bytes(out).decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise ValueError(_TEXT_ERROR) from None


def _snappy_length(data: bytes) -> int:
    """The uncompressed length a raw Snappy block starts with: a varint of at most 5 bytes (32 bits)."""
    length = 0
    for i, byte in enumerate(data[:5]):
        length |= (byte & 0x7F) << (7 * i)
        if not byte & 0x80:
            if length > 0xFFFFFFFF:
                break
            return length
    raise ValueError(_SNAPPY_ERROR)  # empty, unterminated within 5 bytes, or past 32 bits


def register(con: Any) -> None:
    """Add __kf_sf_parse_ip and __kf_sf_decompress to DuckDB connection ``con``. A NULL argument gives NULL;
    calling it again on the same connection changes nothing."""
    from duckdb.sqltypes import BOOLEAN, INTEGER, VARCHAR
    have = {row[0] for row in con.execute("SELECT function_name FROM duckdb_functions() WHERE function_name LIKE "
                                          "'__kf_sf_%'").fetchall()}  # the parity runs register on a given con
    if "__kf_sf_parse_ip" not in have:
        con.create_function("__kf_sf_parse_ip", parse_ip, [VARCHAR, INTEGER], VARCHAR, side_effects=False)
    if "__kf_sf_decompress" not in have:
        con.create_function("__kf_sf_decompress", decompress, [VARCHAR, VARCHAR, BOOLEAN], VARCHAR,
                            side_effects=False)
