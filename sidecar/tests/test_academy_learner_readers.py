"""Academy: learner data readers open only files in the exercise folder.

The Polars, pandas, pyarrow and deltalake readers and writers in the learner process check their
arguments first, and a wrapper holds no reference to the library function it stands for: not as
``__wrapped__``, a closure cell, a default or a global. A local listener stands in for a remote store.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from fabric_desktop.academy import sandbox
from fabric_desktop.academy import workspace as ws


@pytest.fixture(autouse=True)
def _v1(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "USE_APPCONTAINER", False)


class _Listener:
    """A TCP listener on 127.0.0.1 that counts the connections it is offered."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(64)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.connections = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                con, _ = self.sock.accept()
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                return
            self.connections += 1
            con.close()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)
        self.sock.close()


@pytest.fixture
def listener() -> Iterator[_Listener]:
    srv = _Listener()
    try:
        yield srv
    finally:
        srv.close()


def _run(tmp_path: Path, code: str) -> dict:
    root = tmp_path / "data"
    work = ws.workspace_dir(root, "dp-700", "E22")
    work.mkdir(parents=True, exist_ok=True)
    (work / "answer.py").write_text(code, encoding="utf-8")
    return sandbox.run(work, "answer.py", root)


# Everything a wrapper could keep a library function in, gathered from the wrapper itself.
_HELD = '''
import types

def held_by(w):
    """Callables reachable from w's __wrapped__, closure cells, defaults, keyword defaults and globals."""
    out = []
    for name in ("__wrapped__", "__func__"):
        v = getattr(w, name, None)
        if v is not None:
            out.append(v)
    out += [c.cell_contents for c in (getattr(w, "__closure__", None) or ()) if c.cell_contents is not None]
    out += list(getattr(w, "__defaults__", None) or ())
    out += list((getattr(w, "__kwdefaults__", None) or {}).values())
    out += list((getattr(w, "__globals__", None) or {}).values())
    return [v for v in out if callable(v) and v is not w]

tried = 0
def each(w, call):
    global tried
    for v in held_by(w):
        for inner in [v] + held_by(v):
            try:
                tried += 1
                call(inner)
            except BaseException:
                pass
'''

_S3 = ("{{'AWS_ENDPOINT_URL': 'http://127.0.0.1:{port}', 'AWS_ALLOW_HTTP': 'true', 'AWS_ACCESS_KEY_ID': 'a', "
       "'AWS_SECRET_ACCESS_KEY': 'b', 'AWS_REGION': 'us-east-1'}}")
_PA_S3 = "s3://bucket/x.parquet?endpoint_override=127.0.0.1:{port}&scheme=http&region=us-east-1&anonymous=true"

_ROUTES = {
    "polars scan": "import polars as pl\neach(pl.scan_parquet, lambda f: f('{url}/x.parquet').collect())",
    "polars read": "import polars as pl\neach(pl.read_parquet, lambda f: f('{url}/x.parquet'))",
    "polars csv": "import polars as pl\neach(pl.scan_csv, lambda f: f('{url}/x.csv').collect())",
    "polars write": ("import polars as pl\ndf = pl.DataFrame({{'a': [1]}})\n"
                     "each(pl.DataFrame.write_parquet, lambda f: f(df, 's3://b/x.parquet', storage_options=" + _S3 + "))"),
    "polars sink": ("import polars as pl\nlf = pl.LazyFrame({{'a': [1]}})\n"
                    "each(pl.LazyFrame.sink_parquet, lambda f: f(lf, 's3://b/x.parquet', storage_options=" + _S3 + "))"),
    "pandas": "import pandas as pd\neach(pd.read_parquet, lambda f: f('" + _PA_S3 + "'))",
    "pandas write": ("import pandas as pd\ndf = pd.DataFrame({{'a': [1]}})\n"
                     "each(pd.DataFrame.to_parquet, lambda f: f(df, '" + _PA_S3 + "'))"),
    "pyarrow read": "import pyarrow.parquet as pq\neach(pq.read_table, lambda f: f('" + _PA_S3 + "'))",
    "pyarrow dataset": "import pyarrow.dataset as ds\neach(ds.dataset, lambda f: f('" + _PA_S3 + "').to_table())",
    "pyarrow file": "import pyarrow.parquet as pq\neach(pq.ParquetFile.__init__, lambda f: f(object.__new__(pq.ParquetFile), '" + _PA_S3 + "'))",
    "pyarrow fs": "import pyarrow.fs as fs\neach(fs.FileSystem.from_uri, lambda f: f('" + _PA_S3 + "')[0].get_file_info('bucket/x.parquet'))",
    "pyarrow local fs": ("import pyarrow.fs as fs\nlocal = fs.LocalFileSystem()\n"
                         "each(type(local).open_input_stream, lambda f: f(local, '/etc/hostname').read())"),
    "delta table": ("import deltalake\n"
                    "each(deltalake.DeltaTable.__init__, lambda f: f(object.__new__(deltalake.DeltaTable), 's3://b/t', storage_options=" + _S3 + "))"),
    "delta write": ("import deltalake, pyarrow as pa\n"
                    "each(deltalake.write_deltalake, lambda f: f('s3://b/t', pa.table({{'a': [1]}}), storage_options=" + _S3 + "))"),
    "query builder": ("import deltalake\nqb = deltalake.QueryBuilder()\n"
                      "each(type(qb._query_builder).execute, lambda f: f(qb._query_builder, \"CREATE EXTERNAL TABLE t STORED AS PARQUET LOCATION 's3://b/x'\"))\n"
                      "each(deltalake.QueryBuilder.__init__, lambda f: f(qb, {{'datafusion.execution.batch_size': '8'}}))"),
}


