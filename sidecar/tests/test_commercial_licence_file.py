"""Signed licence documents (WR-913) and the billing boundary (WR-914).

Valid, expired, tampered, wrong-key and clock-rollback documents; the trusted key store ships empty; the
sandbox key is never accepted from it; last_validated comes only from the signed time, capped at now.
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

from fabric_desktop.commercial import billing
from fabric_desktop.commercial import catalog as cat
from fabric_desktop.commercial import licence as lic
from fabric_desktop.commercial import licence_file as lf
from fabric_desktop.commercial.__main__ import main as cli_main

NOW = dt.datetime(2026, 12, 27, 12, tzinfo=dt.timezone.utc)
CAT = cat.load()


@pytest.fixture()
def issuer() -> billing.SandboxIssuer:
    return billing.SandboxIssuer()


def payload(**extra) -> dict:
    base = {"licence_id": "L-1", "edition": "professional", "kind": "individual",
            "issued_at": NOW.isoformat(), "validated_at": NOW.isoformat(),
            "ends": (NOW + dt.timedelta(days=365)).isoformat()}
    base.update(extra)
    return base


def check(issuer, doc, now=NOW, **kw):
    return lf.verify(doc, CAT, now, keys=issuer.keys(), **kw)


# ---- what ships -----------------------------------------------------------------------------------------

def test_no_trusted_key_ships():
    assert lf.TRUSTED_KEYS == {}


def test_a_valid_document_is_untrusted_without_a_shipped_key(issuer):
    result = lf.verify(issuer.sign(payload()), CAT, NOW)
    assert result.reason == "untrusted_key" and result.licence is None


def test_a_sandbox_key_is_never_accepted_from_the_default_store(issuer, monkeypatch):
    monkeypatch.setattr(lf, "TRUSTED_KEYS", issuer.keys())
    assert lf.verify(issuer.sign(payload()), CAT, NOW).reason == "untrusted_key"


def test_the_sandbox_key_lives_in_memory_and_is_fresh_each_time():
    a, b = billing.SandboxIssuer(), billing.SandboxIssuer()
    assert a.key_id.startswith(lf.SANDBOX_PREFIX) and a.key_id != b.key_id
    assert a.public_key() != b.public_key() and len(a.public_key()) == 32
    assert not any(isinstance(v, bytes) and len(v) > 32 for v in vars(a).values())


# ---- valid, expired, tampered, wrong key, rollback ------------------------------------------------------

def test_a_valid_document_gives_an_active_licence(issuer):
    result = check(issuer, issuer.sign(payload(plan="founding_professional", attributes=["founding_forger"])))
    assert result.ok and result.licence_id == "L-1" and result.key_id == issuer.key_id
    assert lic.state(result.licence, NOW) == "active"
    assert lic.effective_edition(result.licence, NOW) == "professional"
    assert result.licence.attributes == ("founding_forger",)


def test_an_expired_document_verifies_but_falls_back_to_community(issuer):
    ended = payload(ends=(NOW - dt.timedelta(days=90)).isoformat(),
                    issued_at=(NOW - dt.timedelta(days=400)).isoformat(),
                    validated_at=(NOW - dt.timedelta(days=100)).isoformat())
    result = check(issuer, issuer.sign(ended))
    assert result.ok
    assert lic.state(result.licence, NOW) == "expired"
    assert lic.effective_edition(result.licence, NOW) == "community"


def test_a_grace_document_keeps_its_edition(issuer):
    result = check(issuer, issuer.sign(payload(ends=(NOW - dt.timedelta(days=5)).isoformat(),
                                               validated_at=(NOW - dt.timedelta(days=6)).isoformat())))
    assert lic.state(result.licence, NOW) == "grace"


@pytest.mark.parametrize("tamper", [
    lambda env, body: env.update(payload=lf.b64e(body.replace(b"professional", b"enterprise__"))),
    lambda env, body: env.update(payload=lf.b64e(body.replace(b'"L-1"', b'"L-2"'))),
    lambda env, body: env.update(signature=lf.b64e(bytes(64))),
    lambda env, body: env.update(signature=env["signature"][:-2] + ("AA" if env["signature"][-2:] != "AA" else "BB")),
])
def test_a_tampered_document_is_refused(issuer, tamper):
    env = json.loads(issuer.sign(payload()))
    body = lf.b64d(env["payload"])
    tamper(env, body)
    result = check(issuer, json.dumps(env))
    assert result.reason in ("bad_signature", "malformed") and result.licence is None


def test_a_document_signed_by_another_key_is_refused(issuer):
    other = billing.SandboxIssuer()
    doc = other.sign(payload())
    # Same key id, wrong key: signature check fails.
    forged = json.loads(doc)
    forged["key_id"] = issuer.key_id
    assert check(issuer, json.dumps(forged)).reason == "bad_signature"
    # Its own key id, which this caller does not trust.
    assert check(issuer, doc).reason == "untrusted_key"


def test_a_clock_behind_the_signed_time_is_a_rollback(issuer):
    doc = issuer.sign(payload())
    result = check(issuer, doc, now=NOW - dt.timedelta(days=2))
    assert result.reason == "clock_rollback" and result.licence is None
    # Inside the allowed skew it is fine, and last_validated is capped at now.
    early = NOW - lf.CLOCK_SKEW + dt.timedelta(seconds=1)
    result = check(issuer, doc, now=early)
    assert result.ok and result.licence.last_validated == early


def test_a_clock_behind_the_high_water_mark_is_a_rollback(issuer):
    old = issuer.sign(payload(validated_at=(NOW - dt.timedelta(days=40)).isoformat()))
    # The app has already seen a signed time of NOW; the clock is wound back 35 days to revive an old file.
    result = check(issuer, old, now=NOW - dt.timedelta(days=35), high_water=NOW)
    assert result.reason == "clock_rollback"
    assert check(issuer, old, now=NOW, high_water=NOW).ok


def test_last_validated_comes_from_the_signed_time_not_the_clock(issuer):
    signed = NOW - dt.timedelta(days=20)
    result = check(issuer, issuer.sign(payload(validated_at=signed.isoformat())), now=NOW)
    assert result.licence.last_validated == signed
    # The offline window counts from the signed time: 31 days later the licence is in grace.
    assert lic.state(result.licence, signed + dt.timedelta(days=31)) == "grace"


# ---- payload and envelope rules -------------------------------------------------------------------------

@pytest.mark.parametrize("change,needle", [
    ({"edition": "platinum"}, "edition"),
    ({"kind": "lifetime-ish"}, "kind"),
    ({"plan": "free_money"}, "plan"),
    ({"attributes": ["data_god"]}, "attributes"),
    ({"features": ["platform.nope.nothing"]}, "features"),
    ({"seats": -1}, "seats"),
    ({"seats": 0}, "seats"),
    ({"seats": True}, "seats"),
    ({"email": "someone@example.com"}, "not a known field"),
    ({"validated_at": "yesterday"}, "validated_at"),
    ({"licence_id": ""}, "licence_id"),
])
def test_payload_rules(issuer, change, needle):
    result = check(issuer, issuer.sign(payload(**change)))
    assert result.reason == "bad_payload" and any(needle in p for p in result.problems)


@pytest.mark.parametrize("doc,reason", [
    (b"", "malformed"),
    (b"not json", "malformed"),
    (b"[]", "malformed"),
    (b'{"format": "kratosforge-licence@1"}', "malformed"),
    (json.dumps({"format": "other@9", "key_id": "k", "payload": "", "signature": ""}).encode(), "unknown_format"),
    (b"x" * (lf.MAX_BYTES + 1), "malformed"),
    (b"[" * 40_000, "malformed"),
])
def test_envelope_rules(issuer, doc, reason):
    assert check(issuer, doc).reason == reason


def test_the_verification_dict_carries_no_signature_payload_or_subject(issuer):
    out = check(issuer, issuer.sign(payload(subject="opaque-123"))).as_dict()
    text = json.dumps(out)
    assert "opaque-123" not in text and "signature" not in out and "payload" not in out


# ---- billing boundary -----------------------------------------------------------------------------------

def test_activate_fetches_and_verifies(issuer):
    issuer.record("ORDER-9", payload(edition="team", kind="organization", seats=10))
    document, result = billing.activate(issuer, billing.LicenceRequest("ORDER-9"), CAT, NOW, keys=issuer.keys())
    assert document and result.ok and result.licence.seats == 10
    assert lic.effective_edition(result.licence, NOW) == "team"


def test_activate_with_an_unknown_reference_returns_nothing(issuer):
    document, result = billing.activate(issuer, billing.LicenceRequest("NOPE"), CAT, NOW, keys=issuer.keys())
    assert document is None and not result.ok


def test_any_licence_source_works_through_the_boundary(issuer):
    class Bank:  # e.g. an invoice paid by transfer, issued by hand
        name = "invoice"

        def fetch(self, request: billing.LicenceRequest) -> bytes:
            return issuer.sign(payload(licence_id=request.order_ref))

    _, result = billing.activate(Bank(), billing.LicenceRequest("INV-77"), CAT, NOW, keys=issuer.keys())
    assert result.ok and result.licence_id == "INV-77"


def test_sandbox_payload_is_a_valid_payload(issuer):
    result = check(issuer, issuer.sign(billing.sandbox_payload("academy_plus", NOW)))
    assert result.ok and result.licence.edition == "academy_plus"


def test_the_commercial_package_imports_no_payment_sdk():
    import pathlib

    root = pathlib.Path(lf.__file__).parent
    text = "\n".join(p.read_text(encoding="utf-8") for p in root.glob("*.py"))
    for name in ("stripe", "paddle", "lemonsqueezy", "requests", "urllib", "http.client", "socket"):
        assert f"import {name}" not in text and f"from {name}" not in text


# ---- CLI ------------------------------------------------------------------------------------------------

def test_cli_sandbox(capsys):
    assert cli_main(["licence", "sandbox", "team"]) == 0
    out = capsys.readouterr().out
    assert '"ok": true' in out and '"edition": "team"' in out
    assert cli_main(["licence", "sandbox", "platinum"]) == 1


def test_cli_verify(tmp_path, capsys, issuer):
    path = tmp_path / "licence.json"
    path.write_bytes(issuer.sign(payload()))
    assert cli_main(["licence", "verify", str(path)]) == 1
    assert "untrusted_key" in capsys.readouterr().out
    assert cli_main(["licence", "verify", str(path), "--key", f"{issuer.key_id}={issuer.public_key().hex()}"]) == 0
    assert '"state": "active"' in capsys.readouterr().out
    assert cli_main(["licence", "verify", str(path), "--key", "k=zz"]) == 2
    assert cli_main(["licence", "verify", str(tmp_path / "missing.json")]) == 1
    assert cli_main(["licence"]) == 2


def test_a_deeply_nested_signed_payload_is_bad_payload_not_a_crash(issuer):
    body = b"[" * 40_000
    env = {"format": lf.FORMAT, "key_id": issuer.key_id, "payload": lf.b64e(body),
           "signature": lf.b64e(issuer._key.sign(body))}
    assert check(issuer, json.dumps(env)).reason == "bad_payload"


def test_cli_verify_a_nested_file_prints_no_traceback(tmp_path, capsys):
    path = tmp_path / "nested.json"
    path.write_bytes(b"[" * 40_000)
    assert cli_main(["licence", "verify", str(path)]) == 1
    assert "malformed" in capsys.readouterr().out


def test_an_envelope_with_an_extra_key_is_malformed(issuer):
    env = json.loads(issuer.sign(payload()))
    env["note"] = "hello"
    assert check(issuer, json.dumps(env)).reason == "malformed"


def test_a_valid_looking_document_over_the_size_cap_is_malformed(issuer):
    env = json.loads(issuer.sign(payload()))
    env["key_id"] = issuer.key_id
    big = json.dumps(env).replace('"format"', " " * (lf.MAX_BYTES + 1) + '"format"', 1)
    assert json.loads(big) == env  # still a valid, correctly signed document apart from its size
    assert check(issuer, big).reason == "malformed"


def test_signed_seats_are_kept_as_signed(issuer):
    assert check(issuer, issuer.sign(payload(seats=7))).licence.seats == 7
    assert check(issuer, issuer.sign(payload())).licence.seats == 1
