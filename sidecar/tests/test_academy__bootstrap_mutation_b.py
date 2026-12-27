"""academy/_bootstrap.py from a mutation run, in this process: the file's functions are loaded on their own (the
file runs ``_main`` when executed whole), and what they would change for real is stood in for. The audit hook is
called directly and never added; the import guard goes on a stand-in ``sys``; the data libraries, DuckDB and
Windows (ctypes.WinDLL) are fakes. No learner process or sandbox is started."""

from __future__ import annotations

import ast
import ctypes
import importlib
import io
import json
import ntpath
import os
import re
import sys
import types
import warnings
from pathlib import PurePosixPath
from types import SimpleNamespace

import pytest

from fabric_desktop.academy import sandbox

BLOCKED = frozenset({"fabric_desktop", "msal"})
WIN = sys.platform == "win32"
N = os.path.normcase   # _main hands the hook its folders in Windows' case: lower, with backslashes


def load() -> dict:
    """The bootstrap's top-level code without the closing ``try: _main()``."""
    tree = ast.parse(sandbox.BOOTSTRAP.read_text(encoding="utf-8"))
    body = [n for n in tree.body if not isinstance(n, ast.Try)]
    scope: dict = {"__name__": "kf_bootstrap_under_test", "__builtins__": __builtins__}
    exec(compile(ast.Module(body, []), str(sandbox.BOOTSTRAP), "exec"), scope)  # noqa: S102 - our own file
    return scope


@pytest.fixture
def b():
    return load()


@pytest.fixture(autouse=True)
def _full_path_name(monkeypatch):
    """Windows' GetFullPathNameW (os.path._getfullpathname), which _resolver's AppContainer branch
    takes, stood in for by abspath where there is none."""
    if not hasattr(os.path, "_getfullpathname"):
        monkeypatch.setattr(os.path, "_getfullpathname", os.path.abspath, raising=False)


class Exit(Exception):
    """os._exit, stood in for so the test process goes on."""


@pytest.fixture
def no_exit(monkeypatch):
    def _exit(rc):
        raise Exit(rc)
    monkeypatch.setattr(os, "_exit", _exit)


# --------------------------------------------------------------------------- _resolver

def test_outside_an_appcontainer_a_path_is_made_absolute_then_its_links_followed(b, tmp_path, monkeypatch):
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    monkeypatch.chdir(tmp_path)
    resolve = b["_resolver"](False)
    assert resolve("link/x.txt") == N(str(tmp_path / "real" / "x.txt"))   # lowercase on Windows
    assert resolve("a/../b") == N(str(tmp_path / "b"))


class WinFolders:
    """What an AppContainer resolver sees on Windows, stood in for: ``\\`` separators,
    GetFullPathNameW (ntpath.normpath here, for whole paths) and os.lstat answering from ``entries``
    (file attributes, or an error to raise; a folder otherwise). Each path looked at is recorded."""

    def __init__(self, monkeypatch, entries=None):
        self.entries, self.seen = dict(entries or {}), []
        monkeypatch.setattr(os, "sep", "\\")
        monkeypatch.setattr(os.path, "_getfullpathname", ntpath.normpath, raising=False)
        monkeypatch.setattr(os, "lstat", self.lstat)

    def lstat(self, p):
        self.seen.append(p)
        got = self.entries.get(p, 0x10)   # FILE_ATTRIBUTE_DIRECTORY
        if isinstance(got, BaseException):
            raise got
        return SimpleNamespace(st_file_attributes=got)


def test_in_an_appcontainer_a_path_is_made_absolute_without_following_links(b, monkeypatch):
    disk = WinFolders(monkeypatch)
    resolve = b["_resolver"](True, "C:\\w")
    assert resolve("C:\\w\\d\\..\\real\\x.txt") == "C:\\w\\real\\x.txt"
    assert disk.seen == ["C:\\w\\real", "C:\\w\\real\\x.txt"]
    assert resolve("C:/w/new/f") == "C:\\w\\new\\f"
    assert resolve("C:\\w") == "C:\\w" and disk.seen[2:] == ["C:\\w\\new", "C:\\w\\new\\f"]
    for beside in ("C:\\w2\\x", "C:\\x", "D:\\w\\x"):   # outside the workspace: not checked here
        assert resolve(beside) == beside
    assert len(disk.seen) == 4


def test_in_an_appcontainer_a_workspace_path_compares_without_case(b, monkeypatch):
    disk = WinFolders(monkeypatch, {"C:\\Work\\J": 0x400})
    resolve = b["_resolver"](True, "C:\\Work")
    with pytest.raises(PermissionError, match="can't follow a link"):
        resolve("c:/WORK/J/x")
    assert disk.seen == ["C:\\Work\\J"]   # the workspace as it was given, then the path's own parts


def test_in_an_appcontainer_a_link_inside_the_workspace_is_refused(b, monkeypatch):
    disk = WinFolders(monkeypatch, {"C:\\w\\j": 0x400 | 0x10})
    resolve = b["_resolver"](True, "C:\\w")
    for target in ("C:\\w\\j", "C:\\w\\j\\x.txt", "C:\\w\\a\\..\\j\\x.txt"):
        with pytest.raises(PermissionError, match="^An Academy exercise can't follow a link.$"):
            resolve(target)
    assert b["_resolver"](True, "C:\\w\\")("C:\\w\\ok") == "C:\\w\\ok"
    assert disk.seen[-1] == "C:\\w\\ok"


def test_in_an_appcontainer_other_attributes_are_not_a_link(b, monkeypatch):
    WinFolders(monkeypatch, {"C:\\w\\d": 0x10 | 0x20 | 0x800 | 0x1000 | 0x400000})
    assert b["_resolver"](True, "C:\\w")("C:\\w\\d\\x") == "C:\\w\\d\\x"


def test_in_an_appcontainer_a_folder_that_cant_be_checked_is_refused(b, monkeypatch):
    for error in (PermissionError("denied"), OSError("bad")):
        WinFolders(monkeypatch, {"C:\\w\\d": error})
        with pytest.raises(PermissionError, match="^An Academy exercise can't use a path it can't check.$") as err:
            b["_resolver"](True, "C:\\w")("C:\\w\\d\\x")
        assert err.value.__cause__ is None and err.value.__suppress_context__


def test_in_an_appcontainer_what_doesnt_exist_yet_stops_the_check(b, monkeypatch):
    disk = WinFolders(monkeypatch, {"C:\\w\\gone": FileNotFoundError(), "C:\\w\\f": NotADirectoryError(),
                                    "C:\\w\\gone\\j": 0x400, "C:\\w\\f\\j": 0x400})
    resolve = b["_resolver"](True, "C:\\w")
    assert resolve("C:\\w\\gone\\j") == "C:\\w\\gone\\j"
    assert resolve("C:\\w\\f\\j") == "C:\\w\\f\\j"
    assert disk.seen == ["C:\\w\\gone", "C:\\w\\f"]


def test_in_an_appcontainer_without_a_workspace_nothing_is_checked(b, monkeypatch):
    disk = WinFolders(monkeypatch, {"C:\\j": 0x400})
    assert b["_resolver"](True)("C:\\j") == "C:\\j"
    assert b["_resolver"](True, "")("C:\\j") == "C:\\j"
    assert disk.seen == []


def test_in_an_appcontainer_a_workspace_at_a_root_joins_its_parts_with_one_separator(b, monkeypatch):
    disk = WinFolders(monkeypatch)
    assert b["_resolver"](True, "D:\\")("D:\\a\\b") == "D:\\a\\b"
    assert disk.seen == ["D:\\a", "D:\\a\\b"]


def test_in_an_appcontainer_the_resolver_keeps_what_it_was_made_with(b, monkeypatch):
    disk = WinFolders(monkeypatch, {"C:\\w\\j": 0x400})
    resolve = b["_resolver"](True, "C:\\w")
    monkeypatch.setattr(os, "lstat", lambda p: SimpleNamespace(st_file_attributes=0))
    monkeypatch.setattr(os.path, "_getfullpathname", lambda p: "C:\\w\\ok", raising=False)
    monkeypatch.setattr(os, "sep", "/")
    for name in ("len", "PermissionError", "OSError"):
        monkeypatch.setitem(b, name, None)
    with pytest.raises(PermissionError, match="can't follow a link"):
        resolve("C:\\w\\j\\x")
    assert disk.seen == ["C:\\w\\j"]


# --------------------------------------------------------------------------- the audit hook

def hook(b, work, reads=(), denied=(), libs=(), end_addr=0, platform=sys.platform):
    added = []
    b["sys"] = SimpleNamespace(addaudithook=added.append, platform=platform,
                               getfilesystemencoding=sys.getfilesystemencoding)
    def roots(ps):   # as _main hands them over: followed, and in Windows' case
        return tuple(N(os.path.realpath(p)) for p in ps)
    b["_install"](N(os.path.realpath(work)), roots(reads), roots(denied), BLOCKED, roots(libs), b["_real_path"](),
                  end_addr)
    (h,) = added
    return h


@pytest.fixture
def places(tmp_path):
    p = SimpleNamespace(app=tmp_path / "app", reads=tmp_path / "py", libs=tmp_path / "libs", other=tmp_path / "other")
    p.work = p.app / "academy" / "w"
    for d in (p.work, p.reads, p.libs, p.other):
        d.mkdir(parents=True)
    return p


def test_the_hook_refuses_an_import_of_a_blocked_package_only(b, places):
    h = hook(b, places.work, reads=[places.reads])
    site = str(places.reads)   # native modules load from the Python install
    for name in ("fabric_desktop", "fabric_desktop.auth", "msal"):
        with pytest.raises(PermissionError, match=f"^{name} isn't available in an Academy exercise.$"):
            h("import", (name, None, None, None, None))
    assert h("import", ("msal_extensions", None, None, None, None)) is None
    assert h("import", ("json", None, None, None, None)) is None
    for name in ("pkg.msal", "a.fabric_desktop.b"):   # any part of the name
        with pytest.raises(PermissionError, match=f"^{re.escape(name)} isn't available in an Academy exercise.$"):
            h("import", (name, None, None, None, None))
    for file in ("/site/msal.cpython-313.so", "C:\\site\\msal.pyd", b"/site/msal.so"):   # the file's own name
        with pytest.raises(PermissionError, match=r"^msal isn't available in an Academy exercise\.$"):
            h("import", ("pkg.other", file, None, None, None))
    assert h("import", ("pkg.other", os.path.join(site, "msalx.so"), None, None, None)) is None
    assert h("import", ("pkg.other", os.path.join(site, "msal", "x.so"), None, None, None)) is None


def test_the_hook_lets_its_own_folder_be_read_and_written(b, places):
    h = hook(b, places.work, reads=[places.reads], denied=[places.app])
    for path in (str(places.work), str(places.work / "x.csv"), str(places.work / "x.csv").encode()):
        for mode in ("r", "w", "a", "x", "r+", None):
            assert h("open", (path, mode, 0)) is None
    assert h("open", (None, "w", 0)) is None and h("open", (5, "w", 0)) is None


def test_the_hook_refuses_the_apps_files_and_writes_outside_its_folder(b, places):
    h = hook(b, places.work, reads=[places.reads, places.app], denied=[places.app])
    with pytest.raises(PermissionError, match="can't open files of the app or its grading"):
        h("open", (str(places.app / "settings.json"), "r", 0))
    with pytest.raises(PermissionError, match="can't open files of the app"):
        h("open", (str(places.app), "r", 0))
    for mode in ("w", "a", "x", "r+", "rb+", "wb"):
        with pytest.raises(PermissionError, match="^An Academy exercise can write only in its own folder.$"):
            h("open", (str(places.reads / "x"), mode, 0))
    for flag in (os.O_WRONLY, os.O_RDWR, os.O_CREAT, os.O_APPEND, os.O_TRUNC):
        with pytest.raises(PermissionError, match="write only in its own folder"):
            h("open", (str(places.reads / "x"), None, flag))
        with pytest.raises(PermissionError, match="write only in its own folder"):
            h("open", (str(places.reads / "x"), "r", flag))
    assert h("open", (str(places.reads / "x"), "r", os.O_RDONLY)) is None
    assert h("open", (str(places.reads / "x"), None, None)) is None
    assert h("open", (str(places.reads), "rb", 0)) is None


def test_the_hook_reads_only_its_read_roots(b, places):
    h = hook(b, places.work, reads=[places.reads])
    with pytest.raises(PermissionError, match="^An Academy exercise can read only its own folder.$"):
        h("open", (str(places.other / "x"), "r", 0))
    with pytest.raises(PermissionError, match="read only its own folder"):
        h("open", (str(places.reads) + "2", "r", 0))   # a sibling with the same start isn't inside
    with pytest.raises(PermissionError, match="read only its own folder"):
        hook(b, places.work)("open", (str(places.reads / "x"), "r", 0))


def test_the_hook_lets_a_learner_library_be_read_never_written(b, places):
    h = hook(b, places.work, libs=[places.libs], denied=[places.libs])
    assert h("open", (str(places.libs / "lib.py"), "r", 0)) is None
    with pytest.raises(PermissionError, match="can't open files of the app"):
        h("open", (str(places.libs / "lib.py"), "w", 0))
    with pytest.raises(PermissionError, match="write only in its own folder"):
        hook(b, places.work, libs=[places.libs])("open", (str(places.libs / "lib.py"), "a", 0))


def test_the_hook_compares_the_followed_path(b, places):
    (places.work / "out").symlink_to(places.other)
    h = hook(b, places.work)
    with pytest.raises(PermissionError, match="write only in its own folder"):
        h("open", (str(places.work / "out" / "x"), "w", 0))
    (places.other / "in").symlink_to(places.work)
    assert h("open", (str(places.other / "in" / "x"), "w", 0)) is None


def test_the_hook_refuses_network_processes_and_native_calls_by_prefix_or_name(b, places):
    h = hook(b, places.work)
    for event in ("socket.connect", "subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn",
                  "os.fork", "os.kill", "ctypes.dlopen", "winreg.OpenKey", "_winapi.CreateProcess", "urllib.Request",
                  "http.client.connect", "smtplib.connect", "ssl.wrap_socket", "_ssl.x", "webbrowser.open",
                  "gc.get_objects", "sys._current_frames", "os.symlink", "os.link", "pty.spawn", "os.add_dll_directory",
                  "msvcrt.x", "signal.pthread_kill", "os.startfile", "os.killpg", "os.forkpty", "ftplib.connect",
                  "gc.get_referrers", "gc.get_referents", "poplib.x", "imaplib.x", "nntplib.x", "telnetlib.x"):
        with pytest.raises(PermissionError, match=rf"^An Academy exercise can't do that \({event}\).$"):
            h(event, ())
    for event in ("os.systemx", "socketx.y", "gc.collect", "os.getcwd", "compile", "exec"):
        assert h(event, ()) is None


def test_the_hook_lets_kf_end_now_end_this_process_only(b, places):
    h = hook(b, places.work, end_addr=4242)
    assert h("ctypes.call_function", (4242, (-1, 3))) is None
    for args in ((4243, (-1, 3)), (4242, (-2, 3)), (4242, [-1, 3]), (4242, (-1, 3, 0)), (4242, (-1,)),
                 (4242, (True, 3)), (4242, (-1, True)), (4242, (-1.0, 3)), (4242, (-1, "3"))):
        with pytest.raises(PermissionError, match="can't do that"):
            h("ctypes.call_function", args)
    with pytest.raises(PermissionError, match="can't do that"):
        hook(b, places.work)("ctypes.call_function", (0, (-1, 3)))


def test_the_hook_lets_files_change_only_in_its_folder(b, places):
    h = hook(b, places.work)
    for event in ("os.remove", "os.rename", "os.mkdir", "shutil.rmtree", "shutil.copyfile", "os.chdir", "os.putenv",
                  "os.unsetenv", "os.chmod", "os.utime", "os.truncate", "os.replace", "os.rmdir", "os.chown",
                  "os.chflags", "os.mkfifo", "os.mknod", "os.removexattr", "os.setxattr"):
        assert h(event, (str(places.work / "a"), 7, None)) is None
        with pytest.raises(PermissionError, match="^An Academy exercise can change files only in its own folder.$"):
            h(event, (str(places.work / "a"), str(places.other / "b")))
        with pytest.raises(PermissionError, match="change files only in its own folder"):
            h(event, (str(places.other / "b").encode(),))
    assert h("os.removex", (str(places.other),)) is None


def test_the_hook_keeps_listings_out_of_the_apps_folders_but_not_its_own(b, places):
    h = hook(b, places.work, denied=[places.app])
    for event in ("os.listdir", "os.scandir", "os.walk", "glob.glob", "os.getxattr", "os.listxattr",
                  "pathlib.Path.glob", "pathlib.Path.rglob"):
        with pytest.raises(PermissionError, match="^An Academy exercise can't look in the app's folders.$"):
            h(event, (None, str(places.app)))
        assert h(event, (str(places.work),)) is None
        assert h(event, (str(places.other), 3)) is None


def test_a_glob_pattern_is_checked_by_the_folder_before_its_first_wildcard(b, places):
    """Windows can't look up a name with a wildcard in it, so a pattern is checked as the folder it lists."""
    h = hook(b, places.work, denied=[places.app])
    for event in ("glob.glob", "pathlib.Path.glob", "pathlib.Path.rglob"):
        for pattern in ("*.csv", "data/*.csv", "data/sub?/[ab].csv", str(places.work / "**" / "*.csv")):
            assert h(event, (pattern, True)) is None
        assert h(event, (str(places.app) + "?",)) is None   # lists the folder app is in, not app
        for pattern in (str(places.app / "*"), str(places.app / "sub*" / "x")):
            with pytest.raises(PermissionError, match="^An Academy exercise can't look in the app's folders.$"):
                h(event, (pattern,))
    with pytest.raises(PermissionError, match="look in the app's folders"):
        h("os.listdir", (str(places.app / "a[1]"),))   # a listing names a folder as it is


def test_the_folder_of_a_glob_pattern(b, places):
    h = hook(b, places.work)
    code = h.__code__
    listed = dict(zip(code.co_varnames[code.co_argcount - len(h.__defaults__):code.co_argcount], h.__defaults__, strict=True))["_listed"]
    win = sys.platform == "win32"
    assert listed("data/x.csv") == "data/x.csv" and listed("*.csv") == "." and listed("/*") == "/"
    assert listed("a/b/c*d/e") == "a/b" and listed("a/b?") == "a" and listed("a[") == "."
    assert listed("C:/*") == ("C:/" if win else "C:")
    assert listed("a\\b\\*") == ("a/b" if win else ".")


# --------------------------------------------------------------------------- the import guard and kf_end_now

def test_the_import_guard_drops_blocked_modules_and_refuses_them_from_then_on(b):
    first = object()
    fake = SimpleNamespace(modules={"fabric_desktop": 1, "fabric_desktop.auth": 2, "msal": 3, "msalx": 4, "json": 5},
                           meta_path=[first])
    b["sys"] = fake
    b["_guard_imports"](BLOCKED)
    assert set(fake.modules) == {"msalx", "json"}
    guard = fake.meta_path[0]
    assert fake.meta_path[1] is first and len(fake.meta_path) == 2
    with pytest.raises(ImportError, match=r"^fabric_desktop\.x isn't available in an Academy exercise\.$"):
        guard.find_spec("fabric_desktop.x")
    assert guard.find_spec("msalx") is None and guard.find_spec("json", None, None) is None
    with pytest.raises(ImportError, match=r"^pkg\.msal\.x isn't available in an Academy exercise\.$"):
        guard.find_spec("pkg.msal.x")


class Stream:
    def __init__(self, broken=False):
        self.broken, self.flushed = broken, 0

    def flush(self):
        self.flushed += 1
        if self.broken:
            raise ValueError("closed")


def test_kf_end_now_flushes_both_streams_then_exits(b, monkeypatch):
    ended = []
    monkeypatch.setattr(os, "_exit", ended.append)
    out, err = Stream(broken=True), Stream()
    b["sys"] = SimpleNamespace(platform="linux", stdout=out, stderr=err)
    end, addr = b["_ender"]()
    assert addr == 0
    end(7)
    assert ended == [7] and (out.flushed, err.flushed) == (1, 1)


def test_on_windows_kf_end_now_terminates_this_process(b, monkeypatch):
    calls, ended = [], []
    proto = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint)
    terminate = proto(lambda handle, rc: calls.append((handle, rc)) or 1)

    def dll(name, **kw):
        assert name == "kernel32" and kw == {}
        return SimpleNamespace(TerminateProcess=terminate)

    monkeypatch.setattr(ctypes, "WinDLL", dll, raising=False)
    monkeypatch.setattr(os, "_exit", ended.append)
    out, err = Stream(), Stream()
    b["sys"] = SimpleNamespace(platform="win32", stdout=out, stderr=err)
    end, addr = b["_ender"]()
    assert addr == ctypes.cast(terminate, ctypes.c_void_p).value and addr
    assert terminate.argtypes == (ctypes.c_void_p, ctypes.c_uint)
    end(-1)
    assert calls == [(ctypes.c_void_p(-1).value, 0xFFFFFFFF)] and ended == [-1]
    assert (out.flushed, err.flushed) == (1, 1)


# --------------------------------------------------------------------------- small helpers

def test_a_refused_call_names_what_it_refused(b):
    with pytest.raises(PermissionError, match=r"^An Academy exercise can't use pyarrow\.fs\.x\.$"):
        b["_refused"]("pyarrow.fs.x")(1, k=2)


# --------------------------------------------------------------------------- the library hook

def stand_in(b, hooks, modules=None):
    """A stand-in sys whose audit reaches ``hooks`` as _install's audit hooks would. _through takes its
    audit when the bootstrap is loaded, so it is pointed at the same one."""
    def audit(event, *args):
        for h in list(hooks):
            h(event, args)
    b["sys"] = SimpleNamespace(modules={} if modules is None else modules, platform=sys.platform, audit=audit)
    b["_through"].__defaults__ = (audit,)
    return audit


def holder(b, check=None):
    """What _wrap_native's ``held`` does: keeps each function, with ``check`` (when it is given what
    to name), what, the checked argument names, a selector and a text position, and gives back its
    number. ``asked`` records what each call gave besides the function."""
    kept, asked = [], []

    def held(fn, what=None, selector=None, text=None):
        asked.append((what, selector, text))
        kept.append((fn, check if what else None, what, b["_ARG_NAMES"], selector, text))
        return len(kept) - 1
    held.asked = asked
    return kept, held


