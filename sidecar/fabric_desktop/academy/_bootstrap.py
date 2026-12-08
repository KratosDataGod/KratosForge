"""The first code in an Academy learner process (ACD-005). Not imported by the engine: sandbox.py
reads this file's text and runs it with ``python -I -c``, so the learner process never has the
engine package on its path. Everything it needs comes in one JSON argument.

It guards against accidents, it is not a security boundary (docs/academy/grading-sandbox.md): a
Python audit hook can't see what native code does, so the native readers and writers learners use
(Polars, DuckDB, delta-rs, pyarrow, pandas) are wrapped to refuse URLs and paths outside the
workspace as well. Order matters: the job check, then the import guard and audit hook, then the
wrappers, then the learner's script.
"""

import json
import os
import sys

# Annotations that name these are quoted: this process imports nothing for them (mypy reads the block;
# no "from __future__ import annotations", which the learner's compile() would inherit).
TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Any, NoReturn


def _resolver(appcontainer: bool, root: "str | None" = None) -> "Callable[[str], str]":
    """How the guards turn a path into the one Windows will open.

    ``os.path.abspath`` first: Windows itself collapses ``.`` and ``..`` in a path before following any
    link (GetFullPathNameW), so the guards do the same, and no ``..`` is ever left in what they compare.
    Then ``realpath`` follows links. Inside an AppContainer it can't: GetFinalPathNameByHandleW is
    denied there, and ``realpath`` would hand back the path as given. So in an AppContainer, a path
    inside the workspace is checked folder by folder from the workspace down, and it fails closed: a
    link (any reparse point), or a folder that can't be checked, is refused."""
    if not appcontainer:
        return _real_path()
    # Windows' own GetFullPathNameW (ntpath.abspath is Python code that looks up its helpers when it
    # runs); everything else here is a C function or a method of str taken now.
    abspath, lstat, sep = getattr(os.path, "_getfullpathname", os.path.abspath), os.lstat, os.sep
    roots = (abspath(root),) if root else ()   # the workspace: inside an AppContainer, nothing else is writable

    def resolve(p: str, _roots: "tuple[str, ...]" = roots, _err: "type[Exception]" = PermissionError,
                _abspath: "Callable[[str], str]" = abspath, _lstat: "Callable[..., Any]" = lstat, _sep: str = sep,
                _len: "Callable[[Any], int]" = len, _missing: "tuple[type[BaseException], ...]" = (FileNotFoundError, NotADirectoryError),
                _oserror: "type[BaseException]" = OSError) -> str:
        full = _abspath(p)
        for top in _roots:
            f, r = full.replace("/", "\\").lower(), top.replace("/", "\\").lower()
            if f != r and not f.startswith(r.rstrip(_sep) + _sep):
                continue
            cur = top
            for part in full[_len(top):].split(_sep):
                if not part:
                    continue
                cur = cur + _sep + part if not cur.endswith(_sep) else cur + part
                try:
                    st = _lstat(cur)
                except _missing:
                    break   # what follows doesn't exist yet: nothing there can be a link
                except _oserror:
                    raise _err("An Academy exercise can't use a path it can't check.") from None
                if st.st_file_attributes & 0x400:   # FILE_ATTRIBUTE_REPARSE_POINT
                    raise _err("An Academy exercise can't follow a link.")
        return full

    return resolve


def _main() -> None:
    cfg = json.loads(sys.argv[1])
    norm = os.path.normcase   # Windows paths compare without case
    if sys.platform == "win32":
        work = os.path.realpath(os.path.abspath(cfg["workspace"]))
        real = _resolver(bool(cfg.get("appcontainer")), work)
    else:
        real = _real_path(False)
        work = real(cfg["workspace"])
    reads = tuple(norm(real(p)) for p in cfg["read_roots"])
    denied = tuple(norm(real(p)) for p in cfg["denied_roots"])
    blocked = frozenset(cfg["blocked_modules"])
    libs = tuple(norm(real(p)) for p in cfg.get("lib_roots", []))
    sys.path[:0] = [os.path.realpath(p) for p in cfg.get("lib_roots", [])]   # read-only learner libraries

    if sys.platform == "win32" and cfg.get("require_job", True):
        # The engine assigns the Job Object while this process is suspended; refuse to run without it.
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.OpenJobObjectW.restype = wintypes.HANDLE
        k.OpenJobObjectW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        k.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        # The engine names its job, or (in an AppContainer, whose object namespace is its own) hands
        # this process a QUERY-only handle to it. Asking about a NULL job would accept any job, such
        # as a CI runner's.
        shared, name = cfg.get("job_handle"), cfg.get("job_name")
        if isinstance(shared, int) and not isinstance(shared, bool) and shared > 0:
            job = shared
        elif cfg.get("appcontainer"):
            job = None   # an AppContainer run without its handle is refused, never looked up by name
        else:
            job = k.OpenJobObjectW(0x0004, False, name) if isinstance(name, str) and name else None   # JOB_OBJECT_QUERY
        inside_job = wintypes.BOOL(False)
        if not job or not k.IsProcessInJob(k.GetCurrentProcess(), job, ctypes.byref(inside_job)) or not inside_job.value:
            sys.stderr.write("academy: the learner process isn't in its job; nothing was run.\n")
            os._exit(3)
        k.CloseHandle(job)   # the learner script gets no handle to the job
        if cfg.get("appcontainer"):
            # The engine says "sandboxed" for this run only if this token really is an AppContainer's.
            adv = ctypes.WinDLL("advapi32", use_last_error=True)
            adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
            adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                ctypes.POINTER(wintypes.DWORD)]
            token, flag, size = wintypes.HANDLE(), wintypes.DWORD(0), wintypes.DWORD(0)
            ok = adv.OpenProcessToken(k.GetCurrentProcess(), 0x0008, ctypes.byref(token))   # TOKEN_QUERY
            ok = ok and adv.GetTokenInformation(token, 29, ctypes.byref(flag), 4, ctypes.byref(size))   # TokenIsAppContainer
            if token:
                k.CloseHandle(token)
            if not ok or not flag.value:
                sys.stderr.write("academy: the learner process isn't in its AppContainer; nothing was run.\n")
                os._exit(3)

    end_now, end_addr = _ender()   # before the hook, which refuses ctypes from then on
    _guard_imports(blocked)
    # The data libraries are imported and wrapped first (some load native code through ctypes). Their
    # own readers and writers, and what DuckDB's hook needs, go straight from one call to the other, so
    # no name here holds them.
    _install(norm(work), reads, denied, blocked, libs, real, end_addr, *_wrap_native(work, real))
    os.chdir(work)
    script = os.path.join(work, cfg["script"])
    with open(script, encoding="utf-8") as fh:
        source = fh.read()
    code = compile(source, script, "exec")
    sys.argv = [script]
    scope = {"__name__": "__main__", "__file__": script, "__builtins__": __builtins__, "kf_end_now": end_now}
    exec(code, scope)  # noqa: S102 - the learner's own exercise script, in this guarded process


def _ender() -> "tuple[Callable[[int], NoReturn], int]":
    """``kf_end_now(rc)``, for a script that must end at once (pyspark_lab.LEARNER_SCRIPT), and the address
    of the one native call it makes, for the audit hook to allow.

    On Windows ``os._exit`` is ExitProcess: it stops delta-rs's and DuckDB's worker threads wherever they
    are, then runs each library's shutdown code, which can crash (0xC0000005) on what a stopped thread
    left behind, after the learner's code finished. TerminateProcess runs none of it. It is looked up
    here, before the hook refuses ctypes, and only on this process (the pseudo-handle -1)."""
    def flush() -> None:
        for f in (sys.stdout, sys.stderr):
            try:
                f.flush()
            except Exception:   # noqa: BLE001  # silent-ok: a closed stream has nothing left to lose
                pass

    if sys.platform != "win32":
        def end(rc: int, _flush: "Callable[[], None]" = flush, _exit: "Callable[[int], NoReturn]" = os._exit) -> "NoReturn":
            _flush()
            _exit(rc)
        return end, 0
    import ctypes
    k = ctypes.WinDLL("kernel32")
    terminate = k.TerminateProcess
    terminate.argtypes = (ctypes.c_void_p, ctypes.c_uint)
    addr = ctypes.cast(terminate, ctypes.c_void_p).value or 0

    def end_win(rc: int, _flush: "Callable[[], None]" = flush, _terminate: "Any" = terminate,
                _exit: "Callable[[int], NoReturn]" = os._exit) -> "NoReturn":
        _flush()
        _terminate(-1, rc & 0xFFFFFFFF)   # -1: this process
        _exit(rc)   # if TerminateProcess returned
    return end_win, addr


