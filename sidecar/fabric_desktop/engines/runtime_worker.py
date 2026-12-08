"""The process a separate-runtime engine runs a notebook's cells in (engines/runtimes.py).

Started as ``python -I runtime_worker.py <site-packages> <kind>``, where the folder holds the
runtime's packages (databricks-connect and its own pyspark, for kind ``databricks-connect``;
Snowpark with local testing, for kind ``snowpark-local``). The
folder is added as a site directory, so its .pth files run, and its entries go ahead of the
engine's own site-packages. ``-I`` keeps this file's folder, the user's site-packages and PYTHON*
variables off ``sys.path``, so the engine's modules and its local Spark stand-in can't load here.
This file imports nothing from KratosForge; each kind's start (``STARTS``) is the only part that
differs between runtimes.

Sign-in comes from variables the engine sets (for Databricks Connect, DATABRICKS_*: a CLI profile
name, the host and auth type, or a service principal), read by the platform's SDK. Once the session
has signed in, the kind's secret variables are removed from os.environ, so cells can't read them.

Protocol, one JSON object per line. In: {"op": "start"}, {"op": "exec", "id", "code", "preview_rows"},
{"op": "interrupt"}, {"op": "quit"}. Out: {"op": "started", "client", "python"} or {"op": "error"},
then {"op": "result", "id", "status", "outputs"} per exec. A cell runs in a thread so interrupt can
reach the session (``spark.interruptAll()``) while it runs.
"""

from __future__ import annotations

import ast
import base64
import contextlib
import io
import json
import os
import sys
import threading
import time
import traceback
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # annotations only: this worker imports nothing more at run time
    from collections.abc import Callable, Iterator

_OUT = sys.stdout
_SEND = threading.Lock()


def send(message: dict) -> None:
    with _SEND:
        _OUT.write(json.dumps(message, default=str) + "\n")
        _OUT.flush()


def _preview(df: Any, rows: int) -> dict[str, Any]:
    """The first ``rows`` rows of a DataFrame. Counting all of them would run another Spark job.
    A Snowpark DataFrame's come from collect(): its to_pandas needs pyarrow, which the pinned
    Snowpark runtime doesn't include."""
    if type(df).__module__.startswith("snowflake.snowpark"):
        return {"type": "frame", "columns": [str(c) for c in df.columns],
                "rows": [list(r) for r in df.limit(rows).collect()]}
    pdf = df.limit(rows).toPandas()
    data = pdf.astype(object).where(pdf.notna(), None).values.tolist()
    return {"type": "frame", "columns": [str(c) for c in pdf.columns], "rows": data}


def _is_frame(value: Any) -> bool:
    return hasattr(value, "toPandas") and hasattr(value, "limit") and hasattr(value, "schema")


def _protocol_lines(stream: Any) -> Iterator[str]:
    """Lines from the engine. On Windows a read left waiting on a pipe blocks every other call on
    that pipe (GetFileType, fstat, isatty) until a line comes, so a cell whose imports check stdin
    (pandas does) would hang while the main loop waits. There the loop asks PeekNamedPipe what has
    arrived and reads only that, so no read is ever left waiting."""
    if sys.platform != "win32":
        yield from stream
        return
    import ctypes
    import msvcrt
    from ctypes import wintypes
    peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
    peek.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                     ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    peek.restype = wintypes.BOOL
    fd = stream.fileno()
    handle = msvcrt.get_osfhandle(fd)
    ready = wintypes.DWORD()
    pending = b""
    while True:
        if not peek(handle, None, 0, None, ctypes.byref(ready), None):
            return  # the engine closed its end
        if not ready.value:
            time.sleep(0.02)
            continue
        pending += os.read(fd, ready.value)
        *lines, pending = pending.split(b"\n")
        for line in lines:
            yield line.decode("utf-8", "replace")


def _version(distribution: str) -> str:
    try:
        import importlib.metadata
        return importlib.metadata.version(distribution)
    except Exception:  # noqa: BLE001  # silent-ok: the version only labels the session
        return ""


# The longest value sent to the engine as a secret (secret_redaction.WIRE_CHARS: characters, or bytes);
# the engine takes nothing longer. This file imports nothing from KratosForge, so tests check that these
# match secret_redaction's.
SECRET_CHARS = 64 * 1024
REDACTED = "[REDACTED]"
MIN_CHARS = 4
_in_get = threading.local()
_in_dbutils = threading.local()  # set while dbutils.secrets reads, so the secrets API's own hook stays quiet
_secret_forms: list[str] = []  # every form a read secret prints as, longest first; masked in this worker's outputs
_FORMS = threading.Lock()