def entry(fn, check=None, what=None, names=frozenset(), selector=None, text=None):
    """One of the originals as _library_hook takes them."""
    return (fn, check, what, names, selector, text)


def holds_none_of(fn, kept):
    """``fn`` reaches none of ``kept`` (entries, or the functions in them): not as ``__wrapped__``, a
    closure cell or a default."""
    kept = [*kept, *(k[0] for k in kept if type(k) is tuple)]
    fn = getattr(fn, "__func__", fn)
    reach = [getattr(fn, "__wrapped__", None), *(fn.__defaults__ or ()), *(fn.__kwdefaults__ or {}).values(),
             *(c.cell_contents for c in fn.__closure__ or ())]
    return not any(r is k for r in reach for k in kept) and not hasattr(fn, "__wrapped__")


def library_hook(b, originals, busy=None):
    """_library_hook over ``originals``, with its own ``busy`` unless one is given."""
    return b["_library_hook"](tuple(originals), [0] if busy is None else busy)


def fns(held):
    """The functions among the originals _wrap_native hands the library hook."""
    return [e[0] for e in held]


def test_the_library_hook_runs_what_it_holds_by_number(b):
    hooks, seen = [], []

    def peek(*a, **k):
        f = sys._getframe(1).f_locals
        seen.append((f.get("_o", "missing"), f.get("entry", "missing")))
        return a, k
    hooks.append(library_hook(b, (entry(peek, lambda path, what: None, "a thing"), entry(lambda: "second"))))
    stand_in(b, hooks)
    assert b["_through"](0, [1, 2], {"x": 3}) == ((1, 2), {"x": 3})
    assert b["_through"](1, (), {}) == "second" and b["_through"](0, (), {}) == ((), {})
    assert seen == [(None, None), (None, None)]   # the hook let go of what it holds before the call began


def test_the_library_hook_refuses_a_number_it_doesnt_hold(b):
    hooks = []
    hooks.append(library_hook(b, (entry(lambda: 1),)))
    stand_in(b, hooks)
    for index in (1, 2, -1):
        with pytest.raises(PermissionError, match=r"^An Academy exercise can't call that\.$"):
            b["_through"](index, (), {})


def test_the_library_hook_answers_only_its_own_well_formed_event(b):
    called = []
    h = library_hook(b, (entry(lambda *a: called.append(a)),))
    for event, args in (("academy.duckdb.connect", (0, (), {}, [])), ("academy.library.call", (0, (), {})),
                        ("academy.library.call", (0, (), {}, [], 1)), ("academy.library.call", (True, (), {}, [])),
                        ("academy.library.call", (0.0, (), {}, [])), ("academy.library.call", (0, [], {}, [])),
                        ("academy.library.call", (0, (), [], [])), ("academy.library.call", (0, (), {}, ())),
                        ("academy.library.call", (0, (), {}, [None]))):
        box = args[3] if len(args) > 3 else None
        before = list(box) if isinstance(box, list) else box
        assert h(event, args) is None and called == []
        assert box == before
    box = []
    h("academy.library.call", (0, (5,), {}, box))
    assert called == [(5,)] and box == [(False, None)]


def test_a_call_with_no_answer_or_two_is_refused(b):
    hooks = []
    stand_in(b, hooks)
    with pytest.raises(PermissionError, match=r"^An Academy exercise can't call that here\.$"):
        b["_through"](0, (), {})
    hooks.append(library_hook(b, (entry(lambda: 1),)))
    hooks.append(lambda event, args: args[3].append((False, 2)))
    with pytest.raises(PermissionError, match="can't call that here"):
        b["_through"](0, (), {})


def test_the_library_hook_hands_back_an_error_without_its_frames(b):
    hooks = []

    def fails():
        try:
            raise KeyError("first")
        except KeyError as exc:
            raise ValueError("then") from exc

    def group():
        raise ExceptionGroup("several", [OSError("one"), TypeError("two")])
    hooks.append(library_hook(b, (entry(fails), entry(group))))
    stand_in(b, hooks)
    with pytest.raises(ValueError, match="^then$") as err:
        b["_through"](0, (), {})
    tb, names = err.value.__traceback__, []
    while tb is not None:
        names.append(tb.tb_frame.f_code.co_name)
        tb = tb.tb_next
    assert names[-1] == "_through" and "hook" not in names
    assert isinstance(err.value.__cause__, KeyError) and err.value.__cause__.__traceback__ is None
    assert err.value.__context__ is err.value.__cause__
    with pytest.raises(ExceptionGroup) as grouped:
        b["_through"](1, (), {})
    assert [type(e) for e in grouped.value.exceptions] == [OSError, TypeError]
    assert all(e.__traceback__ is None for e in grouped.value.exceptions)


def test_a_bare_error_follows_a_loop_of_errors_once(b):
    first, second = ValueError("a"), KeyError("b")
    for e in (first, second):
        try:
            raise e
        except Exception:  # noqa: BLE001 - each gets a traceback
            pass
    first.__context__, second.__cause__ = second, first
    assert b["_bare_error"](first) is first
    assert first.__traceback__ is None and second.__traceback__ is None


def _recording_check(checked):
    """A path check that records what it is given and refuses a name with "outside" in it."""
    def check(v, what):
        assert type(v) is str
        checked.append((v, what))
        if "outside" in v:
            raise PermissionError("outside the folder")
    return check


def test_a_guarded_class_has_the_hook_check_its_table_and_refuse_storage_options(b):
    made, checked, hooks = [], [], []
    check = _recording_check(checked)
    kept, held = holder(b, check)

    class Table:
        def __init__(self, table_uri, version=None, **kw):
            """Opens the table."""
            made.append((table_uri, version, kw))

    original = Table.__init__
    stand_in(b, hooks)
    b["_guard_init"](Table, "a Delta table", held)
    assert held.asked == [("a Delta table", None, None)]
    assert kept == [(original, check, "a Delta table", b["_ARG_NAMES"], None, None)]
    assert Table.__init__ is not original and holds_none_of(Table.__init__, kept)
    assert (Table.__init__.__name__, Table.__init__.__qualname__, Table.__init__.__doc__) == (
        "__init__", original.__qualname__, "Opens the table.")
    with pytest.raises(PermissionError, match="can't call that here"):
        Table("t")   # the original runs only from the library hook, which checks the table
    assert made == [] and checked == []
    hooks.append(library_hook(b, tuple(kept)))
    Table("t", 3, without_files=True)
    Table("u", storage_options={})
    assert made == [("t", 3, {"without_files": True}), ("u", None, {"storage_options": {}})]
    assert checked == [("t", "a Delta table"), ("u", "a Delta table")]
    with pytest.raises(PermissionError, match="^An Academy exercise can't use remote storage options.$"):
        Table("v", storage_options={"account": "x"})
    with pytest.raises(PermissionError, match="^outside the folder$"):
        Table("outside")
    with pytest.raises(PermissionError, match="^outside the folder$"):
        Table(table_uri="outside", version=2)
    assert len(made) == 2 and checked[-1] == ("outside", "a Delta table")
    Table(table_uri="w", version=4)   # the first argument by name
    assert made[-1] == ("w", 4, {}) and checked[-1] == ("w", "a Delta table")


def test_a_guarded_class_can_name_an_argument_that_must_be_plain_text(b):
    made, checked, hooks = [], [], []
    kept, held = holder(b, _recording_check(checked))

    class Table:
        def __init__(self, table_uri, version=None):
            made.append((table_uri, version))

    class Named:
        def __str__(self):
            return "outside"

    stand_in(b, hooks)
    b["_guard_init"](Table, "a Delta table", held, (1, "table_uri"))
    assert held.asked == [("a Delta table", None, (1, "table_uri"))] and kept[0][5] == (1, "table_uri")
    hooks.append(library_hook(b, tuple(kept)))
    Table("t")
    Table(b"u")
    assert made == [("t", None), (b"u", None)]
    for value in (Named(), 5, None, ["t"]):
        with pytest.raises(PermissionError, match=r"^An Academy exercise names a Delta table in plain text\.$"):
            Table(value)
        with pytest.raises(PermissionError, match=r"^An Academy exercise names a Delta table in plain text\.$"):
            Table(table_uri=value)
    assert len(made) == 2 and checked == [("t", "a Delta table"), ("u", "a Delta table")]


# --------------------------------------------------------------------------- what the library hook takes as a file name

PLAIN_TEXT = r"^An Academy exercise passes a file's name as plain text\.$"
PLAIN_LIST = r"^An Academy exercise passes file names as a plain list\.$"
CALLED = []   # every method of the classes below that runs appends here


class Text(str):
    """Text whose own conversions and joins answer something else."""

    def __str__(self):
        CALLED.append("Text.__str__")
        return "other"

    def __add__(self, other):
        CALLED.append("Text.__add__")
        return "other"

    def __radd__(self, other):
        CALLED.append("Text.__radd__")
        return "other"

    def __iter__(self):
        CALLED.append("Text.__iter__")
        return iter("other")


class Bytes(bytes):
    def __add__(self, other):
        CALLED.append("Bytes.__add__")
        return b"other"

    def __radd__(self, other):
        CALLED.append("Bytes.__radd__")
        return b"other"


class Names(list):
    def __iter__(self):
        CALLED.append("Names.__iter__")
        return iter(["other"])


class Pair(tuple):
    def __iter__(self):
        CALLED.append("Pair.__iter__")
        return iter(("other",))


class Key(str):
    """A class-dictionary key that compares and hashes as the text it holds."""

    def __eq__(self, other):
        CALLED.append("Key.__eq__")
        return str.__eq__(self, other)

    def __hash__(self):
        CALLED.append("Key.__hash__")
        return str.__hash__(self)


def _hidden(base):
    """A subclass of ``base`` whose metaclass gives it an mro without ``base``, so isinstance answers False."""
    class Hiding(type):
        def mro(cls):
            return (cls, object)
    cls = Hiding("Hidden" + base.__name__, (base,), {})
    assert type.__dict__["__mro__"].__get__(cls) == (cls, object)
    return cls


@pytest.fixture
def called():
    CALLED.clear()
    yield CALLED
    CALLED.clear()


def scan(b, value, selector=None):
    found = []
    assert b["_scan_paths"](value, found, selector) is None
    return found


def test_the_scan_takes_exact_text_and_bytes_as_file_names(b, called):
    s = "a/b.csv"
    found = scan(b, s)
    assert found == [s] and found[0] is s
    found = scan(b, os.fsencode("a/é.csv"))
    assert found == ["a/é.csv"] and type(found[0]) is str
    assert sorted(scan(b, ("a", [b"b", ("c",)], "d", "a"))) == ["a", "a", "b", "c", "d"]
    assert scan(b, []) == [] and called == []


def test_the_scan_goes_three_lists_deep_and_refuses_a_fourth(b):
    assert scan(b, [[["a"]]]) == ["a"] and scan(b, ((("a",),),)) == ["a"]
    assert sorted(scan(b, [("a", ["b"])])) == ["a", "b"]
    for value in ([[[["a"]]]], [[[[]]]], ((((),),),), [[[("a",)]]], ("a", [("b", ["c", ["d"]])])):
        with pytest.raises(PermissionError, match=PLAIN_LIST):
            scan(b, value)
    assert scan(b, ([], [[]], ((),))) == []
    with pytest.raises(PermissionError, match=PLAIN_LIST):
        scan(b, ([[[]]],))   # an empty list counts toward the depth too
    with pytest.raises(PermissionError, match=PLAIN_LIST):
        scan(b, ["a", ["b", ["c", ["d"]]]])


def test_the_scan_takes_an_exact_selectors_folder_and_refuses_a_subclass(b, called):
    class Selector:
        def __init__(self, base_dir):
            self.base_dir = base_dir

    found = scan(b, Selector(Text("d")), Selector)
    assert found == ["d"] and type(found[0]) is str and called == []
    assert sorted(scan(b, [Selector("x"), "y"], Selector)) == ["x", "y"]
    assert scan(b, Selector("d")) == []   # without a selector to look for it is any other object
    assert scan(b, SimpleNamespace(base_dir="d"), Selector) == []
    for value in (type("Sub", (Selector,), {})("d"), [type("Sub", (Selector,), {})("d")]):
        with pytest.raises(PermissionError, match=PLAIN_TEXT):
            scan(b, value, Selector)


def test_the_scan_refuses_anything_else_a_library_could_read_as_a_name(b, called):
    class Named:
        def __fspath__(self):
            CALLED.append("Named.__fspath__")
            return "a"

    class Inherits(Named):
        pass

    class Failing:
        def __fspath__(self):
            CALLED.append("Failing.__fspath__")
            raise RuntimeError("never asked")

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)   # a class dictionary with a key that isn't text
        numbered = type("Numbered", (), {1: 2})()
    keyed = type("Keyed", (), {Key("__fspath__"): lambda self: "a"})()
    other_key = type("OtherKey", (), {Key("other"): 1})()
    values = [Text("a"), Bytes(b"a"), Names(["a"]), Pair(("a",)), Named(), Inherits(), Failing(),
              _hidden(str)("a"), _hidden(bytes)(b"a"), _hidden(list)(["a"]), _hidden(tuple)(("a",)),
              keyed, numbered, other_key, [Text("a")], ("a", [Named()]), [[_hidden(str)("a")]]]
    called.clear()
    for value in values:
        with pytest.raises(PermissionError, match=PLAIN_TEXT):
            scan(b, value)
    assert called == []


def test_the_scan_reads_the_real_type_and_runs_no_code_of_it(b, called):
    class Watching(type):
        def __getattribute__(cls, name):
            CALLED.append(("getattribute", name))
            return type.__getattribute__(cls, name)

        def __getattr__(cls, name):
            CALLED.append(("getattr", name))
            raise AttributeError(name)

        def __eq__(cls, other):
            CALLED.append("eq")
            return True

        def __hash__(cls):
            CALLED.append("hash")
            return 1

        def __iter__(cls):
            CALLED.append("iter")
            return iter(())

        @property
        def __mro__(cls):
            CALLED.append("mro")
            return (cls, str, object)

        @property
        def __dict__(cls):
            CALLED.append("dict")
            return {"__fspath__": 1}

    class Pretending:
        @property
        def __class__(self):
            CALLED.append("__class__")
            return str

        def __getattribute__(self, name):
            CALLED.append(("instance getattribute", name))
            return object.__getattribute__(self, name)

        def __eq__(self, other):
            CALLED.append("instance eq")
            return True

        __hash__ = object.__hash__

    plain, pretending = Watching("Plain", (), {})(), Pretending()
    speaking = Watching("Speaking", (), {"__fspath__": lambda self: "a"})()
    text = Watching("TextLike", (str,), {})("a")
    called.clear()
    assert scan(b, plain) == [] and scan(b, pretending) == [] and scan(b, [plain, pretending]) == []
    for value in (speaking, text):
        with pytest.raises(PermissionError, match=PLAIN_TEXT):
            scan(b, value)
    assert called == []


def test_the_scan_passes_other_values_and_finds_no_name_in_them(b):
    for value in (5, 1.5, None, True, {"path": "/outside"}, io.BytesIO(b"x"), object(), bytearray(b"/x"),
                  memoryview(b"/x"), SimpleNamespace(base_dir="/x"), [io.BytesIO(), 3], int):
        assert scan(b, value) == []
        assert scan(b, value, type("Selector", (), {})) == []


def test_the_argument_names_checked_as_file_names(b):
    assert b["_ARG_NAMES"] == frozenset({
        "source", "file", "path", "target", "table_or_uri", "table_uri", "where", "database", "base_dir",
        "path_or_paths", "uri", "filepath_or_buffer", "path_or_buf", "io", "input_file", "dest", "sink", "src",
        "destination", "output_file", "root_path", "filename", "output_path", "path_or_buffer", "sources",
        "paths_or_selector", "paths", "metadata_path", "stream"})


def test_plain_makes_path_objects_and_text_subclasses_plain(b, called):
    plain = b["_plain"]

    class AsBytes:
        def __fspath__(self):
            return b"p/q"

    class AsText:
        def __fspath__(self):
            return Text("r")

    for value, want, kind in ((PurePosixPath("a/b"), "a/b", str), (AsBytes(), b"p/q", bytes), (AsText(), "r", str),
                              (Text("abc"), "abc", str), (Bytes(b"abc"), b"abc", bytes),
                              (_hidden(str)("abc"), "abc", str),
                              ("abc", "abc", str), (b"abc", b"abc", bytes)):
        got = plain(value)
        assert type(got) is kind and got == want, value
    assert plain(Text("x"), 2) == "x" and type(plain(Text("x"), 2)) is str
    with pytest.raises(TypeError):   # bytes with no buffer of their own (the mro holds no bytes) aren't joined
        plain(_hidden(bytes)(b"abc"))
    assert called == []


def test_plain_converts_lists_and_tuples_two_deep_keeping_the_container(b, called):
    plain = b["_plain"]
    got = plain(["a", Text("b"), PurePosixPath("c"), 5])
    assert type(got) is list and got == ["a", "b", "c", 5] and [type(x) for x in got] == [str, str, str, int]
    got = plain((Text("a"), Bytes(b"b")))
    assert type(got) is tuple and got == ("a", b"b") and [type(x) for x in got] == [str, bytes]
    for value, kind in ((Names([Text("a")]), list), (Pair((Text("a"),)), tuple)):
        got = plain(value)
        assert type(got) is kind and got == kind(["a"]) and type(got[0]) is str
    for value in (_hidden(list)([Text("a")]), _hidden(tuple)((Text("a"),))):
        with pytest.raises(TypeError, match="__iter__"):   # read as a list or tuple, never by its own __iter__
            plain(value)
    got = plain([[Text("a")]])
    assert type(got[0]) is list and type(got[0][0]) is str
    inner = [Text("z")]
    got = plain(([inner],))
    assert got[0][0] is inner and type(inner[0]) is Text
    names = Names([Text("a")])
    assert plain(names, 2) is names
    assert called == []


def test_plain_passes_anything_else_on_as_it_is(b):
    for value in (5, None, {"a": Text("b")}, io.BytesIO(), object(), bytearray(b"x"), SimpleNamespace(base_dir="x")):
        assert b["_plain"](value) is value


# --------------------------------------------------------------------------- the library hook's checks

def _checking(b, checked, called, check=True, names=frozenset({"path"}), selector=None, text=None):
    """A library hook holding one function that records its calls, checked as "a thing" when ``check``."""
    def fn(*a, **k):
        called.append((a, k))
        return "done"
    return library_hook(b, (entry(fn, _recording_check(checked) if check else None, "a thing", names,
                                     selector, text),))


def answer(h, args=(), kwargs=None, index=0):
    box = []
    assert h("academy.library.call", (index, tuple(args), {} if kwargs is None else kwargs, box)) is None
    assert len(box) == 1
    return box[0]


def refused(h, match, args=(), kwargs=None):
    failed, error = answer(h, args, kwargs)
    assert failed and type(error) is PermissionError and re.search(match, str(error)), error
    assert error.__traceback__ is None


def test_the_library_hook_checks_every_positional_and_named_file_name(b):
    checked, called = [], []
    h = _checking(b, checked, called)
    assert answer(h, ("a", b"b", ["c", ("d",)]), {"path": "e", "other": "f"}) == (False, "done")
    assert sorted(checked) == [(p, "a thing") for p in "abcde"] and checked[-1] == ("e", "a thing")
    assert called == [(("a", b"b", ["c", ("d",)]), {"path": "e", "other": "f"})]
    checked.clear()
    called.clear()
    for args, kwargs in ((("outside",), {}), (("a", ["outside"]), {}), ((), {"path": "outside"}),
                         ((), {"path": [b"outside"]})):
        refused(h, "^outside the folder$", args, kwargs)
    assert called == [] and checked[-1] == ("outside", "a thing")


def test_the_library_hook_refuses_storage_options_and_file_systems(b):
    checked, called = [], []
    h = _checking(b, checked, called)
    for key in ("storage_options", "filesystem", "_deletion_files"):
        for value in ({"k": 1}, "x", [], 0, False, type("Options", (dict,), {})(), object()):
            refused(h, r"^An Academy exercise can't use remote storage options\.$", ("a",), {key: value})
    assert called == [] and checked == []
    assert answer(h, ("a",), {"storage_options": {}, "filesystem": None}) == (False, "done")
    assert answer(h, ("a",), {"storage_options": None, "filesystem": {}, "_deletion_files": None}) == (False, "done")
    assert answer(h, ("a",), {"_deletion_files": {}}) == (False, "done")
    assert len(called) == 3


def test_the_library_hook_takes_argument_names_as_plain_text_only(b):
    checked, called = [], []
    h = _checking(b, checked, called)
    for kwargs in ({1: "a"}, {Text("path"): "a"}, {"other": "a", Key("x"): "b"}):
        refused(h, r"^An Academy exercise names a library's arguments in plain text\.$", (), kwargs)
    assert called == [] and checked == []


def test_a_name_it_doesnt_check_is_still_scanned(b, called):
    checked, ran = [], []
    h = _checking(b, checked, ran)
    assert answer(h, (), {"other": "outside", "more": [b"outside"]}) == (False, "done")
    assert checked == [] and len(ran) == 1
    for value in (Text("a"), _hidden(str)("a"), [[[["a"]]]], ["a", Bytes(b"b")]):
        refused(h, "plain (text|list)", (), {"other": value})
        refused(h, "plain (text|list)", (value,))
    assert len(ran) == 1 and checked == [] and called == []


def test_without_a_check_the_library_hook_passes_everything_on(b):
    checked, called = [], []
    h = _checking(b, checked, called, check=False, text=(0, "path"))
    for args in (("outside", Text("a"), [[[["b"]]]]), (5, {"storage_options": {"k": 1}}), (object(),)):
        assert answer(h, args) == (False, "done")
        assert called[-1] == (args, {})
    assert checked == []


def test_the_bootstraps_own_functions_take_no_named_arguments(b):
    checked, called = [], []
    h = _checking(b, checked, called, check=False)
    for kwargs in ({"path": "a"}, {"x": 1}, {"storage_options": None}):
        refused(h, r"^An Academy exercise can't call that\.$", ("a",), kwargs)
    assert called == [] and checked == []


def test_the_library_hook_lets_go_of_the_others_while_it_checks(b):
    seen, other = [], (lambda: "other")

    def check(path, what):
        f = sys._getframe(1).f_locals
        seen.append((path, f["_o"], f["entry"][0].__name__))
        assert not any(v is other for v in f.values())

    def mine(*a):
        return a
    h = library_hook(b, (entry(other), entry(mine, check, "a thing")))
    assert answer(h, ("a",), {}, index=1) == (False, ("a",))
    assert seen == [("a", None, "mine")]