def _guard_imports(blocked: "frozenset[str]") -> None:
    """The engine package and sign-in libraries can't be imported, from here on."""
    import importlib.abc

    class _Guard(importlib.abc.MetaPathFinder):
        def find_spec(self, name: str, path: "Any" = None, target: "Any" = None,
                      _blocked: "frozenset[str]" = blocked, _split: "Callable[..., list[str]]" = str.split,
                      _error: "type[Exception]" = ImportError) -> None:
            for part in _split(name, "."):
                if part in _blocked:
                    raise _error(name + " isn't available in an Academy exercise.")
            return None

    for name in list(sys.modules):
        if name.partition(".")[0] in blocked:
            del sys.modules[name]
    sys.meta_path.insert(0, _Guard())


def _install(work: str, reads: "tuple[str, ...]", denied: "tuple[str, ...]", blocked: "frozenset[str]", libs: "tuple[str, ...]" = (),
             real: "Callable[[str], str]" = os.path.realpath, end_addr: int = 0,
             originals: "tuple[Any, ...]" = (), duck: "tuple[Any, Any, Any, str, Any] | None" = None) -> None:
    """The audit hook. Its state is bound as default arguments of immutable values, and the
    function is kept nowhere the learner's code can name. A second hook holds the data libraries'
    own readers and writers (``originals``, from _wrap_native) and runs them for the wrappers. With
    DuckDB (``duck``, from _lock_duckdb), a third hook opens its connections, and DuckDB's modules
    can't be imported again."""
    refuse_names = ("socket.", "subprocess.", "os.system", "os.exec", "os.spawn", "os.posix_spawn",
                    "os.fork", "os.forkpty", "os.startfile", "os.kill", "os.killpg", "signal.pthread_kill",
                    "pty.", "ctypes.", "winreg.", "_winapi.", "msvcrt.", "gc.get_objects", "gc.get_referrers",
                    "gc.get_referents", "sys._current_frames", "os.link", "os.symlink", "webbrowser.", "urllib.",
                    "http.", "ftplib.", "smtplib.", "poplib.", "imaplib.", "nntplib.", "telnetlib.", "_ssl.",
                    "ssl.", "os.add_dll_directory",
                    # a trace or profile function is handed every frame, those of the hooks below included
                    "sys.settrace", "sys.setprofile", "sys.monitoring.")
    write_names = ("os.remove", "os.rename", "os.replace", "os.mkdir", "os.rmdir", "os.chmod", "os.chown",
                   "os.truncate", "os.utime", "os.chflags", "os.mkfifo", "os.mknod", "os.removexattr",
                   "os.setxattr", "shutil.", "os.chdir", "os.putenv", "os.unsetenv")
    list_names = ("os.listdir", "os.scandir", "os.walk", "glob.glob", "os.getxattr", "os.listxattr", "pathlib.Path.glob",
                  "pathlib.Path.rglob")

    # Up while the DuckDB or library hook checks a call (see the first lines of hook).
    busy = [0]
    # The functions the DuckDB and library hooks call, whose code and default arguments can't change.
    helpers = [_scan_paths, _bare_error]
    for entry in originals:
        if entry[1] is not None:
            helpers.append(entry[1])
        else:   # the bootstrap's own (deltalake's QueryBuilder), and the helpers it keeps as defaults
            helpers.append(entry[0])

    win = sys.platform == "win32"

    def norm(p: str, _win: bool = win) -> str:
        return p.replace("/", "\\").lower() if _win else p   # Windows paths compare without case

    work, reads, denied, libs = norm(work), tuple(map(norm, reads)), tuple(map(norm, denied)), tuple(map(norm, libs))
    sep = "\\" if win else "/"
    mask = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

    # Everything the hook calls is taken now and bound as a default argument: a C function, a method
    # of str, tuple or list, or a function of this file that does the same. So code that changes a
    # builtin or a module (os, os.path, stat) changes nothing the hook does.
    def text(p: "Any", _type: type = type, _str: type = str, _bytes: type = bytes, _join: "Callable[..., str]" = "".join,
             _decode: "Callable[..., str]" = bytes.decode,
             _bjoin: "Callable[..., bytes]" = b"".join, _enc: str = sys.getfilesystemencoding(),
             _errors: str = "surrogatepass" if win else "surrogateescape", _wrong: "type[BaseException]" = TypeError) -> str:
        """A path the event names, as plain text (a str or bytes subclass gives only its characters).
        The os functions raise their events with the path already as text; anything else (an object
        with __fspath__, which shutil, pathlib and os.walk pass on as given) is a TypeError, so no
        code of the caller's runs here. What those functions then do raises its own events."""
        if _type(p) is _str:
            return p
        if _type(p) is _bytes:
            return _decode(p, _enc, _errors)
        try:
            return _join((p,))   # a str subclass: its characters, through no method of its own
        except _wrong:
            return _decode(_bjoin((p,)), _enc, _errors)   # a bytes subclass; anything else is a TypeError

    def under(path: str, roots: "tuple[str, ...]", _sep: str = sep) -> bool:
        for r in roots:
            if path == r or path.startswith(r.rstrip(_sep) + _sep):
                return True
        return False

    def named(event: str, names: "tuple[str, ...]") -> bool:
        """``event`` is one of ``names``, or starts with one that ends with a dot."""
        for n in names:
            if event == n or (n.endswith(".") and event.startswith(n)):
                return True
        return False

    # Where the write events carry a folder handle (dir_fd) for a path: (path, handle) argument positions.
    # A name relative to a handle is looked up from that folder, not the current one (see the hook).
    at_handle = {"os.remove": ((0, 1),), "os.rmdir": ((0, 1),), "os.mkdir": ((0, 2),), "os.chmod": ((0, 2),),
                 "os.chown": ((0, 3),), "os.utime": ((0, 3),), "os.mkfifo": ((0, 2),), "os.mknod": ((0, 3),),
                 "os.rename": ((0, 2), (1, 3)), "os.replace": ((0, 2), (1, 3))}

    def climbs(path: str, _sep: str = sep, _win: bool = win) -> bool:
        """``path`` is relative and has a ``..`` in it (on Windows, a path from a drive's root is whole)."""
        if path.startswith("/") or path.startswith(_sep):
            return False
        if _win and path[1:3] in (":\\", ":/"):
            return False
        for part in path.replace("\\", "/").split("/"):
            if part == "..":
                return True
        return False

    def listed(path: str, _len: "Callable[[Any], int]" = len, _win: bool = win) -> str:
        """The folder a glob pattern (``data/*.csv``) lists: cut back to the folder before its first
        wildcard, which Windows can't look up as a name."""
        cut = _len(path)
        for wild in ("*", "?", "["):
            at = path.find(wild)
            if at != -1 and at < cut:
                cut = at
        if cut == _len(path):
            return path
        head = path[:cut].replace("\\", "/") if _win else path[:cut]
        folder, slash, _ = head.rpartition("/")
        if not slash:
            return "."
        if folder == "" or (_win and folder.endswith(":")):
            return folder + "/"   # the root, or a drive's root
        return folder

    # The first hook's own helpers too, and every function any of them keeps as a default argument
    # (the library check's link-following, the QueryBuilder's helpers), however deep.
    helpers += [real, text, under, named, climbs, norm, listed]
    function = type(_install)
    protected_ids: "set[int]" = set()
    while helpers:
        f = helpers.pop()
        if type(f) is not function or id(f) in protected_ids:
            continue
        protected_ids.add(id(f))
        helpers += [*(f.__defaults__ or ()), *(f.__kwdefaults__ or {}).values()]
    protected = frozenset(protected_ids)

    def hook(event: str, args: "tuple[Any, ...]", _work: str = work, _libs: "tuple[str, ...]" = libs,
             _reads: "tuple[str, ...]" = reads, _denied: "tuple[str, ...]" = denied, _blocked: "frozenset[str]" = blocked,
             _refuse: "tuple[str, ...]" = refuse_names, _write: "tuple[str, ...]" = write_names, _list: "tuple[str, ...]" = list_names,
             _real: "Callable[[str], str]" = real, _text: "Callable[[Any], str]" = text,
             _norm: "Callable[[str], str]" = norm, _under: "Callable[..., bool]" = under,
             _named: "Callable[..., bool]" = named, _mask: int = mask, _climbs: "Callable[[str], bool]" = climbs,
             _listed: "Callable[[str], str]" = listed,
             _at: "dict[str, tuple[tuple[int, int], ...]]" = at_handle, _stat: "Callable[..., Any]" = os.stat,
             _oserror: "type[BaseException]" = OSError, _dict_get: "Callable[..., Any]" = dict.get,
             _err: "type[Exception]" = PermissionError, _end: int = end_addr, _duck: bool = duck is not None,
             _busy: "list[int]" = busy, _type: type = type, _str: type = str, _int: type = int, _tuple: type = tuple,
             _len: "Callable[[Any], int]" = len, _wrong: "tuple[type[BaseException], ...]" = (TypeError, ValueError),
             _frames: "frozenset[str]" = frozenset(("tb_frame", "gi_frame", "cr_frame", "ag_frame", "f_back")),
             _held_state: "frozenset[str]" = frozenset(("__code__", "__defaults__", "__kwdefaults__")),
             _protected: "frozenset[int]" = protected, _id: "Callable[[Any], int]" = id) -> None:
        if _busy[0] and (event == "sys._getframe" or event == "sys._getframemodulename"
                         or (event == "object.__getattr__" and _type(args[1]) is _str and args[1] in _frames)):
            # While the DuckDB or library hook checks a call, nothing may look at the frames above.
            raise _err("An Academy exercise can't look at the running code's frames here.")
        if (event == "object.__setattr__" and _type(args[1]) is _str and args[1] in _held_state
                and _id(args[0]) in _protected):
            # The hooks' helpers keep what they call as default arguments, so those stay as they were made.
            raise _err("An Academy exercise can't change a function's code or default arguments.")

        def where(p: "Any") -> str:
            return _norm(_real(_text(p)))

        if event == "import":
            name = _text(args[0])
            # Any part of the name, and the file's own name: a native module loaded from its file under
            # another package's name still starts up as the module its file is.
            file = "" if args[1] is None else _text(args[1]).replace("\\", "/").rpartition("/")[2].partition(".")[0]
            if file in _blocked:
                raise _err(file + " isn't available in an Academy exercise.")
            for part in name.split("."):
                if part in _blocked:
                    raise _err(name + " isn't available in an Academy exercise.")
            # DuckDB is imported (and its connect replaced) before this hook starts; a second import
            # of the package or of its native module, under any name, would bring back the original.
            if _duck and (name == "duckdb" or "_duckdb" in name.split(".")
                          or (args[1] is not None and _text(args[1]).replace("\\", "/").rpartition("/")[2]
                              .startswith("_duckdb."))):
                raise _err("An Academy exercise uses the duckdb module it starts with.")
            return
        if event == "open":
            path, mode, flags = args[0], args[1], args[2]
            if path is None or _type(path) is _int:
                return
            full = where(path)
            if mode is None:   # os.open, which may be given a folder handle (dir_fd) the event doesn't show
                if _climbs(_text(path)):
                    raise _err("An Academy exercise opens files by a path without '..' here.")
                if not _under(full, (_work,)):
                    try:
                        folder = (_stat(full).st_mode & 0o170000) == 0o040000
                    except _oserror:
                        folder = False
                    if folder:   # a handle to a folder outside its own would reach that folder's files
                        raise _err("An Academy exercise can open folders only in its own folder.")
                writing = False
            else:
                try:
                    m = _text(mode)
                except _wrong:
                    m = "w"   # a mode that isn't text: taken as a write
                writing = "w" in m or "a" in m or "x" in m or "+" in m
            if flags is not None and (_type(flags) is not _int or flags & _mask):
                writing = True
            if _under(full, (_work,)):
                return   # its own folder, which may sit inside the app's data folder
            if not writing and _under(full, _libs):
                return   # a learner library the engine built and checked (sandbox.run lib_roots)
            if _under(full, _denied):
                raise _err("An Academy exercise can't open files of the app or its grading.")
            if writing:
                raise _err("An Academy exercise can write only in its own folder.")
            if not _under(full, _reads):
                raise _err("An Academy exercise can read only its own folder.")
            return
        if (event == "ctypes.call_function" and _end and args[0] == _end and _type(args[1]) is _tuple
                and _len(args[1]) == 2 and _type(args[1][0]) is _int and args[1][0] == -1
                and _type(args[1][1]) is _int):   # plain ints: ctypes passes an object's _as_parameter_
            return   # kf_end_now: TerminateProcess on this process only (_ender)
        if _named(event, _refuse):
            raise _err("An Academy exercise can't do that (" + event + ").")
        if _named(event, _write) or event in _list:
            changing = _named(event, _write)
            pattern = event == "glob.glob" or event == "pathlib.Path.glob" or event == "pathlib.Path.rglob"
            for at_path, at_fd in _dict_get(_at, event, ()):
                if _len(args) > at_fd and _type(args[at_fd]) is _int and args[at_fd] != -1:
                    try:
                        named_path = _text(args[at_path])
                    except _wrong:
                        continue
                    if _climbs(named_path):
                        raise _err("An Academy exercise changes files by a path without '..' here.")
            for p in args:
                try:
                    t = _text(p)
                except _wrong:
                    continue   # not a path: a mode, a flag, a file descriptor
                full = _norm(_real(_listed(t) if pattern else t))
                if changing and not _under(full, (_work,)):
                    raise _err("An Academy exercise can change files only in its own folder.")
                if not changing and _under(full, _denied) and not _under(full, (_work,)):
                    raise _err("An Academy exercise can't look in the app's folders.")
            return

    sys.addaudithook(hook)
    if duck is not None:
        sys.addaudithook(_duckdb_hook(*duck, busy))
    if originals:
        sys.addaudithook(_library_hook(tuple(originals), busy))


