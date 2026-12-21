"""Pairing a phone with this PC by QR code (MC-002; docs/product/mobile-companion-decisions.md).

The person clicks Pair a phone. The PC makes a request: an id, a 32-byte one-time secret and a
120-second expiry, and shows them as a QR code with the PC's companion public key and the
addresses the phone can try. The QR holds no token and nothing about the person: the secret works
once, for two minutes, and only to start a pairing that the person must still approve on the PC.

    kfpair:1?id=<request id>&pc=<PC public key>&k=<secret>&x=<expiry, epoch seconds>&a=<host:port,...>

(keys and secret base64url, no padding)

The phone runs Noise XXpsk3 as initiator with the secret as PSK and a prologue naming the request
and the PC key, so a phone holding another code, or talking to another PC, can't finish. In the
third message it sends who it is: a name, its platform and two P-256 public keys (monitor and
operational, MC-ADR-003), signed by the monitor key over its Noise key and the request id.

The secret is burned on the first attempt, whether it succeeds or not (security design T2, M4).
A request that finished its handshake waits for the person, who sees the phone's name and a
6-digit code that the phone shows too; both are derived from the handshake hash, so a phone in the
middle would show a different code. At most MAX_WAITING requests exist at once.

Nothing here is written to disk, and the QR text is never logged.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode, urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from . import noise

SCHEME = "kfpair"
VERSION = "1"
REQUEST_SECONDS = 120
MAX_WAITING = 3
MAX_ADDRESSES = 8
GRANTS = ("monitor", "monitor_and_run")
PLATFORMS = ("ios", "android")


class PairingError(Exception):
    """A pairing that can't go on. ``code`` is what the phone is told."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64(text: Any, size: int | None = None) -> bytes:
    if not isinstance(text, str) or len(text) > 200 or not text.isascii():
        raise PairingError("invalid", "A key or secret isn't base64url")
    try:
        out = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError):
        raise PairingError("invalid", "A key or secret isn't base64url") from None
    if size is not None and len(out) != size:
        raise PairingError("invalid", "A key or secret has the wrong length")
    return out


def prologue(request_id: str, pc_public: bytes) -> bytes:
    return b"kfpair:1|" + request_id.encode("ascii") + b"|" + pc_public


def code(handshake_hash: bytes) -> str:
    """The 6 digits both screens show, from the handshake hash."""
    n = int.from_bytes(hashlib.sha256(b"kf-pairing-code|" + handshake_hash).digest()[:8], "big") % 1_000_000
    return f"{n:06d}"


def device_statement(noise_public: bytes, request_id: str) -> bytes:
    """What the phone's monitor key signs at pairing: its Noise key, for this request only."""
    return b"kf-device|1|" + request_id.encode("ascii") + b"|" + noise_public


def qr_text(request_id: str, pc_public: bytes, secret: bytes, expires: float, addresses: list[str]) -> str:
    query = {"id": request_id, "pc": b64(pc_public), "k": b64(secret), "x": str(int(expires)),
             "a": ",".join(addresses[:MAX_ADDRESSES])}
    return f"{SCHEME}:{VERSION}?{urlencode(query)}"


def parse_qr(text: str) -> dict[str, Any]:
    """What a phone reads from the code. Used by the tests and the PoC's phone-side checks."""
    if not isinstance(text, str) or len(text) > 2048 or not text.startswith(f"{SCHEME}:{VERSION}?"):
        raise PairingError("invalid", "That isn't a KratosForge pairing code")
    q = {k: v[0] for k, v in parse_qs(urlsplit(text).query, keep_blank_values=True, strict_parsing=True).items()}
    if set(q) != {"id", "pc", "k", "x", "a"}:
        raise PairingError("invalid", "The pairing code is missing a part, or has an extra one")
    return {"id": q["id"], "pc": unb64(q["pc"], 32), "k": unb64(q["k"], 32), "x": int(q["x"]),
            "a": [a for a in q["a"].split(",") if a][:MAX_ADDRESSES]}


def _p256(public: bytes) -> ec.EllipticCurvePublicKey:
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)
    except ValueError:
        raise PairingError("invalid", "A device key isn't a P-256 public key") from None


def _clean(value: Any, limit: int) -> str:
    text = value if isinstance(value, str) else ""
    return "".join(c for c in text if c.isprintable())[:limit].strip()


@dataclass
class Request:
    id: str
    secret: bytes
    created: float
    expires: float
    state: str = "waiting"  # waiting -> handshaking -> approval -> paired | denied; or expired, failed
    handshake: noise.Handshake | None = None
    session: noise.Session | None = None
    device: dict[str, Any] = field(default_factory=dict)
    code: str = ""
    grant: str = ""