def test_a_text_argument_is_refused_unless_it_is_text_or_bytes(b, called):
    checked, ran = [], []
    h = _checking(b, checked, ran, names=frozenset({"table_uri"}), text=(1, "table_uri"))

    class Named:
        def __str__(self):
            CALLED.append("Named.__str__")
            return "a"
    message = r"^An Academy exercise names a thing in plain text\.$"
    for value in (Named(), None, 5, ["a"], ("a",), io.BytesIO(), bytearray(b"a")):
        refused(h, message, ("self", value))
        refused(h, message, ("self",), {"table_uri": value})
    assert ran == [] and checked == [] and called == []
    assert answer(h, ("self", "t")) == (False, "done") and answer(h, ("self",), {"table_uri": b"u"}) == (False, "done")
    assert answer(h, ("self",)) == (False, "done") and answer(h, (Named(),)) == (False, "done")
    assert checked == [("self", "a thing"), ("t", "a thing"), ("self", "a thing"), ("u", "a thing"),
                       ("self", "a thing")]
    for value in (Text("t"), Bytes(b"t"), _hidden(str)("t")):
        refused(h, PLAIN_TEXT, ("self", value))   # text, but not plain text: the scan refuses it first
        refused(h, PLAIN_TEXT, ("self",), {"table_uri": value})
    refused(h, PLAIN_TEXT, (Text("t"), "t"))   # elsewhere the scan refuses it


def test_through_sends_plain_arguments_and_plain_names(b, called):
    seen = []

    def record(event, args):
        if event == "academy.library.call":
            seen.append(args)
            args[3].append((False, "ok"))
    stand_in(b, [record])
    inner = [Text("z")]
    assert b["_through"](4, [Text("a"), PurePosixPath("p"), ([inner],), 5],
                         {Text("k"): Bytes(b"v"), "n": (b"t", Text("u"))}) == "ok"
    ((index, a, k, box),) = seen
    assert index == 4 and type(a) is tuple and a == ("a", "p", ([inner],), 5)
    assert [type(x) for x in a] == [str, str, tuple, int] and a[2][0][0] is inner
    assert type(k) is dict and list(k) == ["k", "n"] and all(type(key) is str for key in k)
    assert type(k["k"]) is bytes and k["k"] == b"v" and type(k["n"]) is tuple and type(k["n"][1]) is str
    assert box == [(False, "ok")] and called == []


# --------------------------------------------------------------------------- DuckDB and deltalake's QueryBuilder

class Con:
    def __init__(self, fail=False):
        self.ran, self.fail = [], fail

    def execute(self, sql):
        if self.fail:
            raise RuntimeError("no default connection")
        self.ran.append(sql)


def locked_settings(ran, work="/w/it''s"):
    """The SET statements a locked connection ran: an extension folder that is never made, then the rest."""
    first, *rest = ran
    assert first.startswith("SET extension_directory = '") and "kf-no-extensions-" in first
    return rest == ["SET autoinstall_known_extensions = false", "SET autoload_known_extensions = false",
                    f"SET allowed_directories = ['{work}']", "SET enable_external_access = false",
                    "SET memory_limit = '1GB'", "SET lock_configuration = true"]


def lock(b, db, work, check, hooked=True):
    """_lock_duckdb with a stand-in sys whose audit reaches the connect hook it hands back, as _install's
    DuckDB audit hook does."""
    hooks = []
    stand_in(b, hooks)
    duck = b["_lock_duckdb"](db, work, check)
    if duck is not None and hooked:
        hooks.append(b["_duckdb_hook"](*duck, [0]))
    return duck


def _db(default):
    opened = []

    def connect(database=":memory:", *args, **kwargs):
        con = Con()
        opened.append((database, args, kwargs, con))
        return con
    return SimpleNamespace(connect=connect, default_connection=default, sql=lambda q: q, cursor=lambda: 1,
                           DuckDBPyConnection=Con), opened


def test_every_duckdb_connection_is_locked_to_the_workspace(b):
    default = Con()
    db, opened = _db(lambda: default)
    checked = []

    def check(v, what):
        checked.append((v, what))
        if "outside" in v:
            raise PermissionError("outside the folder")

    work = os.path.abspath(os.path.join(os.sep, "w", "it's"))
    lock(b, db, work, check)
    assert locked_settings(default.ran, work.replace("'", "''"))
    for database in (":memory:", "", None, ":memory:named"):
        db.connect(database)
    assert checked == [] and [o[0] for o in opened] == [":memory:", "", ":memory:", ":memory:named"]
    db.connect("data.duckdb", read_only=True, config={"threads": 2})
    assert checked == [("data.duckdb", "a DuckDB database")]
    database, (read_only, config), kwargs, _ = opened[-1]
    assert database == os.path.join(work, "data.duckdb") and read_only is True and kwargs == {}
    assert config["threads"] == 2 and config["autoinstall_known_extensions"] is False
    assert config["autoload_known_extensions"] is False and "kf-no-extensions-" in config["extension_directory"]
    assert all(locked_settings(con.ran, work.replace("'", "''")) for *_, con in opened)
    db.connect()
    assert opened[-1][0] == ":memory:"
    count = len(opened)
    with pytest.raises(PermissionError, match="^outside the folder$"):
        db.connect("outside.duckdb")
    assert len(opened) == count and checked[-1] == ("outside.duckdb", "a DuckDB database")
    assert db.sql("x") == "x"   # the default connection was locked, so module calls stay


def test_a_duckdb_connection_comes_only_from_the_hook(b):
    db, opened = _db(lambda: Con())
    lock(b, db, "/w", lambda v, what: None, hooked=False)
    with pytest.raises(PermissionError, match="can't open a DuckDB connection here"):
        db.connect()
    assert opened == []
    with pytest.raises(TypeError, match="takes a database file name"):
        db.connect(3)


def test_the_hook_hands_back_its_refusal(b):
    db, opened = _db(lambda: Con())
    lock(b, db, "/w", lambda v, what: None)
    with pytest.raises(PermissionError, match="can't give DuckDB the setting 'extension_directory'"):
        db.connect(config={"extension_directory": "/elsewhere"})
    assert opened == []


def test_a_default_connection_that_is_an_attribute_is_locked_too(b):
    default = Con()
    db, _ = _db(default)
    lock(b, db, "/w/it's", lambda v, what: None)
    assert locked_settings(default.ran)


def test_without_a_locked_default_connection_duckdbs_module_calls_are_refused(b):
    db, _ = _db(lambda: Con(fail=True))
    assert lock(b, db, "/w", lambda v, what: None) is None
    for name in ("sql", "cursor", "connect"):   # connect too: there is no locked hook to open one
        with pytest.raises(PermissionError, match=rf"^An Academy exercise can't use duckdb\.{name}\.$"):
            getattr(db, name)()
    assert not hasattr(db, "query")


@pytest.fixture
def delta(monkeypatch):
    """A stand-in deltalake with its DeltaTable, deltalake._internal's RawDeltaTable, and deltalake.query
    with its QueryBuilder and native PyQueryBuilder, in sys.modules. ``check_path`` stands in for
    _wrap_native's: it records what it is given and refuses a URL or a name with "outside" in it."""
    ran, checked = [], []

    class Py:
        def __init__(self, config):
            ran.append(("config", config))

        def register(self, table_name, delta_table):
            ran.append(("register", table_name, delta_table))
            return "registered"

        def execute(self, sql):
            ran.append(("inner", sql))
            return "rows"

    class QueryBuilder:
        def __init__(self, session_config=None):
            raise AssertionError("replaced")

        def execute(self, sql):
            ran.append(("outer", sql))
            return "outer rows"

        def register(self, table_name, delta_table):
            ran.append(("outer register", table_name))
            return self

    class RawDeltaTable:
        def __init__(self, uri):
            self.uri = uri

        def table_uri(self):
            ran.append(("table_uri", self.uri))
            return self.uri

    class DeltaTable:
        def __init__(self, uri):
            self._table = RawDeltaTable(uri)

    def check_path(path, what):
        assert type(path) is str
        checked.append((path, what))
        if "outside" in path or "://" in path:
            raise PermissionError("outside the folder")

    query = types.ModuleType("deltalake.query")
    query.QueryBuilder, query.PyQueryBuilder = QueryBuilder, Py
    internal = types.ModuleType("deltalake._internal")
    internal.PyQueryBuilder, internal.RawDeltaTable = Py, RawDeltaTable
    top = types.ModuleType("deltalake")
    top.PyQueryBuilder = object()   # not the native one: left alone
    top.DeltaTable = DeltaTable
    for name, mod in (("deltalake.query", query), ("deltalake._internal", internal), ("deltalake", top)):
        monkeypatch.setitem(sys.modules, name, mod)
    return SimpleNamespace(query=query, internal=internal, top=top, ran=ran, Py=Py, QueryBuilder=QueryBuilder,
                           Raw=RawDeltaTable, DeltaTable=DeltaTable, checked=checked, check_path=check_path)


def lock_query_builder(b, delta):
    """_lock_query_builder with what it holds kept by the library hook, as _wrap_native and _install do.
    ``delta.audit`` raises the event straight to the hook, as any code can."""
    hooks = []
    kept, held = holder(b, lambda v, what: pytest.fail("the bootstrap's own functions get no path check"))
    delta.audit = stand_in(b, hooks)
    b["_lock_query_builder"](held, delta.check_path)
    assert held.asked == [(None, None, None)] * len(kept)
    hooks.append(library_hook(b, tuple(kept)))
    return kept


NEW, REGISTER, RUN = 0, 1, 2   # the order _lock_query_builder holds its functions in


def event(delta, index, *args):
    """The library event for ``index``, raised with ``args`` as they are (not made plain first)."""
    box = []
    delta.audit("academy.library.call", index, args, {}, box)
    assert len(box) == 1
    failed, value = box[0]
    if failed:
        assert value.__traceback__ is None
        raise value
    return value


def test_the_query_builder_runs_one_select_only(b, delta):
    kept = lock_query_builder(b, delta)
    assert len(kept) == 3 and not any(isinstance(k, (delta.Py, type)) for k in fns(kept))
    assert [k[0].__name__ for k in kept] == ["new", "register_table", "run"]
    assert [k[1:] for k in kept] == [(None, None, b["_ARG_NAMES"], None, None)] * 3
    qb = delta.QueryBuilder({"datafusion.execution.batch_size": 10})
    assert delta.ran == [("config", {"datafusion.execution.batch_size": "10"})]   # handed on as text
    for sql in ("SELECT 1", " with t as (select 1) select * from t; ", "select 'drop table x' -- copy\n",
                "SELECT /* insert */ 2", "SELECT 'a;b'"):
        assert qb.execute(sql) == "rows"
    assert [r[0] for r in delta.ran[1:]] == ["inner"] * 5   # QueryBuilder's own execute is never reached
    assert [r[1] for r in delta.ran[1:]] == ["SELECT 1", " with t as (select 1) select * from t; ",
                                             "select 'drop table x' -- copy\n", "SELECT /* insert */ 2", "SELECT 'a;b'"]
    for sql in ("SELECT 1; SELECT 2", "COPY t TO 'x'", "CREATE EXTERNAL TABLE t LOCATION 'x'", "selectx 1",
                "SELECT * FROM t WHERE x IN (DELETE FROM t)", "select 1 /* a\n */ ; drop table t", "EXPLAIN ANALYZE SELECT 1",
                "SELECT 1 UNION SELECT set", "with x as (insert into t values (1)) select 1"):
        with pytest.raises(PermissionError, match=r"runs one SELECT \(or WITH \.\.\. SELECT\)"):
            qb.execute(sql)
    assert _inner_is_checked(qb, delta)
    count = len(delta.ran)
    with pytest.raises(PermissionError, match="runs one SELECT"):
        b["_through"](RUN, (1, "drop table t"), {})   # what the hook runs checks the statement again
    assert len(delta.ran) == count


def _inner_is_checked(qb, delta):
    """The native builder is reached only through register and execute, and its execute is checked too.
    The object the QueryBuilder holds keeps only its builder's number."""
    inner = qb._query_builder
    assert not hasattr(inner, "__dict__")
    for name in ("register", "execute"):
        cells = [c.cell_contents for c in getattr(type(inner), name).__closure__ or ()]
        assert not any(isinstance(c, delta.Py) for c in cells)
    table = delta.DeltaTable("t")
    assert inner.register(table_name=7, delta_table=table) is None
    assert delta.ran[-1] == ("register", "7", table._table) and delta.ran[-1][2] is table._table
    assert delta.checked[-1] == ("t", "a Delta table")
    assert inner.execute("select 1") == "rows" and delta.ran[-1] == ("inner", "select 1")
    with pytest.raises(PermissionError, match="runs one SELECT"):
        inner.execute("drop table t")
    return True


def test_the_query_builder_takes_execution_settings_only(b, delta):
    lock_query_builder(b, delta)
    first, second = delta.QueryBuilder(), delta.QueryBuilder({})
    assert delta.ran == [("config", None), ("config", {})]
    assert (first._query_builder.execute("select 1"), second._query_builder.execute("select 2")) == ("rows", "rows")
    with pytest.raises(PermissionError, match="^An Academy exercise can set only datafusion.execution settings.$"):
        delta.QueryBuilder({"datafusion.execution.x": 1, "datafusion.catalog.location": "s3://x"})
    with pytest.raises(PermissionError, match="can set only datafusion.execution settings"):
        b["_through"](NEW, ({"datafusion.catalog.location": "x"},), {})   # checked again where it is made
    assert len(delta.ran) == 4


def test_the_native_query_builder_is_refused_where_it_is_reachable(b, delta):
    keep = delta.top.PyQueryBuilder
    lock_query_builder(b, delta)
    for mod in (delta.query, delta.internal):
        with pytest.raises(PermissionError, match="can't use deltalake's PyQueryBuilder; use deltalake.QueryBuilder"):
            mod.PyQueryBuilder({})
    assert delta.top.PyQueryBuilder is keep


@pytest.mark.parametrize("missing", [("query", "PyQueryBuilder"), ("query", "QueryBuilder"), ("top", "DeltaTable"),
                                     ("internal", "RawDeltaTable")])
def test_without_deltalakes_query_module_or_its_types_nothing_is_changed(b, delta, monkeypatch, missing):
    qb = delta.QueryBuilder
    monkeypatch.delattr(getattr(delta, missing[0]), missing[1])
    assert lock_query_builder(b, delta) == []
    assert delta.internal.PyQueryBuilder is delta.Py
    assert qb.execute(None, "drop") == "outer rows" and qb.register(None, "t", None) is None
    assert delta.ran == [("outer", "drop"), ("outer register", "t")]


def test_the_query_builder_registers_a_delta_table_in_the_folder(b, delta):
    lock_query_builder(b, delta)
    qb = delta.QueryBuilder()
    table = delta.DeltaTable("t")
    assert qb.register("t", table) is qb and delta.ran[-1] == ("register", "t", table._table)
    assert delta.checked == [("t", "a Delta table")] and ("outer register", "t") not in delta.ran

    class Named:
        def __str__(self):
            return "named"
    qb.register(Named(), table)
    assert delta.ran[-1] == ("register", "named", table._table)
    for uri, seen in (("file:///w/a%20b", "/w/a b"), ("file:///C:/w/t", "C:/w/t"), ("file:///x", "/x"),
                      ("file:///C:", "C:"), ("file:ab:c", "file:ab:c"), ("t", "t")):
        event(delta, REGISTER, 1, "t", delta.DeltaTable(uri))
        assert delta.checked[-1] == (seen, "a Delta table") and delta.ran[-1][2].uri == uri


def test_the_query_builder_refuses_a_table_outside_the_folder(b, delta):
    lock_query_builder(b, delta)
    delta.QueryBuilder()
    count = sum(r[0] == "register" for r in delta.ran)
    for uri, seen in (("file:///outside/t", "/outside/t"), ("file:///C:/outside/t", "C:/outside/t"),
                      ("s3://bucket/t", "s3://bucket/t"), ("file://host/share/t", "file://host/share/t"),
                      ("../outside", "../outside")):
        with pytest.raises(PermissionError, match="^outside the folder$"):
            event(delta, REGISTER, 1, "t", delta.DeltaTable(uri))
        assert delta.checked[-1] == (seen, "a Delta table")
    with pytest.raises(PermissionError, match="^outside the folder$"):
        delta.QueryBuilder().register("t", delta.DeltaTable("file:///outside/t"))
    assert sum(r[0] == "register" for r in delta.ran) == count


def test_the_query_builders_own_functions_take_only_their_own_builder(b, delta):
    lock_query_builder(b, delta)
    assert event(delta, NEW, None) == 1 and event(delta, NEW, {}) == 2
    table = delta.DeltaTable("t")
    count = len(delta.ran)
    message = r"^An Academy exercise can use only the QueryBuilder it made\.$"
    for number in (0, 3, -1, "1", 1.0, True, None, type("Number", (int,), {})(1)):
        with pytest.raises(PermissionError, match=message):
            event(delta, REGISTER, number, "t", table)
        with pytest.raises(PermissionError, match=message):
            event(delta, RUN, number, "select 1")
    assert len(delta.ran) == count and delta.checked == []
    assert event(delta, RUN, 2, "select 1") == "rows" and delta.ran[-1] == ("inner", "select 1")


def test_the_query_builders_own_functions_take_plain_text(b, delta, called):
    lock_query_builder(b, delta)
    event(delta, NEW, None)
    table = delta.DeltaTable("t")
    count = len(delta.ran)
    for name in (7, None, b"t", Text("t"), ["t"]):
        with pytest.raises(PermissionError, match=r"^An Academy exercise gives the QueryBuilder a table name as plain text\.$"):
            event(delta, REGISTER, 1, name, table)
    for sql in (5, None, b"select 1", Text("select 1"), ["select 1"]):
        with pytest.raises(PermissionError, match=r"^An Academy exercise gives the QueryBuilder its SQL as plain text\.$"):
            event(delta, RUN, 1, sql)
    with pytest.raises(PermissionError, match="runs one SELECT"):
        event(delta, RUN, 1, "drop table t")
    assert len(delta.ran) == count and delta.checked == [] and called == []


def test_the_query_builders_settings_are_a_plain_dictionary_of_execution_settings(b, delta, called):
    lock_query_builder(b, delta)
    plain = r"^An Academy exercise gives the QueryBuilder its settings as plain text\.$"
    for config in ("a", [], 5, (), type("Settings", (dict,), {})(), type("Settings", (dict,), {})({"datafusion.execution.a": "1"}),
                   {1: "a"}, {"datafusion.execution.a": 1}, {"datafusion.execution.a": Text("1")},
                   {Text("datafusion.execution.a"): "1"}, {"datafusion.execution.a": None}):
        with pytest.raises(PermissionError, match=plain):
            event(delta, NEW, config)
    for config in ({"datafusion.catalog.location": "x"}, {"datafusion.execution.a": "1", "datafusion.execution": "1"},
                   {"Datafusion.execution.a": "1"}):
        with pytest.raises(PermissionError, match=r"^An Academy exercise can set only datafusion\.execution settings\.$"):
            event(delta, NEW, config)
    assert delta.ran == [] and called == []
    config = {"datafusion.execution.a": "1", "datafusion.execution.b": "2"}
    assert event(delta, NEW, config) == 1 and event(delta, NEW, None) == 2 and event(delta, NEW, {}) == 3
    assert delta.ran == [("config", config), ("config", None), ("config", {})]
    assert delta.ran[0][1] is not config and type(delta.ran[0][1]) is dict


def test_the_query_builder_registers_only_a_delta_table_read_by_its_own_type(b, delta, called):
    lock_query_builder(b, delta)
    event(delta, NEW, None)
    message = r"^An Academy exercise registers a deltalake\.DeltaTable with the QueryBuilder\.$"

    class Fields(dict):
        def items(self):
            CALLED.append("Fields.items")
            return dict.items(self)

        def __iter__(self):
            CALLED.append("Fields.__iter__")
            return dict.__iter__(self)

        def __getitem__(self, key):
            CALLED.append("Fields.__getitem__")
            return dict.__getitem__(self, key)

    def table(**fields):
        t = object.__new__(delta.DeltaTable)
        t.__dict__.update(fields)
        return t

    with_fields = delta.DeltaTable("t")
    with_fields.__dict__ = Fields(with_fields.__dict__)
    keyed = table()
    keyed.__dict__[Key("_table")] = delta.Raw("t")
    subclass_raw = type("Raw", (delta.Raw,), {})("t")
    values = ["t", delta.Raw("t"), None, SimpleNamespace(_table=delta.Raw("t")),
              type("Table", (delta.DeltaTable,), {})("t"), with_fields, table(), table(_table=None),
              table(_table="t"), table(_table=subclass_raw), table(_table=SimpleNamespace(table_uri=lambda: "t")), keyed]
    called.clear()
    for value in values:
        with pytest.raises(PermissionError, match=message):
            event(delta, REGISTER, 1, "t", value)
    with pytest.raises(PermissionError, match=r"^An Academy exercise registers a Delta table in its own folder\.$"):
        event(delta, REGISTER, 1, "t", delta.DeltaTable(b"t"))
    with pytest.raises(PermissionError, match=message):
        delta.QueryBuilder().register("t", with_fields)
    assert called == [] and delta.checked == []
    assert not any(r[0] == "register" for r in delta.ran)
    assert [r for r in delta.ran if r[0] == "table_uri"] == [("table_uri", b"t")]


# --------------------------------------------------------------------------- _path_checker

OUT = r"^An Academy exercise can use only files in its own folder \(a file\)\.$"
LINK, DIR, FILE = 0o120000, 0o040000, 0o100000


class Disk:
    """A stand-in file system for _path_checker: ``entries`` maps a path to a link's target, "dir",
    "file", or an error to raise; anything else isn't there. Every lstat and readlink is recorded."""

    def __init__(self, entries, win=False):
        self.entries, self.win, self.calls = entries, win, []

    def lstat(self, path):
        self.calls.append(("lstat", path))
        e = self.entries.get(path)
        if e is None:
            raise FileNotFoundError(path)
        if isinstance(e, BaseException):
            raise e
        if isinstance(e, tuple):   # a reparse point on Windows: (attributes, target)
            return SimpleNamespace(st_mode=FILE, st_file_attributes=e[0])
        mode = DIR if e == "dir" else FILE if e == "file" else LINK
        return SimpleNamespace(st_mode=mode, st_file_attributes=0)

    def readlink(self, path):
        self.calls.append(("readlink", path))
        e = self.entries[path]
        if isinstance(e, tuple):
            e = e[1]
        if isinstance(e, BaseException):
            raise e
        return e

    def stated(self):
        return [p for c, p in self.calls if c == "lstat"]


