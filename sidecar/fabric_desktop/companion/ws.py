"""The small part of WebSocket (RFC 6455) the companion listener needs, in the standard library
(MC-003). Everything a phone sends before it has finished a Noise handshake passes through here,
so this is kept short, bounded and fuzzed (tests/test_companion_ws.py).

What it accepts:
- an HTTP/1.1 GET upgrade whose header block is at most MAX_HEADER bytes, with no ``Origin`` (a
  browser page can't reach the listener) and a valid ``Sec-WebSocket-Key``;
- binary frames, masked (clients must mask), FIN set (no fragmented messages), payload at most
  MAX_PAYLOAD; ping, pong and close control frames of at most 125 bytes.

Anything else is a ``WsError`` and the connection is closed. Text frames are refused: every
message on this channel is a Noise message.
"""

from __future__ import annotations

import base64
import hashlib
import struct
from dataclasses import dataclass

from .. import b64

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_HEADER = 8 * 1024
MAX_PAYLOAD = 1 << 20
PATH = "/v1/companion"

OP_CONT, OP_TEXT, OP_BINARY, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA


class WsError(Exception):
    """The peer broke the protocol; close the connection."""


def parse_upgrade(head: bytes, path: str = PATH) -> str:
    """Check an upgrade request's header block (up to and including the blank line) and return the
    ``Sec-WebSocket-Accept`` to answer with. ``path`` is the one path accepted (the relay has its own)."""
    if len(head) > MAX_HEADER or not head.endswith(b"\r\n\r\n"):
        raise WsError("header too long or not ended")
    try:
        text = head.decode("ascii")
    except UnicodeDecodeError:
        raise WsError("header isn't ASCII") from None
    lines = text[:-4].split("\r\n")
    request = lines[0].split(" ")
    if len(request) != 3 or request[0] != "GET" or request[1] != path or request[2] != "HTTP/1.1":
        raise WsError("not a GET upgrade of the companion path")
    headers: dict[str, str] = {}
    for line in lines[1:]:
        name, sep, value = line.partition(":")
        if not sep or not name or name != name.strip() or any(c in name for c in " \t"):
            raise WsError("malformed header line")
        key = name.lower()
        if key in headers:
            raise WsError("repeated header")
        headers[key] = value.strip()
    if "origin" in headers:
        raise WsError("browser pages can't use the companion listener")
    if "upgrade" not in {t.strip().lower() for t in headers.get("connection", "").split(",")}:
        raise WsError("no Connection: Upgrade")
    if headers.get("upgrade", "").lower() != "websocket" or headers.get("sec-websocket-version") != "13":
        raise WsError("not WebSocket 13")
    key = headers.get("sec-websocket-key", "")
    try:
        if len(b64.decode_exact(key)) != 16:
            raise WsError("bad key")
    except ValueError:
        raise WsError("bad key") from None
    return base64.b64encode(hashlib.sha1(key.encode("ascii") + GUID).digest()).decode("ascii")  # noqa: S324 - SHA-1 is what RFC 6455 fixes for the accept key; it protects nothing


def accept_response(accept: str) -> bytes:
    return ("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode("ascii")


REFUSED = b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"


@dataclass(frozen=True)
class Frame:
    opcode: int
    payload: bytes


def frame_size(head: bytes) -> tuple[int, int] | None:
    """From a frame's first bytes: (header length, payload length), or None if more bytes are needed.
    Refuses what this channel never accepts before the payload is read."""
    if len(head) < 2:
        return None
    b0, b1 = head[0], head[1]
    if b0 & 0x70:
        raise WsError("reserved bits set")
    if not b0 & 0x80:
        raise WsError("fragmented messages aren't accepted")
    opcode = b0 & 0x0F
    if opcode not in (OP_BINARY, OP_CLOSE, OP_PING, OP_PONG):
        raise WsError("only binary and control frames are accepted")
    if not b1 & 0x80:
        raise WsError("client frames must be masked")
    n = b1 & 0x7F
    if opcode >= OP_CLOSE and n > 125:
        raise WsError("control frame too long")
    if n == 126:
        if len(head) < 4:
            return None
        n, size = struct.unpack(">H", head[2:4])[0], 4
        if n < 126:
            raise WsError("length not minimally encoded")
    elif n == 127:
        if len(head) < 10:
            return None
        n, size = struct.unpack(">Q", head[2:10])[0], 10
        if n < 65536:
            raise WsError("length not minimally encoded")
    else:
        size = 2
    if n > MAX_PAYLOAD:
        raise WsError("message too large")
    return size + 4, n


def decode(data: bytes) -> tuple[Frame, int] | None:
    """One frame from the start of ``data``: (frame, bytes used), or None if it isn't all there."""
    sized = frame_size(data[:10])
    if sized is None:
        return None
    header, n = sized
    if len(data) < header + n:
        return None
    mask = data[header - 4:header]
    body = data[header:header + n]
    payload = bytes(b ^ mask[i % 4] for i, b in enumerate(body))
    return Frame(data[0] & 0x0F, payload), header + n


def encode(opcode: int, payload: bytes) -> bytes:
    """A server frame (unmasked, FIN set)."""
    n = len(payload)
    if n > MAX_PAYLOAD:
        raise WsError("message too large")
    if n < 126:
        head = struct.pack(">BB", 0x80 | opcode, n)
    elif n < 65536:
        head = struct.pack(">BBH", 0x80 | opcode, 126, n)
    else:
        head = struct.pack(">BBQ", 0x80 | opcode, 127, n)
    return head + payload


def client_frame(opcode: int, payload: bytes, mask: bytes = b"\x01\x02\x03\x04", fin: bool = True) -> bytes:
    """A masked frame as a phone sends it (for tests and the PoC's own phone-side checks)."""
    n = len(payload)
    b0 = (0x80 if fin else 0) | opcode
    if n < 126:
        head = struct.pack(">BB", b0, 0x80 | n)
    elif n < 65536:
        head = struct.pack(">BBH", b0, 0x80 | 126, n)
    else:
        head = struct.pack(">BBQ", b0, 0x80 | 127, n)
    return head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
