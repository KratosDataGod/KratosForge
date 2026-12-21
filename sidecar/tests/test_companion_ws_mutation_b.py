"""companion/ws.py paths its first mutation run (batch 725, docs/quality/mutation/batch-725.md) found
untested: the header and payload limits at their exact sizes, each length encoding's edges, the RFC 6455
opcode values, the FIN and mask bits read alone, a key of the wrong length, and frozen frames."""

from __future__ import annotations

import base64
import dataclasses

import pytest

from fabric_desktop.companion import ws

KEY = base64.b64encode(b"0123456789abcdef").decode()
MASK = b"\x00\x00\x00\x00"


def upgrade(*lines: str, key: str = KEY, connection: str = "Upgrade") -> bytes:
    rows = [f"GET {ws.PATH} HTTP/1.1", "Host: 192.168.1.20:51515", f"Connection: {connection}",
            "Upgrade: websocket", "Sec-WebSocket-Version: 13", f"Sec-WebSocket-Key: {key}", *lines]
    return ("\r\n".join(rows) + "\r\n\r\n").encode()


def padded(size: int) -> bytes:
    bare = len(upgrade("X-Pad: "))
    return upgrade("X-Pad: " + "a" * (size - bare))


def test_a_header_block_of_exactly_8192_bytes_is_read_and_one_byte_more_is_not():
    assert len(padded(8192)) == 8192 and ws.parse_upgrade(padded(8192))
    with pytest.raises(ws.WsError, match="too long"):
        ws.parse_upgrade(padded(8193))


def test_no_connection_upgrade_is_refused():
    with pytest.raises(ws.WsError, match="Connection: Upgrade"):
        ws.parse_upgrade(upgrade(connection="keep-alive"))


def test_a_key_of_15_or_17_bytes_is_refused():
    for n in (15, 17):
        with pytest.raises(ws.WsError, match="bad key"):
            ws.parse_upgrade(upgrade(key=base64.b64encode(b"k" * n).decode()))


def test_the_opcodes_are_rfc_6455s():
    assert (ws.OP_CONT, ws.OP_TEXT, ws.OP_BINARY, ws.OP_CLOSE, ws.OP_PING, ws.OP_PONG) == (0, 1, 2, 8, 9, 10)
    frame, _ = ws.decode(bytes([0x89, 0x80]) + MASK)  # type: ignore[misc]
    assert frame == ws.Frame(ws.OP_PING, b"")


def test_a_frame_cant_be_changed():
    with pytest.raises(dataclasses.FrozenInstanceError):
        ws.Frame(2, b"x").payload = b"y"  # type: ignore[misc]


def test_two_bytes_are_enough_for_a_short_frames_size():
    assert ws.frame_size(bytes([0x82, 0x80])) == (6, 0)
    assert ws.frame_size(bytes([0x82])) is None


def test_four_bytes_are_enough_for_a_16_bit_length():
    assert ws.frame_size(bytes([0x82, 0xFE, 0x00, 0x7E])) == (8, 126)
    assert ws.frame_size(bytes([0x82, 0xFE, 0x00])) is None


def test_fin_and_mask_are_each_read_on_their_own_bit():
    with pytest.raises(ws.WsError, match="fragmented"):
        ws.decode(bytes([0x09, 0x81]) + MASK + b"x")  # a ping without FIN
    with pytest.raises(ws.WsError, match="masked"):
        ws.decode(bytes([0x82, 0x01]) + b"x")  # one byte, not masked


def test_control_frames_of_125_bytes_pass_and_126_are_refused():
    frame, _ = ws.decode(ws.client_frame(ws.OP_PING, b"p" * 125))  # type: ignore[misc]
    assert frame.payload == b"p" * 125
    with pytest.raises(ws.WsError, match="control frame too long"):
        ws.decode(ws.client_frame(ws.OP_CLOSE, b"c" * 126))


def test_a_payload_of_exactly_one_mib_is_the_most():
    assert len(ws.encode(ws.OP_BINARY, b"x" * 1_048_576)) == 1_048_576 + 10
    with pytest.raises(ws.WsError, match="too large"):
        ws.encode(ws.OP_BINARY, b"x" * 1_048_577)
    with pytest.raises(ws.WsError, match="too large"):
        ws.decode(bytes([0x82, 0xFF]) + (1_048_577).to_bytes(8, "big") + MASK)


def test_server_frames_use_the_shortest_length_form():
    assert ws.encode(ws.OP_BINARY, b"x" * 125)[:2] == b"\x82\x7d"
    assert ws.encode(ws.OP_BINARY, b"x" * 126)[:4] == b"\x82\x7e\x00\x7e"
    assert ws.encode(ws.OP_BINARY, b"x" * 65535)[:4] == b"\x82\x7e\xff\xff"
    assert ws.encode(ws.OP_BINARY, b"x" * 65536)[:10] == b"\x82\x7f" + (65536).to_bytes(8, "big")


def test_a_phone_frame_without_fin_has_only_its_opcode_in_the_first_byte():
    assert ws.client_frame(ws.OP_BINARY, b"", fin=False)[0] == 0x02
    assert ws.client_frame(ws.OP_TEXT, b"")[0] == 0x81
    assert ws.client_frame(ws.OP_CONT, b"", fin=False)[0] == 0x00