def follower(b, disk, readlink=None):
    """_path_parts' parts, looking at ``disk`` through its defaults."""
    parts = b["_path_parts"](disk.win)

    def follow(value, base, trusted):
        return parts(value, base, trusted, disk.lstat, readlink or disk.readlink)
    return follow


def checker(b, disk, work="/w/ws", readlink=None):
    check = b["_path_checker"](work, disk.win)
    follow = follower(b, disk, readlink)

    def run(value, what="a file"):
        return check(value, what, follow)
    return run


def test_the_path_checker_takes_a_path_in_the_workspace_and_stats_only_below_it(b):
    disk = Disk({"/w/ws/a": "dir", "/w/ws/a/b": "file"})
    check = checker(b, disk)
    for value in ("a/b", "./a/./b", "/w/ws/a/b", "a//b", "/w/ws", "/w/ws/", "", ".", "a/../a/b"):
        assert check(value) is None, value
    assert "/w" not in disk.stated() and "/w/ws" not in disk.stated()   # the workspace's own folders
    assert disk.stated()[:2] == ["/w/ws/a", "/w/ws/a/b"]
    for value in ("/w/other", "/w", "/", "../x", "a/../../x", "/w/ws2/x", "/w/ws/../ws2"):
        with pytest.raises(PermissionError, match=OUT):
            check(value)


def test_the_path_checker_refuses_a_url_a_share_and_what_isnt_plain_text(b):
    check = checker(b, Disk({}))
    for value in ("s3://b/x", "file:///w/ws/x", "//server/x", "\\\\server\\x"):
        with pytest.raises(PermissionError, match=r"^An Academy exercise works on files in its own folder, not a file at a URL\.$"):
            check(value)
    for value in (b"a", Text("a"), None, PurePosixPath("a")):
        with pytest.raises(PermissionError, match=r"^An Academy exercise names a file in plain text\.$"):
            check(value)


def test_the_path_checker_follows_links_where_they_point(b):
    disk = Disk({"/w/ws/in": "sub", "/w/ws/sub": "dir", "/w/ws/abs": "/w/ws/sub", "/w/ws/out": "/etc",
                 "/w/ws/up": "../ws/sub", "/w/ws/d": "dir", "/w/ws/d/far": "../../other", "/w/ws/deep": "/other/deep",
                 "/other": "dir", "/other/deep": "dir"})
    check = checker(b, disk)
    for value in ("in/x", "abs/x", "up/x", "in"):
        assert check(value) is None, value
    assert ("readlink", "/w/ws/in") in disk.calls
    disk.entries.update({"/w/ws/d/rel": "near", "/w/ws/d/near": "dir"})
    assert check("d/rel/x") is None and ("lstat", "/w/ws/d/near") in disk.calls   # beside the link, not the workspace
    assert check("deep/../../w/ws/x") is None   # /other/deep/../../w/ws/x
    for value in ("out", "out/x", "d/far/x", "deep/../x"):   # POSIX follows the link before .. (/other/x)
        with pytest.raises(PermissionError, match=OUT):
            check(value)


def test_the_path_checker_follows_forty_links_and_no_more(b):
    chain = {f"/w/ws/l{i}": f"l{i + 1}" for i in range(41)}
    chain["/w/ws/l41"] = "dir"
    disk = Disk(dict(chain, **{"/w/ws/loop": "loop"}))
    check = checker(b, disk)
    assert check("l1") is None   # l1 .. l40: forty links
    with pytest.raises(PermissionError, match=OUT):
        check("l0")   # forty-one
    with pytest.raises(PermissionError, match=OUT):
        check("loop/x")
    assert sum(c == "readlink" for c, _ in disk.calls) == 40 * 3   # the 41st link is refused before it is read


def test_the_path_checker_stops_looking_below_a_name_that_isnt_there(b):
    disk = Disk({"/w/ws/gone": FileNotFoundError(), "/w/ws/f": NotADirectoryError()})
    check = checker(b, disk)
    assert check("gone/x/y") is None and check("f/x") is None and check("new/a/b/../c") is None
    assert disk.stated() == ["/w/ws/gone", "/w/ws/f", "/w/ws/new"]
    with pytest.raises(PermissionError, match=OUT):
        check("gone/../../x")


def test_the_path_checker_refuses_a_path_it_cant_look_at(b):
    disk = Disk({"/w/ws/d": PermissionError("denied"), "/w/ws/l": OSError("bad"), "/w/ws/b": "x"})
    disk.entries["/w/ws/l"] = "link"   # a link whose target can't be read
    check = checker(b, disk)
    with pytest.raises(PermissionError, match=OUT) as err:
        check("d/x")
    assert err.value.__cause__ is None and err.value.__context__ is None

    def readlink(path):
        raise OSError("unreadable")
    with pytest.raises(PermissionError, match=OUT) as err:
        checker(b, disk, readlink=readlink)("l")
    assert err.value.__cause__ is None and err.value.__context__ is None
    with pytest.raises(PermissionError, match=OUT):
        checker(b, disk, readlink=lambda path: b"/w/ws/x")("l")   # a target that isn't text


def test_the_path_checker_on_windows_takes_dots_out_first_then_follows_links(b):
    disk = Disk({"c:\\users\\w\\a": "dir", "c:\\users\\w\\l": "d:\\elsewhere", "c:\\users\\w\\r": (0x400, "c:\\users\\w\\a"),
                 "c:\\users\\w\\x": (0x400, "\\\\?\\C:\\Users\\W\\a"), "c:\\users\\w\\y": (0x400, "\\\\?\\C:\\other"),
                 "c:\\users\\w\\u": (0x400, "\\\\server\\share"), "c:\\users\\w\\s": "\\users\\w\\a"}, win=True)
    check = checker(b, disk, "C:\\Users\\W")
    for value in ("a\\b", "a/b", "C:\\USERS\\W\\a", "c:/users/w/a", "\\users\\w\\a", "l\\..\\a",
                  "C:\\..\\..\\users\\w\\a", "r\\b", "x\\b", "s\\b", "a\\.\\b"):
        assert check(value) is None, value
    assert "c:\\users\\w\\l" not in disk.stated()   # l\.. is gone before any link is looked at
    assert "c:" not in disk.stated() and "c:\\users" not in disk.stated() and "c:\\users\\w" not in disk.stated()
    for value in ("C:x", "C:", "c:..\\x", "C:xusers\\w\\a", "\\other", "d:\\users\\w\\a", "l", "l\\x", "y", "u", "a\\b:stream",
                  "a\\b.", "a\\b ", "a.\\b", "..\\x"):
        with pytest.raises(PermissionError, match=OUT):
            check(value)
    for value in ("\\\\server\\share\\x", "\\\\?\\C:\\Users\\W\\a", "//server/x"):
        with pytest.raises(PermissionError, match="at a URL"):
            check(value)


# --------------------------------------------------------------------------- what runs while the hooks check

def installed(b, work, originals=(), duck=None, reads=(), locked=((), ())):
    """_install's hooks, over a stand-in sys: the audit hook, then the DuckDB and library hooks."""
    added = []
    b["sys"] = SimpleNamespace(addaudithook=added.append, platform=sys.platform,
                               getfilesystemencoding=sys.getfilesystemencoding)
    b["_install"](N(os.path.realpath(work)), tuple(N(os.path.realpath(r)) for r in reads), (), BLOCKED, (),
                  b["_real_path"](), 0, originals, duck, locked)
    return added


FRAMES = r"^An Academy exercise can't look at the running code's frames here\.$"


def test_while_a_hook_checks_nothing_may_look_at_frames(b, tmp_path):
    busy = []

    def lib(*a):
        return "done"

    def check(path, what):
        busy.append(lib_hook.__defaults__[3][0])
        for event, args in (("sys._getframe", (0,)), ("sys._getframemodulename", (0,)),
                            *(("object.__getattr__", (object(), name)) for name in
                              ("tb_frame", "gi_frame", "cr_frame", "ag_frame", "f_back"))):
            with pytest.raises(PermissionError, match=FRAMES):
                first(event, args)
        assert first("object.__getattr__", (object(), "f_code")) is None
        assert first("object.__getattr__", (object(), Text("f_back"))) is None

    first, lib_hook = installed(b, tmp_path, (entry(lib, check, "a thing"),))
    assert first("sys._getframe", (0,)) is None and first("object.__getattr__", (object(), "tb_frame")) is None
    box = []
    lib_hook("academy.library.call", (0, ("a",), {}, box))
    assert box == [(False, "done")] and busy == [1] and lib_hook.__defaults__[3] == [0]
    for event in ("sys.settrace", "sys.setprofile", "sys.monitoring.register_callback", "sys.monitoring.set_events"):
        with pytest.raises(PermissionError, match=rf"^An Academy exercise can't do that \({re.escape(event)}\)\.$"):
            first(event, ())


def _busy_hook(b, fn, check=None, names=frozenset()):
    busy = [0]
    return library_hook(b, (entry(fn, check, "a thing" if check else None, names),), busy), busy


def test_busy_is_up_while_the_library_hook_checks_and_down_while_the_library_runs(b):
    seen = []
    h, busy = _busy_hook(b, lambda *a: seen.append(("call", busy[0])) or "done",
                         lambda p, what: seen.append(("check", busy[0])))
    assert answer(h, ("a",)) == (False, "done") and seen == [("check", 1), ("call", 0)] and busy == [0]

    def refuse(p, what):
        seen.append(("refuse", busy[0]))
        raise PermissionError("outside the folder")
    h, busy = _busy_hook(b, lambda *a: pytest.fail("not called"), refuse)
    assert answer(h, ("a",))[0] and busy == [0]
    h, busy = _busy_hook(b, lambda *a: pytest.fail("not called"), lambda p, what: None)
    for args, kwargs in ((([[[["a"]]]],), {}), ((Text("a"),), {}), ((), {1: "a"}), ((), {"filesystem": 1})):
        assert answer(h, args, kwargs)[0] and busy == [0]

    def fails(*a):
        seen.append(("fails", busy[0]))
        raise ValueError("library error")
    h, busy = _busy_hook(b, fails, lambda p, what: None)
    failed, error = answer(h, ("a",))
    assert failed and type(error) is ValueError and busy == [0] and seen[-1] == ("fails", 0)


def test_busy_stays_up_while_the_bootstraps_own_functions_run(b):
    seen = []
    h, busy = _busy_hook(b, lambda *a: seen.append(busy[0]) or "own")
    assert answer(h, ("a",)) == (False, "own") and seen == [1] and busy == [0]

    def fails(*a):
        seen.append(busy[0])
        raise PermissionError("own refusal")
    h, busy = _busy_hook(b, fails)
    assert answer(h, ())[0] and seen[-1] == 1 and busy == [0]
    assert answer(h, (), {"x": 1})[0] and busy == [0]
    box = []
    h("academy.library.call", (5, (), {}, box))   # a number it doesn't hold: busy never went up
    assert box[0][0] and busy == [0]


def test_busy_is_up_while_the_duckdb_hook_connects(b):
    seen, busy = [], [0]

    class C:
        def execute(self, statement):
            seen.append(("execute", statement, busy[0]))

    def connect(database, read_only, config):
        seen.append(("connect", busy[0]))
        return C()

    h = b["_duckdb_hook"](connect, (), ("SET x",), "/w", C.execute, busy)
    box = []
    h("academy.duckdb.connect", (":memory:", False, {}, box))
    assert type(box[0]) is C and seen == [("connect", 1), ("execute", "SET x", 1)] and busy == [0]
    for args in (("/elsewhere/x", False, {}), (":memory:", 1, {}), (":memory:", False, {"bad": 1}),
                 (":memory:", False, {"threads": object()})):
        box = []
        h("academy.duckdb.connect", (*args, box))
        assert isinstance(box[0], PermissionError) and box[0].__traceback__ is None and busy == [0]

    def broken(database, read_only, config):
        raise RuntimeError("no database")
    h = b["_duckdb_hook"](broken, (), (), "/w", C.execute, busy)
    box = []
    h("academy.duckdb.connect", (":memory:", False, {}, box))
    assert type(box[0]) is RuntimeError and busy == [0]


def test_the_duckdb_hook_runs_its_settings_with_the_execute_it_was_given(b):
    ran = []

    class C:
        def execute(self, statement):
            pytest.fail("the class's execute, changed later")

    def own(con, statement):
        ran.append(statement)

    h = b["_duckdb_hook"](lambda *a: C(), (), ("SET a", "SET b"), "/w", own, [0])
    box = []
    h("academy.duckdb.connect", (":memory:", False, {}, box))
    assert type(box[0]) is C and ran == ["SET a", "SET b"]


def test_the_hooks_helpers_keep_their_code_and_defaults(b, tmp_path):
    def helper():
        return 1

    def own(*, _helper=helper, _plain=5):
        return _helper()

    def check(path, what):
        pass

    def lib():
        pass

    first, lib_hook = installed(b, tmp_path, (entry(lib, check, "a thing"), entry(own)))
    message = r"^An Academy exercise can't change a function's code or default arguments\.$"
    for fn in (b["_scan_paths"], b["_bare_error"], check, own, helper):
        for name in ("__code__", "__defaults__", "__kwdefaults__"):
            with pytest.raises(PermissionError, match=message):
                first("object.__setattr__", (fn, name, None))
        assert first("object.__setattr__", (fn, "__doc__", None)) is None
        assert first("object.__setattr__", (fn, Text("__code__"), None)) is None
    for fn in (lib, b["_plain"], b["_through"], lambda: 1):
        assert first("object.__setattr__", (fn, "__defaults__", None)) is None
    # The first hook's own helpers, and what they keep in turn (the path routine under _real).
    own_helpers = [kept(first)[n] for n in ("_real", "_text", "_under", "_named", "_climbs", "_norm", "_listed")]
    own_helpers.append(kept(own_helpers[0])["_follow"])
    for fn in own_helpers:
        with pytest.raises(PermissionError, match=message):
            first("object.__setattr__", (fn, "__defaults__", None))


# --------------------------------------------------------------------------- what the hooks call

@pytest.fixture
def shadowed(b):
    """Every builtin the hooks could look up by name, shadowed in the bootstrap's globals by one that
    records its use, after the hooks were made."""
    used = []

    def shadow(name):
        def fn(*a, **k):
            used.append(name)
            raise AssertionError(f"{name} looked up when called")
        return fn

    def apply():
        for name in ("type", "len", "str", "bytes", "list", "tuple", "dict", "set", "id", "getattr", "isinstance",
                     "PermissionError", "BaseException", "TypeError", "int", "frozenset", "iter", "next"):
            b[name] = shadow(name)
    return SimpleNamespace(apply=apply, used=used)


def test_the_library_hook_and_its_helpers_call_only_what_they_were_given(b, shadowed, tmp_path):
    checked = []
    (tmp_path / "w").mkdir()
    check = b["_path_checker"](str(tmp_path / "w"), sys.platform == "win32")   # the real disk, so its own rules

    def path_check(path, what):
        checked.append(path)
        check(path, what)

    def lib(*a, **k):
        return "done"
    h = library_hook(b, (entry(lib, path_check, "a thing", b["_ARG_NAMES"]),))
    shadowed.apply()
    assert answer(h, ("a", [b"b", ("c",)]), {"path": "d", "other": 5}) == (False, "done")
    for args, kwargs, match in (((str(tmp_path / "out"),), {}, "own folder"), (([[[["a"]]]],), {}, "plain list"),
                                ((Text("a"),), {}, "plain text"), (("a",), {1: "x"}, "plain text"),
                                (("a",), {"storage_options": {"k": 1}}, "remote storage")):
        failed, error = answer(h, args, kwargs)
        assert failed and re.search(match, str(error)) and error.__traceback__ is None
    assert shadowed.used == [] and sorted(checked[:4]) == ["a", "b", "c", "d"]


def test_the_bare_error_reads_errors_through_their_own_descriptors(b, shadowed):
    ran = []

    class Watched(Exception):
        def __setattr__(self, name, value):
            ran.append(("setattr", name))
            object.__setattr__(self, name, value)

        def __getattribute__(self, name):
            ran.append(("getattribute", name))
            return object.__getattribute__(self, name)

        @property
        def exceptions(self):
            ran.append("exceptions")
            return ()

    class Group(ExceptionGroup):
        @property
        def exceptions(self):
            ran.append("group exceptions")
            return ()

    def raised(e):
        try:
            raise e
        except BaseException:  # noqa: BLE001 - each gets a traceback
            return e

    inner, cause, context = raised(KeyError("inner")), raised(ValueError("cause")), raised(OSError("context"))
    group = raised(Group("g", [inner]))
    watched = raised(Watched("w"))
    BaseException.__dict__["__cause__"].__set__(watched, cause)
    BaseException.__dict__["__context__"].__set__(watched, group)
    BaseException.__dict__["__context__"].__set__(cause, context)
    ran.clear()
    shadowed.apply()
    assert b["_bare_error"](watched) is watched
    tb = BaseException.__dict__["__traceback__"].__get__
    assert all(tb(e) is None for e in (watched, cause, context, group, inner))
    assert ran == [] and shadowed.used == []


def test_the_query_builders_own_functions_call_what_they_took_when_locked(b, delta, monkeypatch, shadowed):
    lock_query_builder(b, delta)
    for cls, name in ((delta.Py, "register"), (delta.Py, "execute"), (delta.Raw, "table_uri")):
        monkeypatch.setattr(cls, name, lambda *a, **k: pytest.fail("changed after the lock"))
    table = delta.DeltaTable("t")
    shadowed.apply()
    assert event(delta, NEW, None) == 1 and event(delta, NEW, {"datafusion.execution.a": "1"}) == 2
    assert event(delta, REGISTER, 1, "t", table) is None and event(delta, RUN, 1, "select 1") == "rows"
    assert delta.ran[-3:] == [("table_uri", "t"), ("register", "t", table._table), ("inner", "select 1")]
    with pytest.raises(PermissionError, match="runs one SELECT"):
        event(delta, RUN, 1, "drop table t")
    assert shadowed.used == []


def test_a_locked_duckdb_runs_its_settings_with_its_own_execute(b, monkeypatch):
    db, opened = _db(lambda: Con())
    lock(b, db, "/w", lambda v, what: None)
    monkeypatch.setattr(Con, "execute", lambda self, sql: None)   # learner code changes the class afterwards
    db.connect()
    assert locked_settings(opened[-1][3].ran, "/w")


def test_without_duckdbs_own_execute_its_module_calls_are_refused(b):
    db, opened = _db(lambda: Con())
    db.DuckDBPyConnection = type("NoExecute", (), {})
    assert lock(b, db, "/w", lambda v, what: None) is None
    for name in ("sql", "cursor", "connect"):
        with pytest.raises(PermissionError, match=rf"^An Academy exercise can't use duckdb\.{name}\.$"):
            getattr(db, name)()
    assert opened == []


@pytest.mark.parametrize(("uri", "path"), [
    ("file:///w/a%20b", "/w/a b"), ("file:///w/%41%4a%4A", "/w/AJJ"), ("file:///w%41", "/wA"),
    ("file:///w/%a", "/w/%a"), ("file:///w/%", "/w/%"), ("file:///w/%zz", "/w/%zz"), ("file:///w/%4", "/w/%4"),
    ("file:///w/%１２", "/w/%１２"), ("file:///w/%2e%2e/x", "/w/../x"), ("file:///w/%2F", "/w//"),
    ("file:///w/%C3%A9", "/w/é"), ("file:///w/%ff", "/w/\udcff"), ("file:///C:/x", "C:/x"), ("file:///C:", "C:"),
    ("file:///x", "/x"), ("file:///", "/"), ("s3://b/x", "s3://b/x"), ("file://h/x", "file://h/x"),
    ("file:x", "file:x"), ("FILE:///x", "FILE:///x"), ("t", "t"), ("file:///w/é", "/w/é")])
def test_a_file_url_is_read_as_its_path(b, delta, uri, path):
    kept = lock_query_builder(b, delta)
    file_path = kept[REGISTER][0].__kwdefaults__["_path"]
    got = file_path(uri)
    assert type(got) is str and got == path


# --------------------------------------------------------------------------- _main

class Fn:
    """One Windows function: argtypes and restype are set by the bootstrap; calls go to ``impl``."""

    def __init__(self, impl):
        self.impl, self.argtypes, self.restype = impl, None, None

    def __call__(self, *args):
        return self.impl(*args)


class Win:
    """kernel32's and advapi32's calls for the job and AppContainer checks."""

    def __init__(self, in_job=True, call_ok=True, app_flag=1, token_ok=True, info_ok=True, token=77):
        self.calls, self.in_job, self.call_ok = [], in_job, call_ok
        self.app_flag, self.token_ok, self.info_ok, self.token = app_flag, token_ok, info_ok, token

    def dll(self, name, use_last_error=False):
        assert use_last_error
        k = {"GetCurrentProcess": lambda: -1, "OpenJobObjectW": self.open_job, "IsProcessInJob": self.is_in_job,
             "CloseHandle": lambda h: self.calls.append(("close", getattr(h, "value", h))) or 1}
        a = {"OpenProcessToken": self.open_token, "GetTokenInformation": self.token_info}
        return SimpleNamespace(**{n: Fn(f) for n, f in {"kernel32": k, "advapi32": a}[name].items()})

    def open_job(self, access, inherit, name):
        self.calls.append(("open", access, inherit, name))
        return 99

    def is_in_job(self, process, job, ref):
        self.calls.append(("in_job", process, job))
        ref._obj.value = self.in_job
        return self.call_ok

    def open_token(self, process, access, ref):
        self.calls.append(("token", process, access))
        ref._obj.value = self.token
        return self.token_ok

    def token_info(self, token, cls, ref, size, ref_size):
        self.calls.append(("info", token.value, cls, size))
        ref._obj.value = self.app_flag
        return self.info_ok


