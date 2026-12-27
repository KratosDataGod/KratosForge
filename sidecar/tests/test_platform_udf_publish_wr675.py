"""WR-675, from live runs on the test workspace (2026-12-07): right after UDF_Platform was published it answered
500 to ensure_schema and issue_keys, and a Finish or repair run again at once was refused with Fabric's publish
cooldown (DeployCooldownBlock), because repair published the same functions again. Now setup publishes
UDF_Platform only when the code Fabric has differs from this build's (read back from Fabric, never trusted from
this PC), or can't be read, or the item is missing, and a call that is safe to repeat backs off
2, 4, 8 and 16 s on a 5xx before the error is said. Fabric is faked: nothing reaches a tenant."""

from __future__ import annotations

import base64
import json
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


SETTINGS = {"runtime": "PYTHON",
            "connectedDataSources": [{"alias": "platform", "artifactId": "sql-1", "artifactType": "SqlDbNative",
                                      "workspaceId": "ws-1"}],
            "functions": [{"name": "issue_keys", "isPublicEndpointEnabled": True}],
            "libraries": {"public": [], "private": []}}
CODE = {"function_app.py": "def issue_keys(): ...", "resources/functions.json": "{}",
        "definition.json": json.dumps(SETTINGS)}


def _settings(**changed):
    return json.dumps(dict(SETTINGS, **changed))


class Counting(Fabric):
    """Fabric with getDefinition: answers each UDF's definition as published, in Fabric's base64 parts."""

    def __init__(self, *a, unreadable=False, **kw):
        super().__init__(*a, **kw)
        self.saved = []
        self.unreadable = unreadable

    def save_item(self, ws, item_type, name, definition=None, description=""):
        self.saved.append(item_type)
        return super().save_item(ws, item_type, name, definition, description)

    def get_item_definition(self, ws, item_id, fmt=None):
        if self.unreadable:
            raise RuntimeError("Fabric didn't send the item's definition")
        files = next(i for i in self.items if i["id"] == item_id)["definition"]
        return {"definition": {"parts": [{"path": p, "payload": base64.b64encode(t.encode()).decode(),
                                          "payloadType": "InlineBase64"} for p, t in files.items()]}}


@pytest.fixture
def code(monkeypatch):
    monkeypatch.setattr(udf, "definition", lambda ws, sql_id: dict(CODE))


def _udf(fabric):
    return next(i for i in fabric.items if i["type"] == "UserDataFunction")


# --------------------------------------------------------------------------- publishing only what changed

def test_repair_doesnt_publish_the_same_code_again(code):
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    again = setup.setup(fabric, _token, "dev", existing=first["config"])
    assert _details(again)[setup.FUNCTIONS] == f"Kept {setup.FUNCTIONS}" and again["ready"]
    assert fabric.saved.count("UserDataFunction") == 1  # not published a second time


def test_code_changed_in_fabric_is_put_back(code):
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    _udf(fabric)["definition"] = dict(CODE, **{"function_app.py": "def issue_keys(): return 'edited in Fabric'"})
    again = setup.setup(fabric, _token, "dev", existing=first["config"])
    assert _details(again)[setup.FUNCTIONS] == f"Updated {setup.FUNCTIONS}"
    assert _udf(fabric)["definition"]["function_app.py"] == CODE["function_app.py"]


def test_function_metadata_changed_in_fabric_is_put_back(code):
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    _udf(fabric)["definition"] = dict(CODE, **{"resources/functions.json": '{"edited": true}'})
    assert _details(setup.setup(fabric, _token, "dev", existing=first["config"]))[setup.FUNCTIONS] == (
        f"Updated {setup.FUNCTIONS}")


@pytest.mark.parametrize("edited", [
    {"connectedDataSources": [{"alias": "platform", "artifactId": "another-db", "artifactType": "SqlDbNative",
                               "workspaceId": "ws-1"}]},
    {"connectedDataSources": [{"alias": "platform", "artifactId": "sql-1", "artifactType": "SqlDbNative",
                               "workspaceId": "another-ws"}]},
    {"connectedDataSources": []},
    {"functions": [{"name": "issue_keys", "isPublicEndpointEnabled": False}]},
    {"libraries": {"public": [], "private": [{"name": "someone-elses.whl"}]}},
])
def test_a_connection_or_setting_changed_in_fabric_is_put_back(code, edited):
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    _udf(fabric)["definition"] = dict(CODE, **{"definition.json": _settings(**edited)})
    again = setup.setup(fabric, _token, "dev", existing=first["config"])
    assert _details(again)[setup.FUNCTIONS] == f"Updated {setup.FUNCTIONS}"
    assert json.loads(_udf(fabric)["definition"]["definition.json"]) == SETTINGS


def test_settings_fabric_adds_of_its_own_dont_cause_a_publish(code):
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    _udf(fabric)["definition"] = dict(CODE, **{"definition.json": json.dumps(dict(SETTINGS, **{"$schema": "x"}),
                                                                           indent=4)})
    assert _details(setup.setup(fabric, _token, "dev", existing=first["config"]))[setup.FUNCTIONS] == (
        f"Kept {setup.FUNCTIONS}")


@pytest.mark.parametrize("published", ["not json", "[]", None])
def test_a_definition_json_that_cant_be_read_is_put_back(code, published):
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    files = dict(CODE)
    if published is None:
        del files["definition.json"]
    else:
        files["definition.json"] = published
    _udf(fabric)["definition"] = files
    assert _details(setup.setup(fabric, _token, "dev", existing=first["config"]))[setup.FUNCTIONS] == (
        f"Updated {setup.FUNCTIONS}")


def test_a_new_build_with_other_code_publishes_it(code, monkeypatch):
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    monkeypatch.setattr(udf, "definition", lambda ws, sql_id: dict(CODE, **{"function_app.py": "def new(): ..."}))
    assert _details(setup.setup(fabric, _token, "dev", existing=first["config"]))[setup.FUNCTIONS] == (
        f"Updated {setup.FUNCTIONS}")


def test_a_definition_fabric_wont_send_is_published_again(code):
    fabric = Counting(unreadable=True)
    first = setup.setup(fabric, _token, "dev")
    again = setup.setup(fabric, _token, "dev", existing=first["config"])
    assert _details(again)[setup.FUNCTIONS] == f"Updated {setup.FUNCTIONS}" and again["ready"]
    assert fabric.saved.count("UserDataFunction") == 2


def test_a_udf_deleted_in_fabric_is_created_again(code):
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    fabric.items = [i for i in fabric.items if i["type"] != "UserDataFunction"]
    out = setup.setup(fabric, _token, "dev", existing=first["config"])
    assert _details(out)[setup.FUNCTIONS] == f"Created {setup.FUNCTIONS}" and out["ready"]


def test_nothing_is_kept_on_this_pc_to_decide_it(code):
    fabric = Counting()
    first = setup.setup(fabric, _token, "dev")
    assert set(first["config"]) == {"workspace_id", "workspace_name", "meta_id", "landing_id", "sql_id",
                                    "functions_id", "varlib_id"}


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
