"""Shared test setup."""

import errno
import faulthandler
import ipaddress
import json
import os
import re
import socket
import sys
import threading
import time

import msal
import pytest


@pytest.fixture(scope="module", autouse=True)
def no_background_threads_left_running():
    """A module stops the kernels, awake clocks and timers it starts (tests/thread_guard.py, WR-967)."""
    from tests import thread_guard
    before = thread_guard.watched()
    yield
    left = thread_guard.leftovers(before)
    assert not left, f"this module left background threads running: {left}; close what started them at teardown"


@pytest.fixture(autouse=True)
def no_real_event_log(monkeypatch):
    """Audit writes also record the trail's end in the Windows event log (audit_anchor.py). Tests don't
    add records to this PC's real log, and don't read ones other tests left; test_audit_anchor.py uses
    a fake log, and one marked Windows-only test the real one."""
    from fabric_desktop import audit_anchor
    monkeypatch.setattr(audit_anchor, "writer", audit_anchor._no_writer)
    monkeypatch.setattr(audit_anchor, "reader", audit_anchor._no_reader)
    monkeypatch.setattr(audit_anchor, "_off_until", 0.0)  # a failure another test caused doesn't carry over


class FakeEventLog:
    """An event log in memory: ``audit_anchor``'s writer and reader."""

    def __init__(self):
        self.records: list[str] = []
        self.fail = None  # an exception to raise on write and read

    def write(self, value):
        if self.fail:
            raise self.fail
        self.records.append(value)

    def read(self):
        if self.fail:
            raise self.fail
        return list(reversed(self.records))


@pytest.fixture
def event_log(monkeypatch):
    from fabric_desktop import audit_anchor
    log = FakeEventLog()
    monkeypatch.setattr(audit_anchor, "writer", log.write)
    monkeypatch.setattr(audit_anchor, "reader", log.read)
    monkeypatch.setattr(audit_anchor, "_off_until", 0.0)
    monkeypatch.setattr(audit_anchor, "_cache", {})
    return log


@pytest.fixture(autouse=True)
def duckdb_default_connection_left_clean():
    """After each test, DuckDB's default connection (duckdb.sql, spark without a session) holds no result
    and no failed transaction. A result a test left unread is released by the next query; if a Cancel
    test's interrupt() aborted it meanwhile, later tests' queries failed with "Current transaction is
    aborted". A connection that can't run SELECT 1 is replaced. It uses the real duckdb module, imported
    here before the test, since a test may put a fake or None in sys.modules["duckdb"]."""
    import duckdb

    yield
    try:
        duckdb.default_connection().execute("SELECT 1").fetchall()
    except duckdb.Error:
        duckdb.set_default_connection(duckdb.connect())


@pytest.fixture(autouse=True)
def spark_session_time_zone_left_utc():
    """After each test, the process's local Spark session (spark_local.session(), which every Kernel in this
    process shares) is back on UTC, its default. A test that set spark.sql.session.timeZone and didn't unset
    it changed every later test's timestamps in that worker, whichever test file came next (main 7b43ff88's
    Windows run: Europe/Paris, left set, moved from_utc_timestamp by an hour in test_spark_compat_edges)."""
    yield
    spark_local = sys.modules.get("fabric_desktop.spark_local")
    live = getattr(spark_local, "_session", None)
    if live is None:
        return
    try:
        if "spark.sql.session.timeZone" in live.conf._set:
            live.conf.unset("spark.sql.session.timeZone")
    except Exception:  # noqa: BLE001  # silent-ok: a session a test closed or faked is replaced by the next one
        spark_local._session = None


@pytest.fixture(autouse=True)
def no_interactive_sign_in(monkeypatch):
    """Sign-in needs no setup now, so a test that reaches it would open a browser and wait.
    Make it fail at once instead, as it does for someone who closes the sign-in window."""
    def refuse(self, scopes, **kwargs):
        return {"error": "access_denied", "error_description": "no interactive sign-in in tests"}
    monkeypatch.setattr(msal.PublicClientApplication, "acquire_token_interactive", refuse)


@pytest.fixture(autouse=True)
def no_sign_in_announcement(monkeypatch):
    """cli.main sets auth.announce for the rest of the process (a command says whose sign-in it uses). In
    tests each test starts without it, so one test's command line doesn't print lines into another's."""
    from fabric_desktop import auth, cli
    monkeypatch.setattr(auth, "announce", None)
    monkeypatch.setattr(cli, "_identity_said", False)


