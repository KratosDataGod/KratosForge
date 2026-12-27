"""WR-429: a secret a Databricks Connect cell reads through ``dbutils.secrets`` reaches the engine before
the cell's result, so the engine masks it in that result and wherever else it prints (its log, receipt
exports, a support bundle), as Databricks does in its own notebooks. The runtime worker sends each value
the SDK's ``get``/``getBytes`` returns ({"secret": ...}, the shape secret_redaction.wire gives), and the
engine's reader remembers it with the same rules as a kernel's (remember_wire). Only made-up values here."""

from __future__ import annotations

import base64
import io
import json
import os
import sys
from types import ModuleType, SimpleNamespace

import pytest

from fabric_desktop import secret_redaction
from fabric_desktop.engines import runtime_worker
from fabric_desktop.engines import runtimes as rt
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from fabric_desktop.secret_redaction import REDACTED

VALUE = "made-up-dbx-value-Q7R2W9X4"

# A stand-in for databricks-connect and the Databricks SDK's dbutils, as the runtime folder holds them.
# Like the SDK, get reads through getBytes; the value comes from the worker's environment.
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
DBUTILS = '''
import base64, os

class _SecretsUtil:
    def __init__(self, api=None):
        self._api = api

    def getBytes(self, scope, key):
        return base64.b64decode(base64.b64encode(os.environ["WR429_MADE_UP_VALUE"].encode()))

    def get(self, scope, key):
        return self.getBytes(scope, key).decode()
'''


@pytest.fixture(autouse=True)
def _clean():
    secret_redaction.forget_all()
    yield
    secret_redaction.forget_all()


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "rt" / "site-packages"
    for package in ("databricks", "databricks/connect", "databricks/sdk"):
        (f / package).mkdir(parents=True, exist_ok=True)
        (f / package / "__init__.py").write_text("")
    (f / "databricks" / "connect" / "__init__.py").write_text(CONNECT)
    (f / "databricks" / "sdk" / "dbutils.py").write_text(DBUTILS)
    return f


class DbxSession(rt.WorkerSession):
    engine = "databricks-connect"
    label = "Databricks Connect"


@pytest.fixture
def session(folder):
    command = rt.worker_command(sys.executable, folder, "databricks-connect")
    env = dict(os.environ, WR429_MADE_UP_VALUE=VALUE)
    s = DbxSession(SessionConfig("nb"), command, env, start_seconds=60, cwd=str(folder))
    yield s
    s.close()


READ = "from databricks.sdk.dbutils import _SecretsUtil\nu = _SecretsUtil()\n"


def test_a_secret_a_cell_reads_is_masked_in_its_result_and_known_to_the_engine(session):
    assert not secret_redaction.active()
    streamed: list = []
    r = session.execute(CellRequest(READ + "v = u.get('made-up-scope', 'made-up-key')\nprint('the key is', v)\n"
                                    "display(v)\n{'nested': [v]}"), streamed.append)
    assert r.status == "ok", r.outputs
    text = json.dumps(r.outputs)
    assert VALUE not in text and VALUE not in json.dumps(streamed)
    assert r.outputs[0] == {"type": "stream", "text": f"the key is {REDACTED}\n"}
    assert r.outputs[1] == {"type": "text", "text": f"'{REDACTED}'"}
    assert REDACTED in r.outputs[2]["text"]
    # The engine masks it everywhere else it prints from now on.
    assert secret_redaction.redact(f"log line {VALUE}") == f"log line {REDACTED}"


def test_get_bytes_is_masked_too(session):
    r = session.execute(CellRequest(READ + "u.getBytes('made-up-scope', 'made-up-key')"))
    assert r.status == "ok", r.outputs
    assert VALUE not in json.dumps(r.outputs) and REDACTED in r.outputs[0]["text"]
    assert secret_redaction.redact(VALUE) == REDACTED


def test_a_later_cell_that_prints_the_value_without_reading_it_again_is_masked(session):
    assert session.execute(CellRequest(READ + "v = u.get('s', 'k')")).status == "ok"
    r = session.execute(CellRequest("v[::-1][::-1]"))
    assert r.outputs == [{"type": "text", "text": f"'{REDACTED}'"}]


