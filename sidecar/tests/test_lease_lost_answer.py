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
    # ttl=0.6 left about 200 ms for the retry to refill the emptied file before the read: too little on a busy
    # Windows runner (JSONDecodeError on the empty body); 3 s keeps the same beats with room to spare
    assert _hold(backend, ttl=3) is False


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


def test_a_marked_file_is_not_renewed_once_the_lease_ran_out(tmp_path):
    """Fifth on #4110: the hold's own mark renews only within ttl of its last renewal; past it another writer
    could have taken the lease over, so a changed file then means lost."""
    now = [1000.0]
    backend = LocalBackend(tmp_path)
    leases = Leases(backend, "me", ttl=60, clock=lambda: now[0])
    etag = leases.try_acquire(KEY, hold="mine")
    held = Held(leases, KEY, etag, renewed=now[0], mark="mine")
    now[0] += 59.9
    assert held._still_ours(now[0]) is not None  # still inside its length: renewed again
    held = Held(leases, KEY, backend.read(KEY).etag, renewed=1000.0, mark="mine")
    now[0] = 1000.0 + 60
    assert held._still_ours(now[0]) is None  # ran out: lost, whatever the mark says


class _Waits:
    """Held's stop event: records each wait and ends the loop after ``count`` of them."""

    def __init__(self, count):
        self.count, self.waits = count, []

    def wait(self, seconds):
        self.waits.append(seconds)
        return len(self.waits) > self.count

    def set(self):
        pass


class _Fails(LocalBackend):
    """A renewal that raises for the calls listed in ``failing`` (1-based) and works otherwise."""

    def __init__(self, folder, failing):
        super().__init__(folder)
        self.failing, self.calls = set(failing), 0

    def replace(self, key, data, etag):
        self.calls += 1
        if self.calls in self.failing:
            raise TimeoutError("read timed out")
        return super().replace(key, data, etag)


def test_failed_renewals_retry_sooner_doubling_to_the_beat_and_reset_after_one_works(tmp_path):
    """Fifth on #4110: 2, 4, 8 and 16 s after failures in a row, never past the beat (ttl / 3), and the beat
    again once a renewal works (WR-834)."""
    backend = _Fails(tmp_path, failing={1, 2, 3, 4, 5, 7})
    leases = Leases(backend, "me", ttl=60, clock=lambda: 1000.0)  # a fixed clock: never unrenewed past ttl
    etag = leases.try_acquire(KEY, hold="mine")
    backend.calls = 0
    held = Held(leases, KEY, etag, renewed=1000.0, mark="mine")
    held._stop = _Waits(8)
    held._renew()
    assert held._stop.waits == [20.0, 2.0, 4.0, 8.0, 16.0, 20.0, 20.0, 2.0, 20.0]
    assert not held.lost