@pytest.fixture(autouse=True)
def no_remembered_secrets():
    """dbutils.secrets keeps the values it read for the process, so one test's secret would be
    redacted in the next test's output."""
    from fabric_desktop import secret_redaction
    secret_redaction.forget_all()
    yield
    secret_redaction.forget_all()


# A test module that runs `fabric-desktop pipeline run` through the command line: ["pipeline", "run", ...],
# on one line or split over several.
CLI_PIPELINE_RUN = re.compile(r"""["']pipeline["']\s*,\s*["']run["']""")
_cli_pipeline_modules: dict[str, bool] = {}


def runs_cli_pipelines(path) -> bool:
    """Whether the test module at ``path`` runs a pipeline through the command line."""
    key = str(path)
    if key not in _cli_pipeline_modules:
        try:
            text = open(key, encoding="utf-8").read()
        except OSError:
            text = ""
        _cli_pipeline_modules[key] = bool(CLI_PIPELINE_RUN.search(text))
    return _cli_pipeline_modules[key]


@pytest.fixture(scope="session", autouse=True)
def fingerprint_key_in_tmp(tmp_path_factory):
    """Keyed fingerprints (keyed_fingerprint) make their key on first use in this PC's data folder; under the
    tests it lives in a tmp folder, never the real data folder of whoever runs them."""
    from fabric_desktop import keyed_fingerprint
    path = tmp_path_factory.mktemp("fingerprint-key") / "fingerprint.key"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(keyed_fingerprint, "key_path", lambda: path)
        yield path


@pytest.fixture(autouse=True)
def cli_pipeline_runs_keep_their_data_in_tmp(request):
    """A command-line pipeline run writes its audit lines to this PC's data folder (cli._pipeline_run), so
    in a module that runs one, the data folder is in the test's tmp_path, never the real one of whoever
    runs the tests. A module's own fixture can still point it at another folder in tmp_path."""
    if not runs_cli_pipelines(request.node.path):
        return
    tmp_path = request.getfixturevalue("tmp_path")
    monkeypatch = request.getfixturevalue("monkeypatch")
    folder = tmp_path / "cli-data"
    monkeypatch.setenv("LOCALAPPDATA", str(folder))
    monkeypatch.setattr("fabric_desktop.service.data_dir", lambda: folder / "FabricDesktop")


@pytest.fixture(autouse=True)
def table_maintenance_jobs_are_recorded_in_tmp(request, tmp_path_factory, monkeypatch):
    """FabricClient.run_table_maintenance records each job it starts in this PC's data folder (maintenance_jobs,
    WR-676), so every test's record is its own file under the run's temporary folder, never the real one. Nothing
    is made until a test starts a job."""
    from fabric_desktop import maintenance_jobs

    name = f"{abs(hash(request.node.nodeid)):x}.json"
    monkeypatch.setattr(maintenance_jobs, "path", lambda: tmp_path_factory.getbasetemp() / "maintenance-jobs" / name)


class _NoSignInService:
    """MSAL's HTTP client for tests. Building a PublicClientApplication asks the sign-in service for its
    settings (the authority's OpenID configuration), so every test that made an Authenticator needed the
    internet. This answers that question, and the one about which host names are the same cloud, the way
    login.microsoftonline.com does, and refuses anything else, so no test can reach Microsoft."""

    def get(self, url, params=None, headers=None, **kwargs):
        if url.endswith("/v2.0/.well-known/openid-configuration"):
            base = url[: -len("/v2.0/.well-known/openid-configuration")]
            body = {"issuer": "https://login.microsoftonline.com/{tenantid}/v2.0",
                    "authorization_endpoint": f"{base}/oauth2/v2.0/authorize",
                    "token_endpoint": f"{base}/oauth2/v2.0/token",
                    "device_authorization_endpoint": f"{base}/oauth2/v2.0/devicecode"}
            return _Reply(200, json.dumps(body))
        if url.endswith("/common/discovery/instance"):  # which host names are one cloud (for cached accounts)
            hosts = ["login.microsoftonline.com", "login.windows.net", "login.microsoft.com", "sts.windows.net"]
            return _Reply(200, json.dumps({"metadata": [{"preferred_network": hosts[0], "preferred_cache": hosts[1],
                                                         "aliases": hosts}]}))
        raise AssertionError(f"a test reached the sign-in service: GET {url}")

    def post(self, url, params=None, data=None, headers=None, **kwargs):
        raise AssertionError(f"a test reached the sign-in service: POST {url}")

    def close(self):
        pass


