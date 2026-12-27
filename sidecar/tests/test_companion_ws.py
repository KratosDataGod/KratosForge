"""The companion listener's WebSocket parsing (MC-003): what a phone may send before Noise, and a
seeded fuzz of both parsers (release-blocking per the security design, T14)."""

from __future__ import annotations

import base64
import random

import pytest

from fabric_desktop.companion import ws

KEY = base64.b64encode(b"0123456789abcdef").decode()


def upgrade(*extra: str, path: str = ws.PATH, key: str = KEY) -> bytes:
    lines = [f"GET {path} HTTP/1.1", "Host: 192.168.1.20:51515", "Connection: Upgrade", "Upgrade: websocket",
             "Sec-WebSocket-Version: 13", f"Sec-WebSocket-Key: {key}", *extra]
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


def test_a_good_upgrade_gets_the_rfc_accept_value() -> None:
    # RFC 6455 section 1.3's own example key and answer.
    head = upgrade(key="dGhlIHNhbXBsZSBub25jZQ==")
    assert ws.parse_upgrade(head) == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="
    assert b"101 Switching Protocols" in ws.accept_response("x")


@pytest.mark.parametrize("head", [
    upgrade("Origin: https://evil.example"),
    upgrade(path="/"),
    upgrade(key="short"),
    upgrade(key="!!!!"),
    upgrade("Connection: keep-alive"),
    upgrade("Sec-WebSocket-Version: 13"),
    upgrade().replace(b"GET", b"POST"),
    upgrade().replace(b"HTTP/1.1", b"HTTP/1.0", 1),
    upgrade().replace(b"websocket", b"h2c"),
    upgrade("Bad Header Line"),
    upgrade(" X: folded"),
    upgrade("X-Pad: " + "a" * ws.MAX_HEADER),
    upgrade()[:-2],
    upgrade().replace(b"Host", "Hést".encode()),
])
def test_bad_upgrades_are_refused(head: bytes) -> None:
    with pytest.raises(ws.WsError):
        ws.parse_upgrade(head)


@pytest.mark.parametrize("size", [0, 1, 125, 126, 65535, 65536, ws.MAX_PAYLOAD])
def test_frames_round_trip_at_each_length_encoding(size: int) -> None:
    payload = bytes(range(256)) * (size // 256) + bytes(size % 256)
    frame, used = ws.decode(ws.client_frame(ws.OP_BINARY, payload))  # type: ignore[misc]
    assert frame == ws.Frame(ws.OP_BINARY, payload) and used == len(ws.client_frame(ws.OP_BINARY, payload))


def test_partial_frames_ask_for_more() -> None:
    whole = ws.client_frame(ws.OP_BINARY, b"x" * 300)
    for cut in (0, 1, 3, 7, len(whole) - 1):
        assert ws.decode(whole[:cut]) is None


@pytest.mark.parametrize("data", [
    ws.client_frame(ws.OP_TEXT, b"hi"),
    ws.client_frame(ws.OP_BINARY, b"hi", fin=False),
    ws.client_frame(ws.OP_CONT, b"hi"),
    ws.client_frame(ws.OP_PING, b"x" * 126),
    bytes([0x82, 0x02]) + b"hi",  # not masked
    bytes([0xC2, 0x82]) + b"\x00" * 6,  # reserved bit
    bytes([0x82, 0xFE, 0x00, 0x05]) + b"\x00" * 9,  # 16-bit length for a short payload
    bytes([0x82, 0xFF]) + (100).to_bytes(8, "big") + b"\x00" * 4,  # 64-bit length for a short payload
    bytes([0x82, 0xFF]) + (ws.MAX_PAYLOAD + 1).to_bytes(8, "big"),  # too large, refused before reading it
    bytes([0x8B, 0x80]) + b"\x00" * 4,  # unknown opcode
])
def test_bad_frames_are_refused(data: bytes) -> None:
    with pytest.raises(ws.WsError):
        ws.decode(data)


def test_server_frames() -> None:
    assert ws.encode(ws.OP_BINARY, b"hi") == b"\x82\x02hi"
    assert ws.encode(ws.OP_BINARY, b"x" * 200)[:4] == b"\x82\x7e\x00\xc8"
    assert ws.encode(ws.OP_BINARY, b"x" * 70000)[:2] == b"\x82\x7f"
    with pytest.raises(ws.WsError):
        ws.encode(ws.OP_BINARY, b"x" * (ws.MAX_PAYLOAD + 1))


def test_fuzz_the_frame_parser() -> None:
    """Random and mutated bytes: decode only ever returns a frame, None, or WsError."""
    rng = random.Random(3408)
    seeds = [ws.client_frame(op, rng.randbytes(n)) for op, n in
             ((ws.OP_BINARY, 0), (ws.OP_BINARY, 200), (ws.OP_BINARY, 70000), (ws.OP_PING, 5), (ws.OP_CLOSE, 2))]
    for _ in range(20000):
        if rng.random() < 0.5:
            data = bytearray(rng.choice(seeds))
            for _ in range(rng.randint(1, 4)):
                data[rng.randrange(len(data))] = rng.randrange(256)
            data = data[:rng.randint(0, len(data))]
        else:
            data = bytearray(rng.randbytes(rng.randint(0, 40)))
        try:
            out = ws.decode(bytes(data))
        except ws.WsError:
            continue
        if out is not None:
            frame, used = out
            assert 0 < used <= len(data) and len(frame.payload) <= ws.MAX_PAYLOAD


def test_fuzz_the_upgrade_parser() -> None:
    rng = random.Random(1408)
    good = upgrade()
    accepted = 0
    for _ in range(20000):
        data = bytearray(good)
        for _ in range(rng.randint(0, 3)):
            data[rng.randrange(len(data))] = rng.randrange(256)
        try:
            ws.parse_upgrade(bytes(data))
            accepted += 1
        except ws.WsError:
            pass
    assert accepted > 0  # some mutations are harmless (a Host value), and none crash
