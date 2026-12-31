"""Licence issuer HTTP routes (WR-1241): a bad shape, an unknown order or a path-like value is a 404 that never
reads the store; a real order gets a signed document that the app accepts. Fake sandbox data only."""

from __future__ import annotations

import pytest

from tests.test_issuer_paddle import NOW, SECRET, completed, issuer, keys, paddle, post  # noqa: F401
from kf_issuer import routes  # noqa: E402  (test_issuer_paddle puts deploy/issuer on sys.path)

from fabric_desktop.commercial import catalog as cat
from fabric_desktop.commercial import licence_file as lf

TXN = "txn_" + "a1" * 13   # the shape of a Paddle transaction id


class CountingStore:
    def __init__(self, inner):
        self.inner, self.reads = inner, 0

    def get(self, order_ref):
        self.reads += 1
        return self.inner.get(order_ref)

    def __getattr__(self, name):
        return getattr(self.inner, name)


@pytest.fixture
def counted(issuer):  # noqa: F811
    issuer.store = CountingStore(issuer.store)
    return issuer


@pytest.mark.parametrize("ref", [
    "", "txn_1", "TXN_" + "a" * 26, "txn_" + "A" * 26, "txn_" + "a" * 25, "txn_" + "a" * 27,
    "txn_../x", "txn_..%2Fx", "%2F", "../" + TXN, TXN + "/..", TXN + "%00", TXN + "\n", " " + TXN,
    "txn_" + "a" * 10_000, "\u0074xn_" + "\uff41" * 26, None, 7, b"txn_" + b"a" * 26,
])
def test_a_bad_shape_is_404_without_reading_the_store(counted, ref):
    assert routes.licence(ref, counted, NOW) == routes.NOT_FOUND
    assert counted.store.reads == 0


def test_an_unknown_order_of_the_right_shape_is_the_same_404(counted):
    assert routes.licence(TXN, counted, NOW) == routes.NOT_FOUND
    assert counted.store.reads == 1


def test_a_known_order_gets_a_signed_document_the_app_accepts(issuer):  # noqa: F811
    assert post(issuer, completed(txn=TXN))[0] == 200
    status, body, headers = routes.licence(TXN, issuer, NOW)
    assert status == 200 and headers == {"Content-Type": "application/json", "Cache-Control": "no-store"}
    assert lf.verify(body, cat.load(), NOW, keys=keys(issuer)).ok


def test_the_webhook_route_passes_the_issuer_outcome_through(issuer):  # noqa: F811
    body = completed(txn=TXN)
    assert routes.webhook(issuer, {"Paddle-Signature": paddle.sign(body, SECRET, NOW)}, body, NOW) == (200, b"issued", {})
    assert routes.webhook(issuer, {}, body, NOW) == (401, b"invalid signature", {})
