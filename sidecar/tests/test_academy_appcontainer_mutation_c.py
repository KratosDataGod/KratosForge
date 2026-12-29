"""Mutation tests for academy/appcontainer.py (docs/quality/mutation/batch-740.md): the parts batch 453
left as Windows-only, run on any PC with the Windows DLLs, msvcrt and winreg stood in for. The fakes
answer as the Windows API does (out parameters written through ``byref``) and record each call, so
the arguments the engine passes can be checked. Nothing here loads a real DLL or starts a process."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
import types

import pytest

from fabric_desktop.academy import appcontainer as ac


class _Fn:
    def __init__(self, dll, name):
        self.dll, self.name = dll, name

    def __call__(self, *args):
        self.dll.log.append((self.name, args))
        handler = self.dll.handlers.get(self.name)
        return handler(*args) if handler else 1


class _Dll:
    def __init__(self, name, log, handlers, **kw):
        self.__dict__.update(dll_name=name, kw=kw, log=log, handlers=handlers, fns={})

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name not in self.fns:
            self.fns[name] = _Fn(self, name)
        return self.fns[name]


@pytest.fixture
def win(monkeypatch):
    """``ac._api()`` with every DLL a recording fake; ``win.on[name]`` answers a call."""
    log, on, dlls = [], {}, {}

    def load(name, **kw):
        dlls[name] = _Dll(name, log, on, **kw)
        return dlls[name]

    monkeypatch.setattr(ctypes, "WinDLL", load, raising=False)
    api = ac._api()
    return types.SimpleNamespace(api=api, log=log, on=on, dlls=dlls)


def _calls(win, name):
    return [args for n, args in win.log if n == name]


def _obj(ref):
    return ref._obj


def _value(h):
    return h.value if hasattr(h, "value") else h


# ---- _api, _sid_string, capability_sid


def test_api_loads_the_five_dlls_keeping_the_last_error_except_ole32(win):
    assert {n: d.kw for n, d in win.dlls.items()} == {
        "kernel32": {"use_last_error": True}, "advapi32": {"use_last_error": True},
        "userenv": {"use_last_error": True}, "ole32": {}, "kernelbase": {"use_last_error": True}}
    assert win.api is not None and win.api.k is win.dlls["kernel32"] and win.api.env is win.dlls["userenv"]
    assert win.api.ctypes is ctypes and win.api.k.GetCurrentProcess.restype is win.api.wt.HANDLE


def _names_sids(win, text="S-1-15-2-99", ok=1):
    def convert(sid, ref):
        _obj(ref).value = text
        return ok
    win.on["ConvertSidToStringSidW"] = convert


def test_sid_string_names_the_sid_and_frees_windows_text(win):
    _names_sids(win)
    assert ac._sid_string(win.api, 5) == "S-1-15-2-99"
    assert _calls(win, "ConvertSidToStringSidW")[0][0] == 5
    assert len(_calls(win, "LocalFree")) == 1


def test_sid_string_refuses_a_sid_windows_wont_name(win):
    _names_sids(win, ok=0)
    with pytest.raises(OSError, match="wouldn't name the exercise's AppContainer"):
        ac._sid_string(win.api, 5)


def _derives(win, count=1, ok=1, keep=[]):  # noqa: B006 - keeps the SID array alive
    arr = (ctypes.c_void_p * 2)(111, 222)
    keep.append(arr)

    def derive(name, groups, gcount, sids, scount):
        ctypes.c_void_p.from_address(ctypes.addressof(_obj(sids))).value = ctypes.addressof(arr)
        _obj(scount).value = count
        return ok
    win.on["DeriveCapabilitySidsFromName"] = derive


def test_capability_sid_is_the_first_sid_windows_derives_and_its_text(win):
    _derives(win)
    _names_sids(win, "S-1-15-3-1024-1")
    assert ac.capability_sid(win.api) == (111, "S-1-15-3-1024-1")
    assert _calls(win, "DeriveCapabilitySidsFromName")[0][0] == "KratosForgeAcademyRuntime"
    assert _calls(win, "ConvertSidToStringSidW")[0][0] == 111


@pytest.mark.parametrize("count, ok", [(0, 1), (1, 0)])
def test_capability_sid_refuses_a_failed_derive_or_no_sid(win, count, ok):
    _derives(win, count=count, ok=ok)
    _names_sids(win)
    with pytest.raises(OSError, match="wouldn't make the exercise runtime's capability"):
        ac.capability_sid(win.api)


# ---- Profile


def _profiles(win, folder, hr=0, folder_hr=0):
    def create(name, display, desc, caps, count, ref):
        _obj(ref).value = 0x1234
        return hr

    def path_of(sid, ref):
        _obj(ref).value = str(folder)
        return folder_hr
    win.on["CreateAppContainerProfile"] = create
    win.on["GetAppContainerFolderPath"] = path_of
    win.on["DeleteAppContainerProfile"] = lambda name: 0
    _names_sids(win, "S-1-15-2-7")


def test_a_profile_has_a_name_of_its_own_a_sid_and_a_folder_made_for_it(win, tmp_path):
    folder = tmp_path / "Packages" / "kf" / "AC"
    _profiles(win, folder)
    p = ac.Profile(win.api)
    assert p.name.startswith("KratosForge.Academy.") and len(p.name) == len("KratosForge.Academy.") + 24
    name, display, desc, caps, count, _ = _calls(win, "CreateAppContainerProfile")[0]
    assert name == p.name and caps is None and count == 0
    assert p.sid.value == 0x1234 and p.sid_string == "S-1-15-2-7" and p.folder == folder and folder.is_dir()
    assert _calls(win, "GetAppContainerFolderPath")[0][0] == "S-1-15-2-7"
    assert len(_calls(win, "CoTaskMemFree")) == 1
    p.close()
    assert _calls(win, "DeleteAppContainerProfile") == [(p.name,)] and len(_calls(win, "FreeSid")) == 1
    assert p.sid is None
    p.close()
    assert len(_calls(win, "DeleteAppContainerProfile")) == 1


def test_a_profile_whose_folder_is_already_there_is_kept(win, tmp_path):
    _profiles(win, tmp_path)
    assert ac.Profile(win.api).folder == tmp_path


def test_a_profile_windows_wont_make_is_refused_with_its_hresult(win, tmp_path):
    _profiles(win, tmp_path, hr=-2147024891)
    with pytest.raises(OSError, match=r"wouldn't make an AppContainer for the exercise \(0x80070005\)"):
        ac.Profile(win.api)


def test_a_profile_without_a_folder_is_deleted_and_refused(win, tmp_path):
    _profiles(win, tmp_path / "x", folder_hr=1)
    with pytest.raises(OSError, match="didn't give the exercise's AppContainer a folder"):
        ac.Profile(win.api)
    assert len(_calls(win, "DeleteAppContainerProfile")) == 1 and not (tmp_path / "x").exists()


# ---- LowboxProcess, query_handle


@pytest.fixture
def lowbox(win, monkeypatch, tmp_path):
    pipes = {11: os.pipe(), 13: os.pipe()}
    opened = []

    def open_osfhandle(h, flags):
        opened.append((h, flags))
        return pipes[h][0]

    monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(open_osfhandle=open_osfhandle))
    handles = iter([11, 12, 13, 14])

    def create_pipe(r, w, sa, size):
        _obj(r).value, _obj(w).value = next(handles), next(handles)
        assert _obj(sa).bInheritHandle and size == 0
        return 1

    def init(buf, count, flags, size):
        assert count == 2 and flags == 0
        if buf is None:
            _obj(size).value = 48
            return 0
        return 1

    seen = {}

    def update(buf, flags, attr, value, size, prev, ret):
        assert flags == 0 and prev is None and ret is None, "dwFlags is reserved and must be 0"
        if attr == 0x00020009:
            sc = _obj(value)
            seen["sc"] = (sc.AppContainerSid, sc.CapabilityCount, sc.Capabilities[0].Sid,
                          sc.Capabilities[0].Attributes, size == ctypes.sizeof(sc))
        else:
            seen["handles"] = (list(value), size == ctypes.sizeof(value))
        return 1

    def create_process(app, cmd, pa, ta, inherit, flags, block, cwd, si, pi):
        s = _obj(si).StartupInfo
        seen["process"] = (app, cmd.value, inherit, flags, block, cwd, s.cb, s.dwFlags, s.hStdOutput, s.hStdError)
        _obj(pi).hProcess, _obj(pi).hThread, _obj(pi).dwProcessId = 500, 501, 42
        return 1

    win.on.update(CreatePipe=create_pipe, InitializeProcThreadAttributeList=init,
                  UpdateProcThreadAttribute=update, CreateProcessW=create_process)
    profile = types.SimpleNamespace(sid=ctypes.c_void_p(77))

    def start(inherit=(9,)):
        return ac.LowboxProcess(win.api, ["C:\\py\\python.exe", "boot.py", "a b"], tmp_path,
                                {"B": "2", "A": "1"}, profile, 88, list(inherit))

    yield types.SimpleNamespace(win=win, seen=seen, opened=opened, start=start, pipes=pipes)
    for r, w in pipes.values():
        for fd in (r, w):
            try:
                os.close(fd)
            except OSError:
                pass


def _closed(win):
    return [_value(a[0]) for a in _calls(win, "CloseHandle")]


def test_a_lowbox_process_starts_suspended_in_its_appcontainer_with_two_pipes_and_the_job(lowbox, tmp_path):
    proc = lowbox.start()
    win, seen = lowbox.win, lowbox.seen
    assert [(_value(a[0]), a[1], a[2]) for a in _calls(win, "SetHandleInformation")] == [(11, 1, 0), (13, 1, 0)]
    assert seen["handles"] == ([12, 14, 9], True)
    assert seen["sc"] == (77, 1, 88, 0x00000004, True)
    app, cmd, inherit, flags, block, cwd, cb, dwflags, out, err = seen["process"]
    assert app == "C:\\py\\python.exe" and cmd == subprocess.list2cmdline(["C:\\py\\python.exe", "boot.py", "a b"])
    assert inherit is True and flags == 0x00080000 | 0x00000004 | 0x08000000 | 0x00000400
    assert block == "A=1\0B=2\0\0" and cwd == str(tmp_path)
    assert cb == ctypes.sizeof(win.api.StartupInfoEx) and dwflags == 0x100 and (out, err) == (12, 14)
    assert _closed(win) == [12, 14, 501] and len(_calls(win, "DeleteProcThreadAttributeList")) == 1
    assert proc.pid == 42 and proc._handle == 500 and proc.returncode is None
    assert lowbox.opened == [(11, os.O_RDONLY), (13, os.O_RDONLY)]
    os.write(lowbox.pipes[11][1], b"out")
    os.write(lowbox.pipes[13][1], b"err")
    assert proc.stdout.read(3) == b"out" and proc.stderr.read(3) == b"err"
    proc.stdout.close()
    proc.stderr.close()


def test_a_lowbox_process_without_a_job_inherits_only_its_pipes(lowbox):
    proc = lowbox.start(inherit=())
    assert lowbox.seen["handles"] == ([12, 14], True)
    proc.stdout.close()
    proc.stderr.close()


@pytest.mark.parametrize("fail, why", [
    ("pipe", "wouldn't make the exercise's output pipe"),
    ("init", "wouldn't prepare the exercise's process"),
    ("caps", "wouldn't give the exercise its AppContainer"),
    ("handles", "wouldn't limit the exercise's handles"),
    ("create", r"wouldn't start the exercise in its AppContainer \(5\)"),
])
def test_a_lowbox_process_windows_wont_set_up_is_refused_by_name(lowbox, monkeypatch, fail, why):
    win = lowbox.win
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 5, raising=False)
    if fail == "pipe":
        win.on["CreatePipe"] = lambda *a: 0
    elif fail == "init":
        win.on["InitializeProcThreadAttributeList"] = lambda *a: 0
    elif fail == "create":
        win.on["CreateProcessW"] = lambda *a: 0
    else:
        attr = 0x00020009 if fail == "caps" else 0x00020002
        real = win.on["UpdateProcThreadAttribute"]
        win.on["UpdateProcThreadAttribute"] = lambda *a: 0 if a[2] == attr else real(*a)
    with pytest.raises(ac.SetupFailed, match=why):
        lowbox.start()
    if fail in ("caps", "handles", "create"):
        assert _closed(win) == [12, 14] and len(_calls(win, "DeleteProcThreadAttributeList")) == 1


def _process(win, handle=500):
    proc = ac.LowboxProcess.__new__(ac.LowboxProcess)
    proc.api, proc._handle, proc.returncode = win.api, handle, None
    return proc


def test_wait_waits_for_ever_or_the_timeout_in_ms_and_answers_the_exit_code(win):
    waits = []

    def wait(h, ms):
        waits.append((h, ms))
        return 0

    def exit_code(h, ref):
        _obj(ref).value = 3
        return 1
    win.on.update(WaitForSingleObject=wait, GetExitCodeProcess=exit_code)
    proc = _process(win)
    assert proc.wait() == 3 and proc.returncode == 3
    assert proc.wait(1.5) == 3 and proc.wait(-2) == 3
    assert waits == [(500, 0xFFFFFFFF), (500, 1500), (500, 0)]


@pytest.mark.parametrize("timeout, said", [(2.0, 2.0), (None, 0)])
def test_wait_past_its_timeout_raises_timeout_expired(win, timeout, said):
    win.on["WaitForSingleObject"] = lambda h, ms: 0x102
    with pytest.raises(subprocess.TimeoutExpired) as e:
        _process(win).wait(timeout)
    assert e.value.timeout == said and e.value.cmd == "academy learner process"
    assert _calls(win, "GetExitCodeProcess") == []


def test_kill_terminates_with_code_1_and_close_closes_the_handle_once(win):
    proc = _process(win)
    proc.kill()
    assert _calls(win, "TerminateProcess") == [(500, 1)]
    proc.close()
    proc.close()
    assert _closed(win) == [500] and proc._handle == 0


def test_query_handle_duplicates_the_job_for_query_only_and_inheritable(win):
    win.on["GetCurrentProcess"] = lambda: -1

    def dup(src, job, dst, ref, access, inherit, options):
        _obj(ref).value = 321
        return 1
    win.on["DuplicateHandle"] = dup
    assert ac.query_handle(win.api, "job") == 321
    src, job, dst, ref, access, inherit, options = _calls(win, "DuplicateHandle")[0]
    assert (src, job, dst, access, inherit, options) == (-1, "job", -1, 0x0004, True, 0)
    win.on["DuplicateHandle"] = lambda *a: 0
    with pytest.raises(OSError, match="wouldn't share the exercise's job"):
        ac.query_handle(win.api, "job")


# ---- sweep, with the registry stood in for


class _Key:
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def registry(win, monkeypatch, tmp_path):
    """Mappings of four SIDs: ours old, ours new (in use), another app's, and ours with no folder."""
    monkeypatch.setattr(ac, "_swept", False)
    old = tmp_path / "old"
    new = tmp_path / "new"
    other = tmp_path / "other"
    for f in (old, new, other):
        f.mkdir()
    past = time.time() - 3600
    os.utime(old, (past, past))
    os.utime(other, (past, past))
    monikers = {"S-old": "kratosforge.academy.aaa", "S-new": "kratosforge.academy.bbb",
                "S-other": "someone.else", "S-gone": "kratosforge.academy.ccc", "S-broken": None}
    folders = {"S-old": old, "S-new": new, "S-other": other, "S-gone": tmp_path / "missing"}
    opened = []

    def open_key(parent, sub):
        opened.append(sub)
        if parent == "HKCU":
            assert sub == ac.MAPPINGS
            return _Key("root")
        if monikers.get(sub) is None:
            raise OSError("no key")
        return _Key(sub)

    def enum_key(root, i):
        if i >= len(monikers):
            raise OSError("no more")
        return list(monikers)[i]

    def query(key, name):
        assert name == "Moniker"
        return (monikers[key.name], 1)

    reg = types.SimpleNamespace(HKEY_CURRENT_USER="HKCU", OpenKey=open_key, EnumKey=enum_key, QueryValueEx=query)
    monkeypatch.setitem(sys.modules, "winreg", reg)

    def path_of(sid, ref):
        if sid not in folders:
            return 1
        _obj(ref).value = str(folders[sid])
        return 0
    win.on["GetAppContainerFolderPath"] = path_of
    win.on["DeleteAppContainerProfile"] = lambda name: 0
    return types.SimpleNamespace(reg=reg, monikers=monikers, folders=folders, opened=opened)


