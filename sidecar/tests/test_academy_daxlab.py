"""dax_lab engine rules (WR-890): query filter, bridge framing, identity checks, caps and grading.

The Windows host is replaced by a fake, so every rule from the Security conditions is checked on any OS.
The real host is exercised on the PC test run."""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

import pytest

from fabric_desktop.academy import daxlab
from fabric_desktop.academy.daxlab import DaxLabError, Proc

GUID = "0f8fad5b-d9cb-469f-a165-70867728950e"


# ------------------------------------------------------------------ query filter

@pytest.mark.parametrize("text", [
    "EVALUATE ROW(\"x\", 1+1)",
    "  // warm-up\nEVALUATE Sales",
    "DEFINE MEASURE Sales[Avg] = AVERAGE(Sales[Amount])\nEVALUATE ROW(\"a\", [Avg])",
    "/* note */ evaluate SUMMARIZECOLUMNS(Sales[Region], \"T\", [Total])",
    "-- c\nDEFINE VAR x = 1 EVALUATE {x}",
    "EVALUATE FILTER(Sales, Sales[Amount] < Sales[Cap])",
])
def test_dax_queries_pass(text: str) -> None:
    assert daxlab.check_query(text).split()[0].upper() in ("DEFINE", "EVALUATE")


@pytest.mark.parametrize("text, why", [
    ("SELECT * FROM $SYSTEM.TMSCHEMA_TABLES", "starts with DEFINE or EVALUATE"),
    ("/* EVALUATE */ SELECT [Measures].[x] ON 0 FROM [Model]", "starts with DEFINE or EVALUATE"),
    ('{"refresh": {"type": "full"}}', "starts with DEFINE or EVALUATE"),
    ("EVALUATE ROW(\"x\", 1) <Envelope><Body><Execute/></Body></Envelope>", "XMLA"),
    ("<?xml version='1.0'?><Batch/>", "XMLA"),
    ("EVALUATE {1} /* fine */ <Statement>x</Statement>", "XMLA"),
    ("DEFINE VAR x = 1", "at least one EVALUATE"),
    ("", "empty"),
    ("// only a comment", "empty"),
    ("EVALUATE {1}\x00", "NUL"),
])
def test_other_commands_are_refused(text: str, why: str) -> None:
    with pytest.raises(DaxLabError, match=why):
        daxlab.check_query(text)


def test_markers_inside_literals_are_text_not_commands() -> None:
    # "--" and "<Execute" inside a string or a bracketed name are data, not comments or envelopes.
    q = 'EVALUATE ROW("note", "a -- b <Execute> c", "n", Sales[x--y])'
    assert daxlab.check_query(q) == q
    assert daxlab.strip_comments("EVALUATE 'Sales // x'[A] // gone") == "EVALUATE 'Sales // x'[A]  "


def test_size_and_type_caps() -> None:
    with pytest.raises(DaxLabError, match="longer than"):
        daxlab.check_query("EVALUATE {1} " + " " * daxlab.MAX_QUERY_CHARS)
    with pytest.raises(DaxLabError, match="text"):
        daxlab.check_query(b"EVALUATE {1}")


@pytest.mark.parametrize("hostile", ["'" * 60_000, '"' * 60_000, "[" * 60_000, "/*" * 30_000, "--\n" * 20_000,
                                     "'a''" * 15_000])
def test_filter_is_linear_on_hostile_text(hostile: str) -> None:
    start = time.thread_time()
    with pytest.raises(DaxLabError):
        daxlab.check_query(hostile)
    assert time.thread_time() - start < 1.0


# ------------------------------------------------------------------ connection string

def test_connection_string_holds_only_an_int_port_and_a_guid() -> None:
    assert daxlab.connection_string("127.0.0.1", 51234) == "Data Source=127.0.0.1:51234"
    assert daxlab.connection_string("::1", 51234) == "Data Source=[::1]:51234"
    assert daxlab.connection_string("127.0.0.1", 51234, GUID) == f"Data Source=127.0.0.1:51234;Initial Catalog={GUID}"
    for bad in (True, "51234", 0, 70000, 1.5, None):
        with pytest.raises(DaxLabError):
            daxlab.connection_string("127.0.0.1", bad)
    for bad_addr in ("localhost", "0.0.0.0", "10.0.0.5", "127.0.0.2", "[::1]", None):  # noqa: S104 - strings only
        with pytest.raises(DaxLabError, match="address"):
            daxlab.connection_string(bad_addr, 51234)
    for bad_db in ("Sales", f"{GUID};Data Source=evil", GUID + "x", "", 5):
        with pytest.raises(DaxLabError):
            daxlab.connection_string("127.0.0.1", 51234, bad_db)