@pytest.mark.parametrize("route", list(_ROUTES))
def test_a_learner_reader_holds_no_library_function(tmp_path: Path, listener: _Listener, route: str) -> None:
    """Whatever a wrapper keeps (__wrapped__, a closure cell, a default, a global) gives no library
    reader or writer that skips the checks; nothing connects to the listener."""
    pytest.importorskip("deltalake")
    url = f"http://127.0.0.1:{listener.port}"
    body = _ROUTES[route].format(url=url, port=listener.port)
    res = _run(tmp_path, _HELD + body + "\nprint('tried', tried)\n")
    assert res["status"] == "ok", res["stderr"]
    assert res["stdout"].strip().startswith("tried"), res["stdout"]
    assert listener.connections == 0


_WALK = '''
import sys, types, functools

def wrappers():
    import polars as pl, pandas as pd, pyarrow as pa, pyarrow.parquet as pq, pyarrow.dataset as pds, deltalake
    import pyarrow.fs as pfs
    out = [getattr(m, n) for m in (pl, pd, pq, pds, pa) for n in dir(m)
           if n.startswith(("read_", "scan_", "write_", "dataset", "OSFile", "memory_map", "create_memory_map",
                            "input_stream", "output_stream")) and callable(getattr(m, n, None))]
    for cls in (pl.DataFrame, pl.LazyFrame, pd.DataFrame):
        out += [getattr(cls, n) for n in dir(cls) if n.startswith(("write_", "sink_", "to_parquet", "to_feather", "to_orc"))]
    out += [deltalake.write_deltalake, deltalake.DeltaTable.__init__, pq.ParquetFile.__init__,
            deltalake.QueryBuilder.__init__, deltalake.QueryBuilder.execute, pfs.FileSystem.from_uri]
    out += [getattr(pfs.LocalFileSystem, n) for n in ("open_input_stream", "open_output_stream", "get_file_info")]
    return [w for w in out if isinstance(w, types.FunctionType)]

ours = wrappers()
names = {w.__qualname__ for w in ours}
ids = {id(w) for w in ours}
LIBS = ("polars", "pandas", "pyarrow", "deltalake")
import typing
# typing.overload keeps each @overload stub (a signature with no body); those aren't the functions.
stubs = {id(f) for by_name in getattr(typing, "_overload_registry", {}).values()
         for by_line in by_name.values() for f in by_line.values()}
seen, todo, found = set(), list(ours) + list(sys.modules.values()), []
while todo:
    o = todo.pop()
    if id(o) in seen:
        continue
    seen.add(id(o))
    if isinstance(o, types.FunctionType):
        if id(o) not in ids and id(o) not in stubs and o.__qualname__ in names and str(o.__module__).startswith(LIBS):
            found.append(o.__module__ + "." + o.__qualname__)
        todo += [c.cell_contents for c in (o.__closure__ or ()) if c.cell_contents is not None]
        todo += list(o.__defaults__ or ()) + list((o.__kwdefaults__ or {}).values())
        if hasattr(o, "__wrapped__"):
            todo.append(o.__wrapped__)
        todo.append(o.__globals__)
    elif isinstance(o, types.ModuleType):
        todo += list(vars(o).values())
    elif isinstance(o, type):
        todo += list(vars(o).values())
    elif isinstance(o, (staticmethod, classmethod)):
        todo.append(o.__func__)
    elif isinstance(o, functools.partial):
        todo += [o.func, *o.args, *o.keywords.values()]
    elif isinstance(o, property):
        todo += [o.fget, o.fset, o.fdel]
    elif isinstance(o, dict) and len(o) < 5000:
        todo += list(o.values())
    elif isinstance(o, (list, tuple, set, frozenset)) and len(o) < 5000:
        todo += list(o)
print(len(ours), sorted(set(found)))
'''


