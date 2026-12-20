"""WR-834: a renewal OneLake took whose answer never came back no longer loses the lease. A renewal is a
create, an append and a flush, each with a short timeout; while a large upload filled the line, one could land
and its answer time out. The holder's etag was then stale, so the next renewal's If-Match failed and the lease
counted as lost with no other writer about, and the write warned that its lease expired. A lease body now
carries its hold's own mark: a changed file with that mark, or an empty one (a renewal between its create and
flush), is this hold's own and is renewed again. A file another writer wrote is still lost at once, and a lease
left unrenewed for its length is still lost, so a dead writer gives the table up as soon as before. Failed
renewals are tried again sooner than the next beat."""

from __future__ import annotations

import json
import time

from fabric_desktop.leases import Held, Leases, LocalBackend

KEY = "LH_Bronze/dbo.events"


class LostAnswers(LocalBackend):
    """Applies a renewal, then raises as a timed-out answer would, ``lose`` times; ``empty`` leaves the file as
    a renewal between its create and flush does."""

    def __init__(self, folder, lose: int = 1, empty: bool = False):
        super().__init__(folder)
        self.lose, self.empty, self.renewals = lose, empty, 0

    def replace(self, key, data, etag):
        self.renewals += 1
        etag = super().replace(key, b"" if self.empty and self.lose else data, etag)
        if self.lose and etag is not None:
            self.lose -= 1
            raise TimeoutError("read timed out")
        return etag


def _hold(backend, ttl=0.6):
    """Whether the lease was lost, and the lease file's body near the end of the hold."""
    leases = Leases(backend, "me", ttl=ttl)
    with leases.hold(KEY) as held:
        time.sleep(ttl * 1.5)  # several beats: the lost answer, then renewals after it
        lost, body = held.lost, json.loads(backend.read(KEY).data)
        assert body["hold"] == held.mark  # renewed again in full, with this hold's mark
    return lost


def test_a_renewal_whose_answer_was_lost_keeps_the_lease(tmp_path):
    backend = LostAnswers(tmp_path, lose=1)
    assert _hold(backend) is False
    assert backend.renewals >= 3  # renewed again after the lost answer, and on


def test_a_renewal_lost_between_its_create_and_flush_keeps_the_lease(tmp_path):
    backend = LostAnswers(tmp_path, lose=1, empty=True)
    assert _hold(backend) is False


def test_a_file_another_writer_wrote_is_still_lost_at_once(tmp_path):
    backend = LocalBackend(tmp_path)
    leases = Leases(backend, "me", ttl=0.6)
    etag = leases.try_acquire(KEY, hold="mine")
    stored = backend.read(KEY)
    backend.replace(
        KEY,
        json.dumps(
            {"owner": "them", "expires": time.time() + 60, "hold": "theirs"}
        ).encode(),
        stored.etag,
    )
    held = Held(leases, KEY, etag, mark="mine")
    held.start()
    deadline = time.time() + 3
    while not held.lost and time.time() < deadline:
        time.sleep(0.02)
    held.stop()
    assert held.lost
    assert (
        json.loads(backend.read(KEY).data)["owner"] == "them"
    )  # theirs is left as it is


def test_a_hold_without_a_mark_is_lost_on_a_changed_file_as_before(tmp_path):
    backend = LocalBackend(tmp_path)
    leases = Leases(backend, "me", ttl=0.6)
    etag = leases.try_acquire(KEY)
    backend.replace(KEY, b"", backend.read(KEY).etag)
    held = Held(leases, KEY, etag)
    held.start()
    deadline = time.time() + 3
    while not held.lost and time.time() < deadline:
        time.sleep(0.02)
    held.stop()
    assert held.lost
