"""WR-333: PARSE_IP and DECOMPRESS_BINARY / DECOMPRESS_STRING in a Snowflake SQL cell, through snowflake_udf. The
pages' own examples are value checks in snowflake_sql_parity.py; these are the limits and refusals around them,
and the conditions Security QC set on the design (fixed errors that never repeat the input, caps checked first)."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf
from fabric_desktop import snowflake_udf
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

SNOWFLAKE = "0920536E6F77666C616B65"  # COMPRESS('Snowflake', 'SNAPPY') on Snowflake's pages


def _run(code: str):
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    con = duckdb.connect()
    snowflake_udf.register(con)
    return con.execute(translation.duckdb_sql).fetchall()


def _stops(code: str, secret: str) -> str:
    with pytest.raises(duckdb.Error) as caught:
        _run(code)
    message = str(caught.value)
    assert secret not in message, message
    return message


@pytest.mark.parametrize("text, says", [
    ("x" * 101, "couldn't read the value as an INET address"),  # past 100 characters
    ("10.0.0." + "1" * 94, "couldn't read the value as an INET address"),
    ("10.0.0.1\x00", "couldn't read the value as an INET address"),  # a control character
    ("10.0.0.1\n", "couldn't read the value as an INET address"),
    ("secret-host", "couldn't read the value as an INET address"),  # ipaddress's own error would repeat it
    ("10.0.0.1/33", "couldn't read the value as an INET address"),
    ("10.0.0.1/x", "couldn't read the value as an INET address"),
    ("10.0.0.1/", "couldn't read the value as an INET address"),
    ("fe80::1%secret", "doesn't read an IPv6 zone"),
])
def test_parse_ip_stops_with_fixed_text_that_never_repeats_the_input(text, says):
    assert says in _stops(f"SELECT parse_ip(t, 'INET') FROM VALUES ('{text}') AS v(t)", text.strip("\x00\n")[-8:])
    error = _run(f"SELECT parse_ip(t, 'INET', 1):error::VARCHAR FROM VALUES ('{text}') AS v(t)")[0][0]
    assert says in error and text.strip("\x00\n")[-8:] not in error


@pytest.mark.parametrize("text, field, want", [
    ("0.0.0.0/0", "ipv4_range_end", 4294967295),
    ("255.255.255.255", "ipv4", 4294967295),
    ("::1", "hex_ipv6", "00000000000000000000000000000001"),
    ("::ffff:1.2.3.4/128", "hex_ipv6_range_start", "00000000000000000000FFFF01020304"),
    ("2001:DB8::1", "host", "2001:DB8::1"),  # as written
    ("10.0.0.1/32", "netmask_prefix_length", 32),
])
def test_parse_ip_reads_the_edges(text, field, want):
    value = _run(f"SELECT parse_ip('{text}', 'INET'):{field}")[0][0]
    assert value == (f'"{want}"' if isinstance(want, str) else str(want))


@pytest.mark.parametrize("code, says", [
    ("SELECT parse_ip('10.0.0.0/8', 'CIDR')", "Snowflake's page shows no CIDR example"),
    ("SELECT parse_ip('10.0.0.0/8', 'cidr')", "Snowflake's page shows no CIDR example"),
    ("SELECT parse_ip('10.0.0.0/8', 'MAC')", "takes the type 'INET' or 'CIDR'"),
    ("SELECT parse_ip(a, b) FROM VALUES ('10.0.0.1', 'INET') AS v(a, b)", "type as the text 'INET'"),
    (f"SELECT decompress_binary(to_binary('{SNOWFLAKE}', 'HEX'), 'ZLIB')", "runs only SNAPPY"),
    (f"SELECT decompress_string(to_binary('{SNOWFLAKE}', 'HEX'), 'zstd(3)')", "runs only SNAPPY"),
    (f"SELECT decompress_binary(to_binary('{SNOWFLAKE}', 'HEX'), 'BZ2')", "runs only SNAPPY"),
    (f"SELECT decompress_binary(to_binary('{SNOWFLAKE}', 'HEX'), 'LZ4')", "runs only SNAPPY"),
])
def test_what_snowflake_doesnt_document_is_refused_by_name(code, says):
    translation = sf.translate(code)
    assert not translation.runnable and says in translation.first_refusal()


def test_a_method_read_from_a_column_is_checked_on_each_row():
    assert _run(f"SELECT decompress_string(to_binary('{SNOWFLAKE}', 'HEX'), m) FROM VALUES ('Snappy') AS v(m)") == [
        ("Snowflake",)]
    message = _stops(f"SELECT decompress_string(to_binary('{SNOWFLAKE}', 'HEX'), m) FROM VALUES "
                     "('ZLIB-secret') AS v(m)", "secret")
    assert "runs only the SNAPPY method" in message


@pytest.mark.parametrize("hex_value", [
    "",  # nothing at all
    "8080808080",  # a varint not ended in 5 bytes
    "FFFFFFFF7F",  # a varint past 32 bits
    "0920536E6F77",  # cut short
    "0900536E6F77666C616B65",  # a bad tag
    "DEADBEEF",
])
def test_bytes_that_arent_snappy_stop_with_fixed_text(hex_value):
    message = _stops(f"SELECT decompress_binary(to_binary('{hex_value}', 'HEX'), 'SNAPPY')", "pyarrow")
    assert "aren't SNAPPY data" in message and "Arrow" not in message


def test_a_tiny_block_that_declares_more_than_64_mib_stops_before_decompressing(monkeypatch):
    import sys
    import types
    calls: list[object] = []
    monkeypatch.setitem(sys.modules, "pyarrow", types.SimpleNamespace(Codec=lambda *a: calls.append(a)))
    declared = (64 << 20) + 1
    varint = bytearray()
    while declared >= 0x80:
        varint.append(declared & 0x7F | 0x80)
        declared >>= 7
    varint.append(declared)
    bomb = bytes(varint) + b"\x00a"
    with pytest.raises(ValueError, match="more than 64 MiB"):
        snowflake_udf.decompress(bomb.hex(), "SNAPPY", False)
    assert calls == []


def test_an_input_past_64_mib_stops_before_reading_it(monkeypatch):
    monkeypatch.setattr(snowflake_udf, "_COMPRESSED_MOST", 4)
    with pytest.raises(ValueError, match="more than 64 MiB"):
        snowflake_udf.decompress(SNOWFLAKE, "SNAPPY", False)


def test_decompress_string_of_bytes_that_arent_utf8_stops():
    import pyarrow as pa
    block = pa.Codec("snappy").compress(b"\xff\xfe secret", asbytes=True).hex()
    assert "aren't UTF-8 text" in _stops(f"SELECT decompress_string(to_binary('{block}', 'HEX'), 'SNAPPY')", "secret")
    assert _run(f"SELECT decompress_binary(to_binary('{block}', 'HEX'), 'SNAPPY')") == [(b"\xff\xfe secret",)]


def test_null_gives_null():
    assert _run(f"SELECT parse_ip(NULL, 'INET', 1), parse_ip('10.0.0.1', 'INET', NULL), "
                f"decompress_binary(NULL, 'SNAPPY'), decompress_string(to_binary('{SNOWFLAKE}', 'HEX'), m) "
                "FROM VALUES (NULL) AS v(m)") == [(None, None, None, None)]


def test_a_snowflake_cell_on_this_pc_has_the_functions():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    try:
        result = session.execute(CellRequest(f"SELECT decompress_string(to_binary('{SNOWFLAKE}', 'HEX'), 'SNAPPY') s, "
                                             "parse_ip('10.0.0.1/8', 'INET'):ipv4_range_start::INT r", "sql",
                                             "snowflake"))
        assert result.status == "ok", result.outputs
        assert result.outputs[-1]["rows"] == [["Snowflake", 167772160]]
    finally:
        session.close()


def test_registering_twice_changes_nothing():
    con = duckdb.connect()
    snowflake_udf.register(con)
    snowflake_udf.register(con)
    assert con.execute("SELECT __kf_sf_parse_ip('10.0.0.1', 0)::JSON->>'ipv4'").fetchone() == ("167772161",)


def test_the_learner_package_has_no_snowflake_udf():
    from fabric_desktop.academy import learner_pkg
    assert "snowflake_udf.py" not in learner_pkg.SOURCES
    assert not any("snowflake_udf" in learner_pkg.text(name) for name in learner_pkg.SOURCES)


def test_the_module_reads_no_file_network_or_process():
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(snowflake_udf))
    imported = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
                for alias in node.names} | {node.module.split(".")[0] for node in ast.walk(tree)
                                             if isinstance(node, ast.ImportFrom) and node.module}
    assert imported <= {"__future__", "annotations", "ipaddress", "json", "re", "typing", "Any", "pyarrow", "duckdb",
                        "BOOLEAN", "INTEGER", "VARCHAR"}, imported
    assert not {"open", "exec", "eval", "__import__"} & {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
