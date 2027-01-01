"""Academy completion certificates (WR-1242): the signed format checked offline, and the Certificates engine calls."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from fabric_desktop import academy_certificate_service as svc_mod
from fabric_desktop import audit, server
from fabric_desktop.academy import exercises
from fabric_desktop.commercial import certificate_file as cf
from fabric_desktop.commercial import licence_file as lf

PAYLOAD = {"type": "kratosforge-certificate", "certificate_id": "kfc_7m2q-9x4d-h3tp", "name": "Alex Morgan", "path": "dp-700",
           "path_title": "Fabric Data Engineer", "completed_on": "2026-12-27", "issued_at": "2026-12-27T12:00:00+00:00",
           "exercises_passed": 102, "exercises_total": 102, "best_exam_percent": 84, "subject": "sub_abc"}


class Signer:
    def __init__(self, key_id: str = "test-1") -> None:
        self.key, self.key_id = Ed25519PrivateKey.generate(), key_id

    def keys(self) -> dict[str, bytes]:
        return {self.key_id: self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)}

    def sign(self, payload: dict, fmt: str = cf.FORMAT) -> bytes:
        body = json.dumps(payload).encode()
        return json.dumps({"format": fmt, "key_id": self.key_id, "payload": lf.b64e(body),
                           "signature": lf.b64e(self.key.sign(body))}).encode()


@pytest.fixture()
def signer(monkeypatch) -> Signer:
    s = Signer()
    monkeypatch.setattr(lf, "TRUSTED_KEYS", s.keys())
    return s


# ---- the format -------------------------------------------------------------------------------------------

def test_a_genuine_certificate_checks_out_and_hides_its_subject(signer):
    check = cf.verify(signer.sign(PAYLOAD))
    assert check.ok and check.certificate["name"] == "Alex Morgan"
    shown = check.as_dict()
    assert shown["result"] == "ok" and not {"subject", "type"} & set(shown["certificate"])


def test_nothing_on_this_pc_can_make_a_certificate_that_checks_out():
    assert lf.TRUSTED_KEYS == {}
    assert cf.verify(Signer().sign(PAYLOAD)).reason == "untrusted_key"
    sandbox = Signer("sandbox-1")
    assert cf.verify(sandbox.sign(PAYLOAD)).reason == "untrusted_key"   # never from the default store
    assert cf.verify(sandbox.sign(PAYLOAD), keys=sandbox.keys()).ok


def test_a_changed_certificate_is_caught(signer):
    doc = json.loads(signer.sign(PAYLOAD))
    body = json.loads(lf.b64d(doc["payload"]))
    body["best_exam_percent"] = 100
    doc["payload"] = lf.b64e(json.dumps(body).encode())
    assert cf.verify(json.dumps(doc)).reason == "bad_signature"


def test_a_licence_is_never_read_as_a_certificate(signer):
    assert cf.verify(signer.sign(PAYLOAD, fmt=lf.FORMAT)).reason == "unknown_format"


def test_rewrapped_payloads_are_refused_both_ways(signer):
    """Security: the separation is in what is signed. A signed licence payload rewrapped as a certificate,
    and a signed certificate payload rewrapped as a licence, are both refused as bad payloads."""
    import datetime as dt

    from fabric_desktop.commercial import catalog as cat
    licence_payload = {"licence_id": "L-1", "edition": "professional", "kind": "individual",
                       "issued_at": "2026-12-27T12:00:00+00:00", "validated_at": "2026-12-27T12:00:00+00:00"}
    as_certificate = cf.verify(signer.sign(licence_payload, fmt=cf.FORMAT))
    assert as_certificate.reason == "bad_payload" and "missing type" in as_certificate.problems
    now = dt.datetime(2026, 12, 28, tzinfo=dt.timezone.utc)
    as_licence = lf.verify(signer.sign(PAYLOAD, fmt=lf.FORMAT), cat.load(), now)
    assert as_licence.reason == "bad_payload" and any("type" in p for p in as_licence.problems)
    assert cf.verify(signer.sign({**PAYLOAD, "type": "kratosforge-licence"})).reason == "bad_payload"


@pytest.mark.parametrize("change", [
    {"extra": 1}, {"name": ""}, {"name": "x" * 81}, {"name": "Alex\u0007"}, {"name": "  Alex  "},
    {"certificate_id": "KFC-1"}, {"path": "../x"}, {"completed_on": "soon"}, {"issued_at": "later"},
    {"exercises_passed": 103}, {"exercises_total": 0}, {"best_exam_percent": 101}, {"best_exam_percent": True},
    {"exercises_total": "102"}, {"path_title": "Fabric\u0007"}, {"type": 1},
])
def test_payload_rules(signer, change):
    assert cf.verify(signer.sign({**PAYLOAD, **change})).reason == "bad_payload"


def test_missing_field_and_non_object_payloads(signer):
    assert cf.verify(signer.sign({k: v for k, v in PAYLOAD.items() if k != "name"})).reason == "bad_payload"
    assert cf.verify(signer.sign(["not", "an", "object"])).reason == "bad_payload"


@pytest.mark.parametrize("doc", [b"", b"{", b"[" * 5000, b"x" * (cf.MAX_BYTES + 1), json.dumps({"format": cf.FORMAT}).encode(),
                                 json.dumps({"format": cf.FORMAT, "key_id": 5, "payload": "", "signature": ""}).encode()])
def test_envelope_rules(signer, doc):
    assert cf.verify(doc).reason == "malformed"


def test_bad_base64_and_unsigned_json(signer):
    good = json.loads(signer.sign(PAYLOAD))
    assert cf.verify(json.dumps({**good, "payload": "caf\u00e9"})).reason == "malformed"
    body = b"not json"
    doc = {**good, "payload": lf.b64e(body), "signature": lf.b64e(signer.key.sign(body))}
    assert cf.verify(json.dumps(doc)).reason == "bad_payload"


def test_clean_name():
    assert cf.clean_name("  Alex   Morgan ") == "Alex Morgan"
    assert cf.clean_name("") is None and cf.clean_name(None) is None and cf.clean_name("a\nb") == "a b"
    assert cf.clean_name("a\u009fb") is None and cf.clean_name("x" * 81) is None


def test_the_disclaimer_says_what_a_certificate_is_not():
    assert "isn't a Microsoft, Databricks or Snowflake certification" in cf.DISCLAIMER and "not proctored" in cf.DISCLAIMER


# ---- the engine calls -------------------------------------------------------------------------------------

class Exams:
    def __init__(self, scores):
        self.scores = scores

    def finished(self, pack):
        return [{"kind": "practice", "result": {"percent": p}} for p in self.scores] + [{"kind": "diagnostic", "result": {"percent": 100}}]


class Svc(svc_mod.AcademyCertificateMixin):
    def __init__(self, passed=(), scores=()):
        self.passed, self.scores = list(passed), list(scores)

    def _profile_path(self):
        return Path("unused")

    def _exam_store(self):
        return Exams(self.scores)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(svc_mod.known_folders, "export_folder", lambda: tmp_path / "Downloads")
    return tmp_path


@pytest.fixture()
def rows(monkeypatch):
    def included(_profile):
        return [{"type": "academy.exercise", "verdict": "passed", "ref": {"id": f"dp-700/{e}"}} for e in Svc.current.passed]
    monkeypatch.setattr(svc_mod.progress, "load", lambda _p: {})
    monkeypatch.setattr(svc_mod.progress, "included", included)


def make(passed=(), scores=()):
    Svc.current = Svc(passed, scores)
    return Svc.current


LIVE = [e["id"] for e in exercises.exercises("dp-700") if e.get("status") == "live"]


def test_methods_are_served_and_only_save_is_audited():
    assert svc_mod.METHODS <= server.METHODS
    assert svc_mod.METHODS - {"academy_certificate_save"} <= audit.READ_ONLY
    assert audit.audited("academy_certificate_save")


def test_requirements_follow_the_learners_own_progress(home, rows):
    out = make(LIVE[:10], [55, 62.4]).academy_certificates("dp-700")
    req = out["requirements"]
    assert (req["exercises_passed"], req["exercises_total"], req["best_exam_percent"]) == (10, len(LIVE), 62)
    assert not out["complete"] and out["gives_certificates"] and out["service"] == "not_set_up"
    assert out["kept"] == [] and "isn't a Microsoft" in out["disclaimer"]
    done = make([*LIVE, "not-a-live-one"], [70]).academy_certificates("dp-700")
    assert done["complete"] and done["requirements"]["exercises_passed"] == len(LIVE)


def test_a_score_just_under_the_bar_never_passes(home, rows):
    req = make(LIVE, [69.5, float("nan"), float("inf"), True]).academy_certificates("dp-700")["requirements"]
    assert req["best_exam_percent"] == 69 and req["exam_done"] is False
    assert make(LIVE, [70.0]).academy_certificates("dp-700")["requirements"]["exam_done"] is True
    assert make(LIVE, [69.5]).academy_certificate_request("dp-700", "Alex") == {"result": "not_complete"}


def test_a_diagnostic_never_counts_as_the_practice_exam(home, rows):
    assert make(LIVE, []).academy_certificates("dp-700")["requirements"]["best_exam_percent"] is None


def test_only_paths_out_of_experimental_give_certificates():
    assert svc_mod.path_gives_certificates("dp-700")
    assert not svc_mod.path_gives_certificates("dbx-de-associate")
    assert not svc_mod.path_gives_certificates("nope")


def test_get_certificate_checks_then_says_the_service_isnt_set_up(home, rows):
    assert make(LIVE, [84]).academy_certificate_request("dp-700", "  ") == {"result": "bad_name"}
    assert make(LIVE[:1], [84]).academy_certificate_request("dp-700", "Alex") == {"result": "not_complete"}
    assert make(LIVE, [84]).academy_certificate_request("dp-700", "Alex Morgan") == {"result": "service_unavailable"}
    assert make(LIVE, [84]).academy_certificate_request("dbx-de-associate", "Alex") == {"result": "path_not_ready"}
    assert not (home / "FabricDesktop" / "academy" / "certificates").exists()


def test_check_a_certificate_file(home, signer):
    assert make().academy_certificate_check(signer.sign(PAYLOAD).decode())["result"] == "ok"
    assert make().academy_certificate_check("{}")["result"] == "malformed"


def test_kept_certificates_are_listed_and_saved_as_signed(home, rows, signer):
    folder = svc_mod._kept_folder()
    folder.mkdir(parents=True)
    doc = signer.sign(PAYLOAD)
    (folder / f"{PAYLOAD['certificate_id']}.json").write_bytes(doc)
    (folder / "kfc_aaaa-bbbb-cccc.json").write_bytes(b"changed")   # left out
    (folder / "kfc_dddd-eeee-ffff.json").write_bytes(b" " * (cf.MAX_BYTES + 1))   # too large: never read
    out = make().academy_certificates("dp-700")
    assert [c["certificate_id"] for c in out["kept"]] == [PAYLOAD["certificate_id"]]
    first = Path(make().academy_certificate_save(PAYLOAD["certificate_id"])["path"])
    second = Path(make().academy_certificate_save(PAYLOAD["certificate_id"])["path"])
    assert first.read_bytes() == doc and first.name == "DP-700 certificate 2026-12-27.json"
    assert second.name == "DP-700 certificate 2026-12-27 (2).json"
    with pytest.raises(ValueError, match="isn't on this PC"):
        make().academy_certificate_save("kfc_aaaa-bbbb-cccc")
    (folder / "kfc_dddd-eeee-ffff.json").write_bytes(doc + b" " * cf.MAX_BYTES)   # too large: never read
    with pytest.raises(ValueError, match="isn't on this PC"):
        make().academy_certificate_save("kfc_dddd-eeee-ffff")
    with pytest.raises(ValueError, match="isn't a certificate ID"):
        make().academy_certificate_save("../../x")