# The settings a learner's duckdb.connect(config=...) may give, matched without case: ones that change how
# queries run and name no file or folder (the PySpark shim's among them). memory_limit is set to 1GB again
# after connecting, so a larger one doesn't hold.
DUCKDB_CONFIG_KEYS = frozenset({
    "threads", "worker_threads", "memory_limit", "max_memory", "timezone", "calendar", "default_null_order",
    "null_order", "default_order", "disabled_optimizers", "preserve_insertion_order", "enable_progress_bar",
    "enable_progress_bar_print", "enable_object_cache", "errors_as_json", "max_expression_depth",
    "integer_division", "scalar_subquery_error_on_multiple_rows", "arrow_large_buffer_size",
    "arrow_lossless_conversion", "arrow_output_list_view", "produce_arrow_string_view", "python_enable_replacements",
    "pandas_analyze_sample", "order_by_non_integer_literal", "default_collation", "checkpoint_threshold",
    "wal_autocheckpoint", "late_materialization_max_rows", "ieee_floating_point_ops",
})


def _path_parts(win: bool = sys.platform == "win32", every_reparse_point: bool = True) -> "Callable[..., list[str]]":
    """How a path is followed to the file the system opens, made only of what can't be changed after
    this runs: C functions taken now (os.lstat, os.readlink) and the methods of str, list and the stat
    result. ``parts(value, base, trusted)`` makes plain text ``value`` whole (a relative one is under
    ``base``, given as parts), follows links itself, at most 40, as the system would (on Windows ``..``
    is taken out first, GetFullPathNameW; on POSIX as it comes), and gives the parts of the result,
    lowercase on Windows: ``["c:", "users", ...]`` or ``["", "home", ...]``. The folders of ``trusted``
    (parts, resolved when the process started) aren't looked at again. A path it can't look at, a
    share, and on Windows a name it would trim are refused with PermissionError. On Windows a reparse
    point that names no other path (``every_reparse_point`` False: no name-surrogate bit, such as a
    cloud file) is read as the file it is; otherwise every reparse point is followed or refused."""

    def parts(value: str, base: "list[str]", trusted: "list[str]", _lstat: "Callable[..., Any]" = os.lstat,
              _readlink: "Callable[..., Any]" = os.readlink, _err: "type[Exception]" = PermissionError,
              _missing: "tuple[type[BaseException], ...]" = (FileNotFoundError, NotADirectoryError), _oserror: "type[BaseException]" = OSError,
              _type: type = type, _str: type = str, _len: "Callable[[Any], int]" = len, _win: bool = win,
              _all: bool = every_reparse_point) -> "list[str]":
        outside = _err("An Academy exercise can't use that path.")

        def whole(p: str, base: "list[str]") -> "list[str]":
            """``p`` as the parts of a whole path; a relative one is under ``base`` (parts)."""
            if not _win:
                return [""] + p[1:].split("/") if p.startswith("/") else base + p.split("/")
            p = p.replace("/", "\\").lower()
            if p.startswith("\\\\?\\") and _len(p) > 6 and p[5] == ":":
                p = p[4:]   # how readlink gives a link's target
            if p.startswith("\\\\"):
                raise outside
            if _len(p) >= 2 and p[1] == ":":
                if _len(p) == 2 or p[2] != "\\":
                    raise outside   # C:name is relative to that drive's current folder
                out, rest = [p[:2]], p[3:].split("\\")
            elif p.startswith("\\"):
                out, rest = base[:1], p[1:].split("\\")
            else:
                out, rest = base, p.split("\\")
            for part in rest:   # Windows takes .. out before it looks at any link
                if part == "" or part == ".":
                    continue
                if part == "..":
                    if _len(out) > 1:
                        out.pop()
                    continue
                if ":" in part or part.endswith(".") or part.endswith(" "):
                    raise outside   # a stream name, or a name Windows would trim
                out.append(part)
            return out

        todo = whole(value, base[:])
        todo.reverse()
        done = [todo.pop()]   # the drive, or "" for /
        links, missing = 0, False
        while todo:
            name = todo.pop()
            if name == "" or name == ".":
                continue
            if name == "..":
                if _len(done) > 1:
                    done.pop()
                continue
            if done + [name] == trusted[:_len(done) + 1]:
                done.append(name)   # a trusted folder, resolved when the process started
                continue
            if not missing:
                here = ("\\" if _win else "/").join(done + [name])
                try:
                    st = _lstat(here)
                except _missing:
                    missing, st = True, None   # nothing below a name that isn't there can be a link
                except _oserror:
                    raise outside from None
                if st is not None and ((st.st_mode & 0o170000) == 0o120000
                                       or (_win and st.st_file_attributes & 0x400
                                           and (_all or st.st_reparse_tag & 0x20000000))):   # a reparse point
                    links += 1
                    if links > 40:
                        raise outside
                    try:
                        target = _readlink(here)
                    except _oserror:
                        raise outside from None
                    if _type(target) is not _str:
                        raise outside
                    rest = whole(target, done[:])
                    rest.reverse()
                    done = [rest.pop()]
                    todo += rest
                    continue
            done.append(name)
        return done

    return parts