def test_sweep_deletes_our_old_profiles_and_one_with_no_folder_once_per_start(win, registry):
    assert ac.sweep(win.api) == 2
    assert _calls(win, "DeleteAppContainerProfile") == [("kratosforge.academy.aaa",), ("kratosforge.academy.ccc",)]
    assert [a[0] for a in _calls(win, "GetAppContainerFolderPath")] == ["S-old", "S-new", "S-gone"]
    assert len(_calls(win, "CoTaskMemFree")) == 3
    assert ac.sweep(win.api) == 0 and len(_calls(win, "DeleteAppContainerProfile")) == 2


def test_sweep_deletes_ours_windows_has_no_folder_for(win, registry):
    registry.folders.clear()
    assert ac.sweep(win.api) == 3
    assert _calls(win, "CoTaskMemFree") == []


def test_sweep_counts_only_the_profiles_windows_deleted(win, registry):
    win.on["DeleteAppContainerProfile"] = lambda name: 0 if name.endswith("ccc") else 5
    assert ac.sweep(win.api) == 1
    assert len(_calls(win, "DeleteAppContainerProfile")) == 2


def test_sweep_without_the_mappings_key_deletes_nothing(win, registry, monkeypatch):
    def refuse(parent, sub):
        raise OSError("no key")
    monkeypatch.setattr(registry.reg, "OpenKey", refuse)
    assert ac.sweep(win.api) == 0 and ac._swept
    assert _calls(win, "DeleteAppContainerProfile") == []