class _Reply:
    def __init__(self, status_code, text):
        self.status_code, self.text, self.headers = status_code, text, {}

    def raise_for_status(self):
        pass


# Tests don't reach the network from the test process. In this process, a TCP connect, a datagram send or a
# host name lookup that would leave this PC (anything but loopback, this PC's own address or a local socket
# file) is refused and remembered, and the test that made it fails, naming the address. Refused rather than
# only recorded, so code that retries or swallows errors can't make the call anyway; remembered, so a test
# whose code catches the error still fails. Not covered: child processes a test starts, native code that opens
# its own sockets (Rust object_store, DuckDB httpfs), and Windows asyncio's Proactor connects (ConnectEx).
# A test that imports this file again (from tests import conftest) runs this code twice: the guard is put in
# once, and every copy shares its list, so no_network checks the list the guard writes to.
_installed = getattr(socket.socket.connect, "kf_outbound", None)
_outbound: list[str] = _installed if _installed is not None else []
# this PC's own addresses, learned from UDP route lookups: a connect to one of them doesn't leave the PC
_own: set[str] = socket.socket.connect.kf_own if _installed is not None else set()  # type: ignore[attr-defined]
_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex
_real_send = socket.socket.send
_real_sendto = socket.socket.sendto
_real_sendmsg = getattr(socket.socket, "sendmsg", None)  # Windows has no sendmsg
_real_getaddrinfo = socket.getaddrinfo
_INET = (socket.AF_INET, socket.AF_INET6)


def _host_is_local(host) -> bool:
    if host is None:
        return True  # no host: a passive (bind) lookup, or the loopback default
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    host = str(host).split("%")[0]
    if host in ("", "localhost") or host in _own:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False  # a host name other than localhost


def _is_local(sock: socket.socket, address) -> bool:
    if sock.family not in _INET or not isinstance(address, tuple):
        return True  # a local socket file (AF_UNIX), or a family that never leaves this PC
    if sock.type == socket.SOCK_DGRAM:
        return True  # a UDP connect sends nothing: it only picks a route (finding this PC's address)
    return _host_is_local(address[0])


def _refuse_outbound(address, what: str = "a connect to") -> OSError:
    _outbound.append(repr(address))
    return ConnectionRefusedError(f"tests don't reach the network: refused {what} {address!r}")


def _guarded_connect(self, address):
    if not _is_local(self, address):
        raise _refuse_outbound(address)
    done = _real_connect(self, address)
    if self.type == socket.SOCK_DGRAM and self.family in _INET:
        _own.add(str(self.getsockname()[0]))
    return done


def _guarded_connect_ex(self, address):
    if not _is_local(self, address):
        _refuse_outbound(address)
        return errno.ECONNREFUSED
    return _real_connect_ex(self, address)


def _check_datagram(sock: socket.socket, address) -> None:
    """A datagram leaves the PC when it is sent, so a send to a peer off this PC is refused. ``address`` is
    the sendto/sendmsg target, or None for the peer a connect picked."""
    if sock.family not in _INET or sock.type != socket.SOCK_DGRAM:
        return
    if address is None:
        try:
            address = sock.getpeername()
        except OSError:
            return  # not connected: the real send fails on its own
    if isinstance(address, tuple) and not _host_is_local(address[0]):
        raise _refuse_outbound(address, "a datagram to")


def _guarded_send(self, data, *args):
    _check_datagram(self, None)
    return _real_send(self, data, *args)


def _guarded_sendto(self, data, *args):
    _check_datagram(self, args[-1] if args else None)
    return _real_sendto(self, data, *args)


def _guarded_sendmsg(self, buffers, *args):
    _check_datagram(self, args[2] if len(args) > 2 else None)
    return _real_sendmsg(self, buffers, *args)  # type: ignore[misc]


def _guarded_getaddrinfo(host, *args, **kwargs):
    name = host.decode("ascii", "replace") if isinstance(host, bytes) else str(host or "")
    if name.lower().rstrip(".").endswith(".invalid"):
        # .invalid never resolves anywhere (RFC 6761), so tests use it for "a name that doesn't resolve":
        # answered here, the same way a resolver would, without a query leaving this PC
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
    if not _host_is_local(host) and host != socket.gethostname():
        _outbound.append(repr(host))
        raise socket.gaierror(socket.EAI_NONAME, f"tests don't reach the network: refused a lookup of {host!r}")
    return _real_getaddrinfo(host, *args, **kwargs)