@pytest.fixture
def main_env(b, tmp_path, monkeypatch, no_exit):
    """_main with its steps recorded and a stand-in sys; returns (run, record)."""
    work = tmp_path / "w"
    work.mkdir()
    (work / "s.py").write_text("RAN.append((__name__, __file__, kf_end_now))\n", encoding="utf-8")
    (tmp_path / "libs").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "libs")
    rec = SimpleNamespace(steps=[], ran=[], stderr=io.StringIO())
    end = object()
    b["_ender"] = lambda: (rec.steps.append("ender"), (end, 55))[1]
    b["_guard_imports"] = lambda blocked: rec.steps.append(("guard", blocked))
    rec.held, rec.duck = (object(), object()), object()
    b["_wrap_native"] = lambda w, real: (rec.steps.append(("wrap", w, real)), (rec.held, rec.duck))[1]
    b["_install"] = lambda *a: rec.steps.append(("install", *a))
    b["__builtins__"] = dict(vars(__builtins__) if isinstance(__builtins__, types.ModuleType) else __builtins__,
                             RAN=rec.ran)
    rec.end, rec.work, rec.tmp = end, work, tmp_path
    monkeypatch.chdir(tmp_path)
    win = Win()
    monkeypatch.setattr(ctypes, "WinDLL", win.dll, raising=False)
    rec.win = win

    def run(platform="linux", **cfg):
        conf = {"workspace": str(work), "script": "s.py", "read_roots": [str(tmp_path / "link")],
                "denied_roots": [str(tmp_path)], "blocked_modules": ["msal"],
                "lib_roots": [str(tmp_path / "link")]} | cfg
        fake = SimpleNamespace(argv=["-c", json.dumps(conf)], platform=platform, path=["first"], stderr=rec.stderr)
        b["sys"] = fake
        rec.sys = fake
        b["_main"]()
    return run, rec


# The POSIX branch of _main follows the workspace as POSIX paths, which a Windows host's paths aren't.
posix_branch = pytest.mark.skipif(sys.platform == "win32", reason="POSIX branch of _main; Windows paths aren't POSIX")


@posix_branch
def test_main_runs_the_steps_in_order_then_the_learners_script(main_env, b):
    run, rec = main_env
    run()
    libs = str(rec.tmp / "libs")
    assert rec.steps[0] == "ender" and rec.steps[1] == ("guard", frozenset({"msal"}))
    real = rec.steps[2][2]
    assert real.__qualname__ == "_real_path.<locals>.real" and N(real(str(rec.tmp / "link"))) == N(libs)
    assert rec.steps[2] == ("wrap", str(rec.work), real)
    assert rec.steps[3] == ("install", N(str(rec.work)), (N(libs),), (N(str(rec.tmp)),), frozenset({"msal"}),
                            (N(libs),), real, 55, rec.held, rec.duck)
    script = os.path.join(str(rec.work), "s.py")
    assert rec.ran == [("__main__", script, rec.end)]
    assert rec.sys.path == [libs, "first"] and rec.sys.argv == [script]
    assert os.getcwd() == str(rec.work)


@posix_branch
def test_main_without_learner_libraries_adds_nothing_to_the_path(main_env):
    run, rec = main_env
    run(lib_roots=[])
    assert rec.sys.path == ["first"] and rec.steps[3][5] == ()


def test_main_on_windows_refuses_to_run_outside_its_named_job(main_env):
    run, rec = main_env
    rec.win.in_job = False
    with pytest.raises(Exit, match="3"):
        run("win32", job_name="Local\\job")
    assert rec.stderr.getvalue() == "academy: the learner process isn't in its job; nothing was run.\n"
    assert rec.win.calls == [("open", 0x0004, False, "Local\\job"), ("in_job", -1, 99)] and rec.ran == []


@pytest.mark.parametrize("cfg", [{}, {"job_name": ""}, {"job_name": 5}, {"job_handle": 0, "job_name": ""},
                                 {"appcontainer": True, "job_name": "Local\\job"},
                                 {"appcontainer": True, "job_handle": -4}, {"appcontainer": True, "job_handle": True},
                                 {"appcontainer": True, "job_handle": "12"}])
def test_main_on_windows_without_a_job_to_ask_about_runs_nothing(main_env, cfg):
    run, rec = main_env
    with pytest.raises(Exit, match="3"):
        run("win32", **cfg)
    assert "isn't in its job" in rec.stderr.getvalue() and rec.ran == []
    assert not any(c[0] in ("in_job", "open") for c in rec.win.calls)


def test_main_on_windows_a_failed_job_question_runs_nothing(main_env):
    run, rec = main_env
    rec.win.call_ok = False
    with pytest.raises(Exit, match="3"):
        run("win32", job_name="j")
    assert rec.ran == []


def test_main_on_windows_in_its_job_closes_the_handle_and_runs(main_env):
    run, rec = main_env
    run("win32", job_name="j")
    assert rec.win.calls == [("open", 4, False, "j"), ("in_job", -1, 99), ("close", 99)]
    assert len(rec.ran) == 1 and rec.steps[3][6].__qualname__ == "_real_path.<locals>.real"


def test_main_on_windows_a_shared_handle_is_used_as_the_job(main_env):
    run, rec = main_env
    run("win32", job_handle=12, appcontainer=True, job_name="j")
    assert rec.win.calls[:3] == [("in_job", -1, 12), ("close", 12), ("token", -1, 0x0008)]
    assert rec.win.calls[3:] == [("info", 77, 29, 4), ("close", 77)] and len(rec.ran) == 1


def test_main_on_windows_can_be_told_no_job_is_needed(main_env):
    run, rec = main_env
    run("win32", require_job=False)
    assert rec.win.calls == [] and len(rec.ran) == 1


@pytest.mark.parametrize("kw", [{"app_flag": 0}, {"token_ok": False}, {"info_ok": False}])
def test_main_in_an_appcontainer_checks_its_token_is_one(main_env, kw):
    run, rec = main_env
    for k, v in kw.items():
        setattr(rec.win, k, v)
    with pytest.raises(Exit, match="3"):
        run("win32", job_handle=12, appcontainer=True)
    assert rec.stderr.getvalue() == "academy: the learner process isn't in its AppContainer; nothing was run.\n"
    assert rec.ran == [] and ("close", 77) in rec.win.calls
    if not kw.get("token_ok", True):
        assert not any(c[0] == "info" for c in rec.win.calls)


def test_main_in_an_appcontainer_without_a_token_closes_nothing_more(main_env):
    run, rec = main_env
    rec.win.token, rec.win.token_ok = 0, False
    with pytest.raises(Exit):
        run("win32", job_handle=12, appcontainer=True)
    assert rec.win.calls == [("in_job", -1, 12), ("close", 12), ("token", -1, 8)]


def test_main_on_windows_uses_the_appcontainer_resolver_for_its_paths(main_env, b):
    run, rec = main_env
    made, seen = [], []

    def resolver(appcontainer, root=None):
        made.append((appcontainer, root))
        return lambda p: seen.append(p) or "/resolved" + p
    b["_resolver"] = resolver
    run("win32", job_handle=12, appcontainer=True, read_roots=[str(rec.work / "r")])
    assert made == [(True, str(rec.work))]
    assert seen[0] == str(rec.work / "r") and str(rec.tmp) in seen
    assert rec.steps[3][2] == (N("/resolved" + str(rec.work / "r")),)


@posix_branch
def test_main_follows_a_linked_workspace_and_needs_no_library_list(main_env, b):
    run, rec = main_env
    (rec.tmp / "wl").symlink_to(rec.work)
    cfg = {"workspace": str(rec.tmp / "wl"), "script": "s.py", "read_roots": [], "denied_roots": [], "blocked_modules": []}
    b["sys"] = rec.sys = SimpleNamespace(argv=["-c", json.dumps(cfg)], platform="linux", path=[], stderr=rec.stderr)
    b["_main"]()
    assert rec.steps[2][1] == str(rec.work) and rec.steps[3][1:6] == (N(str(rec.work)), (), (), frozenset(), ())
    assert rec.sys.path == []


# --------------------------------------------------------------------------- the native readers and writers

def _mod(name, **attrs):
    m = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(m, k, v)
    return m


def _rec(log, name):
    def fn(*args, **kwargs):
        log.append((name, args, kwargs))
        return name
    fn.__name__ = name
    return fn


@pytest.fixture
def native(b, tmp_path, monkeypatch):
    """Stand-in Polars, deltalake, pyarrow, pandas and DuckDB, wrapped by _wrap_native over a stand-in sys
    whose audit reaches the DuckDB and library hooks built from what it returns, as _install adds them."""
    log = []
    work = tmp_path / "w"
    work.mkdir()

    class DataFrame:
        write_csv = _rec(log, "write_csv")
        to_parquet = _rec(log, "to_parquet")
        head = _rec(log, "head")

    class LazyFrame:
        sink_parquet = _rec(log, "sink_parquet")

    pl = _mod("polars", read_csv=_rec(log, "read_csv"), scan_parquet=_rec(log, "scan_parquet"), col=_rec(log, "col"),
              read_Thing=type("read_Thing", (), {}), DataFrame=DataFrame, LazyFrame=LazyFrame)
    pl_sub = _mod("polars.io.csv.functions", read_csv=pl.read_csv, other=pl.col, Kind=type("Kind", (), {}))

    class DeltaTable:
        def __init__(self, table_uri, version=None):
            log.append(("DeltaTable", table_uri))

    dl = _mod("deltalake", write_deltalake=_rec(log, "write_deltalake"), DeltaTable=DeltaTable)

    class ParquetFile:
        def __init__(self, source, **kw):
            log.append(("ParquetFile", source))

    pq = _mod("pyarrow.parquet", read_table=_rec(log, "read_table"), write_table=_rec(log, "write_table"),
              ParquetFile=ParquetFile, ParquetDataset=bytearray)
    ds = _mod("pyarrow.dataset", dataset=_rec(log, "dataset"), field=_rec(log, "field"))

    class RecordBatchFileWriter:
        def __init__(self, sink, schema):
            log.append(("RecordBatchFileWriter", sink))
    ipc_writer_init = RecordBatchFileWriter.__init__

    ipc = _mod("pyarrow.ipc", new_file=_rec(log, "new_file"), open_stream=_rec(log, "open_stream"),
               read_schema=_rec(log, "read_schema"), serialize=_rec(log, "serialize"),
               RecordBatchFileWriter=RecordBatchFileWriter, RecordBatchStreamReader=bytes)

    class FileSystem:
        @staticmethod
        def from_uri(uri):
            log.append(("from_uri", uri))
            return (LocalFileSystem() if "local" in uri else "remote-fs"), uri

    class LocalFileSystem(FileSystem):
        def get_file_info(self, paths):
            log.append(("get_file_info", paths))
            return "info"

        def move(self, src, dest):
            log.append(("move", src, dest))

        def open_input_stream(self, path):
            log.append(("open_input_stream", path))
            return "stream"

    class S3FileSystem(FileSystem):
        pass

    class FileSelector:
        def __init__(self, base_dir):
            self.base_dir = base_dir

    fs = _mod("pyarrow.fs", LocalFileSystem=LocalFileSystem, FileSystem=FileSystem, S3FileSystem=S3FileSystem,
              FileSelector=FileSelector,
              initialize_s3=_rec(log, "initialize_s3"), copy_files=_rec(log, "copy_files"))
    pa_fs_inner = _mod("pyarrow._fs", LocalFileSystem=LocalFileSystem, FileSystem=FileSystem, other=1)
    os_file = _rec(log, "OSFile")
    pa = _mod("pyarrow", OSFile=os_file, memory_map=_rec(log, "memory_map"))
    pa_lib = _mod("pyarrow.lib", OSFile=os_file, memory_map=object())

    class PdFrame:
        to_parquet = _rec(log, "pd_to_parquet")
        to_hdf = _rec(log, "pd_to_hdf")
        to_csv = _rec(log, "pd_to_csv")
    PdFrame.__name__ = "DataFrame"
    pd = _mod("pandas", read_csv=_rec(log, "pd_read_csv"), read_sql=_rec(log, "read_sql"), concat=_rec(log, "concat"),
              DataFrame=PdFrame)

    default = Con()
    db = SimpleNamespace(connect=lambda database=":memory:", *a, **k: Con(), default_connection=lambda: default,
                         DuckDBPyConnection=Con)

    mods = {"polars": pl, "deltalake": dl, "pyarrow.parquet": pq, "pyarrow.dataset": ds, "pyarrow.ipc": ipc, "pyarrow.fs": fs,
            "pyarrow": pa, "pandas": pd, "duckdb": db}

    def import_module(name):
        if name in mods:
            return mods[name]
        raise ImportError(name)

    modules = dict(mods, **{"polars.io.csv.functions": pl_sub, "pyarrow._fs": pa_fs_inner, "pyarrow.lib": pa_lib,
                            "polarsx": _mod("polarsx", read_csv=pl.read_csv), "pandas.gone": None,
                            "pyarrowx": _mod("pyarrowx", LocalFileSystem=LocalFileSystem),
                            "fsspec.like": _mod("fsspec.like", FileSystem=FileSystem)})
    before = SimpleNamespace(read_csv=pl.read_csv, write_csv=DataFrame.write_csv, write_deltalake=dl.write_deltalake,
                             table_init=DeltaTable.__init__, os_file=os_file, from_uri=FileSystem.from_uri,
                             move=LocalFileSystem.move, pd_read_csv=pd.read_csv)
    hooks = []
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(importlib, "import_module", import_module)
        mp.delitem(sys.modules, "deltalake.query", raising=False)
        stand_in(b, hooks, modules)
        held, duck, _locked = b["_wrap_native"](str(work))
    hooks += [b["_duckdb_hook"](*duck, [0]), library_hook(b, held)]
    return SimpleNamespace(audit=b["_through"].__defaults__[0], b_through=b["_through"], ipc=ipc, ipc_writer_init=ipc_writer_init,
                           duck=duck, held=held, before=before, log=log, work=work, out=tmp_path / "out", pl=pl, pl_sub=pl_sub, dl=dl, pq=pq, ds=ds, fs=fs,
                           pa_fs_inner=pa_fs_inner, pa=pa, pa_lib=pa_lib, pd=pd, db=db, default=default,
                           modules=modules, originals=SimpleNamespace(read_csv=os_file and mods["polars"].read_csv,
                                                                       LocalFileSystem=LocalFileSystem,
                                                                       FileSystem=FileSystem, os_file=os_file))


OUTSIDE = r"can use only files in its own folder \({}\)"


def test_polars_reads_are_checked_and_other_functions_left_alone(native):
    n = native
    assert n.pl.read_csv("a.csv") == "read_csv" and n.pl.scan_parquet(str(n.work / "b")) == "scan_parquet"
    assert n.pl.read_csv(n.work) == "read_csv" and n.pl.read_csv(None) == "read_csv"
    for bad in (str(n.out / "x.csv"), "../x.csv", str(n.work) + "2/x", [str(n.work / "a"), str(n.out)],
                (str(n.out),), str(n.out).encode(), n.out):
        with pytest.raises(PermissionError, match=OUTSIDE.format("a Polars read")):
            n.pl.read_csv(bad)
    assert n.pl.read_csv([str(n.work / "a"), b"b"]) == "read_csv" and n.pl.read_csv(io.BytesIO(b"")) == "read_csv"
    assert n.pl.col("../../x") == "col" and n.pl.read_csv.__name__ == "read_csv"
    assert n.pl.read_csv is not n.before.read_csv and n.before.read_csv in fns(n.held)
    assert holds_none_of(n.pl.read_csv, n.held) and holds_none_of(n.pl.DataFrame.write_csv, n.held)
    assert n.pl.col not in fns(n.held) and n.before.write_csv in fns(n.held)
    assert isinstance(n.pl.read_Thing, type) and "wrapper" not in repr(n.pl.read_Thing)


@pytest.mark.parametrize("url", ["s3://b/x", "abfss://c@a.dfs.core.windows.net/x", "\\\\server\\share\\x", "//server/x"])
def test_a_url_or_share_is_refused(native, url):
    with pytest.raises(PermissionError, match=r"^An Academy exercise works on files in its own folder, not a Polars read at a URL\.$"):
        native.pl.read_csv(url)


def test_storage_options_and_file_systems_are_refused_and_named_arguments_checked(native):
    n = native
    for kw in ({"storage_options": {"k": 1}}, {"filesystem": object()}):
        with pytest.raises(PermissionError, match="^An Academy exercise can't use remote storage options.$"):
            n.pl.read_csv("a.csv", **kw)
    assert n.pl.read_csv("a.csv", storage_options={}, filesystem=None) == "read_csv"
    for name in sorted(n.held[0][3]):
        with pytest.raises(PermissionError, match=OUTSIDE.format("a Polars read")):
            n.pl.read_csv(**{name: str(n.out)})
        assert n.pl.read_csv(**{name: "in.csv"}) == "read_csv"
    assert n.pl.read_csv(other=str(n.out)) == "read_csv"


def test_frame_writes_check_the_path_after_the_frame(native):
    n = native
    df = n.pl.DataFrame()
    assert df.write_csv("o.csv") == "write_csv" and n.log[-1][1][1] == "o.csv"
    with pytest.raises(PermissionError, match=OUTSIDE.format("a Polars write")):
        df.write_csv(str(n.out / "o.csv"))
    with pytest.raises(PermissionError, match="a Polars write"):
        n.pl.LazyFrame().sink_parquet(str(n.out))
    assert df.write_csv() == "write_csv" and df.head("../../x") == "head"
    assert n.pl.DataFrame.to_parquet(df, str(n.out)) == "to_parquet"   # not a Polars write name: left alone


def test_the_same_function_reached_through_a_submodule_is_wrapped_too(native):
    n = native
    assert n.pl_sub.read_csv is n.pl.read_csv
    with pytest.raises(PermissionError, match="a Polars read"):
        n.pl_sub.read_csv(str(n.out))
    assert n.pl_sub.other("../x") == "col" and isinstance(n.pl_sub.Kind, type)
    assert n.modules["polarsx"].read_csv is not n.pl.read_csv   # another package: not rewired


def test_delta_writes_and_tables_are_checked(native):
    n = native
    with pytest.raises(PermissionError, match=OUTSIDE.format("a Delta write")):
        n.dl.write_deltalake(str(n.out), None)
    n.dl.DeltaTable("t")
    with pytest.raises(PermissionError, match=OUTSIDE.format("a Delta table")):
        n.dl.DeltaTable(str(n.out))
    assert ("DeltaTable", "t") in n.log
    assert n.dl.write_deltalake("t", None) == "write_deltalake" and n.log[-1] == ("write_deltalake", ("t", None), {})
    assert {n.before.write_deltalake, n.before.table_init} <= set(fns(n.held))
    assert holds_none_of(n.dl.write_deltalake, n.held) and holds_none_of(n.dl.DeltaTable.__init__, n.held)


def test_pyarrow_files_are_checked(native):
    n = native
    for fn in (n.pq.read_table, n.pq.write_table, n.ds.dataset):
        with pytest.raises(PermissionError, match=OUTSIDE.format("a pyarrow file")):
            fn(str(n.out))
    assert n.ds.field("../x") == "field"
    assert n.pq.write_table(type("Table", (), {})(), "o.parquet") == "write_table"
    with pytest.raises(PermissionError, match="a pyarrow file"):
        n.pq.write_table(type("Table", (), {})(), str(n.out))
    n.pq.ParquetFile("a.parquet")
    n.pq.ParquetFile(source="b.parquet")
    assert n.log[-2:] == [("ParquetFile", "a.parquet"), ("ParquetFile", "b.parquet")]
    for call in (lambda: n.pq.ParquetFile(str(n.out)), lambda: n.pq.ParquetFile(source=str(n.out))):
        with pytest.raises(PermissionError, match=OUTSIDE.format("a pyarrow file")):
            call()
    with pytest.raises(PermissionError, match="a pyarrow file"):
        n.pq.ParquetDataset(str(n.out))
    assert n.pq.ParquetDataset(b"ab") == bytearray(b"ab")


def test_pyarrows_ipc_readers_and_writers_are_checked(native):
    n = native
    for call in (lambda: n.ipc.new_file(str(n.out), None), lambda: n.ipc.open_stream(source=str(n.out)),
                 lambda: n.ipc.read_schema(str(n.out)), lambda: n.ipc.RecordBatchFileWriter(str(n.out), None),
                 lambda: n.ipc.RecordBatchFileWriter(sink=str(n.out), schema=None),
                 lambda: n.b_through(fns(n.held).index(n.ipc_writer_init), (None,), {"sink": str(n.out), "schema": None}),
                 lambda: n.ipc.RecordBatchStreamReader(str(n.out).encode())):
        with pytest.raises(PermissionError, match=OUTSIDE.format("a pyarrow file")):
            call()
    assert n.ipc.new_file("o.arrow", None) == "new_file" and n.ipc.serialize(str(n.out)) == "serialize"
    n.ipc.RecordBatchFileWriter("o.arrow", None)
    assert n.log[-1] == ("RecordBatchFileWriter", "o.arrow")
    n.ipc.RecordBatchFileWriter(sink=PurePosixPath("p.arrow"), schema=None)   # the first argument by name
    assert n.log[-1] == ("RecordBatchFileWriter", "p.arrow") and type(n.log[-1][1]) is str
    assert n.ipc.RecordBatchStreamReader(b"ab") == b"ab" and not isinstance(n.ipc.RecordBatchStreamReader, type)
    assert n.ipc_writer_init in fns(n.held) and bytes in fns(n.held)


def test_pyarrows_local_file_system_checks_every_path(native):
    n = native
    local = n.fs.LocalFileSystem()
    assert isinstance(local, n.originals.LocalFileSystem) and n.fs.LocalFileSystem is not n.originals.LocalFileSystem
    assert local.get_file_info(["a", "b"]) == "info" and local.open_input_stream("a") == "stream"
    local.move("a", "b")
    for call in (lambda: local.get_file_info([str(n.out)]), lambda: local.get_file_info(str(n.out)),
                 lambda: local.move("a", str(n.out)), lambda: local.move(str(n.out), "a"),
                 lambda: local.open_input_stream(str(n.out)), lambda: local.move(src="a", dest=str(n.out)),
                 lambda: local.get_file_info(n.fs.FileSelector(str(n.out))),
                 lambda: local.get_file_info(paths_or_selector=n.fs.FileSelector(str(n.out))),
                 lambda: local.get_file_info(paths_or_selector=[str(n.out)]),
                 lambda: local.get_file_info([n.fs.FileSelector(str(n.out))])):
        with pytest.raises(PermissionError, match=OUTSIDE.format("a pyarrow file")):
            call()
    with pytest.raises(PermissionError, match=r"^An Academy exercise passes a file's name as plain text\.$"):
        local.get_file_info(type("Selector", (n.fs.FileSelector,), {})("in"))
    count = len(n.log)
    assert local.get_file_info(n.fs.FileSelector("in")) == "info" and len(n.log) == count + 1
    assert local.get_file_info(SimpleNamespace(base_dir=str(n.out))) == "info"   # not a selector: no file name
    assert n.before.move in fns(n.held) and holds_none_of(type(local).move, n.held)
    assert local.open_input_stream.__name__ == "open_input_stream" and not hasattr(local, "delete_file")
    with pytest.raises(PermissionError, match="can't use pyarrow.fs delete_root_dir_contents"):
        local.delete_root_dir_contents()


