"""Envelope and payload checks in the signed licence reader (WR-913) that no test reached: a bad key_id, a payload
or signature that isn't base64url text, a signed payload that isn't an object, and the module's command line entry."""

from __future__ import annotations

import datetime as dt
import json
import runpy

import pytest

from fabric_desktop.commercial import billing
from fabric_desktop.commercial import catalog as cat
from fabric_desktop.commercial import licence_file as lf

NOW = dt.datetime(2026, 12, 27, 12, tzinfo=dt.timezone.utc)
CAT = cat.load()


@pytest.fixture()
def issuer() -> billing.SandboxIssuer:
    return billing.SandboxIssuer()


def envelope(issuer: billing.SandboxIssuer, **change) -> bytes:
    doc = json.loads(issuer.sign({"licence_id": "L-1"}))
    doc.update(change)
    return json.dumps(doc).encode("utf-8")


@pytest.mark.parametrize("key_id", [123, None, "", "k" * 65])
def test_a_key_id_that_isnt_a_short_string_is_malformed(issuer, key_id):
    result = lf.verify(envelope(issuer, key_id=key_id), CAT, NOW, keys=issuer.keys())
    assert result.reason == "malformed" and result.problems == ("key_id must be a short string",)
    assert result.key_id is None and result.licence is None


def test_a_64_character_key_id_is_long_enough(issuer):
    key_id = "k" * 64
    result = lf.verify(envelope(issuer, key_id=key_id), CAT, NOW, keys={})
    assert result.reason == "untrusted_key" and result.key_id == key_id


@pytest.mark.parametrize("field, value", [
    ("payload", "caf\u00e9"),  # not ASCII
    ("signature", "caf\u00e9"),
    ("payload", 123),  # not text
    ("signature", ["x"]),
    ("payload", "a"),  # one base64 character can't be whole bytes
    ("signature", "abcde"),
])
def test_a_payload_or_signature_that_isnt_base64url_is_malformed(issuer, field, value):
    result = lf.verify(envelope(issuer, **{field: value}), CAT, NOW, keys=issuer.keys())
    assert result.reason == "malformed" and result.key_id == issuer.key_id
    assert result.problems == ("payload or signature is not base64url",)


def test_b64d_round_trips_unpadded_text():
    for raw in (b"", b"a", b"ab", b"abc", bytes(range(256))):
        text = lf.b64e(raw)
        assert "=" not in text and lf.b64d(text) == raw


@pytest.mark.parametrize("signed", [["L-1"], "L-1", 7, None])
def test_a_signed_payload_that_isnt_an_object_is_bad_payload(issuer, signed):
    result = lf.verify(issuer.sign(signed), CAT, NOW, keys=issuer.keys())  # type: ignore[arg-type]
    assert result.reason == "bad_payload" and result.problems == ("payload is not an object",)
    assert result.key_id == issuer.key_id and result.licence is None


def test_the_module_runs_as_a_command(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["fabric_desktop.commercial", "check"])
    with pytest.raises(SystemExit) as stop:
        runpy.run_module("fabric_desktop.commercial", run_name="__main__", alter_sys=False)
    assert stop.value.code == 0
    assert "is consistent." in capsys.readouterr().out