class Pairings:
    """The PC's side of pairing requests, in memory only."""

    def __init__(self, pc_static: noise.KeyPair, clock: Callable[[], float] = time.time):
        self.pc = pc_static
        self.clock = clock
        self._lock = threading.Lock()
        self._requests: dict[str, Request] = {}

    def _drop_old(self) -> None:
        now = self.clock()
        for r in self._requests.values():
            if r.state in ("waiting", "handshaking", "approval") and now >= r.expires:
                r.state, r.secret = "expired", b""
        # Ended requests are kept a little while so the page can say what became of them.
        for rid in [rid for rid, r in self._requests.items() if r.state not in ("waiting", "handshaking", "approval")
                    and now - r.created > 2 * REQUEST_SECONDS]:
            del self._requests[rid]

    def new(self, addresses: list[str]) -> dict[str, Any]:
        """Pair a phone: a new request and the text for its QR code."""
        with self._lock:
            self._drop_old()
            if sum(1 for r in self._requests.values() if r.state in ("waiting", "handshaking", "approval")) >= MAX_WAITING:
                raise PairingError("busy", "Three phones are already waiting to pair. Answer or cancel them first.")
            now = self.clock()
            r = Request("pr_" + secrets.token_hex(8), secrets.token_bytes(32), now, now + REQUEST_SECONDS)
            self._requests[r.id] = r
            return {"id": r.id, "qr": qr_text(r.id, self.pc.public, r.secret, r.expires, addresses),
                    "expires_in": REQUEST_SECONDS}

    def cancel(self, request_id: str) -> None:
        with self._lock:
            r = self._requests.get(request_id)
            if r is not None and r.state in ("waiting", "handshaking", "approval"):
                r.state, r.secret = "cancelled", b""

    def _fail(self, r: Request, why: str, message: str) -> PairingError:
        r.state, r.secret, r.handshake = "failed", b"", None
        return PairingError(why, message)

    # ---- the phone's messages, in order

    def first(self, request_id: Any, message: bytes) -> bytes:
        """The phone's first handshake message. Burns the secret: this is the only attempt."""
        with self._lock:
            self._drop_old()
            r = self._requests.get(request_id) if isinstance(request_id, str) else None
            if r is None:
                raise PairingError("unknown", "This pairing code isn't one this PC made, or it's too old. Show a new one.")
            if r.state == "expired":
                raise PairingError("expired", "This code expired. Show a new one on your PC.")
            if r.state != "waiting":
                raise PairingError("used", "This code was already used. If that wasn't you, deny the request on your PC.")
            secret, r.secret = r.secret, b""
            r.state = "handshaking"
            r.handshake = noise.Handshake(noise.XX_PSK3, False, self.pc, psk=secret,
                                          prologue=prologue(r.id, self.pc.public))
            try:
                r.handshake.read(message)
                return r.handshake.write(b"")
            except noise.NoiseError:
                raise self._fail(r, "handshake", "The pairing handshake failed. Show a new code and try again.") from None

    def third(self, request_id: Any, message: bytes) -> str:
        """The phone's last handshake message, with who it is. Returns the 6-digit code; the request
        then waits for the person."""
        with self._lock:
            self._drop_old()
            r = self._requests.get(request_id) if isinstance(request_id, str) else None
            if r is None or r.state != "handshaking" or r.handshake is None:
                raise PairingError("unknown", "No pairing is under way for this code.")
            try:
                payload = r.handshake.read(message)
            except noise.NoiseError:
                raise self._fail(r, "handshake", "The pairing handshake failed. Show a new code and try again.") from None
            assert r.handshake.session is not None
            session = r.handshake.session
            try:
                hello = json.loads(payload.decode("utf-8")) if len(payload) <= 4096 else None
            except (UnicodeDecodeError, ValueError):
                hello = None
            if not isinstance(hello, dict):
                raise self._fail(r, "invalid", "The phone didn't say who it is.")
            try:
                monitor = unb64(hello.get("monitor_key"), 65)
                operational = unb64(hello.get("operational_key"), 65)
                signature = unb64(hello.get("signature"))
                _p256(operational)
                _p256(monitor).verify(signature, device_statement(session.remote_static, r.id),
                                      ec.ECDSA(hashes.SHA256()))
            except (PairingError, InvalidSignature):
                raise self._fail(r, "invalid", "The phone's keys didn't check out.") from None
            if monitor == operational:
                raise self._fail(r, "invalid", "The phone's two keys must differ.")
            platform = hello.get("platform") if hello.get("platform") in PLATFORMS else "unknown"
            r.session, r.handshake = session, None
            r.device = {"name": _clean(hello.get("name"), 60) or "A phone", "platform": platform,
                        "noise_key": session.remote_static, "monitor_key": monitor, "operational_key": operational}
            r.code = code(session.handshake_hash)
            r.state = "approval"
            return r.code

    # ---- the person, on the PC

    def waiting(self) -> list[dict[str, Any]]:
        """Requests the person must answer: the phone's name, platform and the code to compare."""
        with self._lock:
            self._drop_old()
            return [{"id": r.id, "name": r.device["name"], "platform": r.device["platform"], "code": r.code,
                     "expires_in": max(0, int(r.expires - self.clock()))}
                    for r in self._requests.values() if r.state == "approval"]

    def decide(self, request_id: str, approve: bool, grant: str = "monitor") -> dict[str, Any] | None:
        """Allow or deny. Allow gives the device record to store (keys, grant) and keeps the session so
        the phone can be told; deny ends it. Monitor only is the default grant."""
        if grant not in GRANTS:
            raise ValueError(f"grant should be one of {', '.join(GRANTS)}")
        with self._lock:
            self._drop_old()
            r = self._requests.get(request_id)
            if r is None or r.state != "approval":
                raise PairingError("unknown", "That pairing isn't waiting for an answer any more.")
            if not approve:
                r.state, r.session = "denied", None
                return None
            r.state, r.grant = "paired", grant
            return {"device_id": "dv_" + secrets.token_hex(8), "name": r.device["name"], "platform": r.device["platform"],
                    "noise_key": r.device["noise_key"], "monitor_key": r.device["monitor_key"],
                    "operational_key": r.device["operational_key"], "grant": grant, "paired": self.clock()}

    def state(self, request_id: str) -> str | None:
        with self._lock:
            self._drop_old()
            r = self._requests.get(request_id)
            return r.state if r else None

    def session(self, request_id: str) -> noise.Session | None:
        """The finished pairing's session, to tell the phone the answer. Handed over once."""
        with self._lock:
            r = self._requests.get(request_id)
            if r is None or r.state not in ("paired", "approval"):
                return None
            s = r.session
            if r.state == "paired":
                r.session = None
            return s