def _forms(value: Any) -> set[str]:
    """How a secret prints: itself, the inside of its repr, its UTF-8 bytes' repr (print(b)) and the inside
    of a JSON string (json.dumps, with and without \\u escapes)."""
    if isinstance(value, (bytes, bytearray)):
        data = bytes(value)
        text = data.decode("utf-8", errors="ignore")
        forms = {repr(data)[2:-1]}
    elif isinstance(value, str):
        text = value
        forms = {repr(value.encode("utf-8", errors="surrogatepass"))[2:-1]}
    else:
        return set()
    forms |= {text, repr(text)[1:-1], json.dumps(text)[1:-1], json.dumps(text, ensure_ascii=False)[1:-1]}
    return {f for f in forms if len(f) >= MIN_CHARS}


def _remember(value: Any) -> None:
    """Mask ``value`` in this worker's outputs from now on, whatever its length and however many there are:
    the engine also masks what it is sent (_send_secret), but takes only so many, and none over SECRET_CHARS."""
    forms = _forms(value)
    with _FORMS:
        new = forms - set(_secret_forms)
        if new:
            _secret_forms[:] = sorted({*_secret_forms, *new}, key=len, reverse=True)


def _mask(value: Any) -> Any:
    """``value`` (an output: text, or dicts and lists of them) with every read secret replaced."""
    forms = _secret_forms
    if not forms:
        return value
    if isinstance(value, str):
        for form in forms:
            if form in value:
                value = value.replace(form, REDACTED)
        return value
    if isinstance(value, dict):
        return {k: _mask(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_mask(v) for v in value]
    return value


def _read_secret(value: Any) -> None:
    """A secret a cell just read: masked here, and sent to the engine."""
    _remember(value)
    _send_secret(value)


def _send_secret(value: Any) -> None:
    """Tell the engine a secret value a cell read, before the cell's result, so the engine masks it in that
    result, its log and exports (secret_redaction.remember_wire), as Databricks does in its own notebooks.
    The same shape as secret_redaction.wire, first in the line: {"secret": {"text"} or {"bytes"}}."""
    if isinstance(value, str) and 0 < len(value) <= SECRET_CHARS:
        send({"secret": {"text": value}})
    elif isinstance(value, (bytes, bytearray)) and 0 < len(value) <= SECRET_CHARS:
        send({"secret": {"bytes": base64.b64encode(bytes(value)).decode("ascii")}})


def _report_secrets() -> None:
    """Make ``dbutils.secrets.get`` and ``getBytes`` (the Databricks SDK's, which a cell reaches through
    ``WorkspaceClient().dbutils`` or ``databricks.sdk.runtime``) send each value they return to the
    engine (_send_secret). get reads through getBytes in the SDK; the value is sent once, as text."""
    try:
        from databricks.sdk.dbutils import _SecretsUtil
    except ImportError:  # silent-ok: this runtime has no SDK, so a cell can't read secrets through it
        return
    get, get_bytes = _SecretsUtil.get, _SecretsUtil.getBytes

    def get_secret(self: Any, scope: str, key: str) -> Any:
        outer = getattr(_in_dbutils, "on", False)
        _in_get.on = _in_dbutils.on = True
        try:
            value = get(self, scope, key)
        finally:
            _in_get.on, _in_dbutils.on = False, outer
        _read_secret(value)
        return value

    def get_secret_bytes(self: Any, scope: str, key: str) -> Any:
        outer = getattr(_in_dbutils, "on", False)
        _in_dbutils.on = True
        try:
            value = get_bytes(self, scope, key)
        finally:
            _in_dbutils.on = outer
        if not getattr(_in_get, "on", False):
            _read_secret(value)
        return value

    _SecretsUtil.get, _SecretsUtil.getBytes = get_secret, get_secret_bytes


def _report_api_secrets() -> None:
    """Make the SDK's own ``WorkspaceClient().secrets.get_secret`` report what it returns too. Its ``value``
    is the secret's base64, which the cell decodes itself, as dbutils does (base64.b64decode, not strict):
    both that text and the decoded value are masked here and sent to the engine (_read_secret)."""
    try:
        from databricks.sdk.service.workspace import SecretsAPI
    except ImportError:  # silent-ok: this SDK has no secrets API, so a cell can't read secrets through it
        return
    get_api = SecretsAPI.get_secret

    def get_api_secret(self: Any, scope: str, key: str) -> Any:
        response = get_api(self, scope, key)
        encoded = getattr(response, "value", None)
        # Inside dbutils' get or getBytes (an SDK whose dbutils reads through this API), dbutils reports the
        # value itself, once: not three times against the engine's count.
        if isinstance(encoded, str) and not getattr(_in_dbutils, "on", False):
            _read_secret(encoded)
            try:
                # Padded first: a cell that pads an unpadded value decodes it too.
                _read_secret(base64.b64decode(encoded + "=" * (-len(encoded) % 4)))
            except ValueError:  # silent-ok: not base64, so its text above is the only form a cell can print
                pass
        return response

    SecretsAPI.get_secret = get_api_secret


def _start_databricks_connect() -> tuple[dict[str, Any], Callable[[], Any], str]:
    """``spark`` as a Databricks session; interrupt stops its Spark jobs on the cluster. A secret a cell
    reads through dbutils.secrets or the SDK's secrets.get_secret is masked here and sent to the engine to be
    masked there too (_report_secrets)."""
    import databricks.connect as dbc
    from databricks.connect import DatabricksSession
    _report_secrets()
    _report_api_secrets()
    spark = DatabricksSession.builder.getOrCreate()
    # databricks.connect has no __version__; the installed distribution says
    client = _version("databricks-connect") or getattr(dbc, "__version__", "")
    return {"spark": spark}, spark.interruptAll, client


# Said when a Snowpark cell calls session.sql (engines/snowpark_local.SQL_REFUSED says the same; this file
# imports nothing from KratosForge).
SNOWPARK_SQL_REFUSED = ("session.sql is refused here, because Snowflake's local testing framework can't run SQL. "
                        "Use DataFrame calls, or a Snowflake SQL cell on DuckDB.")
_LOOKUPS = ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyname_ex", "socket.gethostbyaddr",
            "socket.getnameinfo")