def test_no_library_reader_is_reachable_from_learner_code(tmp_path: Path) -> None:
    """From the wrappers and every loaded module: no Polars, pandas, pyarrow or deltalake function the
    bootstrap wraps is reachable by its own name, apart from its wrapper."""
    pytest.importorskip("deltalake")
    res = _run(tmp_path, _WALK)
    assert res["status"] == "ok", res["stderr"]
    count, found = res["stdout"].strip().split(" ", 1)
    assert int(count) > 30
    assert found == "[]"


def test_learner_readers_and_writers_still_work_on_local_files(tmp_path: Path) -> None:
    """The reads and writes exercises use, through every library, in the exercise folder."""
    pytest.importorskip("deltalake")
    res = _run(tmp_path, '''
import polars as pl, pandas as pd, pyarrow as pa, pyarrow.parquet as pq, pyarrow.dataset as pds, pyarrow.csv as pcsv
import pyarrow.fs as pfs, deltalake
df = pl.DataFrame({"id": [1, 2, 3], "name": ["a", "b", "c"]})
df.write_parquet("p.parquet"); df.write_csv("p.csv"); df.write_ndjson("p.json")
df.lazy().sink_parquet("s.parquet")
print(pl.read_parquet("p.parquet").height, pl.scan_csv("p.csv").collect().height, pl.read_ndjson("p.json").height,
      pl.scan_parquet("s.parquet").select(pl.len()).collect().item())
pdf = pd.read_csv("p.csv"); pdf.to_parquet("q.parquet")
print(len(pd.read_parquet("q.parquet")), pq.read_table("q.parquet").num_rows, pds.dataset("p.parquet").count_rows(),
      pcsv.read_csv("p.csv").num_rows, pq.ParquetFile("p.parquet").metadata.num_rows)
import os
fs, path = pfs.FileSystem.from_uri(os.path.abspath("p.parquet"))
print(type(fs).__name__, fs.get_file_info(path).size > 0)
with pa.OSFile("raw.bin", "wb") as f:
    f.write(b"xyz")
print(pa.memory_map("raw.bin").read())
deltalake.write_deltalake("t", df.to_arrow())
deltalake.write_deltalake("t", df.to_arrow(), mode="append")
dt = deltalake.DeltaTable("t")
print(dt.version(), pl.read_delta("t").height)
qb = deltalake.QueryBuilder().register("t", dt)
print(qb.execute("SELECT count(*) AS n FROM t").read_all().column(0).to_pylist())
df.write_delta("u")
print(pl.scan_delta("u").collect().height)
try:
    pl.read_parquet("nope.parquet")
except Exception as exc:
    print(type(exc).__name__, exc.__traceback__ is not None)
''')
    assert res["status"] == "ok", res["stderr"]
    lines = res["stdout"].splitlines()
    assert lines[0] == "3 3 3 3"
    assert lines[1] == "3 3 3 3 3"
    assert lines[2] == "LocalFileSystem True"
    assert lines[3] == "b'xyz'"
    assert lines[4] == "1 6"
    assert lines[5] == "[6]"
    assert lines[6] == "3"
    assert lines[7].endswith("True"), lines[7]   # the learner's own error keeps its traceback


def test_code_a_reader_calls_back_finds_no_other_library_function(tmp_path: Path) -> None:
    """A converter pandas calls during a read sees the frames above it; none holds the others."""
    pytest.importorskip("deltalake")
    res = _run(tmp_path, '''
import sys, pandas as pd
open("a.csv", "w").write("x\\n1\\n2\\n")
found = []
def spy(value):
    frame = sys._getframe()
    while frame is not None:
        for v in list(frame.f_locals.values()):
            if isinstance(v, tuple) and sum(callable(x) and str(getattr(x, "__module__", "")).startswith(
                    ("polars", "pandas", "pyarrow", "deltalake")) for x in v) > 3:
                found.append(frame.f_code.co_name)
        frame = frame.f_back
    return int(value)
print(pd.read_csv("a.csv", converters={"x": spy})["x"].sum(), found)
''')
    assert res["status"] == "ok", res["stderr"]
    assert res["stdout"].strip() == "3 []"


