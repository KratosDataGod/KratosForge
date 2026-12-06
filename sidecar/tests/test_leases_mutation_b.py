"""Mutation batch 555: leases.py, re-scored with --kinds all. The file lock makes its folders, the per-request
timeout is a ninth of the lease, a body's expiry is trusted up to a second past its length, and the renewer
tries every third of the length."""

from __future__ import annotations

import json

import pytest

from fabric_desktop import leases as L


def test_the_file_lock_makes_the_folders_it_needs(tmp_path):
    path = tmp_path / "a" / "b" / "x.lock"
    with L._file_lock(path):
        assert path.exists()


@pytest.mark.parametrize("ttl, timeout", [(9, 1.0), (90, 10.0), (540, 60.0), (900, 60.0)])
def test_a_request_waits_a_ninth_of_the_lease_and_never_past_a_minute(ttl, timeout):
    assert L.lease_timeout(ttl) == timeout


def _leases(now):
    return L.Leases(None, "me", ttl=120, clock=lambda: now)


@pytest.mark.parametrize("ahead, expired", [(120.5, False), (121.0, False), (121.5, True)])
def test_a_body_may_run_up_to_a_second_past_its_length_ahead_of_now(ahead, expired):
    """Up to now + length + 1 the body's own expiry is used (still live); past that it is treated as damaged
    and runs out from the file's write, which here was long ago."""
    now = 10_000.0
    body = json.dumps({"expires": now + ahead, "ttl": 120}).encode()
    assert _leases(now)._expired(L.Stored(body, "e", modified=now - 1000.0)) is expired


@pytest.mark.parametrize("written_ago, expired", [(60.0, False), (121.0, True)])
def test_a_body_far_ahead_runs_out_a_length_after_its_file_was_written(written_ago, expired):
    now = 10_000.0
    body = json.dumps({"expires": now + 10 ** 9, "ttl": 120}).encode()
    assert _leases(now)._expired(L.Stored(body, "e", modified=now - written_ago)) is expired


class _Stop:
    def __init__(self):
        self.waits = []

    def wait(self, seconds):
        self.waits.append(seconds)
        return True  # stopped: the loop ends at once


def test_the_renewer_tries_every_third_of_the_length():
    held = L.Held(L.Leases(None, "me", ttl=90, clock=lambda: 0.0), "k", "e")
    held._stop = _Stop()
    held._renew()
    assert held._stop.waits == [30.0]