def _home_parts(path: str, win: bool = sys.platform == "win32") -> "list[str]":
    """A whole path the process resolved when it started, as the parts _path_parts gives."""
    if win:
        return [p for p in path.replace("/", "\\").lower().split("\\") if p]
    return [""] + [p for p in path.split("/") if p]


def _real_path(win: bool = sys.platform == "win32") -> "Callable[[str], str]":
    """What the first audit hook compares (outside an AppContainer): the whole path with links followed,
    as _path_parts finds it (lowercase on Windows), a relative one under the current folder. Unlike
    os.path.realpath, it looks nothing up when it runs."""
    follow = _path_parts(win, every_reparse_point=False)

    def real(value: str, _follow: "Callable[..., list[str]]" = follow, _cwd: "Callable[[], str]" = os.getcwd,
             _home: "Callable[..., list[str]]" = _home_parts, _win: bool = win) -> str:
        done = _follow(value, _home(_cwd(), _win), [])
        if _win:
            return done[0] + "\\" + "\\".join(done[1:])
        return "/" + "/".join(done[1:])

    return real


def _path_checker(work: str, win: bool = sys.platform == "win32") -> "Callable[[str, str], None]":
    """A check that ``value`` (plain text) names a file in ``work``, made only of what can't be changed
    after this runs (see _path_parts). It refuses a URL and a share, makes the path whole (a relative
    one is in ``work``), follows links, and refuses a path that ends outside ``work`` or that it can't
    look at."""
    full, follow = _home_parts(work, win), _path_parts(win)

    def check(value: str, what: str, _follow: "Callable[..., list[str]]" = follow,
              _err: "type[Exception]" = PermissionError, _type: type = type, _str: type = str,
              _len: "Callable[[Any], int]" = len, _full: "list[str]" = full) -> None:
        if _type(value) is not _str:
            raise _err(f"An Academy exercise names {what} in plain text.")
        if "://" in value or value.startswith("\\\\") or value.startswith("//"):
            raise _err(f"An Academy exercise works on files in its own folder, not {what} at a URL.")
        try:
            done = _follow(value, _full, _full)
        except _err:
            done = []
        if done[:_len(_full)] != _full:
            raise _err(f"An Academy exercise can use only files in its own folder ({what}).")

    return check


def _duckdb_hook(connect: "Callable[..., Any]", at_open: "tuple[tuple[str, Any], ...]", settings: "tuple[str, ...]",
                 work: str, execute: "Callable[..., Any]", busy: "list[int]") -> "Callable[[str, tuple[Any, ...]], None]":
    """The only holder of DuckDB's own connect: it answers the "academy.duckdb.connect" event that
    duckdb.connect raises (_lock_duckdb). It takes only plain values and calls only what it was given
    when it was made (``execute`` is DuckDB's own, unbound), so no code of the caller's runs while it
    does, and ``busy`` is up meanwhile (see _install). It puts the connection, or the error with no
    traceback into this hook, in the caller's list."""
    win = sys.platform == "win32"
    root = (work.replace("/", "\\").lower() if win else work).rstrip("\\/")

    def hook(event: str, args: "tuple[Any, ...]", _connect: "Callable[..., Any]" = connect,
             _at_open: "tuple[tuple[str, Any], ...]" = at_open, _settings: "tuple[str, ...]" = settings,
             _root: str = root, _win: bool = win, _keys: "frozenset[str]" = DUCKDB_CONFIG_KEYS,
             _execute: "Callable[..., Any]" = execute, _busy: "list[int]" = busy, _type: type = type,
             _len: "Callable[[Any], int]" = len, _err: "type[Exception]" = PermissionError,
             _str: type = str, _bool: type = bool, _int: type = int, _float: type = float, _dict: type = dict,
             _list: type = list, _bare: "Callable[..., Any]" = BaseException.with_traceback,
             _base: "type[BaseException]" = BaseException) -> None:
        if event != "academy.duckdb.connect":
            return
        if _len(args) != 4 or _type(args[3]) is not _list or args[3]:
            return
        database, read_only, given, box = args
        _busy[0] += 1
        try:
            if _type(database) is not _str or _type(read_only) is not _bool or _type(given) is not _dict:
                raise _err("An Academy exercise can't open that DuckDB database.")
            if database != "" and not database.startswith(":memory:"):
                path = database.replace("/", "\\").lower() if _win else database
                sep = "\\" if _win else "/"
                rest = path[_len(_root) + 1:] if path.startswith(_root + sep) else None
                bad = not rest or (_win and (":" in rest or path.startswith("\\\\")))
                for part in (rest.split(sep) if rest else ()):
                    bad = bad or part == "" or part == "." or part == ".."
                if bad:
                    raise _err("An Academy exercise can use only files in its own folder (a DuckDB database).")
            config = _dict(_at_open)
            for k, v in _dict.items(given):
                t = _type(v)
                if _type(k) is not _str or not (t is _str or t is _bool or t is _int or t is _float):
                    raise _err("A DuckDB setting takes a plain value in an Academy exercise.")
                if k.lower() not in _keys:
                    raise _err(f"An Academy exercise can't give DuckDB the setting {k!r} when it connects.")
                config[k] = v
            con = _connect(database, read_only, config)
            for statement in _settings:
                _execute(con, statement)
            box.append(con)
        except _base as exc:  # noqa: BLE001 - handed to duckdb.connect, which raises it there
            box.append(_bare(exc, None))
        finally:
            _busy[0] -= 1

    return hook

_CALL_EVENT = "academy.library.call"


