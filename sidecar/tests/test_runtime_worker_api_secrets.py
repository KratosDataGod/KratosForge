"""WR-431: a secret a Databricks Connect cell reads through the SDK's own ``WorkspaceClient().secrets.get_secret``
is masked too. Its ``value`` is the secret's base64, which the cell decodes itself (as dbutils does): both the
base64 text and the decoded value are masked in the cell's output and sent to the engine. Only made-up values."""

from __future__ import annotations

import base64
import io
import json
import os
import sys
from dataclasses import dataclass
from types import ModuleType

import pytest

from fabric_desktop import secret_redaction
from fabric_desktop.engines import runtime_worker
from fabric_desktop.engines import runtimes as rt
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from fabric_desktop.secret_redaction import REDACTED

VALUE = "made-up-api-value-K3P8T1V6"
ENCODED = base64.b64encode(VALUE.encode()).decode()

CONNECT = '''
class _Spark:
    def interruptAll(self):
        pass

class _Builder:
    def getOrCreate(self):
        return _Spark()

class DatabricksSession:
    builder = _Builder()
'''
# The SDK's secrets API, as databricks.sdk.service.workspace holds it: get_secret returns the value's base64.
WORKSPACE = '''
import base64, os
from dataclasses import dataclass

@dataclass
class GetSecretResponse:
    key: str = None
    value: str = None

class SecretsAPI:
    def get_secret(self, scope, key):
        return GetSecretResponse(key, os.environ["WR431_MADE_UP_ENCODED"])
'''
READ = "from databricks.sdk.service.workspace import SecretsAPI\nr = SecretsAPI().get_secret('s', 'k')\n"


@pytest.fixture(autouse=True)
def _clean():
    secret_redaction.forget_all()
    yield
    secret_redaction.forget_all()


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "rt" / "site-packages"
    for package in ("databricks", "databricks/connect", "databricks/sdk", "databricks/sdk/service"):
        (f / package).mkdir(parents=True, exist_ok=True)
        (f / package / "__init__.py").write_text("")
    (f / "databricks" / "connect" / "__init__.py").write_text(CONNECT)
    (f / "databricks" / "sdk" / "service" / "workspace.py").write_text(WORKSPACE)
    return f


class DbxSession(rt.WorkerSession):
    engine = "databricks-connect"
    label = "Databricks Connect"


def _open(folder, encoded: str) -> DbxSession:
    command = rt.worker_command(sys.executable, folder, "databricks-connect")
    return DbxSession(SessionConfig("nb"), command, dict(os.environ, WR431_MADE_UP_ENCODED=encoded),
                      start_seconds=60, cwd=str(folder))


def test_the_decoded_value_and_its_base64_are_masked_and_known_to_the_engine(folder):
    s = _open(folder, ENCODED)
    try:
        r = s.execute(CellRequest(READ + "import base64\nv = base64.b64decode(r.value).decode()\n"
                                  "print('decoded', v)\nprint('raw', r.value)\nr"))
        assert r.status == "ok", r.outputs
        out = json.dumps(r.outputs)
        assert VALUE not in out and ENCODED not in out
        assert r.outputs[0]["text"] == f"decoded {REDACTED}\nraw {REDACTED}\n"
        assert REDACTED in r.outputs[1]["text"]  # the response's repr shows its value
        assert secret_redaction.redact(f"{VALUE} {ENCODED}") == f"{REDACTED} {REDACTED}"
        # A later cell that prints it without reading it again.
        assert s.execute(CellRequest("v")).outputs == [{"type": "text", "text": f"'{REDACTED}'"}]
    finally:
        s.close()