if _installed is None:
    _guarded_connect.kf_outbound = _outbound  # type: ignore[attr-defined]
    _guarded_connect.kf_own = _own  # type: ignore[attr-defined]
    socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign]
    socket.socket.send = _guarded_send  # type: ignore[method-assign]
    socket.socket.sendto = _guarded_sendto  # type: ignore[method-assign]
    if _real_sendmsg is not None:
        socket.socket.sendmsg = _guarded_sendmsg  # type: ignore[method-assign]
    socket.getaddrinfo = _guarded_getaddrinfo


@pytest.fixture(autouse=True)
def no_network():
    _outbound.clear()
    yield
    if _outbound:
        tried = sorted(set(_outbound))
        _outbound.clear()
        pytest.fail(f"this test tried to reach the network: {', '.join(tried)}", pytrace=False)


@pytest.fixture(autouse=True)
def no_sign_in_service(monkeypatch):
    # The desktop's sign-in, and a service principal's (credentials.py) for agents.
    for name in ("PublicClientApplication", "ConfidentialClientApplication"):
        real = getattr(msal, name)

        class Offline(real):
            def __init__(self, *args, **kwargs):
                kwargs.setdefault("http_client", _NoSignInService())
                super().__init__(*args, **kwargs)
        monkeypatch.setattr(msal, name, Offline)


@pytest.fixture(autouse=True)
def cells_in_the_engine_unless_a_test_asks(request, monkeypatch):
    """Notebooks run in a process of their own by default (PB-136), but most tests fake OneLake,
    Fabric or a token by patching this process, and a cell in a process of its own doesn't see
    those patches (it would reach the real service). So tests run cells inside the engine unless
    they turn kernel_process on themselves, or are marked ``real_kernel_default``
    (test_kernel_default.py checks the default itself)."""
    if request.node.get_closest_marker("real_kernel_default") is None:
        from fabric_desktop import app_settings
        monkeypatch.setitem(app_settings.DEFAULTS, "kernel_process", False)


@pytest.fixture(autouse=True)
def saved_policy_in_tmp(monkeypatch, tmp_path):
    """Reading a policy file keeps a copy of it (app_settings.saved_policy_path); keep it out of the
    real profile, so one test's copy can't stand in for another test's broken file."""
    from fabric_desktop import app_settings
    monkeypatch.setattr(app_settings, "saved_policy_path", lambda: tmp_path / "saved-policy" / "policy-last-good.json")
    # Test policy files are the test account's own; the check for that has tests of its own.
    monkeypatch.setattr(app_settings, "user_can_change", lambda path: False)
    monkeypatch.setattr(app_settings, "policy_file_untrusted", lambda: None)
    monkeypatch.setattr(app_settings, "registry_key_untrusted", lambda lists: None)


@pytest.fixture(autouse=True)
def no_lakehouse_left_attached(monkeypatch):
    """The attached lakehouse is the engine's one module global (lakehouse._attached). A test that
    attaches one would otherwise leave it for every later test, so a notebook test passed or failed
    depending on which file ran before it."""
    from fabric_desktop import lakehouse
    monkeypatch.setattr(lakehouse, "_attached", None)
    # Likewise the maintenance guard a Service sets: without the app, OPTIMIZE, VACUUM and RESTORE fail closed.
    monkeypatch.setattr(lakehouse, "maintenance_guard", None)
    # And the Prod typed-name guard a Service sets (prod_writes_service.py): without the app, nothing is marked Prod.
    monkeypatch.setattr(lakehouse, "prod_guard", None)


@pytest.fixture(autouse=True)
def no_databricks_tokens_refused_by_earlier_tests(monkeypatch):
    """Tokens a workspace refused are remembered for the process (databricks_auth._REFUSED); each test
    starts with none, so a stand-in token one test refused can't be withheld in the next."""
    from fabric_desktop.engines import databricks_auth
    monkeypatch.setattr(databricks_auth, "_REFUSED", {})