def _library_hook(originals: "tuple[Any, ...]", busy: "list[int]") -> "Callable[[str, tuple[Any, ...]], None]":
    """The only holder of the data libraries' own readers and writers (_wrap_native). It answers the
    event _through raises, and puts the result, or the error with no traceback into this hook, in the
    caller's list. Each original is held with its own path check, which this hook runs on the
    arguments before the call, so the event raised by any code gets the same check. The check reads
    only plain values (see _scan_paths) and calls only what this hook was given when it was made, so no
    code of the caller's runs during it, and ``busy`` is up meanwhile (see _install). The other
    originals are let go of before the check starts, and the function itself before the call, so code
    the library calls back (a converter, an object passed in) finds none of them in this frame. The
    bootstrap's own functions (no check: deltalake's QueryBuilder) check what they are given
    themselves, the same way, and ``busy`` stays up while they run."""
    def hook(event: str, args: "tuple[Any, ...]", _o: "tuple[Any, ...] | None" = originals,
             _bare: "Callable[[BaseException], BaseException]" = _bare_error,
             _scan: "Callable[..., None]" = _scan_paths, _busy: "list[int]" = busy, _type: type = type,
             _len: "Callable[[Any], int]" = len, _err: "type[Exception]" = PermissionError, _int: type = int,
             _str: type = str, _bytes: type = bytes, _dict: type = dict, _list: type = list, _tuple: type = tuple,
             _base: "type[BaseException]" = BaseException) -> None:
        if event != _CALL_EVENT:
            return
        if (_len(args) != 4 or _type(args[0]) is not _int or _type(args[1]) is not _tuple
                or _type(args[2]) is not _dict or _type(args[3]) is not _list or args[3]):
            return
        i, a, k, box = args
        if not 0 <= i < _len(_o):
            box.append((True, _err("An Academy exercise can't call that.")))
            return
        _busy[0] += 1
        up = True
        entry, _o = _o[i], None  # type: ignore[index]
        try:
            check, what, names, selector, text = entry[1:]
            if check is None and k:   # the bootstrap's own functions take their values by position only
                raise _err("An Academy exercise can't call that.")
            if check is not None:
                found: "list[str]" = []
                for value in a:
                    _scan(value, found, selector)
                for key, value in _dict.items(k):
                    if _type(key) is not _str:
                        raise _err("An Academy exercise names a library's arguments in plain text.")
                    if (key == "storage_options" or key == "filesystem" or key == "_deletion_files") and not (
                            value is None or (_type(value) is _dict and not value)):
                        raise _err("An Academy exercise can't use remote storage options.")
                    _scan(value, found if key in names else [], selector)
                if text is not None:   # every key is plain text now, so looking one up runs nothing else
                    for value in ((a[text[0]],) if _len(a) > text[0] else ()) + ((k[text[1]],) if text[1] in k else ()):
                        if _type(value) is not _str and _type(value) is not _bytes:
                            raise _err(f"An Academy exercise names {what} in plain text.")
                for path in found:
                    check(path, what)
                _busy[0] -= 1   # the library runs now; its own code may look at its frames
                up = False
            # The function is taken from the entry, then the entry is let go of while the arguments are read.
            box.append((False, entry[0](*a, **(k if (entry := None) is None else k))))
        except _base as exc:  # noqa: BLE001 - handed to the wrapper, which raises it there
            entry = None   # let go of the original before anything else runs; busy stays up through _bare
            box.append((True, _bare(exc)))
        finally:
            if up:
                _busy[0] -= 1

    return hook

# The named arguments _library_hook checks as file names (every positional one is checked too).
_ARG_NAMES = frozenset(("source", "file", "path", "target", "table_or_uri", "table_uri", "where", "database", "base_dir",
                        "path_or_paths", "uri", "filepath_or_buffer", "path_or_buf", "io", "input_file", "dest",
                        "sink", "src", "destination", "output_file", "root_path", "filename", "output_path",
                        "path_or_buffer", "sources", "paths_or_selector"))

_MRO = type.__dict__["__mro__"].__get__
_TYPE_DICT = type.__dict__["__dict__"].__get__
_FLAGS = type.__dict__["__flags__"].__get__
# CPython's type flags for a subclass of list, tuple, bytes or str. They come from the C base, so a
# metaclass that gives a class some other mro doesn't hide them.
_LIST, _TUPLE, _BYTES, _STR = 1 << 25, 1 << 26, 1 << 27, 1 << 28


def _scan_paths(value: "Any", found: "list[str]", selector: "Any" = None, _type: type = type,
                _err: "type[Exception]" = PermissionError, _str: type = str, _bytes: type = bytes, _list: type = list,
                _tuple: type = tuple, _mro: "Callable[[type], tuple[type, ...]]" = _MRO,
                _tdict: "Callable[[type], Any]" = _TYPE_DICT, _flags: "Callable[[type], int]" = _FLAGS,
                _sub: int = _LIST | _TUPLE | _BYTES | _STR, _add: "Callable[[str, str], str]" = str.__add__,
                _decode: "Callable[..., str]" = bytes.decode) -> None:
    """Adds the file names in ``value`` (text, bytes, or lists and tuples of them, three deep) to
    ``found``, and refuses any other value a library could take as a file name: a subclass of str,
    bytes, list or tuple, or an object with __fspath__ (_through passes those on as plain text). Other
    values (an open file, a buffer, a data frame) are not file names. It looks only at exact types and
    at class dictionaries read through ``type`` itself, and calls only what it was given when it was
    defined, so no code of the value's own, or that a learner has changed since, runs here."""
    todo = [(value, 0)]
    while todo:
        value, depth = todo.pop()
        t = _type(value)
        if t is _str:
            found.append(value)
            continue
        if t is _bytes:
            found.append(_decode(value, "utf-8", "surrogateescape"))
            continue
        if t is _list or t is _tuple:
            if depth >= 3:
                raise _err("An Academy exercise passes file names as a plain list.")
            for item in value:
                todo.append((item, depth + 1))
            continue
        if selector is not None and t is selector:   # pyarrow's FileSelector, a type that can't be changed
            found.append(_add("", value.base_dir))
            continue
        if _flags(t) & _sub:
            raise _err("An Academy exercise passes a file's name as plain text.")
        for cls in _mro(t):
            if selector is not None and cls is selector:
                raise _err("An Academy exercise passes a file's name as plain text.")
            for name in _tdict(cls):   # a name that isn't plain text could stand for __fspath__
                if _type(name) is not _str or name == "__fspath__":
                    raise _err("An Academy exercise passes a file's name as plain text.")


def _plain(value: "Any", depth: int = 0) -> "Any":
    """``value`` with a path object, or a subclass of str or bytes, made plain text or bytes (in a list
    or tuple too), as _library_hook's check takes them. Anything else is passed on as it is."""
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    flags = _FLAGS(type(value))
    if flags & _STR:
        return str.__add__("", value)
    if flags & _BYTES:
        return bytes.__add__(b"", value)
    if depth < 2 and flags & (_LIST | _TUPLE):
        items = [_plain(v, depth + 1) for v in list.__iter__(value)] if flags & _LIST else \
            [_plain(v, depth + 1) for v in tuple.__iter__(value)]
        return items if flags & _LIST else tuple(items)
    return value


def _bare_error(exc: BaseException, _id: "Callable[[Any], int]" = id, _set: type = set,
                _tb: "Callable[[BaseException, Any], None]" = BaseException.__dict__["__traceback__"].__set__,
                _cause: "Callable[[BaseException], Any]" = BaseException.__dict__["__cause__"].__get__,
                _context: "Callable[[BaseException], Any]" = BaseException.__dict__["__context__"].__get__,
                _group: "Callable[[BaseException], Any]" = BaseExceptionGroup.__dict__["exceptions"].__get__,
                _add: "Callable[[set[int], int], None]" = set.add, _pop: "Callable[[list[Any]], Any]" = list.pop,
                _extend: "Callable[[list[Any], Any], None]" = list.extend,
                _wrong: "type[BaseException]" = TypeError) -> BaseException:
    """``exc`` and the errors it chains to, with no tracebacks (they would lead into the hook's frame).
    It reads and sets them through BaseException's own descriptors and calls only what it was given
    when it was made, so an error class's own attributes run nothing here."""
    seen: "set[int]" = _set()
    todo = [exc]
    while todo:
        e = _pop(todo)
        if e is None or _id(e) in seen:
            continue
        _add(seen, _id(e))
        _tb(e, None)
        _extend(todo, (_cause(e), _context(e)))
        try:
            inner = _group(e)
        except _wrong:   # not an exception group
            continue
        _extend(todo, inner)
    return exc


