"""companion/capabilities.py paths its first mutation run (batch 726, docs/quality/mutation/batch-726.md)
left untested: what each phone call asks the run feed for by default, a run that is gone when the phone
cancels it, a message cut only for a failed SQL run, what starting an allowed item answers, and each
capability's input limits, open output and time limit. A stand-in feed records what it was asked."""

from __future__ import annotations

from typing import Any

import pytest

from fabric_desktop.companion import capabilities as caps
from fabric_desktop.integrations.core import IntegrationError


class Feed:
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self.rows = rows or []
        self.asked: list[tuple[Any, ...]] = []

    def list(self, limit: int = 50, active_only: bool = False) -> dict[str, Any]:
        self.asked.append(("list", limit, active_only))
        return {"runs": list(self.rows), "sources": {}}

    def changes(self, since: int, epoch: str) -> dict[str, Any]:
        self.asked.append(("changes", since, epoch))
        return {"runs": [], "reset": False}

    def get(self, run_id: str) -> dict[str, Any] | None:
        return next((r for r in self.rows if r["id"] == run_id), None)


class Svc:
    def __init__(self, feed: Feed) -> None:
        self._companion_feed = feed


def _row(kind: str, message: str) -> dict[str, Any]:
    return {"id": f"{kind}:x", "kind": kind, "state": "failed", "message": message, "can_cancel": True}


def test_each_call_asks_the_feed_for_what_the_phone_expects_by_default():
    feed = Feed()
    svc = Svc(feed)
    caps.get_pc_status(svc, None)
    caps.list_runs(svc, None)
    caps.watch(svc, None)
    assert feed.asked == [("list", 200, True), ("list", 50, False), ("changes", 0, "")]


def test_only_a_failed_sql_run_has_its_message_cut():
    assert caps.for_phone(_row("sql", "Binder Error: value 42"))["message"] == "Binder Error"
    assert caps.for_phone(_row("sql", ""))["message"] == ""
    assert caps.for_phone(_row("notebooks", "Stopped: cell 3 failed"))["message"] == "Stopped: cell 3 failed"


def test_cancelling_a_run_that_is_gone_says_so():
    with pytest.raises(IntegrationError) as e:
        caps.cancel_run(Svc(Feed()), None, "sql:gone")
    assert e.value.code == "not_found"


def test_starting_an_allowed_item_answers_what_started(monkeypatch):
    started = []

    class Allow:
        def __init__(self, svc: Any) -> None:
            pass

        def check(self, item_id: str) -> dict[str, Any]:
            return {"id": item_id, "name": "Daily notebook"}

    class Runner:
        def run_pc_schedule_now(self, schedule_id: str) -> None:
            started.append(schedule_id)

    monkeypatch.setattr(caps, "AllowList", Allow)
    assert caps.start_saved(Runner(), None, "s1") == {"started": "s1", "name": "Daily notebook"}
    assert started == ["s1"]


def test_each_capability_has_its_input_limits_an_open_output_and_its_time_limit():
    got = {c.id: c for c in caps.capabilities()}
    run_id = {"type": "string", "maxLength": 200}
    assert {k: c.input_schema.get("properties") for k, c in got.items()} == {
        "companion_get_pc_status": {},
        "companion_list_runs": {"limit": {"type": "integer", "minimum": 1, "maximum": 200},
                                "active_only": {"type": "boolean"}},
        "companion_watch": {"since": {"type": "integer", "minimum": 0}, "epoch": {"type": "string", "maxLength": 64}},
        "companion_get_run": {"id": run_id},
        "companion_cancel_run": {"id": run_id},
        "companion_list_runnable": {},
        "companion_start_saved": {"item_id": {"type": "string", "maxLength": 64}},
    }
    for c in got.values():
        assert c.output_schema == {"type": "object", "properties": {}}, c.id   # rows carry any field
    assert {k: c.timeout for k, c in got.items() if not c.read_only} == {
        "companion_cancel_run": 30, "companion_start_saved": 30}
