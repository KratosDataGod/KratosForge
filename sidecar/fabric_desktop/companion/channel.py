"""One paired phone's calls, after its Noise session is up (MC-005; security design T8 to T12).

The phone sends one JSON request per Noise message and gets one JSON answer:

    {"n": 7, "call": "companion_list_runs", "args": {...}}
    {"n": 8, "call": "companion_cancel_run", "args": {"id": "sql:ex_1"}, "request_id": "r-...", "sig": "<b64 DER>"}

Every call goes through ``Registry.invoke`` as the phone's client, on channel ``companion-lan`` or
``companion-relay``, so permissions, the phone switch, policy and the audit trail apply. A call whose
permission is RUN_SAVED_ITEMS (a command) also needs:

- ``request_id``: the phone's own id for this command. The same id from the same phone gets the
  first answer again and never runs twice, even when the two arrive at once;
- ``sig``: an ECDSA P-256 / SHA-256 signature by the phone's operational key, the one the phone only
  uses after Face ID, fingerprint or passcode, over ``statement()``: this session's handshake hash,
  the request id, the capability, its target and the preset. A command signed for another session,
  another run or another capability doesn't verify. A bad or missing signature is refused and audited.

An answer is ``{"n", "ok": true, "result"}`` or ``{"n", "ok": false, "error": {"code", "message"}}``.
Anything that isn't a request this module understands is refused with ``invalid_input``; nothing a phone
sends can name a Python attribute, a file or a command.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import OrderedDict
from typing import Any, Callable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from ..integrations.core import CallContext, Caller, IntegrationError
from ..integrations.permissions import COMPANION_CHANNELS
from ..integrations.registry import COMPANION_PERMISSIONS, Registry
from .pairing import unb64

MAX_REQUEST = 16 * 1024
REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
REMEMBER_SECONDS = 600
REMEMBER_MAX = 512
CALL_TIMEOUT = 30.0
# Answers that mean the command never ran: not remembered, so the same request id can try again.
NOT_RUN = ("integrations_disabled", "permission_denied", "invalid_input", "not_found", "unavailable")


def statement(handshake_hash: bytes, request_id: str, call: str, target: str, preset: str = "") -> bytes:
    """What the operational key signs. Each part is length-prefixed, so no two commands sign the same bytes."""
    out = b"kfop:1"
    for part in (handshake_hash, request_id.encode(), call.encode(), target.encode(), preset.encode()):
        out += len(part).to_bytes(2, "big") + part
    return out


def _target(args: dict[str, Any]) -> str:
    for key in ("id", "item_id"):
        if isinstance(args.get(key), str):
            return str(args[key])
    return ""


class Commands:
    """Answers to commands by (phone, request id), for REMEMBER_SECONDS, so a command the phone sends
    again (it lost the answer, or tapped twice) runs once. Shared by every channel of this engine."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self._lock = threading.Lock()
        self._done: OrderedDict[tuple[str, str], tuple[float, dict[str, Any]]] = OrderedDict()
        self._running: dict[tuple[str, str], threading.Event] = {}

    def _forget_old(self) -> None:
        now = self.clock()
        while self._done and (len(self._done) > REMEMBER_MAX or now - next(iter(self._done.values()))[0] > REMEMBER_SECONDS):
            self._done.popitem(last=False)

    def once(self, key: tuple[str, str], run: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        while True:
            with self._lock:
                self._forget_old()
                if key in self._done:
                    return self._done[key][1]
                waiting = self._running.get(key)
                if waiting is None:
                    mine = self._running[key] = threading.Event()
                    break
            waiting.wait(CALL_TIMEOUT + 5)
        try:
            answer = run()
            if answer.get("ok") or answer.get("error", {}).get("code") not in NOT_RUN:
                with self._lock:
                    self._done[key] = (self.clock(), answer)
            return answer
        finally:
            with self._lock:
                self._running.pop(key, None)
            mine.set()


class CompanionChannel:
    def __init__(self, registry: Registry, service: Any, client: dict[str, Any], handshake_hash: bytes,
                 channel: str, commands: Commands):
        if channel not in COMPANION_CHANNELS:
            raise ValueError(f"channel is one of {', '.join(COMPANION_CHANNELS)}")
        self.registry, self.service, self.client = registry, service, client
        self.handshake_hash, self.channel, self.commands = handshake_hash, channel, commands
        key = (client.get("device_keys") or {}).get("operational") or ""
        try:
            self._operational: ec.EllipticCurvePublicKey | None = ec.EllipticCurvePublicKey.from_encoded_point(
                ec.SECP256R1(), unb64(key, 65))
        except Exception:  # noqa: BLE001 - no usable key: every command is refused
            self._operational = None

    def _ctx(self) -> CallContext:
        return CallContext(Caller(self.client["id"], self.channel, self.client.get("name", "")), timeout=CALL_TIMEOUT)

    def handle(self, message: bytes) -> bytes:
        n: Any = None
        try:
            if len(message) > MAX_REQUEST:
                raise IntegrationError("invalid_input", "That request is too large.")
            try:
                request = json.loads(message.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                raise IntegrationError("invalid_input", "That request isn't JSON.") from None
            if not isinstance(request, dict):
                raise IntegrationError("invalid_input", "A request is a JSON object.")
            n = request.get("n") if isinstance(request.get("n"), int) and not isinstance(request.get("n"), bool) else None
            call, args = request.get("call"), request.get("args", {})
            if not isinstance(call, str) or not isinstance(args, dict):
                raise IntegrationError("invalid_input", "A request names a call and gives its arguments as an object.")
            answer = self._call(call, args, request)
        except IntegrationError as exc:
            answer = {"ok": False, "error": {"code": exc.code, "message": exc.message}}
        return json.dumps({"n": n} | answer, separators=(",", ":"), default=str).encode()

    def _call(self, call: str, args: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        cap = self.registry.get(call)
        if cap is None or cap.permission not in COMPANION_PERMISSIONS:
            return self._invoke(call, args)
        request_id, sig = request.get("request_id"), request.get("sig")
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            return self._refuse(call, args, IntegrationError("invalid_input", "A command needs a request_id."))
        preset = request.get("preset", "")
        if not isinstance(preset, str):
            return self._refuse(call, args, IntegrationError("invalid_input", "preset is a string."))
        if not self._signed(sig, statement(self.handshake_hash, request_id, call, _target(args), preset)):
            return self._refuse(call, args, IntegrationError(
                "permission_denied", "This command wasn't confirmed on the phone. Confirm it with Face ID, "
                "fingerprint or passcode and try again."))
        return self.commands.once((self.client["id"], request_id), lambda: self._invoke(call, args))

    def _signed(self, sig: Any, signed: bytes) -> bool:
        if self._operational is None or not isinstance(sig, str):
            return False
        try:
            self._operational.verify(unb64(sig), signed, ec.ECDSA(hashes.SHA256()))
            return True
        except (InvalidSignature, ValueError, TypeError):
            return False
        except Exception:  # noqa: BLE001 - anything odd about the signature is a refusal  # silent-ok: refusing is the answer
            return False

    def _refuse(self, call: str, args: dict[str, Any], error: IntegrationError) -> dict[str, Any]:
        self.registry.refused(self._ctx(), call, args, error)
        raise error

    def _invoke(self, call: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            return {"ok": True, "result": self.registry.invoke(self.service, call, args, self._ctx())}
        except IntegrationError as exc:
            return {"ok": False, "error": {"code": exc.code, "message": exc.message}}