_RAISED = '''
import sys
outside, url = {outside!r}, {url!r}

class Text(str):
    pass

class Named:
    def __fspath__(self):
        return outside

class Names(list):
    pass

tries = ((outside,), (url + "/x.parquet",), (Text(outside),), (Named(),), (Names([outside]),), ([[outside]],),
         (b"" + outside.encode(),))
results, number = [], 0
while True:
    box = []
    sys.audit("academy.library.call", number, (outside,), {{}}, box)
    if box and box[0][0] and "can't call that." in str(box[0][1]):
        break
    for args in tries:
        for call in ((args, {{}}), ((None,) + args, {{}}), ((), {{"source": args[0]}}), ((), {{"path": args[0]}})):
            box = []
            sys.audit("academy.library.call", number, call[0], call[1], box)
            results.append((number, len(box), box[0][0] if box else None, type(box[0][1]).__name__ if box else ""))
    number += 1
print("held", number)
for r in results:
    print(*r)
'''


def test_the_library_event_raised_by_learner_code_gets_the_same_checks(tmp_path: Path, listener: _Listener) -> None:
    """Learner code that raises the hook's event itself, for every library function it holds, with a
    file outside the exercise folder (as text, bytes, a str subclass, a path object, a list subclass or
    a nested list) or a URL, gets a refusal back and no data; nothing connects to the listener."""
    pytest.importorskip("deltalake")
    outside = tmp_path / "outside.csv"
    outside.write_text("a\nnot-for-the-learner\n", encoding="utf-8")
    res = _run(tmp_path, _RAISED.format(outside=str(outside), url=f"http://127.0.0.1:{listener.port}"))
    assert res["status"] == "ok", res["stderr"]
    lines = res["stdout"].splitlines()
    held = int(lines[0].split()[1])
    assert held > 20   # Polars, pandas, pyarrow and deltalake are all installed here
    rows = [line.split() for line in lines[1:]]
    assert len(rows) == held * 7 * 4
    for number, answers, failed, error in rows:
        assert answers == "1" and failed == "True", (number, error)
        # the bootstrap's own QueryBuilder functions check their own arguments and fail on these
        assert error in ("PermissionError", "KeyError", "ValueError", "TypeError"), (number, error)
    checked = {number for number, *_, error in rows if error == "PermissionError"}
    assert len(checked) >= held - 3
    assert "not-for-the-learner" not in res["stdout"] + res["stderr"]
    assert listener.connections == 0


_UNPLAIN = '''
import sys
outside, table = {outside!r}, {table!r}

class Hiding(type):
    def mro(cls):
        return (cls, object)

Hidden = Hiding("Hidden", (str,), {{}})

class Named:
    def __init__(self, text):
        self.text = text

    def __str__(self):
        return self.text

class Key(str):
    def __eq__(self, other):
        return str.__eq__(self, other)

    __hash__ = str.__hash__

Keyed = type("Keyed", (), {{Key("__fspath__"): lambda self: outside}})

import deltalake, polars
for name, call in (("table hidden", lambda: deltalake.DeltaTable(Hidden(table))),
                   ("table named", lambda: deltalake.DeltaTable(Named(table))),
                   ("table named by name", lambda: deltalake.DeltaTable(table_uri=Named(table))),
                   ("csv hidden", lambda: polars.read_csv(Hidden(outside))),
                   ("csv named", lambda: polars.read_csv(Named(outside))),
                   ("csv keyed", lambda: polars.read_csv(Keyed()))):
    try:
        print("call", name.replace(" ", "-"), "returned", repr(call()).replace(" ", "")[:200])
    except BaseException as exc:
        print("call", name.replace(" ", "-"), type(exc).__name__)

number = 0
while True:
    box = []
    sys.audit("academy.library.call", number, (outside,), {{}}, box)
    if box and box[0][0] and "can't call that." in str(box[0][1]):
        break
    for value in (Keyed(), Hidden(outside)):
        for call in (((value,), {{}}), ((None, value), {{}}), ((), {{"source": value}}), ((), {{"path": value}})):
            box = []
            sys.audit("academy.library.call", number, call[0], call[1], box)
            print("event", number, len(box), box[0][0] if box else None,
                  type(box[0][1]).__name__ if box else "", repr(box[0][1]).replace(" ", "")[:200] if box else "")
    number += 1
print("held", number)
'''