@pytest.fixture(autouse=True)
def runtime_grants_on_record_once_per_worker(request, monkeypatch, tmp_path_factory):
    """Windows only. The exercise runtime's grants are persistent ACEs on this machine's Python
    install, and grant_runtime skips re-granting when the data folder's grants record already
    lists them. Each test has its own tmp data folder, so without this every box start re-granted
    about 116 paths with icacls (14.5 s a time on the CI runner, 70% of the Academy files' time).
    Here each test's data folder starts with this worker's record. Within a worker the first
    grant is still a real one, and a later one trusts the record only after grant_runtime has
    checked the interpreter's own ACE (or granted in this process). Paths the record doesn't list
    yet are granted as before. Tests marked machine_wide_grants (they remove
    the grants, run on their own, and check a cold grant and its record) keep their own records."""
    if sys.platform != "win32" or request.node.get_closest_marker("machine_wide_grants"):
        return
    import shutil

    from fabric_desktop.academy import appcontainer
    shared = tmp_path_factory.getbasetemp() / "shared-runtime-grants.json"
    real = appcontainer.grant_runtime

    def grant_runtime(api, cap_string, lib_roots=None, data_root=None):
        record = appcontainer._grants_file(data_root) if data_root else None
        if record is not None and shared.exists() and not record.exists():
            record.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(shared, record)
        real(api, cap_string, lib_roots, data_root)
        if record is not None and record.exists():
            shutil.copyfile(record, shared)
    monkeypatch.setattr(appcontainer, "grant_runtime", grant_runtime)


# A test that hangs would otherwise hold CI until the job's 6-hour limit, with no output (logs only
# come back once the job ends). After TEST_TIME_LIMIT seconds, print which test it was and every
# thread's stack, then end pytest so the job fails with that in its log.
# Under pytest-xdist (CI) os._exit ends only that worker: xdist reports the test as crashed, and CI's
# --max-worker-restart 0 then stops the run, which fails with the stacks in the log. (Without it,
# xdist 3.8's loadfile scheduler starts a replacement worker that never gets work or a stop, and
# the run waits for the job's time limit.)
TEST_TIME_LIMIT = float(os.environ.get("FD_TEST_TIME_LIMIT", "300"))


def _over_time(item, capman) -> None:
    if capman is not None:
        capman.suspend_global_capture(in_=True)
    sys.stderr.write(f"\n\n{item.nodeid} ran over {TEST_TIME_LIMIT:g} s; stacks of every thread:\n")
    sys.stderr.flush()
    faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
    sys.stderr.flush()
    os._exit(1)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    capman = item.config.pluginmanager.getplugin("capturemanager")
    timer = threading.Timer(TEST_TIME_LIMIT, _over_time, args=(item, capman))
    timer.daemon = True
    timer.start()
    # Backstop in C for a hang that holds the GIL, where the timer thread can't run.
    faulthandler.dump_traceback_later(TEST_TIME_LIMIT + 60, exit=True, file=sys.__stderr__)
    try:
        yield
    finally:
        timer.cancel()
        faulthandler.cancel_dump_traceback_later()


def pytest_terminal_summary(terminalreporter, config):
    """With --durations, also list the test files that take longest in all (setup, call and teardown
    of every test in them), so a slow fixture shows even when no single test is in the slowest list.
    Under pytest-xdist the times are each worker's, added up."""
    if not config.getoption("durations", None):
        return
    files: dict[str, list[float]] = {}
    for reports in terminalreporter.stats.values():
        for report in reports:
            when, nodeid = getattr(report, "when", None), getattr(report, "nodeid", "")
            if when not in ("setup", "call", "teardown") or not nodeid:
                continue
            spent = files.setdefault(nodeid.split("::")[0], [0.0, 0.0, 0])
            spent[0 if when == "setup" else 1] += float(getattr(report, "duration", 0.0) or 0.0)
            spent[2] += when == "call"
    if not files:
        return
    total = sum(s[0] + s[1] for s in files.values())
    terminalreporter.write_sep("=", f"slowest {min(25, len(files))} test files of {len(files)} ({total:.0f}s of test time in all)")
    for path, (setup, rest, count) in sorted(files.items(), key=lambda kv: -(kv[1][0] + kv[1][1]))[:25]:
        terminalreporter.write_line(f"{setup + rest:8.1f}s  setup {setup:7.1f}s  {count:4d} tests  {path}")


