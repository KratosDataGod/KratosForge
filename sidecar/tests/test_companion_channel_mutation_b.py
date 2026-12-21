"""More tests of a paired phone's calls (companion/channel.py), from a mutation run
(docs/quality/mutation/batch-724.md): the request size cap as a number, a command with no target, an `n`
that isn't a whole number, a signature check that fails oddly, and how long and how many answers are
remembered, oldest first. No phone or relay is reached; the phone is a key pair here."""

from __future__ import annotations

import json
from typing import Any

from fabric_desktop.companion import channel as ch
from fabric_desktop.integrations.audit import IntegrationAudit
from fabric_desktop.integrations.store import IntegrationStore
from tests.test_companion_channel import FakeService, Phone, audit, channel, no_policy, send, store, svc  # noqa: F401


def _sized(size: int) -> bytes:
    fits = json.dumps({"n": 1, "call": "companion_get_pc_status", "args": {}, "pad": ""}).encode()
    return fits.replace(b'"pad": ""', b'"pad": "' + b"x" * (size - len(fits)) + b'"')


def test_a_request_of_16_kib_is_read_and_one_byte_more_isnt(store: IntegrationStore, svc: FakeService,  # noqa: F811
                                                             audit: IntegrationAudit) -> None:  # noqa: F811
    c = channel(store, svc, audit, Phone(store))
    assert json.loads(c.handle(_sized(16 * 1024)))["ok"]
    over = json.loads(c.handle(_sized(16 * 1024 + 1)))
    assert over["error"]["message"] == "That request is too large."


def test_a_signed_command_with_no_target_gets_an_answer(store: IntegrationStore, svc: FakeService,  # noqa: F811
                                                        audit: IntegrationAudit) -> None:  # noqa: F811
    phone = Phone(store)
    c = channel(store, svc, audit, phone)
    rid = "req-00000009"
    out = send(c, n=4, call="companion_cancel_run", args={}, request_id=rid,
               sig=phone.sign(rid, "companion_cancel_run", ""))
    assert out["n"] == 4 and out["ok"] is False and out["error"]["code"] == "invalid_input"
    assert svc.cancelled == []


def test_an_n_that_isnt_a_whole_number_comes_back_as_null(store: IntegrationStore, svc: FakeService,  # noqa: F811
                                                         audit: IntegrationAudit) -> None:  # noqa: F811
    c = channel(store, svc, audit, Phone(store))
    for n in ("7", True, 1.5):
        out = send(c, n=n, call="companion_get_pc_status")
        assert out["ok"] and out["n"] is None, n
    assert send(c, n=7, call="companion_get_pc_status")["n"] == 7


class _OddKey:
    def verify(self, *args: Any) -> None:
        raise RuntimeError("something odd about this signature")


def test_a_signature_check_that_fails_oddly_is_a_refusal(store: IntegrationStore, svc: FakeService,  # noqa: F811
                                                        audit: IntegrationAudit) -> None:  # noqa: F811
    c = channel(store, svc, audit, Phone(store))
    c._operational = _OddKey()  # type: ignore[assignment]
    assert c._signed("c2ln", b"statement") is False


def _counting(answer: dict[str, Any]) -> tuple[list[int], Any]:
    runs: list[int] = []

    def go() -> dict[str, Any]:
        runs.append(1)
        return answer
    return runs, go


def test_an_answer_is_remembered_for_exactly_600_seconds() -> None:
    now = [0.0]
    commands = ch.Commands(clock=lambda: now[0])
    runs, go = _counting({"ok": True, "result": 1})
    commands.once(("p", "r"), go)
    now[0] = 600.0
    commands.once(("p", "r"), go)
    assert len(runs) == 1
    now[0] = 600.5
    commands.once(("p", "r"), go)
    assert len(runs) == 2


def test_a_failure_that_may_have_run_is_remembered() -> None:
    commands = ch.Commands(clock=lambda: 0.0)
    runs, go = _counting({"ok": False, "error": {"code": "failed", "message": "it broke"}})
    commands.once(("p", "r"), go)
    commands.once(("p", "r"), go)
    assert len(runs) == 1


def test_at_most_512_answers_are_remembered_and_the_oldest_goes_first() -> None:
    commands = ch.Commands(clock=lambda: 0.0)
    runs: dict[int, int] = {}

    def once(i: int) -> None:
        def go() -> dict[str, Any]:
            runs[i] = runs.get(i, 0) + 1
            return {"ok": True, "result": i}
        commands.once(("p", str(i)), go)

    for i in range(512):
        once(i)
    once(0)
    assert runs[0] == 1, "512 answers are all remembered"
    once(512)
    once(0)
    assert runs[0] == 2, "the 513th answer pushes out the oldest"
    once(512)
    assert runs[512] == 1, "the newest is kept"