_SENDS = ("socket.connect", "socket.sendto", "socket.sendmsg")


def _no_network() -> None:
    """From now on this process refuses every name lookup and every IPv4 or IPv6 connection or datagram,
    to this PC's own addresses too (a local proxy is a route out). An audit hook can't be removed, so
    nothing a library or a cell does later in Python turns it off. Pipes (the engine's messages) and
    AF_UNIX sockets are left alone. On Windows socket.socketpair() connects over AF_INET loopback, so it
    is refused too, and an asyncio event loop can't start in this process: that fails closed.
    A child process a cell starts (subprocess, os.system) isn't covered: the hook is this process's."""
    import socket
    inet = (socket.AF_INET, socket.AF_INET6)

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if event in _LOOKUPS:
            raise PermissionError(f"This Snowpark session has no network: looking up {args[0]!r} was refused.")
        if event in _SENDS and getattr(args[0], "family", None) in inet:
            raise PermissionError(f"This Snowpark session has no network: connecting to {args[1]!r} was refused.")

    sys.addaudithook(hook)


def _start_snowpark_local() -> tuple[dict[str, Any], Callable[[], Any], str]:
    """``session`` as a Snowpark session in Snowflake's local testing framework, with no network and
    its telemetry off; session.sql refused. Nothing to interrupt: the engine ends the process."""
    _no_network()
    from snowflake.snowpark import Session
    from snowflake.snowpark.mock._telemetry import LocalTestOOBTelemetryService
    session = Session.builder.configs({"local_testing": True, "disable_local_testing_telemetry": True}).create()
    if LocalTestOOBTelemetryService.get_instance().enabled:
        session.close()
        raise RuntimeError("Snowpark's local testing telemetry is still on, so the session wasn't started.")

    def sql(*_args: Any, **_kwargs: Any) -> Any:
        raise NotImplementedError("[KratosForge] " + SNOWPARK_SQL_REFUSED)

    session.sql = sql
    return {"session": session}, lambda: None, _version("snowflake-snowpark-python")


# Each kind: how its session starts (names for the cells, how to interrupt, the client version), and
# the variables holding a secret, removed once the session has signed in.
STARTS = {
    "databricks-connect": (_start_databricks_connect,
                           ("DATABRICKS_CLIENT_SECRET", "DATABRICKS_TOKEN", "DATABRICKS_PASSWORD")),
    "snowpark-local": (_start_snowpark_local, ()),
}


