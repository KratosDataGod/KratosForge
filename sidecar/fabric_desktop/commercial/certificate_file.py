"""Signed Academy completion certificates, checked offline (WR-1242, mockup approved by Chris 2026-12-28).

A certificate is a small JSON file in the same envelope as a licence document (licence_file.py), with its
own format name so one can never be read as the other:

    {"format": "kratosforge-certificate@1", "key_id": "...", "payload": "<base64url>", "signature": "<base64url>"}

The issuer signs it once; anyone can check it later in KratosForge without going online. The app only holds
public keys (``licence_file.TRUSTED_KEYS``, empty until an issuer is approved), so nothing on this PC can
make a certificate that checks out. A sandbox key id is never accepted from the default store.

The signed payload names its own type (``"type": "kratosforge-certificate"``) so the separation from licences
is part of what is signed, not only the envelope's format: a licence payload rewrapped as a certificate is
refused, and a licence payload never carries ``type``.

The payload holds only what the certificate prints: the name the learner typed, the path, the date, what
was checked and an anonymous id. Never an email address. A certificate is a KratosForge Academy completion
record, never a vendor certification; ``DISCLAIMER`` says so wherever one is shown.

Pure: checks bytes it is given. No disk, no network, no stored state.
"""

from __future__ import annotations

import binascii
import datetime as dt
import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import licence_file as lf

FORMAT = "kratosforge-certificate@1"
MAX_BYTES = 16 * 1024
NAME_MAX = 80
REASONS = ("ok", "malformed", "unknown_format", "untrusted_key", "bad_signature", "bad_payload")
DISCLAIMER = ("This is a KratosForge Academy completion certificate. It isn't a Microsoft, Databricks or Snowflake "
              "certification and isn't endorsed by them. Exercises were checked by the KratosForge app on the "
              "learner's PC; the practice exam was not proctored.")

CERTIFICATE_ID = re.compile(r"kfc_[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}")
PATH_ID = re.compile(r"[a-z0-9][a-z0-9-]{1,40}")
PAYLOAD_TYPE = "kratosforge-certificate"
_REQUIRED: dict[str, type] = {"type": str, "certificate_id": str, "name": str, "path": str, "path_title": str, "completed_on": str,
                              "issued_at": str, "exercises_passed": int, "exercises_total": int, "best_exam_percent": int}
_OPTIONAL: dict[str, type] = {"subject": str}


@dataclass(frozen=True)
class CertificateCheck:
    reason: str
    certificate: dict[str, Any] | None = None
    key_id: str | None = None
    problems: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return self.reason == "ok"

    def as_dict(self) -> dict[str, Any]:
        """For the screen: what the certificate prints, never its subject id or signature."""
        shown = {k: v for k, v in (self.certificate or {}).items() if k not in ("subject", "type")}
        return {"result": self.reason, "certificate": shown or None}


def clean_name(value: Any) -> str | None:
    """The name for a certificate as typed, trimmed; None when empty, too long or holding control characters."""
    if not isinstance(value, str):
        return None
    name = " ".join(value.split())
    if not 0 < len(name) <= NAME_MAX or any(ord(c) < 32 or 0x7F <= ord(c) < 0xA0 for c in name):
        return None
    return name


def _payload_problems(data: Any) -> list[str]:
    if not isinstance(data, dict):
        return ["payload must be an object"]
    out = [f"unknown field {k!r}" for k in data if k not in _REQUIRED and k not in _OPTIONAL]
    for k, kind in {**_REQUIRED, **_OPTIONAL}.items():
        if k not in data:
            if k in _REQUIRED:
                out.append(f"missing {k}")
            continue
        v = data[k]
        if not isinstance(v, kind) or (kind is int and isinstance(v, bool)):
            out.append(f"{k} must be {kind.__name__}")
    if out:
        return out
    if data["type"] != PAYLOAD_TYPE:
        return [f"type must be {PAYLOAD_TYPE}"]
    if not CERTIFICATE_ID.fullmatch(data["certificate_id"]):
        out.append("certificate_id is not a certificate id")
    if clean_name(data["name"]) != data["name"]:
        out.append("name must be 1 to 80 printable characters")
    title = data["path_title"]
    if not PATH_ID.fullmatch(data["path"]) or not 0 < len(title) <= 120 or any(ord(c) < 32 or 0x7F <= ord(c) < 0xA0 for c in title):
        out.append("path or path_title is not valid")
    try:
        dt.date.fromisoformat(data["completed_on"])
        dt.datetime.fromisoformat(data["issued_at"])
    except ValueError:
        out.append("completed_on or issued_at is not a date")
    total, passed, best = data["exercises_total"], data["exercises_passed"], data["best_exam_percent"]
    if not 0 < total <= 10_000 or not 0 <= passed <= total or not 0 <= best <= 100:
        out.append("exercise counts or exam score are out of range")
    return out


def verify(document: bytes | str, *, keys: Mapping[str, bytes] | None = None) -> CertificateCheck:
    """Check a certificate's envelope, signature and payload. ``keys`` defaults to the app's trusted keys."""
    raw = document.encode("utf-8") if isinstance(document, str) else document
    if not isinstance(raw, (bytes, bytearray)) or not 0 < len(raw) <= MAX_BYTES:
        return CertificateCheck("malformed", problems=("document is empty, too large or not text",))
    try:
        envelope = json.loads(raw)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return CertificateCheck("malformed", problems=("document is not JSON",))
    if not isinstance(envelope, dict) or set(envelope) != {"format", "key_id", "payload", "signature"}:
        return CertificateCheck("malformed", problems=("document needs exactly format, key_id, payload, signature",))
    if envelope["format"] != FORMAT:
        return CertificateCheck("unknown_format", problems=(f"format must be {FORMAT}",))
    key_id = envelope["key_id"]
    if not isinstance(key_id, str) or not 0 < len(key_id) <= 64:
        return CertificateCheck("malformed", problems=("key_id must be a short string",))
    store = lf.TRUSTED_KEYS if keys is None else keys
    public = store.get(key_id)
    if public is None or (keys is None and key_id.startswith(lf.SANDBOX_PREFIX)):
        return CertificateCheck("untrusted_key", key_id=key_id, problems=("no trusted public key for key_id",))
    try:
        payload_bytes, signature = lf.b64d(envelope["payload"]), lf.b64d(envelope["signature"])
    except (ValueError, TypeError, binascii.Error):
        return CertificateCheck("malformed", key_id=key_id, problems=("payload or signature is not base64url",))
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(signature, payload_bytes)
    except (InvalidSignature, ValueError):
        return CertificateCheck("bad_signature", key_id=key_id, problems=("signature does not match",))
    try:
        data = json.loads(payload_bytes)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return CertificateCheck("bad_payload", key_id=key_id, problems=("payload is not JSON",))
    problems = _payload_problems(data)
    if problems:
        return CertificateCheck("bad_payload", key_id=key_id, problems=tuple(problems))
    return CertificateCheck("ok", certificate=dict(data), key_id=key_id)
