"""Held._still_ours (WR-834): after a renewal finds the lease file changed, only a file that carries this hold's
mark (or is empty) is renewed again. A file that is gone, isn't JSON, or is another writer's is lost, and is
left as it is."""
from __future__ import annotations

import json

import pytest

from fabric_desktop.leases import Held, Leases, LocalBackend

KEY = "LH_Bronze/dbo.events"


def _held(tmp_path):
    now = [1000.0]
    backend = LocalBackend(tmp_path)
    leases = Leases(backend, "me", ttl=60, clock=lambda: now[0])
    etag = leases.try_acquire(KEY, hold="mine")
    now[0] += 10
    return backend, Held(leases, KEY, etag, renewed=1000.0, mark="mine"), now


def test_a_lease_file_that_is_gone_is_lost(tmp_path):
    backend, held, now = _held(tmp_path)
    backend._path(KEY).unlink()
    assert held._still_ours(now[0]) is None
    assert backend.read(KEY) is None, "nothing is written back"


@pytest.mark.parametrize("body", [b"{not json", b"[" * 5000 + b"]" * 5000, b'["mine"]', b'{"hold": "theirs"}', b'{"owner": "me"}'])
def test_a_body_that_isnt_this_holds_is_lost_and_left_as_it_is(tmp_path, body):
    backend, held, now = _held(tmp_path)
    backend.replace(KEY, body, backend.read(KEY).etag)
    assert held._still_ours(now[0]) is None
    assert backend.read(KEY).data == body


def test_this_holds_own_body_is_renewed_with_its_mark(tmp_path):
    backend, held, now = _held(tmp_path)
    before = backend.read(KEY).etag
    etag = held._still_ours(now[0])
    stored = backend.read(KEY)
    assert etag == stored.etag and etag != before
    assert json.loads(stored.data)["hold"] == "mine"