# ------------------------------------------------------------------ bridge framing

def _reply(doc: Any, raw: bytes | None = None) -> Any:
    body = raw if raw is not None else json.dumps(doc).encode()
    data = b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body
    pos = [0]

    def read(n: int) -> bytes:
        chunk = data[pos[0]:pos[0] + n]
        pos[0] += len(chunk)
        return chunk
    return read


def test_frame_has_args_and_only_allowed_methods() -> None:
    raw = daxlab.frame("application.state.get/v1", None, 7)
    header, _, body = raw.partition(b"\r\n\r\n")
    assert header == b"Content-Length: " + str(len(body)).encode()
    assert json.loads(body) == {"jsonrpc": "2.0", "id": 7, "method": "application.state.get/v1", "params": {"args": {}}}
    for method in ("report.snapshot.capture/v1", "model.execute", "bridge.shutdown"):
        with pytest.raises(DaxLabError, match="isn't allowed"):
            daxlab.frame(method, None, 1)


def test_reply_is_type_checked_and_capped() -> None:
    ok = {"jsonrpc": "2.0", "id": 1, "result": {"currentFilePath": "C:/lab/Lab.pbip", "hasUnsavedChanges": False}}
    assert daxlab.read_reply(_reply(ok), 1)["currentFilePath"] == "C:/lab/Lab.pbip"
    for bad in ({**ok, "id": 2}, {**ok, "jsonrpc": "1.0"}, {"jsonrpc": "2.0", "id": 1, "result": [1]}, [ok]):
        with pytest.raises(DaxLabError, match="unexpected reply"):
            daxlab.read_reply(_reply(bad), 1)
    with pytest.raises(DaxLabError, match="unexpected reply"):
        daxlab.read_reply(_reply(None, raw=b"[" * 200_000), 1)        # deep nesting: RecursionError
    with pytest.raises(DaxLabError, match="unexpected reply"):
        daxlab.read_reply(_reply(None, raw=b" " * (daxlab.MAX_BODY_BYTES + 1)), 1)
    with pytest.raises(DaxLabError, match="unexpected reply"):
        daxlab.read_reply(lambda n: b"X", 1)                           # endless header
    with pytest.raises(DaxLabError, match="closed"):
        daxlab.read_reply(lambda n: b"", 1)


def test_app_state_types() -> None:
    assert daxlab.app_state({"currentFilePath": None}) == {"currentFilePath": None, "hasUnsavedChanges": False}
    for bad in ({"currentFilePath": 5}, {"currentFilePath": "a\x00b"}, {"currentFilePath": "x", "hasUnsavedChanges": "no"}):
        with pytest.raises(DaxLabError):
            daxlab.app_state(bad)


def test_host_not_ready_is_retried_within_a_budget_then_stops() -> None:
    not_ready = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": "HostNotReady"}}
    calls, rechecks = [0], [0]
    sleeps: list[float] = []

    def call() -> dict[str, Any]:
        calls[0] += 1
        return daxlab.read_reply(_reply(not_ready), 1)
    with pytest.raises(DaxLabError, match="isn't ready"):
        daxlab.call_with_retry(call, lambda: rechecks.__setitem__(0, rechecks[0] + 1),
                               clock=lambda: 0.0, sleep=sleeps.append)
    assert calls[0] == daxlab.NOT_READY_TRIES and rechecks[0] == daxlab.NOT_READY_TRIES - 1
    assert sum(sleeps) <= daxlab.NOT_READY_BUDGET_S

    # Other bridge errors are not retried.
    other = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "Method not found"}}
    with pytest.raises(daxlab.BridgeError):
        daxlab.call_with_retry(lambda: daxlab.read_reply(_reply(other), 1), lambda: None, sleep=lambda s: None)


def test_retry_stops_when_the_time_budget_is_spent() -> None:
    t = [0.0]

    def call() -> dict[str, Any]:
        t[0] += 6.0
        raise daxlab.BridgeError(-32000, "HostNotReady")
    with pytest.raises(DaxLabError, match="isn't ready"):
        daxlab.call_with_retry(call, lambda: None, clock=lambda: t[0], sleep=lambda s: None)
    assert t[0] <= 12.0


# ------------------------------------------------------------------ fake host

LAB = Path("/labs/E76/Lab.pbip")
INSTALL = Path("/Program Files/Microsoft Power BI Desktop/bin")