def _through(index: int, args: "tuple[Any, ...]", kwargs: "dict[str, Any]",
             _audit: "Callable[..., None]" = sys.audit) -> "Any":
    """Run the library function _library_hook holds at ``index``; the hook checks the arguments."""
    box: "list[Any]" = []
    _audit(_CALL_EVENT, index, tuple(_plain(v) for v in args),
           {str.__add__("", key): _plain(v) for key, v in kwargs.items()}, box)
    if len(box) != 1:
        raise PermissionError("An Academy exercise can't call that here.")
    failed, value = box[0]
    if failed:
        raise value
    return value


def _wrap_native(work: str,
                 resolve: "Callable[[str], str]" = os.path.realpath) -> "tuple[tuple[Any, ...], tuple[Any, Any, Any, str, Any] | None]":
    """Polars, DuckDB, delta-rs, pyarrow and pandas read and write files from native code the audit
    hook never sees. Their entry points refuse a URL, ``storage_options`` and a path outside the
    workspace. Only modules that are installed are wrapped; each import is checked by the hook.

    A wrapper holds no reference to the function it stands for: not as ``__wrapped__``, a closure
    cell, a default or a global. It holds only that function's number, and _through asks the second
    audit hook (_install), the only holder of the originals, to run it. Returns the originals, in
    that order, for that hook, and what _install's DuckDB hook needs (_lock_duckdb), or None without
    DuckDB."""
    import importlib

    del resolve   # the path check follows links itself, with functions that can't be changed (_path_checker)
    norm = os.path.normcase
    as_given, work = work, norm(work)   # DuckDB compares its allowed directories with case

    def check(value: "Any", what: str) -> None:
        if isinstance(value, (list, tuple)):
            for v in value:
                check(v, what)
            return
        if isinstance(value, os.PathLike):
            value = os.fspath(value)
        if isinstance(value, bytes):
            value = os.fsdecode(value)
        if not isinstance(value, str):
            return  # an open file, a buffer or a data object: Python's own open was checked
        check_path(value, what)

    check_path = _path_checker(as_given)   # plain text only; refuses a URL, a share and a path outside

    originals: "list[Any]" = []

    def held(fn: "Any", what: "str | None" = None, selector: "Any" = None, text: "tuple[int, str] | None" = None) -> int:
        """``fn``'s number among the originals the second audit hook keeps, with what that hook checks
        before calling it: every positional argument, and the named ones in ARG_NAMES, as files in the
        workspace (``what`` names them in a refusal). With no ``what``, ``fn`` is the bootstrap's own
        and checks what it is given itself. ``text`` (a position and a name) is an argument that must
        be plain text or bytes, for a function that turns anything else into a file name with str()."""
        originals.append((fn, check_path if what else None, what, _ARG_NAMES, selector, text))
        return len(originals) - 1

    def guard(fn: "Callable[..., Any]", what: str) -> "Callable[..., Any]":
        index = held(fn, what)

        def wrapper(*args: "Any", **kwargs: "Any") -> "Any":
            return _through(index, args, kwargs)
        _describe(wrapper, fn)
        return wrapper

    swapped: dict[int, object] = {}   # id(original) -> wrapped, so the same function reached through a submodule is wrapped too

    def wrap_all(module: "Any", prefixes: "tuple[str, ...]", what: str) -> None:
        for name in dir(module):
            fn = getattr(module, name, None)
            if name.startswith(prefixes) and callable(fn) and not isinstance(fn, type):   # classes: _guard_init
                wrapped = swapped.get(id(fn)) or guard(fn, what)
                try:
                    setattr(module, name, wrapped)
                except (AttributeError, TypeError):
                    continue
                swapped[id(fn)] = wrapped

    def rewire(package: str) -> None:
        """Every module of ``package`` (polars.io.csv.functions and the like) that holds one of the
        original functions gets the wrapped one instead."""
        for modname, mod in list(sys.modules.items()):
            if mod is None or not (modname == package or modname.startswith(package + ".")):
                continue
            for name, value in list(vars(mod).items()):
                if (callable(value) and not isinstance(value, type) and id(value) in swapped
                        and value is not swapped[id(value)]):
                    try:
                        setattr(mod, name, swapped[id(value)])
                    except (AttributeError, TypeError):
                        pass

    def maybe(name: str) -> "Any":
        try:
            return importlib.import_module(name)
        except ImportError:
            return None

    pl = maybe("polars")
    if pl is not None:
        wrap_all(pl, ("read_", "scan_"), "a Polars read")
        for cls in (pl.DataFrame, pl.LazyFrame):
            wrap_all(cls, ("write_", "sink_"), "a Polars write")
    dl = maybe("deltalake")
    if dl is not None:
        write = dl.write_deltalake
        dl.write_deltalake = swapped[id(write)] = guard(write, "a Delta write")   # deltalake.writer gets it too (rewire)
        del write
        _guard_init(dl.DeltaTable, "a Delta table", held, (1, "table_uri"))   # DeltaTable takes str() of anything
        _lock_query_builder(held, check_path)
    for modname in ("pyarrow.parquet", "pyarrow.dataset", "pyarrow.csv", "pyarrow.feather", "pyarrow.orc",
                    "pyarrow.json", "pyarrow.ipc"):
        mod = maybe(modname)
        if mod is not None:
            wrap_all(mod, ("read_", "write_", "dataset", "new_", "open_"), "a pyarrow file")
            for cls_name in ("ParquetFile", "ParquetDataset", "ParquetWriter", "CSVWriter", "ORCFile", "ORCWriter",
                             "FeatherDataset", "RecordBatchFileWriter", "RecordBatchStreamWriter",
                             "RecordBatchFileReader", "RecordBatchStreamReader"):
                cls = getattr(mod, cls_name, None)
                if isinstance(cls, type):
                    try:
                        _guard_init(cls, "a pyarrow file", held)
                    except (AttributeError, TypeError):
                        setattr(mod, cls_name, guard(cls, "a pyarrow file"))
    pa_fs = maybe("pyarrow.fs")
    if pa_fs is not None:
        # A file system object can't be confined by SubTreeFileSystem (it lets ".." through), so the
        # local one is a subclass whose path methods check every path first. pyarrow's own readers
        # build it by name and keep working; the paths they get were checked by their wrappers.
        # Remote and other file systems are refused.
        _local = pa_fs.LocalFileSystem

        selector = getattr(pa_fs, "FileSelector", None)

        def _checked_method(name: str) -> "Callable[..., Any]":
            index = held(getattr(_local, name), "a pyarrow file", selector)

            def method(self: "Any", *args: "Any", **kwargs: "Any") -> "Any":
                return _through(index, (self, *args), kwargs)
            method.__name__ = method.__qualname__ = name
            return method

        two = ("move", "copy_file")
        one = ("get_file_info", "create_dir", "delete_dir", "delete_dir_contents", "delete_file",
               "open_input_stream", "open_input_file", "open_output_stream", "open_append_stream", "normalize_path")
        members = {n: _checked_method(n) for n in one + two if hasattr(_local, n)}
        members["delete_root_dir_contents"] = _refused("pyarrow.fs delete_root_dir_contents")
        _base = pa_fs.FileSystem
        base_from_uri = held(_base.from_uri, "a pyarrow file")

        def from_uri(uri: str) -> "tuple[Any, str]":
            """A plain path in the workspace only; a local file system comes back checked."""
            fs, path = _through(base_from_uri, (uri,), {})
            return (checked_local() if type(fs).__name__ == "LocalFileSystem" else fs), path

        members["from_uri"] = staticmethod(from_uri)
        checked_local = type("LocalFileSystem", (_local,), members)

        class _FileSystemMeta(type):   # isinstance and issubclass still answer for the real base class
            def __instancecheck__(cls, obj: object) -> bool:
                return isinstance(obj, _base)

            def __subclasscheck__(cls, sub: type) -> bool:
                return issubclass(sub, _base)

        checked_base = _FileSystemMeta("FileSystem", (), {"from_uri": staticmethod(from_uri)})
        for name in dir(pa_fs):
            if name.endswith("FileSystem") and name not in ("FileSystem", "LocalFileSystem"):
                setattr(pa_fs, name, _refused(f"pyarrow.fs.{name}; read and write files by their names"))
        # pyarrow._fs (where the classes live) and every pyarrow module that imported them by name
        # get the checked ones; pyarrow's native code holds its own references and isn't affected.
        types = {id(_local): checked_local, id(_base): checked_base}
        for modname, mod in list(sys.modules.items()):
            if mod is not None and (modname == "pyarrow" or modname.startswith("pyarrow.")):
                for name, value in list(vars(mod).items()):
                    if id(value) in types and isinstance(value, type):
                        try:
                            setattr(mod, name, types[id(value)])
                        except (AttributeError, TypeError):
                            pass
        for name in ("resolve_s3_region", "initialize_s3", "copy_files"):
            if hasattr(pa_fs, name):
                setattr(pa_fs, name, _refused(f"pyarrow.fs.{name}"))
    pa = maybe("pyarrow")
    if pa is not None:
        lib = sys.modules.get("pyarrow.lib")
        for name in ("OSFile", "memory_map", "create_memory_map", "input_stream", "output_stream"):
            fn = getattr(pa, name, None)
            if fn is not None:
                wrapped = guard(fn, "a pyarrow file")
                setattr(pa, name, wrapped)
                if lib is not None and getattr(lib, name, None) is fn:
                    setattr(lib, name, wrapped)   # pyarrow.lib.OSFile is a class, so rewire skips it
                swapped[id(fn)] = wrapped
    pd = maybe("pandas")
    if pd is not None:
        wrap_all(pd, ("read_",), "a pandas read")
        wrap_all(pd.DataFrame, ("to_parquet", "to_feather", "to_orc", "to_hdf", "to_xml", "to_stata"), "a pandas write")
    db = maybe("duckdb")
    # check, not guard: nothing a learner can reach from duckdb.connect leads to the originals
    duck = _lock_duckdb(db, as_given, check) if db is not None else None
    for package in ("polars", "pyarrow", "pandas", "deltalake"):
        rewire(package)
    out = tuple(originals)
    originals.clear()   # the hook gets the tuple; this list, which held() closes over, keeps nothing
    return out, duck


