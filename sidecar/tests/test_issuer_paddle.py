"""Licence issuer, Paddle adapter (WR-1241): fake sandbox payloads only.

The issuer lives in deploy/issuer (outside the app). These tests check the webhook signature, idempotency
on event id, out-of-order events, refund and cancel paths, and that its documents verify with the app's
own verifier (fabric_desktop.commercial.licence_file).
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy" / "issuer"))

from kf_issuer import paddle  # noqa: E402
from kf_issuer.issuer import Issuer, Product  # noqa: E402
from kf_issuer.store import MemoryStore  # noqa: E402

from fabric_desktop.commercial import catalog as cat  # noqa: E402
from fabric_desktop.commercial import licence as lic  # noqa: E402
from fabric_desktop.commercial import licence_file as lf  # noqa: E402

NOW = dt.datetime(2026, 12, 27, 12, tzinfo=dt.timezone.utc)
SECRET = b"pdl_ntfset_fake_for_tests"
PRICES = {"pri_pro_year": Product("professional"), "pri_team_year": Product("team", kind="organization", seats=10),
          "pri_founding": Product("professional", kind="founding", plan="founding_professional")}


@pytest.fixture()
def issuer() -> Issuer:
    return Issuer(signing_key=Ed25519PrivateKey.generate(), key_id="sandbox-issuer-test",
                  webhook_secret=SECRET, subject_salt=b"salt", products=PRICES, store=MemoryStore())


def keys(issuer: Issuer) -> dict[str, bytes]:
    return {issuer.key_id: issuer.signing_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)}


def event(event_type: str, data: dict, *, event_id: str = "evt_1", occurred: dt.datetime = NOW) -> bytes:
    return json.dumps({"event_id": event_id, "event_type": event_type,
                       "occurred_at": occurred.isoformat().replace("+00:00", "Z"),
                       "notification_id": "ntf_1", "data": data}).encode()


def completed(txn: str = "txn_1", price: str = "pri_pro_year", sub: str | None = "sub_1",
              ends: dt.datetime | None = NOW + dt.timedelta(days=365), **kw) -> bytes:
    data = {"id": txn, "customer_id": "ctm_1", "subscription_id": sub, "status": "completed",
            "items": [{"price": {"id": price}, "quantity": 1}]}
    if ends:
        data["billing_period"] = {"starts_at": NOW.isoformat(), "ends_at": ends.isoformat()}
    return event("transaction.completed", data, **kw)


def post(issuer: Issuer, body: bytes, now: dt.datetime = NOW, secret: bytes = SECRET) -> tuple[int, str]:
    return issuer.handle({"Paddle-Signature": paddle.sign(body, secret, now)}, body, now)


def licence_of(issuer: Issuer, ref: str = "txn_1", now: dt.datetime = NOW):
    result = lf.verify(issuer.document(ref, now), cat.load(), now, keys=keys(issuer))
    assert result.ok, result.problems
    return result


# ---- signature ------------------------------------------------------------------------------------------

def test_a_signed_event_is_accepted(issuer):
    assert post(issuer, completed()) == (200, "issued")


@pytest.mark.parametrize("headers", [
    {}, {"Paddle-Signature": ""}, {"Paddle-Signature": "ts=abc;h1=00"}, {"Paddle-Signature": "h1=00"},
    {"Paddle-Signature": f"ts={int(NOW.timestamp())};h1=" + "0" * 64},
])
def test_a_bad_signature_is_401_and_changes_nothing(issuer, headers):
    assert issuer.handle(headers, completed(), NOW)[0] == 401
    assert issuer.store.records == {} and issuer.store.events == set()


def test_a_wrong_secret_or_a_changed_body_is_refused(issuer):
    body = completed()
    assert post(issuer, body, secret=b"other")[0] == 401
    header = paddle.sign(body, SECRET, NOW)
    assert issuer.handle({"paddle-signature": header}, body.replace(b"pri_pro", b"pri_team"), NOW)[0] == 401


def test_an_old_signature_is_refused_as_a_replay(issuer):
    body = completed()
    header = paddle.sign(body, SECRET, NOW - dt.timedelta(seconds=30))
    assert issuer.handle({"Paddle-Signature": header}, body, NOW)[0] == 401


def test_any_matching_h1_passes_during_secret_rotation(issuer):
    body = completed()
    good = paddle.sign(body, SECRET, NOW)
    ts, h1 = good.split(";")
    assert issuer.handle({"Paddle-Signature": f"{ts};h1={'1' * 64};{h1}"}, body, NOW) == (200, "issued")


def test_a_signed_body_that_is_not_an_event_is_400(issuer):
    for body in (b"not json", b"[]", b"[" * 40_000, json.dumps({"event_id": "e", "data": {}}).encode()):
        assert post(issuer, body)[0] == 400


# ---- purchase, idempotency, documents -------------------------------------------------------------------

def test_a_purchase_issues_a_licence_the_app_accepts(issuer):
    post(issuer, completed())
    result = licence_of(issuer)
    assert result.licence.edition == "professional" and lic.state(result.licence, NOW) == "active"
    assert result.licence_id == "txn_1"


def test_the_same_event_twice_is_handled_once(issuer):
    body = completed()
    assert post(issuer, body) == (200, "issued")
    assert post(issuer, body) == (200, "duplicate")
    assert len(issuer.store.records) == 1


def test_a_team_and_a_founding_price_map_to_their_terms(issuer):
    post(issuer, completed("txn_t", "pri_team_year", event_id="e_t"))
    post(issuer, completed("txn_f", "pri_founding", sub=None, ends=None, event_id="e_f"))
    team = licence_of(issuer, "txn_t").licence
    founding = licence_of(issuer, "txn_f").licence
    assert (team.edition, team.kind, team.seats) == ("team", "organization", 10)
    assert founding.plan == "founding_professional" and founding.ends == NOW + dt.timedelta(days=365)


def test_an_unknown_price_issues_nothing(issuer):
    assert post(issuer, completed(price="pri_mystery")) == (200, "ignored: no known price")
    with pytest.raises(LookupError):
        issuer.document("txn_1", NOW)


def test_the_document_names_no_customer_and_revalidates_on_fetch(issuer):
    post(issuer, completed())
    later = NOW + dt.timedelta(days=10)
    doc = issuer.document("txn_1", later)
    assert b"ctm_1" not in doc
    payload = json.loads(lf.b64d(json.loads(doc)["payload"]))
    assert payload["subject"].startswith("sub_") and "ctm_1" not in payload["subject"]
    assert licence_of(issuer, now=later).validated_at == later


def test_the_log_holds_outcomes_only(issuer):
    post(issuer, completed())
    post(issuer, completed(), secret=b"x")
    assert list(issuer.log) == ["issued", "rejected: signature"]


# ---- cancel and refund ----------------------------------------------------------------------------------

def test_a_cancel_ends_the_subscription_licence(issuer):
    post(issuer, completed())
    cancel_at = NOW + dt.timedelta(days=30)
    body = event("subscription.canceled", {"id": "sub_1", "status": "canceled", "canceled_at": cancel_at.isoformat()},
                 event_id="evt_c", occurred=cancel_at)
    assert post(issuer, body, now=cancel_at) == (200, "ended")
    licence = licence_of(issuer, now=cancel_at).licence
    assert licence.ends == cancel_at
    assert lic.state(licence, cancel_at + dt.timedelta(days=31)) == "expired"


def test_an_approved_refund_revokes_and_a_pending_one_does_not(issuer):
    post(issuer, completed())
    pending = event("adjustment.created", {"action": "refund", "status": "pending_approval", "transaction_id": "txn_1"},
                    event_id="evt_a1")
    assert post(issuer, pending)[1].startswith("ignored")
    approved = event("adjustment.updated", {"action": "refund", "status": "approved", "transaction_id": "txn_1"},
                     event_id="evt_a2")
    assert post(issuer, approved) == (200, "revoked")
    licence = licence_of(issuer).licence
    assert lic.state(licence, NOW) == "revoked" and lic.effective_edition(licence, NOW) == "community"


def test_a_chargeback_revokes_and_a_credit_does_not(issuer):
    post(issuer, completed())
    credit = event("adjustment.created", {"action": "credit", "status": "approved", "transaction_id": "txn_1"},
                   event_id="evt_cr")
    assert post(issuer, credit)[1].startswith("ignored")
    chargeback = event("adjustment.created", {"action": "chargeback", "status": "approved", "transaction_id": "txn_1"},
                       event_id="evt_cb")
    assert post(issuer, chargeback) == (200, "revoked")


def test_a_refund_before_its_purchase_waits_for_a_retry(issuer):
    refund = event("adjustment.updated", {"action": "refund", "status": "approved", "transaction_id": "txn_1"},
                   event_id="evt_r")
    assert post(issuer, refund) == (409, "retry: unknown transaction")
    assert not issuer.store.seen("evt_r")
    post(issuer, completed())
    assert post(issuer, refund) == (200, "revoked")


def test_a_stale_cancel_does_not_undo_a_newer_change(issuer):
    post(issuer, completed())
    newer = NOW + dt.timedelta(days=5)
    first = event("subscription.canceled", {"id": "sub_1", "canceled_at": newer.isoformat()}, event_id="e1", occurred=newer)
    post(issuer, first)
    old = event("subscription.canceled", {"id": "sub_1", "canceled_at": (NOW + dt.timedelta(days=50)).isoformat()},
                event_id="e0", occurred=NOW + dt.timedelta(days=1))
    assert post(issuer, old) == (200, "ignored: stale")
    assert licence_of(issuer).licence.ends == newer


def test_bad_times_in_a_signed_event_never_crash(issuer):
    body = event("transaction.completed", {"id": "txn_1", "customer_id": "c", "items": [{"price": {"id": "pri_pro_year"}}],
                                           "billing_period": {"starts_at": "soon", "ends_at": "later"}})
    assert post(issuer, body) == (200, "issued")
    assert licence_of(issuer).licence.ends == NOW + dt.timedelta(days=365)
    bad = json.loads(event("customer.updated", {}))
    bad["occurred_at"] = "whenever"
    assert post(issuer, json.dumps(bad).encode())[0] == 400


def test_other_events_are_acknowledged_and_ignored(issuer):
    assert post(issuer, event("customer.updated", {"id": "ctm_1"}))[0] == 200
    assert issuer.store.records == {}


def test_the_issuer_imports_no_app_code_and_no_network():
    root = Path(__file__).resolve().parents[2] / "deploy" / "issuer" / "kf_issuer"
    text = "\n".join(p.read_text(encoding="utf-8") for p in root.glob("*.py"))
    for name in ("import fabric_desktop", "from fabric_desktop", "import requests", "import urllib",
                 "import socket", "http.client", "os.environ", "open("):
        assert name not in text, name


# ---- Azure Table store (fake table clients) -------------------------------------------------------------

class ResourceNotFoundError(Exception):
    pass


class FakeTable:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict] = {}

    def get_entity(self, partition_key: str, row_key: str) -> dict:
        try:
            return dict(self.rows[(partition_key, row_key)])
        except KeyError:
            raise ResourceNotFoundError(row_key) from None

    def upsert_entity(self, entity: dict) -> None:
        self.rows[(entity["PartitionKey"], entity["RowKey"])] = dict(entity)

    def query_entities(self, query_filter: str, *, parameters: dict) -> list[dict]:
        assert "@sub" in query_filter and "'" + parameters["sub"] not in query_filter  # parameterised, never pasted
        return [dict(r) for r in self.rows.values() if r.get("subscription_id") == parameters["sub"]]


def test_the_table_store_runs_the_whole_flow():
    from kf_issuer.table_store import TableStore

    store = TableStore(FakeTable(), FakeTable())
    issuer = Issuer(signing_key=Ed25519PrivateKey.generate(), key_id="sandbox-t", webhook_secret=SECRET,
                    subject_salt=b"s", products=PRICES, store=store)
    assert not store.seen("evt_1") and store.get("txn_1") is None
    assert post(issuer, completed()) == (200, "issued")
    assert post(issuer, completed()) == (200, "duplicate")
    cancel_at = NOW + dt.timedelta(days=3)
    post(issuer, event("subscription.canceled", {"id": "sub_1", "canceled_at": cancel_at.isoformat()},
                       event_id="evt_c", occurred=cancel_at))
    record = store.get("txn_1")
    assert record is not None and record.ends == cancel_at and record.seats == 1
    assert store.by_subscription("sub_1") == record and store.by_subscription("sub_x") is None
    assert licence_of(issuer).licence.ends == cancel_at


def test_the_table_store_raises_other_errors():
    from kf_issuer.table_store import TableStore

    class Broken(FakeTable):
        def get_entity(self, partition_key: str, row_key: str) -> dict:
            raise ConnectionError("down")

    with pytest.raises(ConnectionError):
        TableStore(Broken(), FakeTable()).seen("evt")
