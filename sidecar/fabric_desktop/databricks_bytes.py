"""Databricks SQL's byte-level string functions that DuckDB has no match for, with Python's standard library.

``register`` adds them to a DuckDB connection, and databricks_builtins_sql writes each Databricks call as
one of them. A STRING or BINARY argument goes in as hex(value), the bytes either way, so both bind.

    __kf_url_decode(text, safe)          url_decode, try_url_decode: java.net.URLDecoder's rule
    __kf_make_valid_utf8(hex)            make_valid_utf8: each bad byte sequence as U+FFFD
    __kf_hmac(key hex, message hex, alg) hmac: the MAC as hex
    __kf_bit_reverse(type, value)        bit_reverse: the bits of a value of DuckDB type ``type``
    __kf_zstd(op, hex, level, streaming) zstd_compress, zstd_decompress, try_zstd_decompress (pyarrow's libzstd)

Bad input raises Databricks' error class by name. They read nothing and write nothing.

zstd_compress writes one frame with its content size, as Databricks does without streaming_mode (the bytes of
its documented example match). With streaming_mode it is refused: Databricks' stream frame has other bytes.
A value that decompresses past _ZSTD_MOST stops, so a small value can't fill this PC's memory.
"""

from __future__ import annotations

import hashlib
import hmac as _hmac
import re
from typing import Any

# java.net.URLDecoder reads the two characters after % with Integer.parseInt(..., 16) and refuses a
# negative one, so %+1 is byte 1 and %-0 is byte 0 there, and anything else that isn't two hex digits stops
_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2}|\+[0-9A-Fa-f]|-0)?")

_HMAC = {"SHA224": "sha224", "SHA256": "sha256", "SHA384": "sha384", "SHA512": "sha512", "SHA1": "sha1",
         "MD5": "md5"}

_WIDTH = {"TINYINT": 8, "SMALLINT": 16, "INTEGER": 32, "BIGINT": 64}

_ZSTD_LEVELS = range(1, 23)  # Databricks' zstd_compress takes levels 1 to 22
_ZSTD_MOST = 64 << 20  # bytes one decompressed value may take here (its hex text is twice that)


def url_decode(text: str | None, safe: bool) -> str | None:
    """``text`` as application/x-www-form-urlencoded, decoded the way Databricks' url_decode does it:
    + is a space, %XX a byte, and the bytes UTF-8 with U+FFFD for a bad sequence. A % that isn't followed
    by an escape raises CANNOT_DECODE_URL, or gives NULL when ``safe`` (try_url_decode)."""
    if text is None:
        return None
    out = bytearray()
    at = 0
    for match in _ESCAPE.finditer(text):
        if match.group(1) is None:
            if safe:
                return None
            raise ValueError(f"[CANNOT_DECODE_URL] url_decode() can't decode {text!r}: the % at character "
                             f"{match.start() + 1} isn't followed by two hex digits.")
        out += text[at:match.start()].replace("+", " ").encode("utf-8")
        out.append(int(match.group(1), 16))
        at = match.end()
    out += text[at:].replace("+", " ").encode("utf-8")
    return out.decode("utf-8", errors="replace")


def make_valid_utf8(hex_text: str | None) -> str | None:
    """The bytes ``hex_text`` as UTF-8 text, each bad sequence as U+FFFD."""
    if hex_text is None:
        return None
    return bytes.fromhex(hex_text).decode("utf-8", errors="replace")


