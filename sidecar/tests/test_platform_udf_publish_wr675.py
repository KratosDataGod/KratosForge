"""WR-675, from live runs on the test workspace (2026-12-07): right after UDF_Platform was published it answered
500 to ensure_schema and issue_keys, and a Finish or repair run again at once was refused with Fabric's publish
cooldown (DeployCooldownBlock), because repair published the same functions again. Now setup publishes
UDF_Platform only when its functions changed (or it's missing), and a call that is safe to repeat backs off
2, 4, 8 and 16 s on a 5xx before the error is said. Fabric is faked: nothing reaches a tenant."""

from __future__ import annotations

import types

import pytest
import requests

from fabric_desktop import retrying
from fabric_desktop.central import setup, udf
from fabric_desktop.central.client import CALL_ATTEMPTS, FabricPlatform

from test_platform_setup_steps import Fabric, platform  # noqa: F401 - platform: the autouse UDF stand-in


def _token():
    return "execute-token"


def _details(out):
    return {s["step"]: s["detail"] for s in out["steps"]}


def _udf_saves(fabric, before):
    return [c for c in fabric.created[before:] if c[0] == "UserDataFunction"]


class Counting(Fabric):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.saved = []

    def save_item(self, ws, item_type, name, definition=None, description=""):
        self.saved.append(item_type)
        return super().save_item(ws, item_type, name, definition, description)


# --------------------------------------------------------------------------- publishing only what changed

def test_repair_doesnt_publish_unchanged_functions_again():
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    assert first["config"]["functions_digest"] and fabric.saved.count("UserDataFunction") == 1
    again = setup.setup(fabric, _token, "dev", existing=first["config"])
    assert _details(again)[setup.FUNCTIONS] == f"Kept {setup.FUNCTIONS}" and again["ready"]
    assert fabric.saved.count("UserDataFunction") == 1  # not published a second time
    assert again["config"]["functions_digest"] == first["config"]["functions_digest"]


def test_changed_functions_are_published(monkeypatch):
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    monkeypatch.setattr(udf, "definition", lambda ws, sql_id: {"parts": [ws, sql_id, "a new function"]})
    again = setup.setup(fabric, _token, "dev", existing=first["config"])
    assert _details(again)[setup.FUNCTIONS] == f"Updated {setup.FUNCTIONS}"
    assert fabric.saved.count("UserDataFunction") == 2
    assert again["config"]["functions_digest"] != first["config"]["functions_digest"]


def test_a_platform_set_up_by_an_older_build_publishes_once_and_then_keeps_it():
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    older = {k: v for k, v in first["config"].items() if k != "functions_digest"}
    out = setup.setup(fabric, _token, "dev", existing=older)
    assert _details(out)[setup.FUNCTIONS] == f"Updated {setup.FUNCTIONS}"
    assert _details(setup.setup(fabric, _token, "dev", existing=out["config"]))[setup.FUNCTIONS] == f"Kept {setup.FUNCTIONS}"


def test_a_udf_deleted_in_fabric_is_published_again_even_when_unchanged():
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    fabric.items = [i for i in fabric.items if i["type"] != "UserDataFunction"]
    out = setup.setup(fabric, _token, "dev", existing=first["config"])
    assert _details(out)[setup.FUNCTIONS] == f"Created {setup.FUNCTIONS}" and out["ready"]
    assert fabric.saved.count("UserDataFunction") == 2


# --------------------------------------------------------------------------- backing off on a busy UDF

class Session:
    def __init__(self, statuses):
        self.statuses = list(statuses)
        self.sent = []

    def post(self, url, json=None, timeout=None, headers=None):
        self.sent.append(url.rsplit("/", 1)[-1])
        status = self.statuses.pop(0)
        body = b'{"output": {"keys": {"A": 1}, "inserted": 1}}' if status == 200 else b"Internal Server Error"
        return types.SimpleNamespace(status_code=status, headers={}, content=body, reason="",
                                     text=body.decode(), json=lambda: __import__("json").loads(body))


def _client(statuses):
    waits = []
    session = Session(statuses)
    return FabricPlatform(_token, "ws", "fn", session=session, sleep=waits.append), session, waits


@pytest.mark.parametrize("op, kw", [("ensure_schema", {}), ("issue_keys", {"name": "customer", "business_keys": ["A"]})])
def test_a_busy_udf_is_waited_on_longer_each_time_then_answers(op, kw):
    client, session, waits = _client([500, 500, 500, 200])
    client.call(op, **kw)
    assert waits == [2.0, 4.0, 8.0] and len(session.sent) == 4


def test_a_udf_that_stays_busy_is_said_after_a_bounded_wait_by_name():
    client, session, waits = _client([500] * CALL_ATTEMPTS)
    with pytest.raises(requests.HTTPError, match="UDF_Platform couldn't be reached to issue keys: Fabric answered 500"):
        client.call("issue_keys", name="customer", business_keys=["A"])
    assert len(session.sent) == CALL_ATTEMPTS == 5 and waits == [2.0, 4.0, 8.0, 16.0]
    assert sum(waits) <= 30


def test_a_change_that_isnt_safe_to_repeat_is_still_never_sent_twice_on_a_500():
    client, session, waits = _client([500])
    client._once = False  # an older UDF_Platform: changes go as they are
    with pytest.raises(requests.HTTPError):
        client.call("save_domain", domain={"name": "Sales"})
    assert len(session.sent) == 1 and waits == []


def test_retry_after_still_wins_over_the_backoff():
    waits = []
    resp = types.SimpleNamespace(status_code=503, headers={"Retry-After": "7"})
    retrying.send_with_retry(lambda: resp, "POST", sleep=waits.append, attempts=3, safe=True, backoff=True)
    assert waits == [7.0, 7.0]


def test_without_backoff_the_wait_stays_the_same():
    waits = []
    resp = types.SimpleNamespace(status_code=503, headers={})
    retrying.send_with_retry(lambda: resp, "POST", sleep=waits.append, attempts=3, safe=True)
    assert waits == [2.0, 2.0]