# A test id carries each parametrized value as text. A long value (a 1,025-column CREATE TABLE, a 5,000-digit
# number) made ids of many KB, and a 20 MB one wedged a Windows runner while xdist and the JUnit report passed
# it around. A text or bytes value over PARAM_ID_LIMIT characters is named by its start, its length and a hash
# of the whole, so ids stay short and still unique; and collection stops on any id over TEST_ID_LIMIT.
PARAM_ID_LIMIT = 60
TEST_ID_LIMIT = 200


def pytest_make_parametrize_id(config, val, argname):
    if not isinstance(val, (str, bytes)) or len(val) <= PARAM_ID_LIMIT:
        return None  # pytest's own id
    import hashlib
    import re
    raw = val.encode("utf-8", "surrogatepass") if isinstance(val, str) else val
    start = re.sub(r"[^A-Za-z0-9_.,:=+-]", "_", (val if isinstance(val, str) else val.decode("latin-1"))[:24])
    return f"{start}...{len(val)}chars-{hashlib.sha256(raw).hexdigest()[:10]}"


# A strict xfail pins a known bug or gap, and the PR that fixes it removes the marker. Its reason names the
# story or issue that will fix it, or the one that records why it stays (WR-123, PB-045, EA-016 or #1234),
# so a pinned bug is never orphaned.
STORY_REF = re.compile(r"\b(?:WR|PB|EA)-\d+\b|#\d+\b")


def unnamed_strict_xfail(mark, strict_default: bool) -> bool:
    """True for an xfail mark that is strict but whose reason names no story or issue."""
    if mark.name != "xfail" or not mark.kwargs.get("strict", strict_default):
        return False
    return not STORY_REF.search(str(mark.kwargs.get("reason", "")))


def pytest_collection_modifyitems(session, config, items):
    long = [item.nodeid for item in items
            if hasattr(item, "callspec") and len(item.callspec.id) > TEST_ID_LIMIT]
    if long:
        shown = "\n".join(f"  {nodeid[:300]}" for nodeid in long[:20])
        raise pytest.UsageError(f"{len(long)} test id(s) are over {TEST_ID_LIMIT} characters; give the "
                                f"parametrize call short ids= (tests/conftest.py TEST_ID_LIMIT):\n{shown}")
    strict = bool(config.getini("xfail_strict"))
    unnamed = [item.nodeid for item in items
               if any(unnamed_strict_xfail(mark, strict) for mark in item.iter_markers("xfail"))]
    if unnamed:
        shown = "\n".join(f"  {nodeid[:300]}" for nodeid in unnamed)
        raise pytest.UsageError(f"{len(unnamed)} strict xfail(s) name no story or issue; put the WR-, PB- or "
                                f"EA- id, or the #issue, that will fix it in the reason (tests/conftest.py "
                                f"STORY_REF):\n{shown}")


@pytest.fixture
def sleep_jump(monkeypatch):
    """time.monotonic, which a call moves forward by ``seconds``, as waking from sleep does. Timed
    waits (Event.wait, so threading.Timer too) are counted on that clock, as on Windows, where a wait
    whose time passed during sleep ends on waking; elsewhere the OS's own monotonic clock stops
    during sleep, so a plain jump wouldn't show the bug."""
    real = time.monotonic
    offset = [0.0]
    active = [True]
    monkeypatch.setattr(time, "monotonic", lambda: real() + offset[0])
    from fabric_desktop import awake_timer
    monkeypatch.setattr(awake_timer, "_monotonic", lambda: real() + offset[0])  # its own binding
    monkeypatch.setattr(awake_timer, "_UNBIASED", None)  # on Windows, so the jumped clock is the one read
    event_wait = threading.Event.wait

    def windows_wait(self, timeout=None):
        if timeout is None:
            return event_wait(self)
        deadline = time.monotonic() + timeout
        while True:
            if not active[0]:  # the test is over and the clock back: end early, as a wait may
                return event_wait(self, 0.05)
            left = deadline - time.monotonic()
            if left <= 0:
                return self.is_set()
            if event_wait(self, min(left, 0.05)):
                return True
    monkeypatch.setattr(threading.Event, "wait", windows_wait)

    def jump(seconds: float) -> None:
        offset[0] += seconds
    yield jump
    active[0] = False


