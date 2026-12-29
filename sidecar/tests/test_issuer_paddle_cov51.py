"""Licence issuer, Paddle adapter (WR-1241), paths test_issuer_paddle doesn't reach: every way a signature header
can be wrong, the clock-skew window on both sides, replays, idempotency on event id, cancel and refund edges, and
malformed signed bodies. Fake sandbox payloads only; nothing reaches Paddle."""

from __future__ import annotations

import datetime as dt
import json

import pytest

from tests.test_issuer_paddle import NOW, SECRET, completed, event, issuer, licence_of, paddle, post  # noqa: F401


def _signed(body: bytes, at: dt.datetime = NOW) -> dict[str, str]:
    return {"Paddle-Signature": paddle.sign(body, SECRET, at)}


def _unchanged(issuer, records=None):  # noqa: F811
    assert issuer.store.events == set() and issuer.store.records == (records or {})


# ---- signature header ----------------------------------------------------------------------------------

@pytest.mark.parametrize("header", [
    None, "", "h1=" + "0" * 64,                             # no ts
    f"ts={int(NOW.timestamp())}",                            # no h1
    f"ts={int(NOW.timestamp())};h1=",                        # an empty h1 doesn't count
    "ts=abc;h1=" + "0" * 64, "ts=-5;h1=" + "0" * 64, "ts=1.5;h1=" + "0" * 64,
    "garbage",
])
def test_a_malformed_or_missing_header_is_401_and_changes_nothing(issuer, header):  # noqa: F811
    headers = {} if header is None else {"Paddle-Signature": header}
    assert issuer.handle(headers, completed(), NOW) == (401, "invalid signature")
    _unchanged(issuer)
    assert list(issuer.log) == ["rejected: signature"]


def test_spaces_around_parts_and_any_header_case_are_read(issuer):  # noqa: F811
    body = completed()
    ts, h1 = paddle.sign(body, SECRET, NOW).split(";")
    assert issuer.handle({"PADDLE-SIGNATURE": f" {ts} ; {h1} "}, body, NOW) == (200, "issued")


def test_no_secret_configured_refuses_everything(issuer):  # noqa: F811
    issuer.webhook_secret = b""
    assert post(issuer, completed(), secret=b"") == (401, "invalid signature")
    _unchanged(issuer)


def test_a_body_over_the_cap_is_refused_before_parsing(issuer):  # noqa: F811
    body = completed()[:-1] + b',"pad":"' + b"x" * paddle.MAX_BODY + b'"}'
    assert post(issuer, body) == (401, "invalid signature")
    _unchanged(issuer)


# ---- clock skew ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("skew, ok", [(-5, True), (5, True), (-6, False), (6, False), (0, True)])
def test_the_signature_time_may_be_off_by_the_tolerance_either_way(issuer, skew, ok):  # noqa: F811
    body = completed()
    status = issuer.handle(_signed(body, NOW + dt.timedelta(seconds=skew)), body, NOW)[0]
    assert status == (200 if ok else 401)


def test_a_captured_request_replayed_later_is_refused(issuer):  # noqa: F811
    body = completed()
    headers = _signed(body)
    assert issuer.handle(headers, body, NOW) == (200, "issued")
    assert issuer.handle(headers, body, NOW + dt.timedelta(seconds=2)) == (200, "duplicate")
    assert issuer.handle(headers, body, NOW + dt.timedelta(minutes=10)) == (401, "invalid signature")


# ---- idempotency ---------------------------------------------------------------------------------------

def test_an_event_id_seen_before_is_a_duplicate_whatever_its_body(issuer):  # noqa: F811
    assert post(issuer, completed(txn="txn_1")) == (200, "issued")
    assert post(issuer, completed(txn="txn_2")) == (200, "duplicate"), "same evt_1, different transaction"
    assert set(issuer.store.records) == {"txn_1"}