class FakeHost:
    def __init__(self) -> None:
        self.procs = [Proc(10, 1, "PBIDesktop.exe"), Proc(11, 10, "msmdsrv.exe"),
                      Proc(20, 1, "PBIDesktop.exe"), Proc(21, 20, "msmdsrv.exe"), Proc(30, 1, "notepad.exe")]
        self.open = {10: "/labs/other/Other.pbip", 20: str(LAB)}
        self.images = {10: INSTALL / "PBIDesktop.exe", 20: INSTALL / "PBIDesktop.exe",
                       11: INSTALL / "msmdsrv.exe", 21: INSTALL / "msmdsrv.exe"}
        self.unsigned: set[Path] = set()
        self.ports = {11: [("127.0.0.1", 50001)], 21: [("127.0.0.1", 50002), ("::1", 50002)]}
        self.catalogs = [GUID]
        self.calls: list[tuple[int, str, Any]] = []
        self.helper_requests: list[dict[str, Any]] = []
        self.reply: dict[str, Any] = {"columns": ["Sales[Region]", "[Total]"], "rows": [["East", 15.0], ["West", 20.0]],
                                      "truncated": False, "server_version": "17.0.97.16"}

    def processes(self) -> list[Proc]:
        return list(self.procs)

    def image_path(self, pid: int) -> Path | None:
        return self.images.get(pid)

    def microsoft_signed(self, path: Path) -> bool:
        return path not in self.unsigned

    def install_root_ok(self, path: Path) -> bool:
        return str(path).startswith("/Program Files/")

    def bridge_call(self, pid: int, method: str, args: Any) -> dict[str, Any]:
        daxlab.frame(method, args, 1)   # the real host frames every call; disallowed methods fail here
        self.calls.append((pid, method, args))
        return {"currentFilePath": self.open.get(pid), "hasUnsavedChanges": False} if method.startswith("application") else {}

    def listening_ports(self, pid: int) -> list[tuple[str, int]]:
        return list(self.ports.get(pid, []))

    def helper(self, request: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        self.helper_requests.append(request)
        return {"catalogs": list(self.catalogs)} if request["mode"] == "catalogs" else dict(self.reply)


@pytest.fixture
def host(monkeypatch: pytest.MonkeyPatch) -> FakeHost:
    monkeypatch.setattr(daxlab, "_same_file", lambda a, b: str(a) == str(b))
    return FakeHost()


def test_runs_on_the_lab_window_only(host: FakeHost) -> None:
    result = daxlab.run_query(host, LAB, "EVALUATE SUMMARIZECOLUMNS(Sales[Region], \"Total\", [Total])")
    assert result.rows == [["East", 15.0], ["West", 20.0]] and result.engine_version == "17.0.97.16"
    q = host.helper_requests[-1]
    assert q["connection"] == f"Data Source=127.0.0.1:50002;Initial Catalog={GUID}"
    assert q["dll"] == str(INSTALL / "Microsoft.PowerBI.AdomdClient.dll")
    # The other window was only asked which file it has open.
    assert all(m == "application.state.get/v1" for _, m, _ in host.calls)
    assert daxlab.verified_label(result) == "EXTERNAL VERIFIED: Power BI Desktop (Analysis Services) 17.0.97.16"


def test_no_window_with_the_lab(host: FakeHost) -> None:
    host.open[20] = "/labs/else.pbip"
    with pytest.raises(DaxLabError, match="Open the lab's project"):
        daxlab.run_query(host, LAB, "EVALUATE {1}")
    assert host.helper_requests == []


def test_unsigned_desktop_or_engine_or_client_is_refused(host: FakeHost) -> None:
    host.unsigned = {INSTALL / "PBIDesktop.exe"}
    with pytest.raises(DaxLabError):
        daxlab.run_query(host, LAB, "EVALUATE {1}")
    host.unsigned = {INSTALL / "msmdsrv.exe"}
    with pytest.raises(DaxLabError, match="engine isn't a Microsoft-signed"):
        daxlab.run_query(host, LAB, "EVALUATE {1}")
    host.unsigned = {INSTALL / "Microsoft.PowerBI.AdomdClient.dll"}
    with pytest.raises(DaxLabError, match="client library"):
        daxlab.run_query(host, LAB, "EVALUATE {1}")
    assert host.helper_requests == []


def test_desktop_outside_a_protected_folder_is_refused(host: FakeHost) -> None:
    host.images[20] = Path("/Users/me/Downloads/PBIDesktop.exe")
    with pytest.raises(DaxLabError):
        daxlab.run_query(host, LAB, "EVALUATE {1}")


def test_engine_must_listen_on_loopback_only(host: FakeHost) -> None:
    host.ports[21] = [("0.0.0.0", 50002)]  # noqa: S104 - a fake listener, nothing binds
    with pytest.raises(DaxLabError, match="beyond this PC"):
        daxlab.run_query(host, LAB, "EVALUATE {1}")


def test_engine_must_be_the_windows_own_child(host: FakeHost) -> None:
    host.procs = [p for p in host.procs if p.pid != 21] + [Proc(21, 10, "msmdsrv.exe")]
    with pytest.raises(DaxLabError, match="engine for this window"):
        daxlab.run_query(host, LAB, "EVALUATE {1}")


def test_catalog_must_be_one_guid(host: FakeHost) -> None:
    for cats in ([], [GUID, GUID], ["AdventureWorks"]):
        host.catalogs = cats
        with pytest.raises(DaxLabError, match="exactly one model"):
            daxlab.run_query(host, LAB, "EVALUATE {1}")


def test_engine_identity_is_checked_again_before_the_query(host: FakeHost) -> None:
    real_helper = host.helper

    def helper(request: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        out = real_helper(request, timeout_s)
        if request["mode"] == "catalogs":
            host.ports[21] = [("127.0.0.1", 59999)]   # the port moved between discovery and the query
        return out
    host.helper = helper  # type: ignore[method-assign]
    with pytest.raises(DaxLabError, match="engine changed"):
        daxlab.run_query(host, LAB, "EVALUATE {1}")


def test_results_are_capped_and_type_checked(host: FakeHost) -> None:
    host.reply = {"columns": ["[x]"], "rows": [[i] for i in range(daxlab.MAX_ROWS + 5)], "server_version": "1"}
    res = daxlab.run_query(host, LAB, "EVALUATE GENERATESERIES(1, 20000)")
    assert len(res.rows) == daxlab.MAX_ROWS and res.truncated
    host.reply = {"columns": ["[x]"], "rows": [["y" * (daxlab.MAX_CELL_TEXT + 10)]]}
    assert len(daxlab.run_query(host, LAB, "EVALUATE {1}").rows[0][0]) == daxlab.MAX_CELL_TEXT
    bad: dict[str, Any]
    for bad in ({"columns": "x", "rows": []}, {"columns": ["a"], "rows": [[{"k": 1}]]},
                {"columns": ["a", "b"], "rows": [[1]]}, {"columns": [], "rows": []}):
        host.reply = bad
        with pytest.raises(DaxLabError, match="unexpected result"):
            daxlab.run_query(host, LAB, "EVALUATE {1}")


def test_engine_errors_reach_the_learner_without_control_characters(host: FakeHost) -> None:
    host.reply = {"error": "Query (1, 10) The syntax for 'x' is incorrect.\x07"}
    with pytest.raises(DaxLabError, match="syntax for 'x' is incorrect") as e:
        daxlab.run_query(host, LAB, "EVALUATE x")
    assert "\x07" not in str(e.value)


def test_refused_queries_never_reach_desktop(host: FakeHost) -> None:
    with pytest.raises(DaxLabError):
        daxlab.run_query(host, LAB, "SELECT 1")
    assert host.calls == [] and host.helper_requests == []


def test_logs_hold_counts_not_dax_or_rows(host: FakeHost, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="fabric_desktop.academy.daxlab"):
        daxlab.run_query(host, LAB, 'EVALUATE ROW("secret_marker", 1)')
    text = caplog.text
    assert "secret_marker" not in text and "East" not in text and "50002" not in text and GUID not in text
    assert "2 rows" in text


def test_reload_is_only_for_the_confirmed_lab(host: FakeHost) -> None:
    daxlab.reload_lab(host, LAB)
    assert (20, "file.reload/v1", {"filePath": str(LAB)}) in host.calls
    assert not any(m == "file.reload/v1" and pid != 20 for pid, m, _ in host.calls)


# ------------------------------------------------------------------ grading

def _res(cols: list[str], rows: list[list[Any]], truncated: bool = False) -> daxlab.QueryResult:
    return daxlab.QueryResult(cols, rows, "17.0", truncated)


def test_grade_matches_any_row_order_and_quoted_names() -> None:
    expected = {"columns": ["Sales[Region]", "[Total]"], "rows": [["West", 20], ["East", 15]]}
    got = _res(["'Sales'[Region]", "[Total]"], [["East", 15.0], ["West", 20.0000000001]])
    assert daxlab.grade(got, expected)["passed"]
    swapped = _res(["[Total]", "Sales[Region]"], [[15.0, "East"], [20.0, "West"]])
    assert daxlab.grade(swapped, expected)["passed"]


def test_grade_says_what_differs_not_the_answer() -> None:
    expected = {"columns": ["Sales[Region]", "[Total]"], "rows": [["East", 15], ["West", 20]]}
    wrong = daxlab.grade(_res(["Sales[Region]", "[Total]"], [["East", 15], ["West", 21]]), expected)
    assert not wrong["passed"] and wrong["detail"] == "1 of 2 rows differ." and "20" not in wrong["detail"]
    assert "columns differ" in daxlab.grade(_res(["Sales[Region]"], [["East"]]), expected)["detail"]
    assert "Expected 2 rows" in daxlab.grade(_res(["Sales[Region]", "[Total]"], [["East", 15]]), expected)["detail"]
    assert "more rows" in daxlab.grade(_res(["Sales[Region]", "[Total]"], [], truncated=True), expected)["detail"]


def test_grade_respects_order_and_tolerance() -> None:
    expected = {"columns": ["[Avg]"], "rows": [[11.6666666666667]], "tolerance": 1e-6}
    assert daxlab.grade(_res(["[Avg]"], [[35 / 3]]), expected)["passed"]
    ordered = {"columns": ["[n]"], "rows": [[1], [2]], "ordered": True}
    assert not daxlab.grade(_res(["[n]"], [[2], [1]]), ordered)["passed"]
    assert daxlab.grade(_res(["[n]"], [[1], [2]]), ordered)["passed"]
    assert not daxlab.grade(_res(["[b]"], [[1]]), {"columns": ["[b]"], "rows": [[True]]})["passed"]


def test_windows_host_refuses_other_platforms(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(daxlab.sys, "platform", "linux")
    with pytest.raises(DaxLabError, match="Windows only"):
        daxlab.WindowsHost()


def test_helper_script_ships_with_the_engine() -> None:
    text = daxlab.HELPER_SCRIPT.read_text(encoding="utf-8")
    assert "Get-AuthenticodeSignature" in text and "ReflectionTypeLoadException" in text
    assert "CommandTimeout" in text and "Initial Catalog=[0-9A-Fa-f]{8}" in text
    pyproject = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    assert '"dax_query.ps1"' in pyproject


def test_engine_on_ipv6_loopback_only_is_reached_by_that_exact_address(host: FakeHost) -> None:
    host.ports[21] = [("::1", 50002)]
    daxlab.run_query(host, LAB, "EVALUATE {1}")
    assert all(r["connection"].startswith("Data Source=[::1]:50002") for r in host.helper_requests)


def test_listener_moving_off_the_chosen_address_is_refused(host: FakeHost) -> None:
    real_helper = host.helper

    def helper(request: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        out = real_helper(request, timeout_s)
        if request["mode"] == "catalogs":
            host.ports[21] = [("::1", 50002)]   # the IPv4 listener went away; same port on the other family
        return out
    host.helper = helper  # type: ignore[method-assign]
    with pytest.raises(DaxLabError, match="engine changed"):
        daxlab.run_query(host, LAB, "EVALUATE {1}")


def test_signed_check_passes_the_path_out_of_band_and_anchors_the_signer() -> None:
    script = daxlab.SIGNED_CHECK_SCRIPT
    assert "$env:KF_DAXLAB_SIGNED_PATH" in script and "$args" not in script
    assert "-cmatch '(^|, )O=Microsoft Corporation(,|$)'" in script
    pattern = re.compile(daxlab.SIGNER_PATTERN)
    assert pattern.search("CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond, S=Washington, C=US")
    assert not pattern.search("CN=x, O=Microsoft Corporation Fake Ltd, C=US")
    assert not pattern.search("CN=x, OU=O=Microsoft Corporation, O=Evil")


def test_helper_script_matches_the_python_side() -> None:
    ps1 = daxlab.HELPER_SCRIPT.read_text(encoding="utf-8")
    assert "-cnotmatch '^Data Source=(127\\.0\\.0\\.1|\\[::1\\]):" in ps1
    assert "localhost" not in ps1.split("$ErrorActionPreference", 1)[1]
    assert f"-cnotmatch '{daxlab.SIGNER_PATTERN}'" in ps1
    assert "max_text_total" in ps1 and "$textUsed -gt $maxTotal" in ps1


# ------------------------------------------------------------------ roles for RLS practice (E10)

def test_role_and_user_join_the_connection_string_only_when_safe() -> None:
    base = f"Data Source=127.0.0.1:51234;Initial Catalog={GUID}"
    assert daxlab.connection_string("127.0.0.1", 51234, GUID, "Region East") == base + ";Roles=Region East"
    assert daxlab.connection_string("127.0.0.1", 51234, GUID, "Region East", "ana@contoso.example") == \
        base + ";Roles=Region East;EffectiveUserName=ana@contoso.example"
    for bad_role in ("East,West", "East;Password=x", "a=b", "'East'", "", " East", "East ", "x" * 101, 5):
        with pytest.raises(DaxLabError, match="role"):
            daxlab.connection_string("127.0.0.1", 51234, GUID, bad_role)
    for bad_user in ("ana", "ana@contoso", "ana@contoso.example;Roles=Admin", "a b@c.example", 7):
        with pytest.raises(DaxLabError, match="user"):
            daxlab.connection_string("127.0.0.1", 51234, GUID, "Region East", bad_user)
    with pytest.raises(DaxLabError, match="role"):
        daxlab.connection_string("127.0.0.1", 51234, None, "Region East")   # a role needs the catalog
    with pytest.raises(DaxLabError, match="role"):
        daxlab.connection_string("127.0.0.1", 51234, GUID, None, "ana@contoso.example")


def test_helper_regex_accepts_exactly_what_python_builds() -> None:
    ps1 = daxlab.HELPER_SCRIPT.read_text(encoding="utf-8")
    pattern = re.search(r"-cnotmatch '(\^Data Source=[^']+)'", ps1)
    assert pattern
    rx = re.compile(pattern.group(1))
    good = [daxlab.connection_string("127.0.0.1", 1),
            daxlab.connection_string("::1", 65535, GUID),
            daxlab.connection_string("127.0.0.1", 51234, GUID, "Region East"),
            daxlab.connection_string("127.0.0.1", 51234, GUID, "R.1-x_y", "a.b+c@sub.contoso.example"),
            daxlab.connection_string("127.0.0.1", 51234, GUID, "A")]
    assert all(rx.match(c) for c in good)
    for bad in ("Data Source=localhost:1", "Data Source=127.0.0.1:1;Roles=East",
                f"Data Source=127.0.0.1:1;Initial Catalog={GUID};Roles=East,West",
                f"Data Source=127.0.0.1:1;Initial Catalog={GUID};Roles=East;Password=x",
                f"Data Source=127.0.0.1:1;Initial Catalog={GUID};EffectiveUserName=a@b.example"):
        assert not rx.match(bad), bad


def _lab_with_roles(tmp_path: Path, files: dict[str, str]) -> Path:
    roles = tmp_path / "Lab.SemanticModel" / "definition" / "roles"
    roles.mkdir(parents=True)
    for name, text in files.items():
        (roles / name).write_text(text, encoding="utf-8")
    return tmp_path / "Lab.pbip"


def test_lab_roles_reads_tmdl_role_names(tmp_path: Path) -> None:
    lab = _lab_with_roles(tmp_path, {"East.tmdl": "role 'Region East'\n\tmodelPermission: read\n",
                                     "Mgr.tmdl": "role Managers\n", "Odd.tmdl": "table Sales\n",
                                     "Q.tmdl": "role 'O''Neil team'\n"})
    assert daxlab.lab_roles(lab) == {"Region East", "Managers", "O'Neil team"}
    assert daxlab.lab_roles(tmp_path / "Missing.pbip") == set()


def test_run_query_refuses_a_role_the_lab_model_lacks(host: FakeHost, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(daxlab, "lab_roles", lambda lab: {"Region East"})
    with pytest.raises(DaxLabError, match="no role"):
        daxlab.run_query(host, LAB, "EVALUATE {1}", role="Admins")
    with pytest.raises(DaxLabError, match="needs a role"):
        daxlab.run_query(host, LAB, "EVALUATE {1}", user="ana@contoso.example")
    daxlab.run_query(host, LAB, "EVALUATE {1}", role="Region East", user="ana@contoso.example")
    assert host.helper_requests[-1]["connection"].endswith(";Roles=Region East;EffectiveUserName=ana@contoso.example")
    assert host.helper_requests[0]["connection"] == "Data Source=127.0.0.1:50002"   # catalogs call carries no role