def test_a_value_longer_than_the_engine_takes_is_still_masked_in_the_output(folder):
    command = rt.worker_command(sys.executable, folder, "databricks-connect")
    long = "made-up-long-" + "Z7" * (secret_redaction.WIRE_CHARS // 2)
    s = DbxSession(SessionConfig("nb"), command, dict(os.environ, WR429_MADE_UP_VALUE=long), start_seconds=60,
                   cwd=str(folder))
    try:
        r = s.execute(CellRequest(READ + "v = u.get('s', 'k')\nprint(v)\nraise ValueError(v)"))
        assert r.status == "error"
        assert long not in json.dumps(r.outputs) and long[:4096] not in json.dumps(r.outputs)
        assert r.outputs[0]["text"] == REDACTED + "\n" and r.outputs[-1]["evalue"] == REDACTED
        assert not secret_redaction.active()  # the engine takes nothing that long; the worker masked it
    finally:
        s.close()


def test_a_value_past_the_engines_count_is_still_masked_in_the_output(session, monkeypatch):
    monkeypatch.setattr(secret_redaction, "_wired", secret_redaction.WIRE_VALUES)
    r = session.execute(CellRequest(READ + "v = u.get('s', 'k')\nv"))
    assert r.outputs == [{"type": "text", "text": f"'{REDACTED}'"}]
    assert not secret_redaction.active()  # past its count the engine drops it; the worker masked it


def test_a_value_inside_something_that_isnt_text_is_masked_as_it_is_sent(folder):
    command = rt.worker_command(sys.executable, folder, "databricks-connect")
    long = "made-up-long-" + "Z7" * (secret_redaction.WIRE_CHARS // 2)
    s = DbxSession(SessionConfig("nb"), command, dict(os.environ, WR429_MADE_UP_VALUE=long), start_seconds=60,
                   cwd=str(folder))
    code = (READ + "v = u.get('s', 'k')\n"
            "class Row:\n    def __str__(self): return 'Row(key=' + v + ')'\n"
            "class Frame:\n    columns = ['a']\n    schema = None\n"
            "    def limit(self, n): return self\n"
            "    def toPandas(self):\n"
            "        import pandas\n"
            "        return pandas.DataFrame({'a': [Row(), v.encode()]})\n"
            "display(Frame())")
    try:
        r = s.execute(CellRequest(code))
        assert r.status == "ok", r.outputs
        assert long not in json.dumps(r.outputs), "a non-text value carried the secret out"
        assert r.outputs[0]["rows"] == [[f"Row(key={REDACTED})"], [f"b'{REDACTED}'"]]
    finally:
        s.close()


def test_a_runtime_without_the_sdk_starts_and_runs_as_before(folder):
    for name in ("dbutils.py", "__init__.py"):
        (folder / "databricks" / "sdk" / name).unlink()
    (folder / "databricks" / "sdk").rmdir()
    command = rt.worker_command(sys.executable, folder, "databricks-connect")
    s = DbxSession(SessionConfig("nb"), command, dict(os.environ), start_seconds=60, cwd=str(folder))
    try:
        assert s.execute(CellRequest("1 + 1")).outputs == [{"type": "text", "text": "2"}]
    finally:
        s.close()


# ---- the worker's side, in this process


class Wire(io.StringIO):
    def messages(self) -> list[dict]:
        return [json.loads(line) for line in self.getvalue().splitlines()]


@pytest.fixture
def wire(monkeypatch):
    w = Wire()
    monkeypatch.setattr(runtime_worker, "_OUT", w)
    return w


@pytest.fixture
def sdk(monkeypatch):
    """A Databricks SDK whose dbutils.secrets returns VALUE; _report_secrets patches this class."""
    class SecretsUtil:
        def getBytes(self, scope, key):
            return VALUE.encode()

        def get(self, scope, key):
            return self.getBytes(scope, key).decode()

    dbutils = ModuleType("databricks.sdk.dbutils")
    dbutils._SecretsUtil = SecretsUtil
    databricks, sdk_module = ModuleType("databricks"), ModuleType("databricks.sdk")
    databricks.__path__, sdk_module.__path__ = [], []
    databricks.sdk, sdk_module.dbutils = sdk_module, dbutils
    for name, module in (("databricks", databricks), ("databricks.sdk", sdk_module), ("databricks.sdk.dbutils", dbutils)):
        monkeypatch.setitem(sys.modules, name, module)
    return SecretsUtil


def test_get_sends_its_value_once_as_text_before_returning_it(wire, sdk):
    runtime_worker._report_secrets()
    assert sdk().get("s", "k") == VALUE
    assert wire.messages() == [{"secret": {"text": VALUE}}]


def test_get_bytes_sends_its_value_as_bytes(wire, sdk):
    runtime_worker._report_secrets()
    assert sdk().getBytes("s", "k") == VALUE.encode()
    assert wire.messages() == [{"secret": {"bytes": base64.b64encode(VALUE.encode()).decode()}}]


def test_a_get_that_fails_sends_nothing_and_a_later_get_bytes_still_sends(wire, sdk):
    runtime_worker._report_secrets()
    get_bytes = sdk.getBytes

    def failing(self, scope, key):
        raise KeyError(key)

    sdk.getBytes = failing
    with pytest.raises(KeyError):
        sdk().get("s", "k")
    assert wire.getvalue() == ""
    sdk.getBytes = get_bytes  # the read flag was cleared even though get failed
    sdk().getBytes("s", "k")
    assert wire.messages() == [{"secret": {"bytes": base64.b64encode(VALUE.encode()).decode()}}]


def test_without_the_sdk_nothing_is_patched(monkeypatch):
    monkeypatch.setitem(sys.modules, "databricks", ModuleType("databricks"))
    runtime_worker._report_secrets()  # no error, nothing to patch


@pytest.mark.parametrize("value", ["", b"", None, 7, ["list"], "x" * (runtime_worker.SECRET_CHARS + 1),
                                   b"x" * (runtime_worker.SECRET_CHARS + 1)])
def test_empty_too_long_or_unknown_values_are_not_sent(wire, value):
    runtime_worker._send_secret(value)
    assert wire.getvalue() == ""


@pytest.mark.parametrize("value", ["a", "x" * runtime_worker.SECRET_CHARS, b"\x00\xff", bytearray(b"made-up")])
def test_the_message_is_the_engines_wire_shape(wire, value):
    runtime_worker._send_secret(value)
    assert wire.messages() == [{"secret": secret_redaction.wire(value)}]
    assert wire.getvalue().startswith('{"secret"')  # the engine's reader skips an over-long line by this


def test_the_worker_and_the_engine_agree_on_the_longest_value_the_mark_and_the_shortest_form():
    assert runtime_worker.SECRET_CHARS == secret_redaction.WIRE_CHARS
    assert runtime_worker.REDACTED == secret_redaction.REDACTED
    assert runtime_worker.MIN_CHARS == secret_redaction.MIN_CHARS


@pytest.fixture
def masks(monkeypatch):
    monkeypatch.setattr(runtime_worker, "_secret_forms", [])
    return runtime_worker


@pytest.mark.parametrize("value", ["made-up-é\u2028-value", b"made-up-\xff-bytes", bytearray(b"made-up-bytes")])
def test_the_worker_masks_each_way_a_value_prints(masks, value):
    masks._remember(value)
    text = value if isinstance(value, str) else bytes(value).decode("utf-8", "ignore")
    printed = [str(value), repr(value), str(text.encode()), text, json.dumps(text), json.dumps({"k": text})]
    out = masks._mask({"text": printed, "nested": [{"evalue": repr(value)}], "n": 5, "t": (repr(value),)})
    assert all(REDACTED in p for p in out["text"]), out
    assert REDACTED in out["nested"][0]["evalue"] and out["n"] == 5 and REDACTED in out["t"][0]


def test_the_worker_masks_the_longest_value_first_and_ignores_short_or_unknown_ones(masks):
    masks._remember("made-up")
    masks._remember("made-up-longer")
    masks._remember("abc")  # shorter than MIN_CHARS, as in the engine
    masks._remember(7)
    assert masks._mask("made-up-longer made-up abc") == f"{REDACTED} {REDACTED} abc"


def test_with_nothing_read_the_output_is_returned_as_is(masks):
    out = {"text": "made-up"}
    assert masks._mask(out) is out


# ---- the engine's reader


def _reader(lines: list[str]) -> rt.WorkerSession:
    s = rt.WorkerSession.__new__(rt.WorkerSession)
    s._lines = __import__("queue").Queue()
    s.proc = SimpleNamespace(stdout=io.StringIO("".join(lines)))
    s._read()
    return s


def _queued(s: rt.WorkerSession) -> list:
    out = []
    while not s._lines.empty():
        out.append(s._lines.get())
    return out


def test_the_reader_remembers_a_secret_and_queues_only_messages():
    s = _reader([json.dumps({"secret": {"text": VALUE}}) + "\n", "not json\n", "[1, 2]\n", "7\n",
                 json.dumps({"op": "result", "id": 1, "outputs": []}) + "\n"])
    assert _queued(s) == [{"op": "result", "id": 1, "outputs": []}, None]
    assert secret_redaction.redact(VALUE) == REDACTED


def test_a_malformed_secret_message_is_dropped_without_a_word(capfd):
    s = _reader([json.dumps({"secret": m}) + "\n" for m in (None, "text", {"text": 5}, {"bytes": "not base64!"})])
    assert _queued(s) == [None]
    assert not secret_redaction.active()
    assert capfd.readouterr() == ("", "")


def test_a_secret_line_longer_than_the_engine_takes_is_not_decoded(monkeypatch):
    def loads(line):
        raise AssertionError("decoded")
    long = '{"secret": {"text": "' + "x" * secret_redaction.WIRE_LINE + '"}}\n'
    monkeypatch.setattr(rt.json, "loads", loads)
    s = _reader([long])
    assert _queued(s) == [None] and not secret_redaction.active()


@pytest.mark.parametrize("value", ["\U0001F600" * runtime_worker.SECRET_CHARS, "\x01" * runtime_worker.SECRET_CHARS,
                                   b"\xff" * runtime_worker.SECRET_CHARS], ids=["astral", "control", "bytes"])
def test_the_longest_value_the_worker_sends_fits_a_line_the_engine_reads(wire, value):
    runtime_worker._send_secret(value)
    assert len(wire.getvalue().rstrip("\n")) <= secret_redaction.WIRE_LINE
    s = _reader([wire.getvalue()])
    assert _queued(s) == [None] and secret_redaction.active()