def test_the_same_purchase_under_a_new_event_id_issues_once(issuer):  # noqa: F811
    post(issuer, completed())
    before = issuer.store.get("txn_1")
    assert post(issuer, completed(event_id="evt_again", ends=NOW + dt.timedelta(days=999))) == (200, "ignored: already issued")
    assert issuer.store.get("txn_1") == before and issuer.store.seen("evt_again")


def test_a_cancel_before_its_purchase_waits_for_a_retry(issuer):  # noqa: F811
    cancel = event("subscription.canceled", {"id": "sub_1", "canceled_at": (NOW + dt.timedelta(days=3)).isoformat()},
                   event_id="evt_c", occurred=NOW + dt.timedelta(days=3))
    assert post(issuer, cancel) == (409, "retry: unknown subscription")
    assert not issuer.store.seen("evt_c")
    post(issuer, completed())
    assert post(issuer, cancel) == (200, "ended")
    assert issuer.store.get("txn_1").ends == NOW + dt.timedelta(days=3)


# ---- cancel and refund ---------------------------------------------------------------------------------

def test_a_cancel_never_extends_a_licence(issuer):  # noqa: F811
    post(issuer, completed(ends=NOW + dt.timedelta(days=30)))
    later = NOW + dt.timedelta(days=90)
    body = event("subscription.canceled", {"id": "sub_1", "canceled_at": later.isoformat()}, event_id="evt_c",
                 occurred=NOW + dt.timedelta(days=1))
    assert post(issuer, body) == (200, "ended")
    assert issuer.store.get("txn_1").ends == NOW + dt.timedelta(days=30)


def test_a_cancel_without_canceled_at_ends_when_it_happened(issuer):  # noqa: F811
    post(issuer, completed())
    at = NOW + dt.timedelta(days=7)
    assert post(issuer, event("subscription.canceled", {"id": "sub_1"}, event_id="evt_c", occurred=at)) == (200, "ended")
    assert licence_of(issuer).licence.ends == at


def test_a_cancel_or_refund_without_its_id_is_acknowledged_and_ignored(issuer):  # noqa: F811
    post(issuer, completed())
    before = issuer.store.get("txn_1")
    assert post(issuer, event("subscription.canceled", {"status": "canceled"}, event_id="e1")) == (200, "ignored")
    assert post(issuer, event("adjustment.updated", {"action": "refund", "status": "approved", "transaction_id": 7},
                              event_id="e2")) == (200, "ignored")
    assert issuer.store.get("txn_1") == before


def test_a_late_refund_still_revokes_and_keeps_the_newest_time(issuer):  # noqa: F811
    post(issuer, completed())
    newer = NOW + dt.timedelta(days=5)
    post(issuer, event("subscription.canceled", {"id": "sub_1"}, event_id="evt_c", occurred=newer))
    refund = event("adjustment.updated", {"action": "refund", "status": "approved", "transaction_id": "txn_1"},
                   event_id="evt_r", occurred=NOW + dt.timedelta(days=1))
    assert post(issuer, refund) == (200, "revoked")
    record = issuer.store.get("txn_1")
    assert record.revoked and record.updated_at == newer


@pytest.mark.parametrize("data", [
    {"customer_id": "ctm_1", "items": [{"price": {"id": "pri_pro_year"}}]},           # no id
    {"id": "txn_1", "items": []},                                                     # no prices
    {"id": "txn_1", "items": [{"price": {}}, "x", {"price": "pri_pro_year"}]},        # prices that aren't there
    {"id": 5, "items": [{"price": {"id": "pri_pro_year"}}]},
])
def test_a_purchase_without_an_id_or_prices_issues_nothing(issuer, data):  # noqa: F811
    assert post(issuer, event("transaction.completed", data)) == (200, "ignored")
    assert issuer.store.records == {}


# ---- malformed signed bodies ---------------------------------------------------------------------------

def _envelope(**change):
    raw = {"event_id": "evt_1", "event_type": "transaction.completed", "occurred_at": "2026-12-27T12:00:00Z", "data": {}}
    raw.update(change)
    return json.dumps({k: v for k, v in raw.items() if v is not ...}).encode()