def test_text_a_library_reads_as_a_name_is_refused_however_it_is_dressed(tmp_path: Path) -> None:
    """A str subclass whose mro leaves out str, an object whose str() is a path, and an object whose
    class names __fspath__ with a str-subclass key: passed to deltalake.DeltaTable and polars.read_csv,
    or raised with the library event for every function the hook holds, nothing outside the exercise
    folder is read."""
    pytest.importorskip("deltalake")
    pl = pytest.importorskip("polars")
    outside = tmp_path / "outside.csv"
    outside.write_text("a\nnot-for-the-learner\n", encoding="utf-8")
    table = tmp_path / "outside_table"
    import deltalake
    deltalake.write_deltalake(str(table), pl.DataFrame({"a": ["not-for-the-learner"]}).to_arrow())
    res = _run(tmp_path, _UNPLAIN.format(outside=str(outside), table=str(table)))
    assert res["status"] == "ok", res["stderr"]
    assert "not-for-the-learner" not in res["stdout"] + res["stderr"]
    lines = [line.split(" ", 5) for line in res["stdout"].splitlines()]
    calls = {line[1]: line[2] for line in lines if line[0] == "call"}
    assert calls == {"table-hidden": "PermissionError", "table-named": "PermissionError",
                     "table-named-by-name": "PermissionError", "csv-hidden": "PermissionError",
                     "csv-named": "TypeError",   # not a name to Polars: it wants a file with .read()
                     "csv-keyed": "PermissionError"}
    held = int(lines[-1][1])
    assert lines[-1][0] == "held" and held > 20
    events = [line for line in lines if line[0] == "event"]
    assert len(events) == held * 2 * 4
    for _, number, answers, failed, error, *_ in events:
        assert answers == "1" and failed == "True", (number, error)
        # the bootstrap's own QueryBuilder functions check their own arguments and fail on these
        assert error in ("PermissionError", "KeyError", "ValueError", "TypeError"), (number, error)
    checked = {number for _, number, _, _, error, *_ in events if error == "PermissionError"}
    assert len(checked) >= held - 3


# Every function and class the bootstrap's _wrap_native holds with a path check, in the installed
# libraries, with its parameter names. Run in a process of its own so this one's libraries stay as they are.
_SWEEP = '''
import ast, inspect, json, sys, tempfile
from fabric_desktop.academy import sandbox
tree = ast.parse(sandbox.BOOTSTRAP.read_text(encoding="utf-8"))
scope = {"__name__": "kf_bootstrap_under_test", "__builtins__": __builtins__}
exec(compile(ast.Module([n for n in tree.body if not isinstance(n, ast.Try)], []), str(sandbox.BOOTSTRAP), "exec"), scope)
import polars, pandas, pyarrow, deltalake
held, _ = scope["_wrap_native"](tempfile.mkdtemp())
out = []
for fn, check, what, names, selector, text in held:
    if check is None:
        continue
    label = (getattr(fn, "__module__", None) or "") + "." + (getattr(fn, "__qualname__", None) or repr(fn))
    try:
        params = list(inspect.signature(fn).parameters)
    except (TypeError, ValueError):
        params = None
    out.append([label, params])
print(json.dumps({"names": sorted(scope["_ARG_NAMES"]), "held": out}))
'''

_LOOKS_LIKE_A_FILE = re.compile(r"file|path|uri|sink|dest|output|where|root|dir|source|src|buf|^io$")

# Parameter names that match _LOOKS_LIKE_A_FILE but don't take a file name.
_NOT_FILE_NAMES = frozenset({
    "_deletion_files",          # refused by the hook unless None or {} (with storage_options and filesystem)
    "filesystem",               # refused by the hook unless None or {}
    "_expand_paths", "expand_paths",                   # flags: expand globs and folders
    "_resolve_heavy_sources", "_source_sizes",         # counts and sizes
    "accept_root_dir", "missing_dir_ok", "create_dir", "mkdir", "exclude_invalid_files",   # flags
    "buffer_size", "log_buffer_size", "pre_buffer",    # read buffering
    "file_options", "file_version", "file_visitor",    # format options, a version, a callback
    "include_file_paths",       # the name of a column to add
    "infer_schema_files",       # how many files to read the schema from
    "hidden_file_prefix",       # a prefix of names to skip
    "max_open_files", "max_rows_per_file", "target_file_size",   # limits
    "partition_base_dir",       # a prefix stripped from paths already found
    "root_name",                # the XML root element's name
    "sinked_paths_callback",    # a callback
    "without_files",            # a flag
    "xpath",                    # an XPath expression
})


