"""Mutation batch 621: mailbox.py re-scored (docs/quality/mutation/batch-621.md). A request nested too deeply
to read is refused in words, and the largest time in epoch seconds the agent counts with."""

from __future__ import annotations

from types import SimpleNamespace

from fabric_desktop import mailbox


def _box() -> mailbox.Mailbox:
    agent = SimpleNamespace(config=SimpleNamespace(name="etl-01"), clock=lambda: 1_800_000_000.0,
                            has_free_worker=lambda: True, queue=None)
    return mailbox.Mailbox(agent, lambda env: None, ["dev"])


def test_a_request_nested_too_deeply_is_refused_in_words():
    data = b"[" * 30_000 + b"]" * 30_000
    assert len(data) <= mailbox.MAX_REQUEST_BYTES
    request, reason = _box()._parse("dev", "r1", data)
    assert request == {}
    assert reason == ("the request can't be read because it's nested too deeply, "
                      "so write it as one flat JSON object, as the contract shows")


def test_a_time_of_10_to_the_12_seconds_is_not_counted_with():
    assert mailbox._finite_time(1e12) is False
    assert mailbox._finite_time(-1e12) is False
    assert mailbox._finite_time(999_999_999_999.0) is True