# A test leaves the process as it found it: working folder, environment variables and time zone. A test that
# changes one and doesn't put it back changes every later test on the same worker, so a failure shows up in
# another test, on another run order. Compared after every fixture's teardown (monkeypatch puts its changes
# back in its own), against the state before the test's setup. A module, class or session fixture may hold a
# change for all its tests (a module's own LOCALAPPDATA, say): what it changed in its setup is left out of the
# check until it is torn down, and its own teardown must put it back.
_STATE_IGNORED_ENV = {"PYTEST_CURRENT_TEST"}
# Modules that set process-wide variables when first imported (Polars its allocator's, onelake delta-rs's
# upload limits, notebook matplotlib's MPLBACKEND), imported here so that a test that happens to import one
# first isn't counted as changing them.
import polars  # noqa: E402, F401
import fabric_desktop.notebook  # noqa: E402, F401
import fabric_desktop.onelake  # noqa: E402, F401


def _process_state() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in _STATE_IGNORED_ENV}
    return {"cwd": os.getcwd(), "env": env, "tz": (time.tzname, time.timezone, time.altzone)}


def _changed(before: dict, after: dict) -> set[str]:
    """What differs: "cwd", "tz", or "env:NAME" for each environment variable."""
    names = set(before["env"]) | set(after["env"])
    return ({"cwd"} if before["cwd"] != after["cwd"] else set()) | ({"tz"} if before["tz"] != after["tz"] else set()) \
        | {f"env:{k}" for k in names if before["env"].get(k) != after["env"].get(k)}


def _state_changes(before: dict, after: dict, held: set[str] = frozenset()) -> list[str]:
    changed = _changed(before, after) - held
    changes = []
    if "cwd" in changed:
        changes.append(f"the working folder ({before['cwd']!r} -> {after['cwd']!r})")
    env = sorted(k[4:] for k in changed if k.startswith("env:"))
    if env:
        changes.append(f"environment variables {', '.join(env)}")
    if "tz" in changed:
        changes.append(f"the time zone ({'/'.join(before['tz'][0])} -> {'/'.join(after['tz'][0])})")
    return changes


_HELD: dict[int, set[str]] = {}  # a wider-scoped fixture (by id) -> what its setup changed, until its teardown
_RELEASED: set[str] = set()  # what wider-scoped fixtures torn down in this test's teardown had held


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(fixturedef, request):
    if fixturedef.scope == "function":
        return (yield)
    before = _process_state()
    try:
        return (yield)
    finally:
        held = _changed(before, _process_state())
        if held:
            _HELD[id(fixturedef)] = held


def pytest_fixture_post_finalizer(fixturedef, request):
    _RELEASED.update(_HELD.pop(id(fixturedef), ()))


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_setup(item):
    item.stash[_STATE_KEY] = _process_state()
    return (yield)


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_teardown(item, nextitem):
    _RELEASED.clear()
    result = yield
    before = item.stash.get(_STATE_KEY, None)
    if before is not None:
        held = _RELEASED.union(*_HELD.values())
        changes = _state_changes(before, _process_state(), held)
        if changes:
            raise AssertionError(f"this test left {' and '.join(changes)} changed: put back what it changed "
                                 "(monkeypatch.setenv, monkeypatch.chdir, or save and restore)")
    return result


_STATE_KEY = pytest.StashKey[dict]()

_SETTRACE, _SETPROFILE = sys.settrace, sys.setprofile


@pytest.fixture(autouse=True)
def _tracer_and_profiler_kept(monkeypatch):
    """A test that calls sys.settrace or sys.setprofile puts back what was there. Turning it off instead
    takes coverage's tracer off this worker, and every later test on it goes unmeasured. The tracer is put
    back after every test, since Python also drops it when deep recursion runs out of stack (the SQL depth
    fuzz does that); only a test that changed it itself and left it changed fails."""
    before = sys.gettrace(), sys.getprofile()
    called: list[str] = []
    monkeypatch.setattr(sys, "settrace", lambda f: called.append("settrace") or _SETTRACE(f))
    monkeypatch.setattr(sys, "setprofile", lambda f: called.append("setprofile") or _SETPROFILE(f))
    yield
    after = sys.gettrace(), sys.getprofile()
    if after != before:
        _SETTRACE(before[0])
        _SETPROFILE(before[1])
        if called:
            pytest.fail(f"this test called sys.{' and sys.'.join(sorted(set(called)))} and left sys.gettrace(), "
                        f"sys.getprofile() as {after!r}, not {before!r}: save them first and put them back",
                        pytrace=False)