def test_pyarrows_file_system_from_uri_is_checked_and_its_local_one_too(native):
    n = native
    fs, path = n.fs.FileSystem.from_uri("local-x")
    assert isinstance(fs, n.fs.LocalFileSystem) and path == "local-x"
    assert n.fs.LocalFileSystem.from_uri("remote-y") == ("remote-fs", "remote-y")
    assert n.before.from_uri in fns(n.held) and holds_none_of(n.fs.FileSystem.from_uri, n.held)
    with pytest.raises(PermissionError, match="a pyarrow file"):
        n.fs.FileSystem.from_uri("s3://x")
    assert isinstance(n.originals.LocalFileSystem(), n.fs.FileSystem) and not isinstance(1, n.fs.FileSystem)
    assert issubclass(n.originals.LocalFileSystem, n.fs.FileSystem) and not issubclass(int, n.fs.FileSystem)
    with pytest.raises(PermissionError, match=r"can't use pyarrow\.fs\.S3FileSystem; read and write files by their names"):
        n.fs.S3FileSystem()
    for name in ("initialize_s3", "copy_files"):
        with pytest.raises(PermissionError, match=rf"can't use pyarrow\.fs\.{name}\."):
            getattr(n.fs, name)()
    assert not hasattr(n.fs, "resolve_s3_region")
    assert n.pa_fs_inner.LocalFileSystem is n.fs.LocalFileSystem and n.pa_fs_inner.FileSystem is not n.originals.FileSystem
    assert n.pa_fs_inner.FileSystem.from_uri("local-z")[1] == "local-z" and n.pa_fs_inner.other == 1
    assert n.modules["pyarrowx"].LocalFileSystem is n.originals.LocalFileSystem   # not pyarrow's: left alone
    assert n.modules["fsspec.like"].FileSystem is n.originals.FileSystem


def test_pyarrows_own_file_openers_are_checked_where_pyarrow_lib_holds_them(native):
    n = native
    for fn in (n.pa.OSFile, n.pa.memory_map, n.pa_lib.OSFile):
        with pytest.raises(PermissionError, match="a pyarrow file"):
            fn(str(n.out))
    assert n.pa_lib.OSFile is n.pa.OSFile and not callable(n.pa_lib.memory_map)
    assert n.pa.OSFile("in") == "OSFile"
    assert n.before.os_file in fns(n.held) and holds_none_of(n.pa.OSFile, n.held)


def test_pandas_reads_and_writes_are_checked(native):
    n = native
    with pytest.raises(PermissionError, match=OUTSIDE.format("a pandas read")):
        n.pd.read_csv(str(n.out))
    with pytest.raises(PermissionError, match=OUTSIDE.format("a pandas write")):
        n.pd.DataFrame().to_parquet(str(n.out))
    with pytest.raises(PermissionError, match=OUTSIDE.format("a pandas read")):
        n.pd.read_sql(str(n.out))   # every read_ function
    with pytest.raises(PermissionError, match=OUTSIDE.format("a pandas write")):
        n.pd.DataFrame().to_hdf(path_or_buf=str(n.out))
    assert n.pd.concat(str(n.out)) == "concat" and n.pd.DataFrame().to_csv(str(n.out)) == "pd_to_csv"   # left alone
    assert n.pd.read_sql("q") == "read_sql" and n.pd.DataFrame().to_hdf("in.h5") == "pd_to_hdf"
    assert n.pd.read_csv("in.csv") == "pd_read_csv" and n.before.pd_read_csv in fns(n.held)


def test_every_original_is_held_with_its_check(native, b):
    n = native
    check = n.held[0][1]
    assert check.__name__ == "check" and len(n.held) == len({id(e[0]) for e in n.held})
    assert all(type(e) is tuple and len(e) == 6 and e[1] is check and e[3] is b["_ARG_NAMES"] for e in n.held)
    by_fn = {id(e[0]): e[2:] for e in n.held}
    sel = n.fs.FileSelector
    expected = {
        n.before.read_csv: ("a Polars read", b["_ARG_NAMES"], None, None),
        n.before.write_csv: ("a Polars write", b["_ARG_NAMES"], None, None),
        n.before.write_deltalake: ("a Delta write", b["_ARG_NAMES"], None, None),
        n.before.table_init: ("a Delta table", b["_ARG_NAMES"], None, (1, "table_uri")),
        n.originals.LocalFileSystem.get_file_info: ("a pyarrow file", b["_ARG_NAMES"], sel, None),
        n.before.move: ("a pyarrow file", b["_ARG_NAMES"], sel, None),
        n.before.from_uri: ("a pyarrow file", b["_ARG_NAMES"], None, None),
        n.before.os_file: ("a pyarrow file", b["_ARG_NAMES"], None, None),
        n.before.pd_read_csv: ("a pandas read", b["_ARG_NAMES"], None, None),
    }
    for fn, want in expected.items():
        assert by_fn[id(fn)] == want, fn
    assert [e[0] for e in n.held if e[5] is not None] == [n.before.table_init]   # only DeltaTable takes str() of anything
    with pytest.raises(PermissionError, match=OUTSIDE.format("x")):
        check(str(n.out), "x")
    assert check(str(n.work / "a"), "x") is None


def test_the_query_builders_own_functions_are_held_with_no_path_check(b, delta, tmp_path, monkeypatch):
    class DeltaTable:
        def __init__(self, table_uri):
            pass

    monkeypatch.setattr(delta.top, "write_deltalake", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(delta.top, "DeltaTable", DeltaTable, raising=False)
    monkeypatch.setattr(importlib, "import_module",
                        lambda name: delta.top if name == "deltalake" else (_ for _ in ()).throw(ImportError(name)))
    stand_in(b, [], {"deltalake": delta.top, "deltalake.query": delta.query})
    held, duck, _locked = b["_wrap_native"](str(tmp_path))
    assert duck is None and len(held) == 5
    assert [e[1].__name__ for e in held[:2]] == ["check", "check"]
    assert [e[1:] for e in held[2:]] == [(None, None, b["_ARG_NAMES"], None, None)] * 3


def test_a_delta_table_is_named_in_plain_text_by_any_route(native, b):
    n = native

    class Named:
        def __str__(self):
            return str(n.out)

    message = r"^An Academy exercise names a Delta table in plain text\.$"
    count = len(n.log)
    for call in (lambda: n.dl.DeltaTable(Named()), lambda: n.dl.DeltaTable(table_uri=Named())):
        with pytest.raises(PermissionError, match=message):
            call()
    index = fns(n.held).index(n.before.table_init)
    table = object.__new__(n.dl.DeltaTable)
    for args, kwargs, match in (((table, Named()), {}, message), ((table,), {"table_uri": Named()}, message),
                                ((table, Text("t")), {}, PLAIN_TEXT), ((table,), {"table_uri": Text("t")}, PLAIN_TEXT)):
        box = []
        n.audit("academy.library.call", index, args, kwargs, box)
        assert len(box) == 1 and box[0][0] and re.search(match, str(box[0][1]))
    with pytest.raises(PermissionError, match=OUTSIDE.format("a Delta table")):
        n.dl.DeltaTable(_hidden(str)(str(n.out)))   # made plain text, then checked
    assert len(n.log) == count
    n.dl.DeltaTable(PurePosixPath("t"))
    assert n.log[-1] == ("DeltaTable", "t") and type(n.log[-1][1]) is str


def test_the_event_raised_by_any_code_gets_the_same_check(native):
    n = native
    index = fns(n.held).index(n.before.read_csv)
    count = len(n.log)
    keyed = type("Keyed", (), {Key("__fspath__"): lambda self: str(n.out)})()
    for args, kwargs, match in (((str(n.out),), {}, OUTSIDE.format("a Polars read")),
                                ((), {"source": str(n.out)}, OUTSIDE.format("a Polars read")),
                                ((_hidden(str)(str(n.out)),), {}, PLAIN_TEXT), ((keyed,), {}, PLAIN_TEXT),
                                ((Text("a"),), {}, PLAIN_TEXT), (("a",), {"storage_options": {"k": 1}}, "remote storage")):
        box = []
        n.audit("academy.library.call", index, args, kwargs, box)
        assert len(box) == 1 and box[0][0] and type(box[0][1]) is PermissionError
        assert re.search(match, str(box[0][1])), box
    assert len(n.log) == count
    with pytest.raises(PermissionError, match=OUTSIDE.format("a Polars read")):
        n.pl.read_csv(_hidden(str)(str(n.out)))   # the wrapper makes it plain text; the hook checks it
    assert len(n.log) == count


def test_duckdb_is_locked_to_the_workspace(native):
    assert locked_settings(native.default.ran, str(native.work).replace("'", "''"))
    assert native.duck is not None and native.duck[3] == str(native.work)
    with pytest.raises(PermissionError, match=OUTSIDE.format("a DuckDB database")):
        native.db.connect(str(native.out / "x.duckdb"))


def test_main_on_windows_a_shared_handle_of_1_is_a_handle(main_env):
    run, rec = main_env
    run("win32", job_handle=1, appcontainer=True)
    assert rec.win.calls[:2] == [("in_job", -1, 1), ("close", 1)] and len(rec.ran) == 1


# --------------------------------------------------------------------------- the first hook's own helpers

def kept(fn):
    """A function's default arguments, by name."""
    code = fn.__code__
    names = code.co_varnames[:code.co_argcount]
    return dict(zip(names[len(names) - len(fn.__defaults__ or ()):], fn.__defaults__ or (), strict=True))


class Spelled:
    """A path object: its own __fspath__ answers, and every call is counted."""

    def __init__(self, path):
        self.path, self.asked = path, 0

    def __fspath__(self):
        self.asked += 1
        CALLED.append("Spelled.__fspath__")
        return self.path


@pytest.fixture
def first(b, places, monkeypatch):
    """The first hook over ``places``, run from the workspace; reads are allowed under places.reads."""
    monkeypatch.chdir(places.work)
    return hook(b, places.work, reads=[places.reads], denied=[places.app])


def test_the_hooks_text_takes_only_str_and_bytes_and_their_subclasses_by_their_characters(first, called):
    text = kept(first)["_text"]
    assert text("a/b") == "a/b" and type(text(Text("a/b"))) is str and text(Text("a/b")) == "a/b"
    assert text(b"a/b") == "a/b" and text(Bytes(b"a/b")) == "a/b"
    if WIN:   # Windows decodes a path strictly (surrogatepass), as os.fsdecode does there
        with pytest.raises(UnicodeDecodeError):
            text(b"a\xff")
    else:
        assert text(b"a\xff") == "a\udcff"   # undecodable bytes kept, as os.fsdecode keeps them
    assert called == []
    path = Spelled("x")
    for value in (path, PurePosixPath("x"), 3, None, ["x"]):
        with pytest.raises(TypeError):
            text(value)
    assert path.asked == 0


def test_the_hooks_text_keeps_the_encoding_it_was_made_with(first, monkeypatch):
    text = kept(first)["_text"]
    errors = "surrogatepass" if WIN else "surrogateescape"
    assert kept(text)["_enc"] == sys.getfilesystemencoding() and kept(text)["_errors"] == errors
    monkeypatch.setattr(sys, "getfilesystemencoding", lambda: "latin-1")
    assert text("é".encode()) == "é"


def test_under_takes_a_root_itself_and_what_is_below_it_only(first):
    under = kept(first)["_under"]

    def p(path):   # the hook compares paths with the platform's separator
        return path.replace("/", os.sep)
    assert under(p("/r"), (p("/r"),)) and under(p("/r/x"), (p("/q"), p("/r"))) and under(p("/r/x"), (p("/r/"),))
    assert not under(p("/r2"), (p("/r"),)) and not under(p("/"), (p("/r"),)) and not under(p("/r"), ())
    assert under(p("/x"), (p("/"),))


def test_named_takes_an_event_or_a_family_that_ends_with_a_dot(first):
    named = kept(first)["_named"]
    assert named("os.remove", ("os.x", "os.remove")) and named("shutil.copyfile", ("shutil.",))
    assert not named("os.removex", ("os.remove",)) and not named("os.remove", ("os.rem",))
    assert not named("shutilx", ("shutil.",)) and not named("os.remove", ())


def test_climbs_finds_a_dotdot_in_a_relative_path_only(first):
    climbs = kept(first)["_climbs"]
    for path in ("..", "../x", "a/../b", "a/..", "a\\..\\b", "./.."):
        assert climbs(path), path
    for path in ("/a/../b", "a/b", "..a", "a..", "a/...", "", ".", "a/.b"):
        assert not climbs(path), path


def test_climbs_on_windows_takes_a_path_from_a_drives_root_as_whole(b, places):
    climbs = kept(hook(b, places.work, platform="win32"))["_climbs"]
    for path in ("C:\\a\\..\\b", "c:/a/../b", "\\a\\..\\b", "/a/../b"):
        assert not climbs(path), path
    for path in ("C:a\\..\\b", "a\\..\\b", "..", "a/../b"):   # C:name is under that drive's current folder
        assert climbs(path), path


def test_the_hook_takes_its_folder_handle_table_as_it_was_made(first):
    assert kept(first)["_at"] == {
        "os.remove": ((0, 1),), "os.rmdir": ((0, 1),), "os.mkdir": ((0, 2),), "os.chmod": ((0, 2),),
        "os.chown": ((0, 3),), "os.utime": ((0, 3),), "os.mkfifo": ((0, 2),), "os.mknod": ((0, 3),),
        "os.rename": ((0, 2), (1, 3)), "os.replace": ((0, 2), (1, 3))}


HANDLE = r"^An Academy exercise changes files by a path without '\.\.' here\.$"
CHANGE = r"^An Academy exercise can change files only in its own folder\.$"


@pytest.mark.parametrize("event, at_path, at_fd", [
    ("os.remove", 0, 1), ("os.rmdir", 0, 1), ("os.mkdir", 0, 2), ("os.chmod", 0, 2), ("os.chown", 0, 3),
    ("os.utime", 0, 3), ("os.mkfifo", 0, 2), ("os.mknod", 0, 3),
    ("os.rename", 0, 2), ("os.rename", 1, 3), ("os.replace", 0, 2), ("os.replace", 1, 3)])
def test_a_name_with_a_dotdot_given_with_a_folder_handle_is_refused(first, event, at_path, at_fd, called):
    def args(path, fd):
        out = [-1] * (at_fd + 1)
        out[0] = out[1] = "plain"   # a name in the current folder
        out[at_path], out[at_fd] = path, fd
        return tuple(out)
    for path in ("sub/../x", b"sub/../x", Text("sub/../x"), Bytes(b"sub/../x"), "../x"):
        for fd in (3, 0):
            with pytest.raises(PermissionError, match=HANDLE):
                first(event, args(path, fd))
    assert first(event, args("sub/../x", -1)) is None   # no handle: whole under the current folder, inside
    assert first(event, args("sub/../x", True)) is None   # not a handle
    assert first(event, args("sub/x", 3)) is None
    assert first(event, args(os.path.join(os.getcwd(), "x"), 3)) is None   # a whole path doesn't use the handle
    with pytest.raises(PermissionError, match=CHANGE):
        first(event, args("../x", -1))
    assert called == []


def test_a_folder_handle_is_looked_for_only_where_the_event_has_one(first):
    assert first("os.chown", ("sub/../x", 0, 0)) is None   # no handle argument
    assert first("os.remove", ("sub/../x",)) is None
    assert first("os.truncate", ("sub/../x", 3)) is None   # no handle in this event
    assert first("os.rename", ("a", "b", -1, -1)) is None
    path = Spelled("sub/../x")
    assert first("os.remove", (path, 3)) is None and path.asked == 0   # not a path: os.remove gives text


OPENS = r"^An Academy exercise opens files by a path without '\.\.' here\.$"
FOLDERS = r"^An Academy exercise can open folders only in its own folder\.$"


def test_os_open_of_a_name_with_a_dotdot_is_refused_even_inside(first, places):
    (places.work / "sub").mkdir()
    for path in ("sub/../x", b"sub/../x", Text("sub/../x"), Bytes(b"sub/../x"), "sub/..", ".."):
        with pytest.raises(PermissionError, match=OPENS):
            first("open", (path, None, os.O_RDONLY))
    assert first("open", ("sub/../x", "r", os.O_RDONLY)) is None   # Python's open, which has no handle
    assert first("open", ("sub/x", None, os.O_RDONLY)) is None
    assert first("open", (str(places.work / "sub" / ".." / "x"), None, os.O_RDONLY)) is None


def test_os_open_of_a_folder_outside_its_own_is_refused(first, places, monkeypatch):
    (places.reads / "pkg").mkdir()
    (places.reads / "f.py").write_text("")
    (places.work / "sub").mkdir()
    (places.work / "out").symlink_to(places.reads, target_is_directory=True)
    for path in (str(places.reads), str(places.reads / "pkg"), "out", str(places.reads).encode()):
        with pytest.raises(PermissionError, match=FOLDERS):
            first("open", (path, None, os.O_RDONLY))
    assert first("open", (str(places.reads), "r", 0)) is None   # Python's open of a folder fails by itself
    assert first("open", (str(places.reads / "f.py"), None, os.O_RDONLY)) is None
    assert first("open", (str(places.reads / "gone"), None, os.O_RDONLY)) is None
    assert first("open", ("sub", None, os.O_RDONLY)) is None and first("open", (".", None, os.O_RDONLY)) is None
    with monkeypatch.context() as m, pytest.raises(PermissionError, match=FOLDERS):
        m.setattr(os, "stat", lambda *a, **k: SimpleNamespace(st_mode=FILE))
        first("open", (str(places.reads), None, os.O_RDONLY))   # os.stat as it was when the hook was made


def test_os_open_of_what_cant_be_looked_at_is_not_a_folder(b, places, monkeypatch):
    seen = []

    def stat(p):
        seen.append(p)
        raise PermissionError("denied")
    monkeypatch.chdir(places.work)
    with monkeypatch.context() as m:   # only while the hook is made: it keeps the os.stat it finds then
        m.setattr(os, "stat", stat)
        h = hook(b, places.work, reads=[places.reads])
    assert h("open", (str(places.reads), None, os.O_RDONLY)) is None
    assert [os.path.normcase(p) for p in seen] == [os.path.normcase(str(places.reads))]
    assert h("open", (str(places.work), None, os.O_RDONLY)) is None and len(seen) == 1   # its own: not looked at
    with pytest.raises(PermissionError, match="read only its own folder"):
        h("open", (str(places.other), None, os.O_RDONLY))


WRITE_ONLY = r"^An Academy exercise can write only in its own folder\.$"


def test_the_open_check_reads_the_mode_and_flags_as_given(first, places):
    target = str(places.reads / "x")

    class Flags(int):
        def __and__(self, other):
            CALLED.append("Flags.__and__")
            return 0
    for mode, flags in ((5, 0), (object(), 0), ("r", Flags(0)), ("r", True), ("r", "0"), ("r", 0.0), (None, Flags(0))):
        with pytest.raises(PermissionError, match=WRITE_ONLY):
            first("open", (target, mode, flags))
    for mode in ("r", "rb", b"r", Text("r"), Bytes(b"rb"), None):
        assert first("open", (target, mode, None)) is None and first("open", (target, mode, 0)) is None
    assert first("open", (None, "w", 0)) is None and first("open", (7, "w", os.O_WRONLY)) is None


def test_the_open_check_uses_the_flags_it_was_made_with(first, places, monkeypatch):
    target = str(places.reads / "x")
    names = ("O_WRONLY", "O_RDWR", "O_CREAT", "O_APPEND", "O_TRUNC")
    flags = [getattr(os, name) for name in names]   # this platform's values, as the hook took them
    reading = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)   # not a write
    for name in names:
        monkeypatch.setattr(os, name, 0)
    for flag in flags:
        with pytest.raises(PermissionError, match=WRITE_ONLY):
            first("open", (target, None, flag))
    assert first("open", (target, None, reading)) is None


def test_the_open_check_takes_no_path_object(first, called):
    path = Spelled("x")
    with pytest.raises(TypeError):
        first("open", (path, "r", 0))
    assert path.asked == 0 and called == []


def test_the_write_and_list_checks_try_every_argument_as_a_path(first, places, called):
    other = str(places.other / "x")
    for args in ((other,), (3, other), (None, 7, other), ("a", other), (Spelled(other), other)):
        with pytest.raises(PermissionError, match=CHANGE):
            first("shutil.copyfile", args)
    for args in ((Spelled(other), "a"), (3, None, b"a", Text("a")), (1.5, ["/"], {"/": 1})):
        assert first("shutil.copyfile", args) is None
    with pytest.raises(PermissionError, match="can't look in the app's folders"):
        first("os.walk", (Spelled("x"), 3, str(places.app)))
    assert first("os.walk", (str(places.other), Spelled(str(places.app)))) is None
    assert called == []


def test_the_import_check_of_a_blocked_package_and_of_duckdb(b, places):
    site = str(places.reads)
    first_only = hook(b, places.work, reads=[places.reads])
    assert first_only("import", ("duckdb", None, None, None, None)) is None   # no DuckDB lock: nothing to keep
    assert first_only("import", ("_duckdb", site + "/_duckdb.so", None, None, None)) is None
    with pytest.raises(PermissionError, match=r"^msal\.x isn't available in an Academy exercise\.$"):
        first_only("import", (Text("msal.x"), None, None, None, None))
    duck = (lambda **k: None, (), (), str(places.work), lambda *a: None)
    h = installed(b, places.work, duck=duck, reads=[places.reads])[0]
    for name, file in (("duckdb", None), ("_duckdb", None), ("pkg._duckdb", None), ("pkg._duckdb.x", None),
                       ("mine", site + "/_duckdb.cpython-313-x86_64-linux-gnu.so"), ("mine", "C:\\site\\_duckdb.pyd"),
                       ("mine", (site + "/_duckdb.so").encode()), (Text("duckdb"), None)):
        with pytest.raises(PermissionError, match=r"^An Academy exercise uses the duckdb module it starts with\.$"):
            h("import", (name, file, None, None, None))
    for name, file in (("duckdbx", None), ("pkg.duckdb_x", None), ("mine", site + "/_duckdb/x.py"),
                       ("mine", site + "/my_duckdb.so"), ("duckdb.x", None), ("json", site + "/json/__init__.py")):
        assert h("import", (name, file, None, None, None)) is None