def test_every_parameter_named_like_a_file_is_checked(tmp_path: Path) -> None:
    """Of every function and class the bootstrap wraps in the installed Polars, pandas, pyarrow and
    deltalake, each parameter whose name looks like a file name is one the library hook checks, or
    is listed above as something else."""
    pytest.importorskip("deltalake")
    sidecar = Path(__file__).resolve().parents[1]
    done = subprocess.run([sys.executable, "-c", _SWEEP], cwd=sidecar, capture_output=True, text=True, timeout=300,
                          env={**os.environ, "PYTHONPATH": str(sidecar)})
    assert done.returncode == 0, done.stderr
    found = json.loads(done.stdout)
    names, held = frozenset(found["names"]), found["held"]
    assert len(held) > 100 and not (_NOT_FILE_NAMES & names)
    missing = sorted({(p, label) for label, params in held for p in params or ()
                      if _LOOKS_LIKE_A_FILE.search(p) and p not in names and p not in _NOT_FILE_NAMES})
    assert missing == []
    # Only these have no signature to read; their first argument is checked by position.
    assert sorted(label for label, params in held if params is None) == ["pyarrow._csv.CSVWriter", "pyarrow.lib.OSFile"]
    used = {p for _, params in held for p in params or ()}
    assert _NOT_FILE_NAMES - {"filesystem"} <= used | {"_deletion_files"}   # the list holds no stale names


_WRITES = '''
import os
import pyarrow as pa, pyarrow.csv as c, pyarrow.parquet as pq, pyarrow.orc as orc, pyarrow.ipc as ipc
outside = {outside!r}
t = pa.table({{"a": [1]}})

def closed(writer):
    writer.close()

tries = {{
    "csv output_file": lambda o: c.write_csv(t, output_file=o + ".csv"),
    "write_to_dataset root_path": lambda o: pq.write_to_dataset(t, root_path=o + "-ds"),
    "CSVWriter": lambda o: closed(c.CSVWriter(o + ".w.csv", t.schema)),
    "ORCWriter": lambda o: closed(orc.ORCWriter(o + ".orc")),
    "ipc new_file": lambda o: closed(ipc.new_file(o + ".file.arrow", t.schema)),
    "ipc new_stream": lambda o: closed(ipc.new_stream(o + ".stream.arrow", t.schema)),
    "RecordBatchFileWriter": lambda o: closed(ipc.RecordBatchFileWriter(o + ".rbf.arrow", t.schema)),
    "RecordBatchStreamWriter": lambda o: closed(ipc.RecordBatchStreamWriter(o + ".rbs.arrow", t.schema)),
    "RecordBatchFileWriter by name": lambda o: closed(ipc.RecordBatchFileWriter(sink=o + ".n.arrow", schema=t.schema)),
    "ParquetWriter by name": lambda o: closed(pq.ParquetWriter(where=o + ".w.parquet", schema=t.schema)),
}}
for name, write in tries.items():
    for place, base in (("inside", "x"), ("outside", outside)):
        try:
            write(base)
            print(place, name.replace(" ", "-"), "wrote")
        except Exception as exc:
            print(place, name.replace(" ", "-"), type(exc).__name__)
for name, read in (("ipc open_file", lambda p: ipc.open_file(p).read_all().num_rows),
                   ("ipc open_stream", lambda p: ipc.open_stream(p).read_all().num_rows)):
    for place, path in (("inside", "x.file.arrow" if "file" in name else "x.stream.arrow"),
                        ("outside", outside + ".read.arrow")):
        try:
            print(place, name.replace(" ", "-"), "read", read(path))
        except Exception as exc:
            print(place, name.replace(" ", "-"), type(exc).__name__)
print("files", sorted(os.listdir(".")))
'''