def test_a_value_longer_than_the_engine_takes_is_masked_by_the_worker(folder):
    long = "made-up-long-" + "Z7" * (secret_redaction.WIRE_CHARS // 2)
    s = _open(folder, base64.b64encode(long.encode()).decode())
    try:
        r = s.execute(CellRequest(READ + "import base64\nbase64.b64decode(r.value).decode()"))
        assert long not in json.dumps(r.outputs) and r.outputs == [{"type": "text", "text": f"'{REDACTED}'"}]
        assert not secret_redaction.active()  # neither form is short enough for the engine
    finally:
        s.close()


def test_a_value_that_isnt_base64_is_still_masked_as_text(folder):
    s = _open(folder, "made-up-not*base64")
    try:
        r = s.execute(CellRequest(READ + "r.value"))
        assert r.outputs == [{"type": "text", "text": f"'{REDACTED}'"}]
    finally:
        s.close()


# ---- in this process


class Wire(io.StringIO):
    def messages(self) -> list[dict]:
        return [json.loads(line) for line in self.getvalue().splitlines()]


@pytest.fixture
def wire(monkeypatch):
    w = Wire()
    monkeypatch.setattr(runtime_worker, "_OUT", w)
    monkeypatch.setattr(runtime_worker, "_secret_forms", [])
    return w


@dataclass
class Response:
    key: str | None = None
    value: object = None


@pytest.fixture
def api(monkeypatch):
    returned: list[Response] = []

    class SecretsAPI:
        def get_secret(self, scope, key):
            return returned.pop(0)

    workspace = ModuleType("databricks.sdk.service.workspace")
    workspace.SecretsAPI = SecretsAPI
    names = ("databricks", "databricks.sdk", "databricks.sdk.service")
    for name in names:
        module = ModuleType(name)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setitem(sys.modules, "databricks.sdk.service.workspace", workspace)
    runtime_worker._report_api_secrets()
    return SecretsAPI, returned


def test_get_secret_sends_the_base64_and_the_decoded_bytes_and_returns_the_response_as_is(wire, api):
    cls, returned = api
    response = Response("k", ENCODED)
    returned.append(response)
    assert cls().get_secret("s", "k") is response
    assert wire.messages() == [{"secret": {"text": ENCODED}},
                               {"secret": {"bytes": base64.b64encode(VALUE.encode()).decode()}}]
    assert runtime_worker._mask(f"{VALUE} {ENCODED}") == f"{REDACTED} {REDACTED}"


@pytest.mark.parametrize("value", [None, 7, b"bytes", ["list"]])
def test_a_response_without_a_text_value_sends_nothing(wire, api, value):
    cls, returned = api
    returned.append(Response("k", value))
    cls().get_secret("s", "k")
    assert wire.getvalue() == ""


def test_a_failed_read_sends_nothing(wire, monkeypatch):
    class SecretsAPI:
        def get_secret(self, scope, key):
            raise PermissionError("made-up refusal")

    workspace = ModuleType("databricks.sdk.service.workspace")
    workspace.SecretsAPI = SecretsAPI
    for name in ("databricks", "databricks.sdk", "databricks.sdk.service"):
        module = ModuleType(name)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setitem(sys.modules, "databricks.sdk.service.workspace", workspace)
    runtime_worker._report_api_secrets()
    with pytest.raises(PermissionError):
        SecretsAPI().get_secret("s", "k")
    assert wire.getvalue() == ""


def test_without_the_secrets_api_nothing_is_patched(monkeypatch):
    monkeypatch.setitem(sys.modules, "databricks", ModuleType("databricks"))
    runtime_worker._report_api_secrets()  # no error, nothing to patch


def test_one_dbutils_read_through_the_secrets_api_sends_one_value(wire, api):
    # An SDK whose dbutils reads through SecretsAPI.get_secret: the API's hook stays quiet inside it.
    cls, returned = api

    class SecretsUtil:
        def getBytes(self, scope, key):
            return base64.b64decode(cls().get_secret(scope, key).value)

        def get(self, scope, key):
            return self.getBytes(scope, key).decode()

    dbutils = ModuleType("databricks.sdk.dbutils")
    dbutils._SecretsUtil = SecretsUtil
    sys.modules["databricks.sdk.dbutils"] = dbutils
    try:
        runtime_worker._report_secrets()
        returned.extend([Response("k", ENCODED), Response("k", ENCODED)])
        assert SecretsUtil().get("s", "k") == VALUE
        assert wire.messages() == [{"secret": {"text": VALUE}}]
        assert SecretsUtil().getBytes("s", "k") == VALUE.encode()
        assert wire.messages()[1:] == [{"secret": {"bytes": base64.b64encode(VALUE.encode()).decode()}}]
        assert not getattr(runtime_worker._in_dbutils, "on", False)
        # Outside dbutils the API reports as before.
        returned.append(Response("k", ENCODED))
        cls().get_secret("s", "k")
        assert len(wire.messages()) == 4
    finally:
        del sys.modules["databricks.sdk.dbutils"]


def test_an_unpadded_value_is_decoded_and_masked_too(wire, api):
    cls, returned = api
    unpadded = base64.b64encode(b"made-up-xy").decode().rstrip("=")
    assert len(unpadded) % 4  # really unpadded
    returned.append(Response("k", unpadded))
    cls().get_secret("s", "k")
    assert wire.messages() == [{"secret": {"text": unpadded}},
                               {"secret": {"bytes": base64.b64encode(b"made-up-xy").decode()}}]
    assert runtime_worker._mask("made-up-xy") == REDACTED


def test_a_get_inside_get_bytes_leaves_the_api_quiet_for_the_rest_of_that_read(wire, api):
    # An SDK whose getBytes calls get and then the secrets API again: the inner get must restore the flag
    # it found (on), not clear it, so the API's second read inside getBytes doesn't report.
    cls, returned = api

    class SecretsUtil:
        def get(self, scope, key):
            return base64.b64decode(cls().get_secret(scope, key).value).decode()

        def getBytes(self, scope, key):
            self.get(scope, key)
            return base64.b64decode(cls().get_secret(scope, key).value)

    dbutils = ModuleType("databricks.sdk.dbutils")
    dbutils._SecretsUtil = SecretsUtil
    sys.modules["databricks.sdk.dbutils"] = dbutils
    try:
        runtime_worker._report_secrets()
        returned.extend([Response("k", ENCODED), Response("k", ENCODED)])
        assert SecretsUtil().getBytes("s", "k") == VALUE.encode()
        # Only dbutils' own values: get's text (from the nested get) and getBytes' bytes; nothing from the API.
        assert wire.messages() == [{"secret": {"text": VALUE}},
                                   {"secret": {"bytes": base64.b64encode(VALUE.encode()).decode()}}]
        assert not getattr(runtime_worker._in_dbutils, "on", False)
    finally:
        del sys.modules["databricks.sdk.dbutils"]