NATIVE_HOME = r"^An Academy exercise loads native modules only from the Python install\.$"


def test_native_code_loads_only_from_the_python_install(b, places, monkeypatch):
    monkeypatch.chdir(places.work)
    (places.reads / "pkg").mkdir()
    (places.reads / "pkg" / "_m.so").write_bytes(b"")
    (places.work / "_m.so").write_bytes(b"")
    (places.work / "in").symlink_to(places.reads / "pkg")
    (places.reads / "into").symlink_to(places.work)
    h = hook(b, places.work, reads=[places.reads])
    for file in (str(places.reads / "pkg" / "_m.so"), (str(places.reads / "pkg" / "_m.so")).encode(), "in/_m.so",
                 Text(str(places.reads / "pkg" / "_m.so"))):
        assert h("import", ("pkg._m", file, None, None, None)) is None
    for file in (str(places.work / "_m.so"), "_m.so", str(places.other / "_m.so"), str(places.reads) + "2/_m.so",
                 str(places.reads / "into" / "_m.so"), b"_m.so"):
        with pytest.raises(PermissionError, match=NATIVE_HOME):
            h("import", ("pkg._m", file, None, None, None))
    assert h("import", ("pkg._m", None, None, None, None)) is None   # not a native module's file
    around = hook(b, places.work, reads=[places.work.parent])   # the workspace inside a read root
    with pytest.raises(PermissionError, match=NATIVE_HOME):
        around("import", ("pkg._m", str(places.work / "_m.so"), None, None, None))


def test_a_native_module_whose_names_were_replaced_cant_be_imported_again(b, places, monkeypatch):
    monkeypatch.chdir(places.work)
    (places.reads / "pkg").mkdir()
    native_file = places.reads / "pkg" / "_native.so"
    native_file.write_bytes(b"")
    (places.reads / "pkg" / "other.so").write_bytes(b"")
    (places.reads / "link.so").symlink_to(native_file)
    h = installed(b, places.work, reads=[places.reads], locked=(("pkg._native", "pkg.lib"), (str(native_file),)))[0]
    for name, shown in (("pkg._native", "pkg._native"), ("pkg.lib", "pkg.lib"), (Text("pkg.lib"), "pkg.lib")):
        with pytest.raises(PermissionError, match=rf"^An Academy exercise uses the {shown} module it starts with\.$"):
            h("import", (name, None, None, None, None))
    for file in (str(native_file), str(places.reads / "link.so"), str(native_file).encode()):
        with pytest.raises(PermissionError, match=r"^An Academy exercise uses the native modules it starts with\.$"):
            h("import", ("mine", file, None, None, None))
    for name, file in (("pkg._nativex", None), ("pkg", None), ("pkg.lib2", None), ("mine", str(places.reads / "pkg" / "other.so"))):
        assert h("import", (name, file, None, None, None)) is None


def test_the_first_hook_uses_none_of_the_names_it_would_look_up_when_it_runs(first, places, b, monkeypatch, called):
    def outcome(event, args):
        try:
            return first(event, args)
        except PermissionError as exc:
            return str(exc)
    calls = [("open", (str(places.reads / "x"), "w", 0)), ("open", ("../../../other/x", "r", 0)),
             ("open", (str(places.reads), None, 0)), ("os.remove", (b"a/../x", 3)),
             ("os.remove", (str(places.other / "x"), -1)), ("open", ("x", "w", os.O_WRONLY)), ("os.remove", ("x", -1))]
    before = [outcome(*c) for c in calls]
    with monkeypatch.context() as m:   # put back before anything is reported
        for name in ("len", "type", "str", "int", "tuple", "isinstance", "any", "all", "map", "iter", "dict", "id",
                     "PermissionError", "OSError", "TypeError", "ValueError", "bytes", "frozenset"):
            m.setitem(b, name, None)   # the bootstrap's own globals
        for name in ("stat", "lstat", "readlink", "fspath"):
            m.setattr(os, name, None)
        m.setattr(os, "getcwd", lambda: "/")
        for name in ("O_WRONLY", "O_RDWR", "O_CREAT", "O_APPEND", "O_TRUNC"):
            m.setattr(os, name, 0)
        m.setattr(os.path, "realpath", lambda p, **k: str(places.work / "x"))
        m.setattr(os.path, "normcase", lambda p: str(places.work / "x"))
        m.setattr(os, "fsdecode", lambda p: str(places.work / "x"))
        after = [outcome(*c) for c in calls]
    assert after == before
    assert [bool(re.match(rx, o or "")) for rx, o in zip(
        (WRITE_ONLY, "^An Academy exercise can read only its own folder", FOLDERS, HANDLE, CHANGE), before[:5], strict=True)] == [True] * 5
    assert before[5:] == [None, None] and called == []


# --------------------------------------------------------------------------- _path_parts, _home_parts and _real_path

class Reparse:
    """os.lstat on Windows, stood in for: ``entries`` maps a path to (attributes, reparse tag, target)
    or "dir"; anything else isn't there. readlink answers a reparse point's target."""

    def __init__(self, entries):
        self.entries, self.read = entries, []

    def lstat(self, path):
        e = self.entries.get(path)
        if e is None:
            raise FileNotFoundError(path)
        if e == "dir":
            return SimpleNamespace(st_mode=DIR, st_file_attributes=0x10, st_reparse_tag=0)
        return SimpleNamespace(st_mode=FILE, st_file_attributes=e[0], st_reparse_tag=e[1])

    def readlink(self, path):
        self.read.append(path)
        return self.entries[path][2]


def test_a_reparse_point_that_names_no_other_path_is_the_file_it_is_when_asked(b):
    disk = Reparse({"c:\\w\\cloud": (0x400, 0x9000001A, "c:\\elsewhere"),   # a cloud file: no name-surrogate bit
                    "c:\\w\\link": (0x400, 0xA000000C, "c:\\w\\d"),   # a symbolic link
                    "c:\\w\\junction": (0x400, 0xA0000003, "c:\\w\\d"),
                    "c:\\w\\plain": (0x20, 0xA000000C, "c:\\elsewhere"), "c:\\w\\d": "dir"})
    some = b["_path_parts"](True, every_reparse_point=False)
    every = b["_path_parts"](True)
    base = ["c:", "w"]

    def parts(fn, value):
        return fn(value, base, base, disk.lstat, disk.readlink)
    assert parts(some, "cloud\\x") == ["c:", "w", "cloud", "x"] and disk.read == []
    assert parts(every, "cloud\\x") == ["c:", "elsewhere", "x"] and disk.read == ["c:\\w\\cloud"]
    for fn in (some, every):
        assert parts(fn, "link\\x") == ["c:", "w", "d", "x"] and parts(fn, "junction") == ["c:", "w", "d"]
        assert parts(fn, "plain\\x") == ["c:", "w", "plain", "x"]   # no reparse attribute: a tag means nothing
    assert disk.read == ["c:\\w\\cloud", "c:\\w\\link", "c:\\w\\junction"] * 1 + ["c:\\w\\link", "c:\\w\\junction"]
    assert kept(some)["_all"] is False and kept(every)["_all"] is True


def test_path_parts_looks_only_below_the_trusted_folders(b):
    disk = Disk({"/w/ws/a": "dir", "/w/x": "dir", "/w/ws2": "dir"})
    parts = b["_path_parts"](False)
    trusted = ["", "w", "ws"]
    assert parts("/w/ws/a/f", ["", "q"], trusted, disk.lstat, disk.readlink) == ["", "w", "ws", "a", "f"]
    assert disk.stated() == ["/w/ws/a", "/w/ws/a/f"]
    assert parts("/w/x", ["", "q"], trusted, disk.lstat, disk.readlink) == ["", "w", "x"]
    assert disk.stated()[2:] == ["/w/x"]   # "w" is trusted, "x" isn't
    assert parts("/w/ws2", ["", "q"], trusted, disk.lstat, disk.readlink) == ["", "w", "ws2"]
    assert parts("f", ["", "q"], [], disk.lstat, disk.readlink) == ["", "q", "f"]
    assert disk.stated()[3:] == ["/w/ws2", "/q"]   # under the base; /q isn't there, so nothing below it is looked at
    assert parts("/", ["", "q"], [], disk.lstat, disk.readlink) == [""]
    assert parts("/..", ["", "q"], [], disk.lstat, disk.readlink) == [""]


def test_path_parts_refuses_a_target_that_isnt_text_and_more_than_forty_links(b):
    parts = b["_path_parts"](False)
    disk = Disk({"/l": "/l"})
    with pytest.raises(PermissionError, match=r"^An Academy exercise can't use that path\.$") as err:
        parts("/l", [""], [], disk.lstat, disk.readlink)
    assert err.value.__cause__ is None and err.value.__suppress_context__ is False
    assert sum(c == "readlink" for c, _ in disk.calls) == 40
    with pytest.raises(PermissionError, match="can't use that path"):
        parts("/l", [""], [], disk.lstat, lambda p: Text("/x"))


def test_home_parts_gives_the_parts_path_parts_compares(b):
    home = b["_home_parts"]
    assert home("/", False) == [""] and home("/a//b/", False) == ["", "a", "b"] and home("/A", False) == ["", "A"]
    assert home("C:\\Users\\W\\", True) == ["c:", "users", "w"] and home("D:/a/B", True) == ["d:", "a", "b"]
    assert home("D:\\", True) == ["d:"]


def test_real_path_follows_links_under_the_current_folder(b, tmp_path, monkeypatch):
    (tmp_path / "d").mkdir()
    (tmp_path / "l").symlink_to(tmp_path / "d", target_is_directory=True)
    real = b["_real_path"](WIN)   # the real disk, so this platform's rules (lowercase on Windows)
    monkeypatch.chdir(tmp_path)
    home = tmp_path.resolve()
    root = os.path.abspath(os.sep)   # "/", or the current drive's root on Windows
    assert real("l/x") == N(str(home / "d" / "x")) and real(root) == N(root)
    assert real(str(tmp_path / "l")) == N(str(home / "d"))
    assert real("l/../x") == N(str(home / "x"))   # POSIX follows l first, Windows takes ".." out first: the same here
    d = N(str(home / "d"))
    with monkeypatch.context() as m:
        m.setattr(os, "getcwd", lambda: "/elsewhere")
        m.setattr(os, "lstat", None)
        got = real("l")
    assert got == d   # what it was made with
    assert kept(kept(real)["_follow"])["_all"] is False


def test_real_path_on_windows_joins_lowercase_parts_with_one_separator(b):
    real = b["_real_path"](True)
    seen = []

    def follow(value, base, trusted):
        seen.append((value, base, trusted))
        return ["c:", "users", "w", "x"] if value != "c:\\" else ["c:"]
    assert real("x", follow, lambda: "C:\\Users\\W") == "c:\\users\\w\\x"
    assert seen == [("x", ["c:", "users", "w"], [])]
    assert real("c:\\", follow, lambda: "C:\\") == "c:\\"


# --------------------------------------------------------------------------- the library hook after a refusal

def test_after_a_refused_check_the_library_hook_lets_go_of_the_original_first(b):
    frames, seen_by_bare = [], []

    def lib(*a):
        return "not called"

    def check(path, what):
        frames.append(sys._getframe(1))   # the library hook's own frame
        raise PermissionError("outside the folder")

    def bare(exc):
        seen_by_bare.append(dict(sys._getframe(1).f_locals))
        return exc
    b["_bare_error"] = bare
    h = library_hook(b, (entry(lib, check, "a thing"), entry(lambda: None)))
    failed, error = answer(h, ("a",))
    assert failed and str(error) == "outside the folder"
    (held,) = seen_by_bare
    assert held["entry"] is None and held["_o"] is None
    (frame,) = frames
    left = dict(frame.f_locals)
    assert left["entry"] is None and left["_o"] is None
    for value in (*held.values(), *left.values()):
        assert value is not lib and not (type(value) is tuple and lib in value)


@pytest.mark.parametrize(("version", "threads"), [("2.0.0", True), ("1.5.6", False), (None, False)])
def test_duckdb_2_connections_get_one_io_thread(b, version, threads):
    """DuckDB 2.0 starts 16 I/O threads a connection, about 150 MB of stacks the memory limit counts (WR-179)."""
    default = Con()
    db, opened = _db(lambda: default)
    replaced = []
    if version:
        db.__version__ = version
        db.set_default_connection = replaced.append
    lock(b, db, os.path.abspath(os.path.join(os.sep, "w", "it's")), lambda fn, what: fn)
    # on DuckDB 2 the default connection is one the bootstrap opened with one I/O thread
    assert len(replaced) == threads and all(opened[0][1][1]["async_threads"] == 1 for _ in replaced)
    db.connect(":memory:", config={"threads": 2})
    config = opened[-1][1][1]
    assert ("SET async_threads = 1" in default.ran) is threads and ("async_threads" in config) is threads
    assert (config.get("async_threads") == 1) is threads and default.ran[-1] == "SET lock_configuration = true"


# --------------------------------------------------------------------------- native modules: deltalake, pyarrow, plugins

def test_swap_everywhere_replaces_the_original_in_every_module_of_the_packages(b):
    original, other, stand = (lambda: 1), (lambda: 2), (lambda: 3)

    class Frozen(types.ModuleType):
        def __setattr__(self, name, value):
            raise AttributeError(name)
    frozen = Frozen("pkg.frozen")
    vars(frozen)["f"] = original
    mods = {"pkg": _mod("pkg", f=original, g=other), "pkg._native": _mod("pkg._native", f=original, h=original),
            "pkgx": _mod("pkgx", f=original), "other.pkg": _mod("other.pkg", f=original), "pkg.gone": None,
            "pkg.frozen": frozen, "two": _mod("two", f=original)}
    stand_in(b, [], mods)
    b["_swap_everywhere"](("pkg", "two"), [(original, stand)])
    assert mods["pkg"].f is stand and mods["pkg"].g is other
    assert mods["pkg._native"].f is stand and mods["pkg._native"].h is stand and mods["two"].f is stand
    assert mods["pkgx"].f is original and mods["other.pkg"].f is original and frozen.f is original


def test_by_position_hands_every_argument_by_position_with_defaults(b):
    seen = []
    hooks = [lambda event, args: event == b["_CALL_EVENT"] and (seen.append(args[:3]), args[3].append((False, "ran")))]
    stand_in(b, hooks)

    def native(table_uri, data, mode="error", storage_options=None):
        """Native help."""
    call = b["_by_position"](native, 4)
    assert call("t", 1) == "ran" and call("t", data=2, storage_options={}) == "ran"
    assert call(PurePosixPath("t"), 3, "append") == "ran"
    assert seen == [(4, ("t", 1, "error", None), {}), (4, ("t", 2, "error", {}), {}), (4, ("t", 3, "append", None), {})]
    with pytest.raises(TypeError):
        call("t")
    assert call.__name__ == "native" and call.__doc__ == "Native help." and holds_none_of(call, [native])


def test_a_native_entry_checks_its_path_and_storage_options_then_calls_by_position(b):
    ran, checked = [], []
    run = b["_native_entry"](lambda *a: ran.append(a) or "done", 4, 1, (2, 3), "a thing", _recording_check(checked))
    assert run("x", "in", None, {}) == "done" and ran == [("x", "in", None, {})] and checked == [("in", "a thing")]
    with pytest.raises(PermissionError, match="outside the folder"):
        run("x", "outside", None, None)
    for options in ({"k": "v"}, [], "", 0, False, Pair(())):
        with pytest.raises(PermissionError, match=r"^An Academy exercise can't use remote storage options\.$"):
            run("x", "in", None, options)
        with pytest.raises(PermissionError, match="remote storage options"):
            run("x", "in", options, None)
    for path in (b"in", Text("in"), None, PurePosixPath("in")):
        with pytest.raises(PermissionError, match=r"^An Academy exercise names a thing in plain text\.$"):
            run("x", path, None, None)
    for args in (("x", "in", None), ("x", "in", None, None, None)):
        with pytest.raises(PermissionError, match=r"^An Academy exercise can't call that\.$"):
            run(*args)
    assert len(ran) == 1
    before = len(checked)
    unchecked = b["_native_entry"](lambda *a: "done", 1, None, (), "a thing", _recording_check(checked))
    assert unchecked(b"anything") == "done" and len(checked) == before


class _Raw:
    """deltalake's RawDeltaTable, stood in for."""
    made = []

    def __init__(self, table_uri, version=None, storage_options=None):
        _Raw.made.append((table_uri, version, storage_options))
        self.uri = table_uri

    @staticmethod
    def is_deltatable(table_uri, storage_options=None):
        return ("is", table_uri)

    @staticmethod
    def get_table_uri_from_data_catalog(data_catalog, database_name, table_name):
        return "catalog"


class _Handler:
    def __init__(self, table_uri, options=None, known_sizes=None):
        self.root = ("root", table_uri, known_sizes)

    @classmethod
    def from_table(cls, table, options=None, known_sizes=None):
        h = cls.__new__(cls)
        h.root = ("table", table.uri, known_sizes)
        return h


def _delta_native(log):
    def write_to_deltalake(table_uri, data, batch_schema, mode, schema_mode=None, partition_by=None, predicate=None,
                           target_file_size=None, name=None, description=None, configuration=None,
                           storage_options=None, writer_properties=None, commit_properties=None,
                           post_commithook_properties=None):
        log.append(("write", table_uri, data, mode, storage_options))
        return "written"

    def create_deltalake(table_uri, schema, partition_by, mode, raise_if_key_not_exists, name=None, description=None,
                         configuration=None, storage_options=None, commit_properties=None,
                         post_commithook_properties=None):
        log.append(("create", table_uri, schema))

    def convert_to_deltalake(uri, partition_schema=None, partition_strategy=None, name=None, description=None,
                             configuration=None, storage_options=None, collect_stats=True, commit_properties=None,
                             post_commithook_properties=None):
        log.append(("convert", uri, storage_options))

    def create_table_with_add_actions(table_uri, schema, add_actions, mode, partition_by, name=None, description=None,
                                      configuration=None, storage_options=None, commit_properties=None,
                                      post_commithook_properties=None):
        log.append(("actions", table_uri, add_actions))

    return dict(write_to_deltalake=write_to_deltalake, create_deltalake=create_deltalake,
                convert_to_deltalake=convert_to_deltalake, create_table_with_add_actions=create_table_with_add_actions,
                init_tracing=_rec(log, "init_tracing"), shutdown_tracing=_rec(log, "shutdown_tracing"),
                rust_core_version=_rec(log, "rust_core_version"), RawDeltaTable=_Raw, DeltaFileSystemHandler=_Handler)


@pytest.fixture
def dl_native(b, monkeypatch):
    """_lock_deltalake over a stand-in deltalake._internal (and the deltalake modules that imported its
    names), with the library hook built from what it held; the check records and refuses "outside"."""
    log, checked = [], []
    _Raw.made.clear()
    names = _delta_native(log)
    internal = _mod("deltalake._internal", **names)
    mods = {"deltalake._internal": internal,
            "deltalake.table": _mod("deltalake.table", RawDeltaTable=_Raw, _create_deltalake=names["create_deltalake"]),
            "deltalake.writer.writer": _mod("deltalake.writer.writer", write_deltalake_rust=names["write_to_deltalake"]),
            "deltalake.fs._base_handler": _mod("deltalake.fs._base_handler", DeltaFileSystemHandler=_Handler, RawDeltaTable=_Raw),
            "deltalakex": _mod("deltalakex", RawDeltaTable=_Raw)}
    imported = []
    monkeypatch.setattr(importlib, "import_module", lambda name: imported.append(name) or (_ for _ in ()).throw(ImportError(name)))
    hooks = []
    stand_in(b, hooks, mods)
    kept, held = holder(b, _recording_check(checked))
    locked = b["_lock_deltalake"](held, _recording_check(checked))
    hooks.append(library_hook(b, kept))
    return SimpleNamespace(log=log, checked=checked, mods=mods, internal=internal, kept=kept, held=held, locked=locked,
                           imported=imported, names=names)


def test_deltalakes_native_names_get_stand_ins_in_every_deltalake_module(dl_native):
    n = dl_native
    assert n.locked == ("deltalake._internal",) and n.imported == ["deltalake.fs"]
    for name, original in n.names.items():
        if name != "rust_core_version":
            assert getattr(n.internal, name) is not original, name
    assert n.internal.rust_core_version is n.names["rust_core_version"]
    assert n.mods["deltalake.table"].RawDeltaTable is n.internal.RawDeltaTable
    assert n.mods["deltalake.table"]._create_deltalake is n.internal.create_deltalake
    assert n.mods["deltalake.writer.writer"].write_deltalake_rust is n.internal.write_to_deltalake
    assert n.mods["deltalake.fs._base_handler"].DeltaFileSystemHandler is n.internal.DeltaFileSystemHandler
    assert n.mods["deltalake.fs._base_handler"].RawDeltaTable is n.internal.RawDeltaTable
    assert n.mods["deltalakex"].RawDeltaTable is _Raw
    assert all(e[1] is None for e in n.kept)   # the bootstrap's own functions, which check themselves
    stand = n.internal.RawDeltaTable
    assert _Raw not in vars(stand).values() and _Raw not in stand.__mro__