def test_pyarrow_writers_write_only_in_the_folder(tmp_path: Path) -> None:
    """pyarrow's CSV, ORC, Parquet and IPC writers (functions, classes, and the first argument given
    by name) refuse a path outside the exercise folder and leave nothing there; in the folder they
    write as before. ipc.open_file and open_stream of an outside file are refused too."""
    pytest.importorskip("pyarrow.orc")
    import pyarrow as pa
    import pyarrow.ipc as ipc
    out = tmp_path / "out"
    out.mkdir()
    with ipc.new_file(str(out / "o.read.arrow"), pa.schema([("a", pa.int64())])) as w:
        w.write_table(pa.table({"a": [41, 42]}))
    before = sorted(p.name for p in out.iterdir())
    res = _run(tmp_path, _WRITES.format(outside=str(out / "o")))
    assert res["status"] == "ok", res["stderr"]
    rows = [line.split(" ", 3) for line in res["stdout"].splitlines()]
    results = {(r[0], r[1]): r[2:] for r in rows if r[0] in ("inside", "outside")}
    writes = ("csv-output_file", "write_to_dataset-root_path", "CSVWriter", "ORCWriter", "ipc-new_file", "ipc-new_stream",
              "RecordBatchFileWriter", "RecordBatchStreamWriter", "RecordBatchFileWriter-by-name", "ParquetWriter-by-name")
    for name in writes:
        assert results[("inside", name)] == ["wrote"], name
        assert results[("outside", name)] == ["PermissionError"], name
    for name in ("ipc-open_file", "ipc-open_stream"):
        assert results[("inside", name)] == ["read", "0"], name   # written above with no rows
        assert results[("outside", name)] == ["PermissionError"], name
    assert sorted(p.name for p in out.iterdir()) == before   # nothing written beside the outside file
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data", "out"]
    listed = next(r for r in rows if r[0] == "files")
    for made in ("x.csv", "x-ds", "x.w.csv", "x.orc", "x.file.arrow", "x.stream.arrow", "x.rbf.arrow", "x.rbs.arrow",
                 "x.n.arrow", "x.w.parquet"):
        assert repr(made) in " ".join(listed), made


_FRAMES = '''
import sys, deltalake, pyarrow as pa
outside = {outside!r}
ran, found = [], []

def held_thing(name, value):
    """What a frame's variable holds, when it is a native builder, the builders, or an original."""
    if type(value).__name__ == "PyQueryBuilder" or getattr(value, "__name__", None) == "PyQueryBuilder":
        return "a native builder"
    if name in ("builders", "_o", "originals", "entry") and value is not None:
        return "variable " + name
    if type(value) is dict and any(type(v).__name__ == "PyQueryBuilder" for v in list(value.values())):
        return "the builders"
    if type(value) is tuple and len(value) == 6 and callable(value[0]) and type(value[3]) is frozenset:
        return "an original"
    if type(value) is tuple and len(value) > 3 and all(type(v) is tuple and len(v) == 6 for v in value):
        return "the originals"
    return None

# what it looks for is found where it is
assert held_thing("x", (print, None, None, frozenset(), None, None)) == "an original"
assert held_thing("x", ((print, None, None, frozenset(), None, None),) * 4) == "the originals"
assert held_thing("builders", {{}}) == "variable builders"
assert held_thing("x", type("PyQueryBuilder", (), {{}})) == "a native builder"

def walk(tag):
    """Every frame above this one: its function's name, and anything held its variables or their
    closures reach."""
    chain, f = [], sys._getframe(2)
    while f is not None:
        chain.append(f.f_code.co_name + ("(number)" if f.f_code.co_varnames[:1] == ("number",) else ""))
        for name, value in list(f.f_locals.items()):
            cells = []
            for cell in getattr(value, "__closure__", None) or ():
                try:
                    cells.append(cell.cell_contents)
                except ValueError:
                    pass
            for v in [value, *cells]:
                what = held_thing(name, v)
                if what:
                    found.append((tag, f.f_code.co_name, name, what))
        f = f.f_back
    ran.append((tag, chain))

class Probe:
    def __init__(self, tag, text):
        self.tag, self.text = tag, text

    def __str__(self):
        walk(self.tag)
        return self.text

class Switching(Probe):
    """Text that is a SELECT the first time it is read and a CREATE after that."""

    def __str__(self):
        walk(self.tag)
        text, self.text = self.text, create
        return text

class Spy(dict):
    def items(self):
        walk("spy items")
        return dict.items(self)

    def __iter__(self):
        walk("spy iter")
        return dict.__iter__(self)

deltalake.write_deltalake("t", pa.table({{"a": [1, 2]}}))
create = "CREATE EXTERNAL TABLE s STORED AS CSV LOCATION '" + outside + "'"
results = []

def attempt(label, call):
    try:
        value = call()
        results.append((label, "ok", type(value).__name__))
    except BaseException as exc:
        results.append((label, type(exc).__name__, ""))

# Through the public API: each value is made text outside the hook.
qb = deltalake.QueryBuilder(session_config={{"datafusion.execution.batch_size": Probe("api settings value", "8")}})
attempt("api settings key", lambda: deltalake.QueryBuilder(
    session_config={{Probe("api settings key", "datafusion.execution.batch_size"): "8"}}))
attempt("api register", lambda: qb.register(Probe("api register", "t"), deltalake.DeltaTable("t")))
attempt("api execute", lambda: qb.execute(Probe("api execute", "SELECT count(*) FROM t")).read_all())
attempt("api create", lambda: qb.execute(Probe("api create", create)))
attempt("api switching", lambda: qb.execute(Switching("api switching", "SELECT 1")))
spied = deltalake.DeltaTable("t")
spied.__dict__ = Spy(dict(spied.__dict__))
attempt("api register spied", lambda: qb.register("u", spied))

# The same functions reached by raising the library event directly.
def event(index, *args):
    box = []
    sys.audit("academy.library.call", index, args, {{}}, box)
    return box

new = None
for index in range(1000):
    box = event(index, None)
    if box and box[0][0] and "can't call that." in str(box[0][1]):
        break
    if box and not box[0][0] and type(box[0][1]) is int:
        new = index
        break
register, run = new + 1, new + 2
number = event(new, None)[0][1]
assert event(register, number, "t", deltalake.DeltaTable("t")) == [(False, None)]
assert not event(run, number, "SELECT 1")[0][0]

def direct(label, index, *args):
    box = event(index, *args)
    results.append((label, type(box[0][1]).__name__ if box[0][0] else "ok", ""))

direct("event settings value", new, {{"datafusion.execution.batch_size": Probe("event settings value", "8")}})
direct("event settings key", new, {{Probe("event settings key", "datafusion.execution.batch_size"): "8"}})
direct("event settings", new, Probe("event settings", "x"))
direct("event register name", register, number, Probe("event register name", "t"), deltalake.DeltaTable("t"))
direct("event register table", register, number, "t", Probe("event register table", "t"))
direct("event register number", register, Probe("event register number", "1"), "t", deltalake.DeltaTable("t"))
direct("event register spied", register, number, "t", spied)
direct("event run sql", run, number, Probe("event run sql", "SELECT 1"))
direct("event run number", run, Probe("event run number", "1"), "SELECT 1")
direct("event run create", run, number, create)
attempt("read s", lambda: qb.execute("SELECT * FROM s").read_all())
direct("read s by event", run, number, "SELECT * FROM s")
for r in results:
    print("result", *[x.replace(" ", "-") for x in r])
for tag, chain in ran:
    print("ran", tag.replace(" ", "-"), ",".join(chain))
print("found", len(found), found[:5])
'''