def _describe(wrapper: "Any", fn: "Any") -> None:
    """The name and help text of ``fn`` on its wrapper, copied as plain strings (no reference to ``fn``)."""
    for attr in ("__name__", "__qualname__", "__doc__"):
        value = getattr(fn, attr, None)
        if isinstance(value, str):
            try:
                setattr(wrapper, attr, str(value))
            except (AttributeError, TypeError):
                pass


def _refused(name: str) -> "Callable[..., NoReturn]":
    def refuse(*_a: "Any", **_k: "Any") -> "NoReturn":
        raise PermissionError(f"An Academy exercise can't use {name}.")
    return refuse


def _guard_init(cls: "Any", what: str, held: "Callable[..., int]", text: "tuple[int, str] | None" = None) -> None:
    index = held(cls.__init__, what, None, text)

    def __init__(self: "Any", *args: "Any", **kwargs: "Any") -> None:
        _through(index, (self, *args), kwargs)

    _describe(__init__, cls.__init__)
    cls.__init__ = __init__


def _lock_query_builder(held: "Callable[..., int]", check_path: "Callable[[str, str], None]") -> None:
    """deltalake's QueryBuilder runs DataFusion SQL, which reads and writes files from native code
    (CREATE EXTERNAL TABLE ... LOCATION, COPY ... TO). It runs one SELECT or WITH statement over the
    Delta tables registered with it, and its session settings are limited to execution ones. The
    native builders, and the functions that make and use them, are held by the second audit hook
    (_wrap_native); a QueryBuilder holds only its builder's number."""
    import re
    import sys as _sys
    query = _sys.modules.get("deltalake.query")
    qb = getattr(query, "QueryBuilder", None)
    real = getattr(query, "PyQueryBuilder", None)
    table_type = getattr(_sys.modules.get("deltalake"), "DeltaTable", None)
    raw_type = getattr(_sys.modules.get("deltalake._internal"), "RawDeltaTable", None)
    if qb is None or real is None or table_type is None or raw_type is None:
        return
    instance_dict = table_type.__dict__["__dict__"].__get__   # taken now, before learner code can change the class
    comments = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
    strings = re.compile(r"'(?:[^']|'')*'")
    banned = re.compile(r"\b(copy|create|location|insert|delete|update|drop|alter|set|external|merge|load|install|"
                        r"attach|prepare|execute|explain\s+analyze)\b", re.I)

    def allowed(sql: "Any") -> str:
        text = comments.sub(" ", str(sql))
        bare = strings.sub("''", text).strip().rstrip(";").strip()
        if ";" in bare or not re.match(r"(?is)\s*(select|with)\b", bare) or banned.search(bare):
            raise PermissionError("An Academy exercise runs one SELECT (or WITH ... SELECT) over the tables "
                                  "registered with the QueryBuilder.")
        return str(sql)

    def settings(session_config: "Any") -> "dict[str, str] | None":
        if session_config is None:
            return None
        out = {str(k): str(v) for k, v in dict(session_config).items()}
        for key in out:
            if not key.startswith("datafusion.execution."):
                raise PermissionError("An Academy exercise can set only datafusion.execution settings.")
        return out

    builders: "dict[int, Any]" = {}
    make, register_on, execute_on = real, real.register, real.execute   # unbound, taken now
    table_uri = raw_type.table_uri
    first_word = re.compile(r"(?is)\s*(select|with)\b")

    # new, register and run are held by the second audit hook and run inside it, so they take only
    # exact plain values, call nothing of the caller's (no str(), dict() or attribute lookup on what
    # they are given) and only what they were given when they were made (defaults): RawDeltaTable and
    # PyQueryBuilder can be changed later. Their wrappers below make the values plain first.
    def in_hook(sql: str, *, _comments: "Any" = comments, _strings: "Any" = strings, _first: "Any" = first_word,
                _banned: "Any" = banned, _err: "type[Exception]" = PermissionError) -> str:
        bare = _strings.sub("''", _comments.sub(" ", sql)).strip().rstrip(";").strip()
        if ";" in bare or _first.match(bare) is None or _banned.search(bare) is not None:
            raise _err("An Academy exercise runs one SELECT (or WITH ... SELECT) over the tables "
                       "registered with the QueryBuilder.")
        return sql

    def file_path(uri: str, *, _len: "Callable[[Any], int]" = len, _int: type = int, _bytes: type = bytes,
                  _decode: "Callable[..., str]" = bytes.decode, _err: "type[Exception]" = PermissionError,
                  _hex: "frozenset[str]" = frozenset("0123456789abcdefABCDEF")) -> str:
        """A local file:// URL as a path (percent signs decoded as urllib.parse.unquote does, /C:/x as
        C:/x); anything else as it is."""
        if not uri.startswith("file:///"):
            return uri
        out = b""
        rest = uri[7:]
        i = 0
        while i < _len(rest):
            if rest[i] == "%" and i + 2 < _len(rest) and rest[i + 1] in _hex and rest[i + 2] in _hex:
                out += _bytes((_int(rest[i + 1:i + 3], 16),))
                i += 3
            else:
                out += rest[i].encode("utf-8", "surrogatepass")
                i += 1
        path = _decode(out, "utf-8", "surrogateescape")
        return path[1:] if _len(path) > 2 and path[2] == ":" else path   # /C:/x on Windows

    def builder_for(number: "Any", *, _type: type = type, _int: type = int, _builders: "dict[int, Any]" = builders,
                    _err: "type[Exception]" = PermissionError) -> "Any":
        if _type(number) is not _int or number not in _builders:
            raise _err("An Academy exercise can use only the QueryBuilder it made.")
        return _builders[number]

    def new(session_config: "Any", *, _type: type = type, _str: type = str, _dict: type = dict, _len: "Callable[[Any], int]" = len,
            _make: "Any" = make, _builders: "dict[int, Any]" = builders, _err: "type[Exception]" = PermissionError) -> int:
        if session_config is not None:
            if _type(session_config) is not _dict:
                raise _err("An Academy exercise gives the QueryBuilder its settings as plain text.")
            for key, value in _dict.items(session_config):
                if _type(key) is not _str or _type(value) is not _str:
                    raise _err("An Academy exercise gives the QueryBuilder its settings as plain text.")
                if not key.startswith("datafusion.execution."):
                    raise _err("An Academy exercise can set only datafusion.execution settings.")
        _builders[_len(_builders) + 1] = _make(None if session_config is None else _dict(session_config))
        return _len(_builders)

    def register_table(number: "Any", table_name: "Any", delta_table: "Any", *, _type: type = type, _str: type = str,
                 _dict: type = dict, _table_type: type = table_type, _raw_type: type = raw_type,
                 _fields: "Callable[[Any], Any]" = instance_dict, _uri: "Callable[[Any], Any]" = table_uri,
                 _register: "Callable[..., Any]" = register_on, _path: "Callable[[str], str]" = file_path,
                 _check: "Callable[[str, str], None]" = check_path, _builder_for: "Callable[[Any], Any]" = builder_for,
                 _err: "type[Exception]" = PermissionError) -> None:
        builder = _builder_for(number)
        if _type(table_name) is not _str:
            raise _err("An Academy exercise gives the QueryBuilder a table name as plain text.")
        if _type(delta_table) is not _table_type:
            raise _err("An Academy exercise registers a deltalake.DeltaTable with the QueryBuilder.")
        fields = _fields(delta_table)
        if _type(fields) is not _dict:   # a learner can set an instance's __dict__ to a dict subclass
            raise _err("An Academy exercise registers a deltalake.DeltaTable with the QueryBuilder.")
        raw = None
        for key, value in _dict.items(fields):
            if _type(key) is _str and key == "_table":
                raw = value
        if _type(raw) is not _raw_type:
            raise _err("An Academy exercise registers a deltalake.DeltaTable with the QueryBuilder.")
        uri = _uri(raw)
        if _type(uri) is not _str:
            raise _err("An Academy exercise registers a Delta table in its own folder.")
        _check(_path(uri), "a Delta table")
        _register(builder, table_name=table_name, delta_table=raw)

    def run(number: "Any", sql: "Any", *, _type: type = type, _str: type = str, _execute: "Callable[..., Any]" = execute_on,
            _allowed: "Callable[[str], str]" = in_hook, _builder_for: "Callable[[Any], Any]" = builder_for,
            _err: "type[Exception]" = PermissionError) -> "Any":
        builder = _builder_for(number)
        if _type(sql) is not _str:
            raise _err("An Academy exercise gives the QueryBuilder its SQL as plain text.")
        return _execute(builder, _allowed(sql))


    to_new, to_register, to_execute = held(new), held(register_table), held(run)

    def builder(number: int) -> "Any":
        """What QueryBuilder calls on its builder; the native builder stays with the hook."""
        class _Builder:
            __slots__ = ()

            def register(self, table_name: str, delta_table: "Any") -> None:
                _through(to_register, (number, str(table_name), delta_table), {})

            def execute(self, sql: "Any") -> "Any":
                return _through(to_execute, (number, allowed(sql)), {})

        return _Builder()

    def __init__(self: "Any", session_config: "dict[str, Any] | None" = None) -> None:
        self._query_builder = builder(_through(to_new, (settings(session_config),), {}))

    def execute(self: "Any", sql: "Any") -> "Any":
        return self._query_builder.execute(allowed(sql))

    def register(self: "Any", table_name: str, delta_table: "Any") -> "Any":
        """The DeltaTable itself goes to the hook, which takes its table from it."""
        self._query_builder.register(table_name, delta_table)
        return self

    qb.__init__, qb.execute, qb.register = __init__, execute, register
    refuse = _refused("deltalake's PyQueryBuilder; use deltalake.QueryBuilder")
    for modname in ("deltalake.query", "deltalake._internal", "deltalake"):
        mod = _sys.modules.get(modname)
        if mod is not None and getattr(mod, "PyQueryBuilder", None) is real:
            setattr(mod, "PyQueryBuilder", refuse)  # noqa: B010 - replaces deltalake's own