def test_deltalakes_native_functions_check_their_path_and_storage_options(dl_native):
    n = dl_native
    i = n.internal
    assert i.write_to_deltalake("t", "data", "schema", "append") == "written"
    assert i.write_to_deltalake(table_uri=PurePosixPath("t2"), data="d", batch_schema="s", mode="overwrite",
                                storage_options={}) == "written"
    i.create_deltalake("c", "schema", [], "error", False)
    i.convert_to_deltalake("conv")
    i.create_table_with_add_actions("a", "schema", ["add"], "error", [])
    assert n.log == [("write", "t", "data", "append", None), ("write", "t2", "d", "overwrite", {}),
                     ("create", "c", "schema"), ("convert", "conv", None), ("actions", "a", ["add"])]
    assert [c[0] for c in n.checked] == ["t", "t2", "c", "conv", "a"]
    assert {c[1] for c in n.checked} == {"a Delta table"}
    calls = (lambda p, **k: i.write_to_deltalake(p, "d", "s", "append", **k),
             lambda p, **k: i.create_deltalake(p, "s", [], "error", False, **k),
             lambda p, **k: i.convert_to_deltalake(p, **k),
             lambda p, **k: i.create_table_with_add_actions(p, "s", [], "error", [], **k))
    for call in calls:
        with pytest.raises(PermissionError, match="outside the folder"):
            call("outside")
        with pytest.raises(PermissionError, match="remote storage options"):
            call("t", storage_options={"AWS_REGION": "x"})
        with pytest.raises(PermissionError, match="names a Delta table in plain text"):
            call(b"t")
    assert len(n.log) == 5
    for name in ("init_tracing", "shutdown_tracing"):
        with pytest.raises(PermissionError, match=rf"can't use deltalake\.{name}"):
            getattr(i, name)("http://collector")
    assert n.log[-1][0] != "init_tracing"


def test_deltalakes_raw_table_is_opened_through_the_check(dl_native):
    import datetime
    n = dl_native
    stand = n.internal.RawDeltaTable
    raw = stand("t")
    assert type(raw) is _Raw and _Raw.made == [("t", None, None)] and n.checked == [("t", "a Delta table")]
    for version in (3, "2024-01-01", datetime.datetime(2024, 1, 1)):
        assert type(stand("t", version=version, storage_options={})) is _Raw
    for version in (1.5, True, [1], b"1"):
        with pytest.raises(PermissionError, match="version as a number, text or a datetime"):
            stand("t", version)
    with pytest.raises(PermissionError, match="outside the folder"):
        stand("outside")
    with pytest.raises(PermissionError, match="remote storage options"):
        stand("t", None, {"k": "v"})
    with pytest.raises(PermissionError, match="names a Delta table in plain text"):
        stand(b"t")
    assert type(stand(Text("t"))) is _Raw and _Raw.made[-1][0].__class__ is str   # the hook passes plain text
    assert len(_Raw.made) == 5
    assert isinstance(raw, stand) and issubclass(_Raw, stand) and not isinstance("t", stand)
    assert stand.is_deltatable("t") == ("is", "t") and n.checked[-1] == ("t", "a Delta table")
    with pytest.raises(PermissionError, match="outside the folder"):
        stand.is_deltatable("outside")
    with pytest.raises(PermissionError, match="remote storage options"):
        stand.is_deltatable("t", {"k": "v"})
    with pytest.raises(PermissionError, match="can't use a data catalog"):
        stand.get_table_uri_from_data_catalog("unity", "db", "t")
    assert stand.__name__ == "RawDeltaTable" and stand.__doc__ == _Raw.__doc__


def test_deltalakes_file_handler_opens_only_a_checked_folder_or_table(dl_native):
    n = dl_native
    stand = n.internal.DeltaFileSystemHandler
    h = stand("t", known_sizes={"a": 1})
    assert type(h) is _Handler and h.root == ("root", "t", {"a": 1}) and n.checked == [("t", "a Delta table's folder")]
    with pytest.raises(PermissionError, match="outside the folder"):
        stand("outside")
    with pytest.raises(PermissionError, match="remote storage options"):
        stand("t", {"k": "v"})
    raw = n.internal.RawDeltaTable("tab")
    assert stand.from_table(raw, {}, {"f": 2}).root == ("table", "tab", {"f": 2})
    assert stand.from_table(raw).root == ("table", "tab", None)

    class Sub(_Raw):
        pass
    for table in (Sub("x"), "tab", SimpleNamespace(uri="tab")):
        with pytest.raises(PermissionError, match="from a deltalake.DeltaTable"):
            stand.from_table(table)
    with pytest.raises(PermissionError, match="remote storage options"):
        stand.from_table(raw, {"k": "v"})
    for sizes in ([], "x", 1):
        with pytest.raises(PermissionError, match=r"^An Academy exercise can't call that\.$"):
            stand.from_table(raw, None, sizes)
    assert isinstance(h, stand) and stand.__name__ == "DeltaFileSystemHandler"


def test_without_deltalakes_native_module_nothing_is_locked(b, monkeypatch):
    stand_in(b, [], {})
    kept, held = holder(b)
    assert b["_lock_deltalake"](held, lambda *a: None) == () and kept == []


def test_the_own_functions_keep_what_they_call_as_defaults(dl_native):
    n = dl_native
    for fn, *_ in n.kept:
        defaults = {**dict(zip(fn.__code__.co_varnames[-len(fn.__defaults__ or ()):], fn.__defaults__ or (), strict=False)),
                    **(fn.__kwdefaults__ or {})}
        assert defaults and all(not name.startswith("_") or True for name in defaults)
        assert fn.__closure__ is None, fn   # what it calls is in its defaults, not a closure cell


class _Native:
    """A native class stood in for: it opens a path when made, in open and in create."""
    opened = []

    def __new__(cls, *args, **kwargs):
        _Native.opened.append(("new", cls.__name__, args, kwargs))
        return super().__new__(cls)

    def __init__(self, source=None, *more, **kwargs):
        _Native.opened.append(("init", source, kwargs))

    def open(self, source, **kwargs):
        _Native.opened.append(("open", source, kwargs))
        return "opened"

    @classmethod
    def create(cls, path, size):
        _Native.opened.append(("create", cls.__name__, path, size))
        return "created"

    @staticmethod
    def helper():
        return "helper"


@pytest.fixture
def subclass_env(b):
    _Native.opened.clear()
    checked = []
    hooks = []
    stand_in(b, hooks)
    kept, held = holder(b, _recording_check(checked))
    hooks.append(lambda event, args: library_hook(b, kept)(event, args))
    return SimpleNamespace(b=b, kept=kept, held=held, checked=checked)


def test_a_checked_subclass_routes_the_methods_that_take_a_path(subclass_env):
    e = subclass_env
    stand = e.b["_checked_subclass"](_Native, "a pyarrow file", e.held, ("open",), ("create",))
    assert stand.__name__ == "_Native" and stand.__module__ == _Native.__module__ and stand.__doc__ == _Native.__doc__
    obj = stand()
    assert type(obj) is stand and obj.open("in.parquet", memory_map=True) == "opened"
    assert stand.create("in.mm", 10) == "created"
    assert _Native.opened[-2:] == [("open", "in.parquet", {"memory_map": True}), ("create", "_Native", "in.mm", 10)]
    assert [c[0] for c in e.checked] == ["in.parquet", "in.mm"]
    with pytest.raises(PermissionError, match="outside the folder"):
        obj.open("outside.parquet")
    with pytest.raises(PermissionError, match="outside the folder"):
        stand.create("outside.mm", 1)
    with pytest.raises(PermissionError, match="outside the folder"):
        obj.open(source="outside.parquet")
    assert stand.helper() == "helper" and stand.open.__name__ == "open" and stand.create.__name__ == "create"
    original = _Native()
    assert isinstance(original, stand) and issubclass(_Native, stand) and issubclass(stand, _Native)
    assert not isinstance(object(), stand)
    assert [e_[1] for e_ in e.kept] == [e.kept[0][1]] * 2 and e.kept[0][2] == "a pyarrow file"


def test_a_checked_subclass_routes_its_making(subclass_env):
    e = subclass_env
    made = e.b["_checked_subclass"](_Native, "a pyarrow file", e.held, new=True)
    _Native.opened.clear()
    obj = made("in.feather", use_threads=True)
    assert type(obj) is made
    assert _Native.opened == [("new", "_Native", ("in.feather",), {"use_threads": True})]   # __init__ left to the type
    assert e.checked == [("in.feather", "a pyarrow file")]
    with pytest.raises(PermissionError, match="outside the folder"):
        made("outside.feather")
    both = e.b["_checked_subclass"](_Native, "a pyarrow file", e.held, new=True, init=True)
    _Native.opened.clear()
    both("in.gz", compression="gzip")
    assert _Native.opened == [("new", "_Native", ("in.gz",), {"compression": "gzip"}),
                              ("init", "in.gz", {"compression": "gzip"})]
    assert e.checked[-2:] == [("in.gz", "a pyarrow file")] * 2
    started = e.b["_checked_subclass"](_Native, "a pyarrow file", e.held, init=True)
    _Native.opened.clear()
    started("in.csv")
    assert _Native.opened == [("new", "_Native", ("in.csv",), {}), ("init", "in.csv", {})]
    with pytest.raises(PermissionError, match="outside the folder"):
        started(source="outside.csv")


def test_a_class_that_cant_be_subclassed_gets_none(subclass_env):
    assert subclass_env.b["_checked_subclass"](bool, "a pyarrow file", subclass_env.held, new=True) is None


def test_a_refused_class_makes_nothing_and_answers_isinstance_for_the_original(b):
    stand = b["_refused_class"](_Native, "pyarrow's _Native")
    _Native.opened.clear()
    for call in (stand, lambda: stand("x"), stand.create, stand.helper):
        with pytest.raises(PermissionError, match=r"^An Academy exercise can't use pyarrow's _Native\.$"):
            call()
    assert _Native.opened == [] and stand.__name__ == "_Native" and stand.__doc__ == _Native.__doc__
    assert isinstance(_Native(), stand) and issubclass(_Native, stand) and not isinstance(1, stand)
    assert _Native not in stand.__mro__ and not hasattr(stand, "open")


def test_stand_in_meta_answers_for_the_original(b):
    meta = b["_stand_in_meta"](_Native)
    stand = meta("S", (), {})
    assert isinstance(_Native(), stand) and issubclass(_Native, stand) and not issubclass(int, stand)
    assert issubclass(b["_stand_in_meta"](_Native, type), type)


@pytest.fixture
def pa_native(b, monkeypatch):
    """_lock_pyarrow over stand-in pyarrow native modules."""
    log, checked = [], []
    _Native.opened.clear()

    def cls(name, module, base=_Native):
        c = type(name, (base,), {})
        c.__module__ = module
        return c
    lib = _mod("pyarrow.lib", MemoryMappedFile=cls("MemoryMappedFile", "pyarrow.lib"),
               CompressedInputStream=cls("CompressedInputStream", "pyarrow.lib"),
               _RecordBatchFileWriter=type("_RecordBatchFileWriter", (), {"_open": lambda self, sink, schema: "w"}),
               __file__="/site/pyarrow/lib.cpython-313-x86_64-linux-gnu.so")
    feather = _mod("pyarrow._feather", write_feather=_rec(log, "write_feather"), FeatherReader=cls("FeatherReader", "pyarrow._feather"),
                   __file__="/site/pyarrow/_feather.pyd")
    parquet = _mod("pyarrow._parquet", ParquetReader=cls("ParquetReader", "pyarrow._parquet"),
                   ParquetWriter=bool, __file__="/site/pyarrow/_parquet.so")

    class SubTreeFileSystem:
        @staticmethod
        def make():
            return "sub"
    SubTreeFileSystem.__module__ = "pyarrow._fs"
    remote = type("S3FileSystem", (), {"__module__": "pyarrow._s3fs"})
    local = type("LocalFileSystem", (), {"__module__": "pyarrow._fs"})
    mine = type("MyFileSystem", (), {"__module__": "learner"})
    fs = _mod("pyarrow._fs", SubTreeFileSystem=SubTreeFileSystem, LocalFileSystem=local, FileSystem=local,
              _copy_files=_rec(log, "_copy_files"), _copy_files_selector=_rec(log, "_copy_files_selector"),
              FileSelector=type("FileSelector", (), {}), __file__="/site/pyarrow/_fs.so")
    s3 = _mod("pyarrow._s3fs", S3FileSystem=remote, __file__="/site/pyarrow/_s3fs.so")
    dataset = _mod("pyarrow._dataset", _filesystemdataset_write=_rec(log, "_filesystemdataset_write"),
                   FileSystemDataset=type("FileSystemDataset", (), {
                       "from_paths": classmethod(lambda c, paths, **k: ("dataset", paths)), "__module__": "pyarrow._dataset"}))
    pa_fs = _mod("pyarrow.fs", SubTreeFileSystem=SubTreeFileSystem, S3FileSystem=remote, MyFileSystem=mine)
    py_mod = _mod("pyarrow._compute_docstrings", __file__="/site/pyarrow/_compute_docstrings.py")
    top = _mod("pyarrow", MemoryMappedFile=lib.MemoryMappedFile, write_feather=feather.write_feather)
    csv_writer = cls("CSVWriter", "pyarrow._csv")
    csv_inner = _mod("pyarrow._csv", CSVWriter=csv_writer, __file__="/site/pyarrow/_csv.so")
    mods = {"pyarrow.lib": lib, "pyarrow._feather": feather, "pyarrow._parquet": parquet, "pyarrow._fs": fs,
            "pyarrow._s3fs": s3, "pyarrow._dataset": dataset, "pyarrow.fs": pa_fs, "pyarrow": top,
            "pyarrow._compute_docstrings": py_mod, "pyarrow._csv": csv_inner, "pyarrow.gone": None,
            "pyarrowx": _mod("pyarrowx", S3FileSystem=remote)}
    originals = SimpleNamespace(lib=dict(vars(lib)), feather=dict(vars(feather)), fs=dict(vars(fs)),
                                dataset=dict(vars(dataset)), csv_writer=csv_writer)
    hooks = []
    stand_in(b, hooks, mods)
    kept, held = holder(b, _recording_check(checked))

    def guard(fn, what):
        index = held(fn, what)
        return lambda *a, **k: b["_through"](index, a, k)
    csv_stand = guard(csv_writer, "a pyarrow file")
    locked = b["_lock_pyarrow"](held, guard, [(csv_writer, csv_stand)])
    hooks.append(lambda event, args: library_hook(b, kept)(event, args))
    return SimpleNamespace(b=b, log=log, checked=checked, mods=mods, kept=kept, locked=locked, originals=originals,
                           SubTreeFileSystem=SubTreeFileSystem, remote=remote, local=local, mine=mine, csv_stand=csv_stand)


def test_pyarrows_native_names_get_checked_stand_ins_in_every_pyarrow_module(pa_native):
    n = pa_native
    lib, top = n.mods["pyarrow.lib"], n.mods["pyarrow"]
    assert n.locked == ("pyarrow._csv", "pyarrow._feather", "pyarrow._fs", "pyarrow._parquet", "pyarrow._s3fs",
                        "pyarrow.lib")   # native files only: not a Python module of the package
    assert top.MemoryMappedFile is lib.MemoryMappedFile and lib.MemoryMappedFile is not n.originals.lib["MemoryMappedFile"]
    assert issubclass(lib.MemoryMappedFile, n.originals.lib["MemoryMappedFile"])
    assert lib.MemoryMappedFile.create("in.mm", 4) == "created"
    with pytest.raises(PermissionError, match="outside the folder"):
        top.MemoryMappedFile.create("outside.mm", 4)
    with pytest.raises(PermissionError, match="outside the folder"):
        lib.CompressedInputStream("outside.gz", "gzip")
    lib.CompressedInputStream("in.gz", "gzip")
    with pytest.raises(PermissionError, match="outside the folder"):
        lib._RecordBatchFileWriter()._open("outside.arrow", None)
    assert lib._RecordBatchFileWriter()._open("in.arrow", None) == "w"
    feather = n.mods["pyarrow._feather"]
    assert top.write_feather is feather.write_feather and feather.write_feather("t", "in.feather") == "write_feather"
    with pytest.raises(PermissionError, match="outside the folder"):
        feather.write_feather("t", "outside.feather")
    with pytest.raises(PermissionError, match="outside the folder"):
        feather.FeatherReader("outside.feather")
    with pytest.raises(PermissionError, match="outside the folder"):
        n.mods["pyarrow._parquet"].ParquetReader().open("outside.parquet")
    writer = n.mods["pyarrow._parquet"].ParquetWriter   # bool can't be subclassed: a checked function instead
    assert writer is not bool and writer("in.parquet") is True
    with pytest.raises(PermissionError, match="outside the folder"):
        writer("outside.parquet")
    with pytest.raises(PermissionError, match="outside the folder"):
        n.mods["pyarrow._dataset"]._filesystemdataset_write("data", "outside")
    with pytest.raises(PermissionError, match="outside the folder"):
        n.mods["pyarrow._dataset"].FileSystemDataset.from_paths(["outside.parquet"])
    assert n.mods["pyarrow._dataset"].FileSystemDataset.from_paths(["in.parquet"], format=1) == ("dataset", ["in.parquet"])
    assert n.mods["pyarrow._csv"].CSVWriter is n.csv_stand   # replaced before, now in pyarrow._csv too
    assert n.log == [("write_feather", ("t", "in.feather"), {})]


def test_pyarrows_other_file_systems_and_copies_are_refused_everywhere(pa_native):
    n = pa_native
    fs, pa_fs = n.mods["pyarrow._fs"], n.mods["pyarrow.fs"]
    for stand in (fs.SubTreeFileSystem, pa_fs.SubTreeFileSystem, n.mods["pyarrow._s3fs"].S3FileSystem, pa_fs.S3FileSystem):
        with pytest.raises(PermissionError, match=r"^An Academy exercise can't use pyarrow's \w+FileSystem; read and write files by their names\.$"):
            stand("/")
    with pytest.raises(PermissionError, match="SubTreeFileSystem"):
        fs.SubTreeFileSystem.make()
    assert isinstance(n.SubTreeFileSystem(), fs.SubTreeFileSystem)
    assert fs.LocalFileSystem is n.local and fs.FileSystem is n.local and pa_fs.MyFileSystem is n.mine
    assert n.mods["pyarrowx"].S3FileSystem is n.remote
    for name in ("_copy_files", "_copy_files_selector"):
        with pytest.raises(PermissionError, match=r"can't use pyarrow\.fs\.copy_files"):
            getattr(fs, name)("a", "b")
    assert n.log == []


def test_without_pyarrow_native_modules_nothing_is_locked(b):
    stand_in(b, [], {"pyarrow": _mod("pyarrow")})
    kept, held = holder(b)
    assert b["_lock_pyarrow"](held, lambda fn, what: fn, []) == () and kept == []


@pytest.fixture
def plugins(b, monkeypatch):
    log = []
    runtime = _mod("_polars_runtime_32._polars_runtime", register_plugin_function=_rec(log, "plugin"),
                   read_ipc_schema=_rec(log, "read_ipc_schema"))
    plugins_mod = _mod("polars.plugins", plr=runtime)

    def getfont(filename, size, index=0, encoding="", font_bytes=b"", layout_engine=0):
        log.append(("getfont", filename, size, index, encoding, font_bytes, layout_engine))
        return "font"
    ft = _mod("PIL._imagingft", getfont=getfont)
    image_font = _mod("PIL.ImageFont", core=ft)
    mods = {"polars._plr": runtime, "_polars_runtime_32._polars_runtime": runtime, "polars.plugins": plugins_mod,
            "PIL._imagingft": ft, "PIL.ImageFont": image_font, "polarsx": _mod("polarsx", f=runtime.register_plugin_function),
            "_polars_runtime_32": _mod("_polars_runtime_32", register_plugin_function=runtime.register_plugin_function)}
    monkeypatch.setattr(importlib, "import_module", lambda name: mods[name] if name in mods else (_ for _ in ()).throw(ImportError(name)))
    hooks = []
    stand_in(b, hooks, mods)
    kept, held = holder(b)
    locked = b["_lock_plugins"](held)
    hooks.append(lambda event, args: library_hook(b, kept)(event, args))
    return SimpleNamespace(log=log, runtime=runtime, ft=ft, kept=kept, locked=locked, mods=mods, getfont=getfont)


def test_polars_plugins_are_refused_where_polars_looks_them_up(plugins):
    n = plugins
    with pytest.raises(PermissionError, match=r"^An Academy exercise can't use Polars plugins\.$"):
        n.mods["polars.plugins"].plr.register_plugin_function(plugin_path="x.so", function_name="f")
    assert n.runtime.read_ipc_schema is not None and n.mods["polarsx"].f is not n.runtime.register_plugin_function
    with pytest.raises(PermissionError, match=r"^An Academy exercise can't use Polars plugins\.$"):
        n.mods["_polars_runtime_32"].register_plugin_function(plugin_path="x.so", function_name="f")
    assert sorted(n.locked) == ["PIL._imagingft", "_polars_runtime_32._polars_runtime", "polars._plr"]
    assert n.log == []


def test_pillow_fonts_are_read_through_pythons_open(plugins, tmp_path, monkeypatch):
    n = plugins
    font_file = tmp_path / "f.ttf"
    font_file.write_bytes(b"font data")
    import builtins
    opened = []
    real_open = open
    monkeypatch.setattr(builtins, "open", lambda *a, **k: opened.append(a) or real_open(*a, **k))
    getfont = n.mods["PIL.ImageFont"].core.getfont
    assert getfont is n.ft.getfont and getfont is not n.getfont
    assert getfont(str(font_file), 12, layout_engine=1) == "font"
    assert opened == [(str(font_file), "rb")]
    assert n.log == [("getfont", "", 12, 0, "", b"font data", 1)]
    assert getfont("", 10, 0, "", b"given", 0) == "font" and len(opened) == 1
    own = n.kept[0][0]
    for data in (b"", Bytes(b"x"), "x", None):
        with pytest.raises(PermissionError, match=r"^An Academy exercise opens a font through Python's open\.$"):
            own(12, 0, "", data, 0)
    with pytest.raises(FileNotFoundError):
        getfont(str(tmp_path / "gone.ttf"), 12)
    assert len(n.log) == 2 and n.kept[0][1] is None


def test_pillow_that_cant_be_read_is_locked_by_name_and_the_bootstrap_goes_on(b, monkeypatch):
    """In an AppContainer, Pillow is installed but not granted: importing it is refused with an OSError."""
    def denied(name):
        raise PermissionError(13, "Access is denied", name)
    monkeypatch.setattr(importlib, "import_module", denied)
    stand_in(b, [], {})
    kept, held = holder(b)
    assert b["_lock_plugins"](held) == ("PIL._imagingft",) and kept == []


def test_without_polars_or_pillow_nothing_is_locked(b, monkeypatch):
    monkeypatch.setattr(importlib, "import_module", lambda name: (_ for _ in ()).throw(ImportError(name)))
    stand_in(b, [], {})
    kept, held = holder(b)
    assert b["_lock_plugins"](held) == () and kept == []