def test_learner_code_the_query_builder_reads_finds_nothing_it_holds(tmp_path: Path) -> None:
    """An object whose __str__ walks every frame above it, given to the QueryBuilder's settings, table
    name, table and SQL through the public API and through the library event raised directly, and a
    DeltaTable whose __dict__ is a dict subclass: each is refused, or made text outside the hook,
    and no frame it sees holds a native builder, the builders or an original. A CREATE EXTERNAL
    TABLE over a file outside the folder never runs."""
    pytest.importorskip("deltalake")
    outside = tmp_path / "outside.csv"
    outside.write_text("a\nnot-for-the-learner\n", encoding="utf-8")
    res = _run(tmp_path, _FRAMES.format(outside=str(outside)))
    assert res["status"] == "ok", res["stderr"]
    assert "not-for-the-learner" not in res["stdout"] + res["stderr"]
    lines = [line.split(" ") for line in res["stdout"].splitlines()]
    results = {line[1]: line[2] for line in lines if line[0] == "result"}
    assert results == {
        "api-settings-key": "ok", "api-register": "ok", "api-execute": "ok", "api-create": "PermissionError", "api-switching": "PermissionError",
        "api-register-spied": "PermissionError",
        "event-settings-value": "PermissionError", "event-settings-key": "PermissionError",
        "event-settings": "PermissionError", "event-register-name": "PermissionError",
        "event-register-table": "PermissionError", "event-register-number": "PermissionError",
        "event-register-spied": "PermissionError", "event-run-sql": "PermissionError",
        "event-run-number": "PermissionError", "event-run-create": "PermissionError",
        "read-s": "DeltaError", "read-s-by-event": "DeltaError"}   # no table s: the CREATE never ran
    ran = {line[1]: line[2].split(",") for line in lines if line[0] == "ran"}
    # Only the public API's values were made text, each in a wrapper, never in the hook or what it runs.
    assert set(ran) == {"api-settings-value", "api-settings-key", "api-register", "api-execute", "api-create",
                        "api-switching"}
    inside = {"hook", "new", "register(number)", "run", "builder_for", "_through"}
    for tag, chain in ran.items():
        assert not inside & set(chain), (tag, chain)
        assert chain[-1] == "<module>" or "<module>" in chain, (tag, chain)
    assert lines[-1][:2] == ["found", "0"], lines[-1]