def _lock_duckdb(db: "Any", work: str, check: "Callable[[Any, str], None]") -> "tuple[Any, Any, Any, str, Any] | None":
    """Every DuckDB connection, the module's default one included, reads only the workspace and
    installs or auto-loads no extension.

    DuckDB keeps extensions under HOME, which is inside the workspace here, so its extension folder is
    moved first to one outside the workspace and allowed_directories that is never created (a random
    name at the top of the workspace's drive). With autoinstall and autoload off as well, INSTALL and
    LOAD of any extension fail, and the extensions built into DuckDB (parquet, json, icu) work as before.

    ``duckdb.connect`` and the native ``_duckdb.connect`` (and any module that holds it) become one
    function that asks the second audit hook (_install) for the connection. That hook alone keeps
    DuckDB's own connect, and it opens each connection with the three extension settings in its config,
    ahead of the learner's own, so they hold while DuckDB applies the rest of it (a TimeZone setting,
    say, would otherwise look for ICU before the SET statements run). Returns what that hook needs,
    or None when DuckDB's connect can't be replaced (its module-level calls are then refused)."""
    def quoted(text: str) -> str:
        return "'" + text.replace("'", "''") + "'"

    no_extensions = os.path.join(os.path.splitdrive(work)[0] + os.sep, "kf-no-extensions-" + os.urandom(16).hex())
    at_open: "tuple[tuple[str, Any], ...]" = (
        ("extension_directory", no_extensions), ("autoinstall_known_extensions", False),
        ("autoload_known_extensions", False))
    async_threads: "tuple[str, ...]" = ()
    if not str(getattr(db, "__version__", "1.0")).startswith(("0.", "1.")):
        # DuckDB 2.0 starts 16 I/O threads with each connection, each with its own stack: about 150 MB
        # a connection that the memory limit counts (RLIMIT_DATA on Linux), against 30 MB on DuckDB 1.x,
        # so a few connections used most of an exercise's 1 GB. One is enough for files on this PC.
        at_open += (("async_threads", 1),)
        async_threads = ("SET async_threads = 1",)
    settings = ("SET extension_directory = " + quoted(no_extensions),
                "SET autoinstall_known_extensions = false", "SET autoload_known_extensions = false",
                "SET allowed_directories = [" + quoted(work) + "]",
                "SET enable_external_access = false", "SET memory_limit = '1GB'", *async_threads,
                "SET lock_configuration = true")
    native = sys.modules.get("_duckdb")
    connection = getattr(native, "DuckDBPyConnection", None) or getattr(db, "DuckDBPyConnection", None)
    execute = getattr(connection, "execute", None)   # unbound, taken now: the class can be changed later
    original = db.connect
    plain, audit = (str, bool, int, float), sys.audit

    def locked(database: "Any" = ":memory:", read_only: "Any" = False, config: "Any" = None) -> "Any":
        if isinstance(database, os.PathLike):
            database = os.fspath(database)
        if database is None:
            database = ":memory:"
        if not isinstance(database, str):
            raise TypeError("duckdb.connect takes a database file name or ':memory:'.")
        if database != "" and not database.startswith(":memory:"):
            check(database, "a DuckDB database")   # refused unless it is in the workspace
            database = os.path.normpath(os.path.join(work, database))
        given = {str(k): (v if type(v) in plain else str(v)) for k, v in dict(config or {}).items()}
        box: "list[Any]" = []
        audit("academy.duckdb.connect", str(database), bool(read_only), given, box)
        if len(box) != 1:
            raise PermissionError("An Academy exercise can't open a DuckDB connection here.")
        if isinstance(box[0], BaseException):
            raise box[0]
        return box[0]

    try:
        if async_threads and callable(getattr(db, "set_default_connection", None)):
            # made by DuckDB, the default connection would start its 16 I/O threads before the SET below
            # stops them, which a tight memory limit can't hold: it is opened here with one, like the rest
            db.set_default_connection(original(":memory:", False, dict(at_open)))
        default = db.default_connection() if callable(getattr(db, "default_connection", None)) else db.default_connection
        if execute is None:
            raise LookupError("DuckDB's connection class")
        for s in settings:
            default.execute(s)
    except Exception:  # noqa: BLE001 - fail closed: the module-level calls would use an unlocked connection
        for name in ("sql", "query", "execute", "executemany", "read_csv", "read_json", "read_parquet",
                     "from_csv_auto", "from_parquet", "from_query", "query_df", "table", "view", "values",
                     "from_df", "from_arrow", "install_extension", "load_extension", "cursor", "connect"):
            for mod in (db, native):
                if mod is not None and hasattr(mod, name):
                    setattr(mod, name, _refused(f"duckdb.{name}"))
        return None
    for mod in list(sys.modules.values()):   # duckdb, _duckdb and anything that imported connect by name
        if mod is None:
            continue
        try:
            names = [n for n, v in vars(mod).items() if v is original]
        except TypeError:
            continue
        for n in names:
            try:
                setattr(mod, n, locked)
            except (AttributeError, TypeError):
                pass
    db.connect = locked
    return (original, at_open, settings, work, execute)


try:
    _main()
except SystemExit:
    raise
except BaseException:  # noqa: BLE001 - the learner's error, shown as Python would, then a non-zero exit
    import traceback
    traceback.print_exc()
    sys.exit(1)