class Worker:
    def __init__(self, kind: str = "databricks-connect") -> None:
        self.kind = kind
        self.namespace: dict = {"__name__": "__main__"}
        self.running = False
        self._interrupt: Callable[[], Any] | None = None

    def start(self) -> None:
        if self.kind not in STARTS:
            raise ValueError(f"No runtime of kind {self.kind!r} in this worker.")
        begin, secrets = STARTS[self.kind]
        names, self._interrupt, client = begin()
        # The SDK has read its settings; cells needn't see a secret in os.environ.
        for name in secrets:
            os.environ.pop(name, None)
        shown: list = []
        self.namespace.update({**names, "display": shown.append})
        # stdin carries the engine's messages; a cell's input() gets end-of-file instead of eating them.
        sys.stdin = io.StringIO("")
        self._shown = shown
        send({"op": "started", "client": client,
              "python": "%d.%d" % sys.version_info[:2]})

    def run(self, cid: Any, code: str, rows: int) -> None:
        self.running = True
        self._shown.clear()
        buf = io.StringIO()
        outputs: list = []
        status = "ok"
        try:
            tree = ast.parse(code, "<cell>", "exec")
            last: ast.Expr | None = None
            if tree.body and isinstance(tree.body[-1], ast.Expr):
                last = tree.body.pop()  # type: ignore[assignment]  # checked just above
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                exec(compile(tree, "<cell>", "exec"), self.namespace)  # noqa: S102 - the person's own cell
                value = eval(compile(ast.Expression(last.value), "<cell>", "eval"), self.namespace) if last else None  # noqa: S307 - its last expression
            if buf.getvalue():
                outputs.append({"type": "stream", "text": buf.getvalue()})
            for item in [*self._shown, *([value] if value is not None else [])]:
                outputs.append(_preview(item, rows) if _is_frame(item) else {"type": "text", "text": repr(item)})
        except BaseException as exc:  # noqa: BLE001 - every failure is the cell's error, sent back
            if buf.getvalue():
                outputs.append({"type": "stream", "text": buf.getvalue()})
            status = "error"
            outputs.append({"type": "error", "ename": type(exc).__name__, "evalue": str(exc),
                            "traceback": traceback.format_exception_only(type(exc), exc)})
        finally:
            self.running = False
        if _secret_forms:  # every leaf as the text send() would write (a Row, bytes, a Decimal), then masked
            outputs = _mask(json.loads(json.dumps(outputs, default=str)))
        send({"op": "result", "id": cid, "status": status, "outputs": outputs})

    def interrupt(self) -> None:
        if self._interrupt is not None and self.running:
            with contextlib.suppress(Exception):  # silent-ok: nothing running remotely to stop
                self._interrupt()


def _trust_windows() -> None:
    """On Windows, check HTTPS (the Databricks SDK's sign-in and API calls) against the Windows
    certificate store, as the engine does (net_trust.py): a network that inspects HTTPS re-signs
    sites with a root only Windows holds. gRPC reads GRPC_DEFAULT_SSL_ROOTS_FILE_PATH instead,
    which the engine sets."""
    if sys.platform != "win32":
        return
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001  # silent-ok: HTTPS keeps Python's own list, as before
        pass


def main() -> None:
    _trust_windows()
    # addsitedir, not sys.path.insert: the folder's .pth files must run (setuptools' distutils
    # shim is one, and pyspark 3.5 imports distutils on Python 3.12). Its entries then go first.
    import site
    n = len(sys.path)
    site.addsitedir(sys.argv[1])
    sys.path[:] = sys.path[n:] + sys.path[:n]
    worker = Worker(sys.argv[2] if len(sys.argv) > 2 else "databricks-connect")
    for line in _protocol_lines(sys.stdin):
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        op = msg.get("op")
        if op == "start":
            try:
                worker.start()
            except BaseException as exc:  # noqa: BLE001 - the engine shows why the session couldn't start
                send({"op": "error", "ename": type(exc).__name__, "evalue": str(exc)})
        elif op == "exec":
            threading.Thread(target=worker.run, args=(msg.get("id"), str(msg.get("code") or ""),
                                                      int(msg.get("preview_rows") or 100)), daemon=True).start()
        elif op == "interrupt":
            worker.interrupt()
        elif op == "quit":
            break


if __name__ == "__main__":
    main()