def hmac(key_hex: str | None, message_hex: str | None, algorithm: str | None) -> str | None:
    """The HMAC of the message's bytes with the key's bytes, as hex; NULL for a NULL."""
    if key_hex is None or message_hex is None or algorithm is None:
        return None
    digest = _HMAC.get(algorithm.upper().replace("-", ""))
    if digest is None:
        raise ValueError(f"[INVALID_PARAMETER_VALUE.HMAC_ALGORITHM] hmac() has no algorithm {algorithm!r}. It "
                         "takes SHA-224, SHA-256, SHA-384, SHA-512, SHA-1 or MD5.")
    if not key_hex:
        raise ValueError("[INVALID_PARAMETER_VALUE.HMAC_CRYPTO_ERROR] hmac() can't use an empty key.")
    # The user's query picks the algorithm: MD5 and SHA-1 here match Databricks, not a security check,
    # so they say so, or an OpenSSL in FIPS mode refuses them.
    def made(data: bytes = b"") -> Any:
        return hashlib.new(digest, data, usedforsecurity=False)

    return _hmac.new(bytes.fromhex(key_hex), bytes.fromhex(message_hex), made).hexdigest()


def bit_reverse(kind: str, value: int | None) -> int | None:
    """``value``'s bits in reverse order, in the two's complement of its type ``kind``."""
    if value is None:
        return None
    width = _WIDTH.get(kind)
    if width is None:
        raise ValueError(f"bit_reverse() takes a TINYINT, SMALLINT, INT or BIGINT in Databricks, not {kind}.")
    bits = int(format(value & ((1 << width) - 1), f"0{width}b")[::-1], 2)
    return bits - (1 << width) if bits >> (width - 1) else bits


def zstd(operation: str | None, hex_value: str | None, level: int | None, streaming: bool | None) -> str | None:
    """``operation`` (compress, decompress or try_decompress) on the bytes ``hex_value``, as hex. NULL for a NULL;
    try_decompress gives NULL where decompress stops."""
    if operation is None or hex_value is None or level is None or streaming is None:
        return None
    import pyarrow as pa

    data = bytes.fromhex(hex_value)
    if operation == "compress":
        if level not in _ZSTD_LEVELS:
            raise ValueError(f"zstd_compress() takes a level from 1 to 22 in Databricks, not {level}.")
        if streaming:
            raise ValueError("zstd_compress() can't run on this PC the way it runs in Databricks, so nothing ran: "
                             "with streaming_mode true Databricks writes its own stream frame, whose bytes this PC "
                             "doesn't make. Leave streaming_mode false; zstd_decompress reads either frame.")
        return bytes(pa.Codec("zstd", level).compress(data, asbytes=True)).hex()
    try:
        if not data:  # no frame at all
            raise OSError
        with pa.input_stream(pa.BufferReader(data), compression="zstd") as stream:
            out = stream.read(_ZSTD_MOST + 1)
    except (OSError, pa.ArrowException):  # not a Zstandard frame, or one cut short
        if operation == "try_decompress":
            return None
        raise ValueError("[INVALID_PARAMETER_VALUE.ZSTD_DECOMPRESS_INPUT] zstd_decompress() got bytes that aren't "
                         "a Zstandard frame; try_zstd_decompress gives NULL for them.") from None
    if len(out) > _ZSTD_MOST:
        raise ValueError("zstd_decompress() stopped: the value decompresses to more than 64 MiB, more than this PC "
                         "reads into one value.")
    return bytes(out).hex()


def register(con: Any) -> None:
    """Add the __kf_ functions above to DuckDB connection ``con``, but __kf_url_decode, which Spark SQL uses too
    (spark_hash.register adds it). A NULL argument gives NULL."""
    from duckdb.sqltypes import BIGINT, BOOLEAN, INTEGER, VARCHAR
    pure: dict[str, Any] = {"side_effects": False}
    con.create_function("__kf_make_valid_utf8", make_valid_utf8, [VARCHAR], VARCHAR, **pure)
    con.create_function("__kf_hmac", hmac, [VARCHAR, VARCHAR, VARCHAR], VARCHAR, **pure)
    con.create_function("__kf_bit_reverse", bit_reverse, [VARCHAR, BIGINT], BIGINT, **pure)
    con.create_function("__kf_zstd", zstd, [VARCHAR, VARCHAR, INTEGER, BOOLEAN], VARCHAR, null_handling="special",
                        **pure)  # try_zstd_decompress gives NULL for bad input