@pytest.mark.parametrize("body", [
    b"not json", b"\xff\xfe\x00", b"[]", b"null", b"[" * 5000 + b"]" * 5000,
    _envelope(data=[]), _envelope(data=...), _envelope(event_id=...), _envelope(event_id=""), _envelope(event_id=5),
    _envelope(event_type=None), _envelope(occurred_at=...), _envelope(occurred_at="yesterday"), _envelope(occurred_at=""),
])
def test_a_signed_body_that_isnt_an_event_is_400_and_not_marked(issuer, body):  # noqa: F811
    assert post(issuer, body) == (400, "not an event")
    _unchanged(issuer)
    assert list(issuer.log) == ["rejected: not an event"]


# ---- Security should-fixes (#4208) ---------------------------------------------------------------------

@pytest.mark.parametrize("ts", ["\u0661\u0662\u0663", "\uff11\uff12\uff13", "9" * 40, "9" * 13])
def test_a_non_ascii_or_huge_timestamp_is_401_not_a_crash(issuer, ts):  # noqa: F811
    headers = {"Paddle-Signature": f"ts={ts};h1=" + "0" * 64}
    assert issuer.handle(headers, completed(), NOW) == (401, "invalid signature")
    _unchanged(issuer)


def test_the_outcome_log_keeps_only_the_latest_entries(issuer):  # noqa: F811
    from kf_issuer.issuer import LOG_KEEP
    for _ in range(LOG_KEEP + 50):
        issuer.handle({}, completed(), NOW)
    assert len(issuer.log) == LOG_KEEP


# ---- Second's mutation survivors (#4208) ---------------------------------------------------------------

def _table_issuer():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from kf_issuer.issuer import Issuer
    from kf_issuer.table_store import TableStore

    from tests.test_issuer_paddle import PRICES, FakeTable
    return Issuer(signing_key=Ed25519PrivateKey.generate(), key_id="sandbox-t", webhook_secret=SECRET,
                  subject_salt=b"s", products=PRICES, store=TableStore(FakeTable(), FakeTable()))


def test_a_refund_stays_revoked_after_a_table_storage_round_trip():
    issuer = _table_issuer()  # noqa: F811
    post(issuer, completed())
    refund = event("adjustment.updated", {"action": "refund", "status": "approved", "transaction_id": "txn_1"},
                   event_id="evt_r")
    assert post(issuer, refund) == (200, "revoked")
    assert issuer.store.get("txn_1").revoked is True
    assert licence_of(issuer).licence.revoked is True


@pytest.mark.parametrize("make", ["memory", "table"])
def test_a_cancel_cuts_the_newest_order_on_the_subscription(issuer, make):  # noqa: F811
    if make == "table":
        issuer = _table_issuer()
    later = NOW + dt.timedelta(days=30)
    post(issuer, completed(txn="txn_old"))
    post(issuer, completed(txn="txn_new", event_id="evt_2", occurred=later), now=later)
    cancel_at = NOW + dt.timedelta(days=40)
    cancel = event("subscription.canceled", {"id": "sub_1", "canceled_at": cancel_at.isoformat()},
                   event_id="evt_c", occurred=cancel_at)
    assert post(issuer, cancel, now=cancel_at) == (200, "ended")
    assert issuer.store.get("txn_new").ends == cancel_at
    assert issuer.store.get("txn_old").ends == NOW + dt.timedelta(days=365)


def test_a_timestamp_without_a_zone_is_read_as_utc(issuer):  # noqa: F811
    assert paddle._time("2026-12-29T10:00:00") == dt.datetime(2026, 12, 29, 10, tzinfo=dt.UTC)
    body = json.dumps({"event_id": "evt_n", "event_type": "transaction.completed",
                       "occurred_at": NOW.replace(tzinfo=None).isoformat(), "notification_id": "ntf_1",
                       "data": json.loads(completed())["data"]}).encode()
    assert post(issuer, body) == (200, "issued")
    assert issuer.store.get("txn_1").issued_at.tzinfo is not None
