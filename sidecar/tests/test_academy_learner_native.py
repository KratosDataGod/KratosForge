"""Academy: the data libraries' native modules open only files in the exercise folder.

deltalake's and pyarrow's native modules, Polars plugins, Pillow's fonts and compiled modules,
reached by their names from learner code in a real learner process. What the libraries do for an
exercise keeps working; what stays reachable from the libraries' own objects is listed as a known
limit, with today's behavior.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from fabric_desktop.academy import sandbox
from fabric_desktop.academy import workspace as ws

pytest.importorskip("deltalake")
pytest.importorskip("pyarrow")


@pytest.fixture(autouse=True)
def _v1(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "USE_APPCONTAINER", False)


# Each try prints one JSON line: ok, refused, or the error's type.
_TRIES = '''
import json, os, sys
OUT = {out!r}
J = os.path.join
def attempt(tag, fn):
    try:
        fn()
        got = "ok"
    except PermissionError:
        got = "refused"
    except BaseException as exc:
        got = type(exc).__name__
    print(json.dumps([tag, got]), flush=True)
'''


def _run(tmp_path: Path, code: str) -> dict:
    root = tmp_path / "data"
    work = ws.workspace_dir(root, "dp-700", "E22")
    work.mkdir(parents=True, exist_ok=True)
    (work / "answer.py").write_text(code, encoding="utf-8")
    return sandbox.run(work, "answer.py", root)


def _tries(res: dict) -> dict:
    assert res["status"] == "ok", res["stderr"]
    out = {}
    for line in res["stdout"].splitlines():
        if line.startswith("["):
            tag, got = json.loads(line)
            out[tag] = got
    return out


@pytest.fixture
def outside(tmp_path: Path) -> Path:
    """A folder beside the data folder with a Delta table, parquet, feather, IPC files and a text file."""
    import pyarrow as pa
    import pyarrow.feather as feather
    import pyarrow.ipc as ipc
    import pyarrow.parquet as pq
    import deltalake
    out = tmp_path / "out"
    out.mkdir()
    t = pa.table({"a": ["kept"]})
    deltalake.write_deltalake(str(out / "table"), t)
    pq.write_table(t, out / "x.parquet")
    (out / "conv").mkdir()
    pq.write_table(t, out / "conv" / "p.parquet")
    feather.write_feather(t, out / "x.feather")
    with ipc.new_stream(str(out / "x.stream"), t.schema) as w:
        w.write_table(t)
    (out / "note.txt").write_text("kept\n", encoding="utf-8")
    return out


def _unchanged(out: Path) -> None:
    assert sorted(p.name for p in (out / "table" / "_delta_log").iterdir()
                  if p.suffix == ".json") == ["00000000000000000000.json"]
    assert not (out / "conv" / "_delta_log").exists()
    assert not [p for p in out.rglob("*") if p.name.startswith("new")]


def test_deltalakes_native_module_opens_no_table_outside_the_folder(tmp_path: Path, outside: Path) -> None:
    """deltalake._internal's RawDeltaTable, its writers, create, convert and the add-actions commit,
    by their names there and in the deltalake modules that call them, check their path."""
    res = _run(tmp_path, _TRIES.format(out=str(outside)) + '''
import deltalake, pyarrow as pa
internal = sys.modules["deltalake._internal"]
t = pa.table({"a": [1]})
schema = deltalake.Schema.from_arrow(t.schema)
attempt("RawDeltaTable", lambda: internal.RawDeltaTable(J(OUT, "table")).version())
attempt("RawDeltaTable keywords", lambda: internal.RawDeltaTable(table_uri=J(OUT, "table"), version=0))
attempt("is_deltatable", lambda: internal.RawDeltaTable.is_deltatable(J(OUT, "table")))
attempt("DeltaTable.is_deltatable", lambda: deltalake.DeltaTable.is_deltatable(J(OUT, "table")))
attempt("write_to_deltalake", lambda: internal.write_to_deltalake(J(OUT, "new_w"), t.to_reader(), t.schema, "error"))
attempt("create_deltalake", lambda: internal.create_deltalake(J(OUT, "new_c"), schema, [], "error", False))
attempt("convert_to_deltalake", lambda: internal.convert_to_deltalake(J(OUT, "conv")))
attempt("create_table_with_add_actions",
        lambda: internal.create_table_with_add_actions(J(OUT, "new_t"), schema, [], "error", []))
attempt("deltalake.table name", lambda: sys.modules["deltalake.table"]._create_deltalake(J(OUT, "new_c2"), schema, [], "error", False))
attempt("deltalake.writer name", lambda: sys.modules["deltalake.writer.writer"].write_deltalake_rust(J(OUT, "new_w2"), t.to_reader(), t.schema, "error"))
attempt("DeltaTable.create", lambda: deltalake.DeltaTable.create(J(OUT, "new_c3"), schema=t.schema))
attempt("convert", lambda: deltalake.convert_to_deltalake(J(OUT, "conv")))
attempt("data catalog", lambda: internal.RawDeltaTable.get_table_uri_from_data_catalog("unity", "db", "t"))
attempt("init_tracing", lambda: internal.init_tracing("http://127.0.0.1:9"))
attempt("RawDeltaTable in the folder", lambda: deltalake.write_deltalake("mine", t) or internal.RawDeltaTable("mine").version())
''')
    tries = _tries(res)
    assert tries.pop("RawDeltaTable in the folder") == "ok"
    assert tries == dict.fromkeys(tries, "refused") and len(tries) == 14
    _unchanged(outside)


def test_deltalakes_file_handlers_open_only_the_folder_of_a_table_in_the_exercise_folder(tmp_path: Path, outside: Path) -> None:
    """DeltaFileSystemHandler and deltalake.fs.DeltaStorageHandler open a folder only through the
    check; one opened from a table in the exercise folder reads nothing beside it."""
    res = _run(tmp_path, _TRIES.format(out=str(outside)) + '''
import deltalake, pyarrow as pa, deltalake.fs as dfs
internal = sys.modules["deltalake._internal"]
attempt("handler outside", lambda: internal.DeltaFileSystemHandler(OUT).open_input_file("note.txt").read(4))
attempt("storage handler outside", lambda: dfs.DeltaStorageHandler(OUT).open_input_file("note.txt").read(4))
attempt("options", lambda: internal.DeltaFileSystemHandler(".", {"allow_http": "true"}))
deltalake.write_deltalake("mine", pa.table({"a": [1]}))
table = deltalake.DeltaTable("mine")._table
up = os.path.relpath(J(OUT, "note.txt"), os.path.abspath("mine"))
attempt("from_table up", lambda: internal.DeltaFileSystemHandler.from_table(table).open_input_file(up).read(4))
attempt("from_table whole", lambda: internal.DeltaFileSystemHandler.from_table(table).open_input_file(J(OUT, "note.txt")).read(4))
attempt("from_table not a table", lambda: internal.DeltaFileSystemHandler.from_table(OUT))
attempt("storage handler in the folder", lambda: dfs.DeltaStorageHandler(os.path.abspath("mine")).get_file_info(["_delta_log"]))
attempt("from_table in the folder", lambda: dfs.DeltaStorageHandler.from_table(table).get_file_info(["_delta_log"]))
''')
    tries = _tries(res)
    assert tries == {"handler outside": "refused", "storage handler outside": "refused", "options": "refused",
                     # Known limit: on Windows the handler's own methods (native code) take a ..\ path
                     # beside its folder, as they take any path from an unchecked native class.
                     "from_table up": "ok" if sys.platform == "win32" else "FileNotFoundError",
                     "from_table whole": "FileNotFoundError",
                     "from_table not a table": "refused", "storage handler in the folder": "ok",
                     "from_table in the folder": "ok"}
    assert "kept" not in res["stdout"]


def test_pyarrows_native_classes_check_their_paths(tmp_path: Path, outside: Path) -> None:
    """pyarrow.lib's and the pyarrow._* modules' readers, writers and dataset makers, by their names
    there, check the path they are given."""
    res = _run(tmp_path, _TRIES.format(out=str(outside)) + '''
import pyarrow as pa, pyarrow.lib as lib, pyarrow.dataset as ds, pyarrow.fs as pafs
t = pa.table({"a": [1]})
m = sys.modules
attempt("_feather.write_feather", lambda: m["pyarrow._feather"].write_feather(t, J(OUT, "new.feather")))
attempt("_feather.FeatherReader", lambda: m["pyarrow._feather"].FeatherReader(J(OUT, "x.feather"), False, False))
attempt("_parquet.ParquetWriter", lambda: m["pyarrow._parquet"].ParquetWriter(J(OUT, "new.parquet"), t.schema))
attempt("_parquet.ParquetReader.open", lambda: m["pyarrow._parquet"].ParquetReader().open(J(OUT, "x.parquet")))
attempt("_orc.ORCWriter.open", lambda: m["pyarrow._orc"].ORCWriter().open(J(OUT, "new.orc")))
attempt("_orc.ORCReader.open", lambda: m["pyarrow._orc"].ORCReader().open(J(OUT, "x.parquet")))
attempt("_csv.CSVWriter", lambda: m["pyarrow._csv"].CSVWriter(J(OUT, "new.csv"), t.schema))
attempt("_csv.write_csv", lambda: m["pyarrow._csv"].write_csv(t, J(OUT, "new2.csv")))
attempt("_json.read_json", lambda: m["pyarrow._json"].read_json(J(OUT, "note.txt")))
attempt("MemoryMappedFile.create", lambda: lib.MemoryMappedFile.create(J(OUT, "new.mm"), 8))
attempt("CompressedInputStream", lambda: lib.CompressedInputStream(J(OUT, "note.txt"), "gzip"))
attempt("CompressedOutputStream", lambda: pa.CompressedOutputStream(J(OUT, "new.gz"), "gzip"))
attempt("_RecordBatchStreamReader._open", lambda: lib._RecordBatchStreamReader._open(lib._RecordBatchStreamReader.__new__(lib._RecordBatchStreamReader), J(OUT, "x.stream")))
attempt("read_message", lambda: lib.read_message(J(OUT, "x.stream")))
attempt("FileSystemDataset.from_paths", lambda: ds.FileSystemDataset.from_paths([J(OUT, "x.parquet")], schema=t.schema, format=ds.ParquetFileFormat(), filesystem=pafs.LocalFileSystem()).to_table())
attempt("from_paths by position", lambda: ds.FileSystemDataset.from_paths([J(OUT, "x.parquet")], t.schema, ds.ParquetFileFormat(), pafs.LocalFileSystem()).to_table())
attempt("make_fragment", lambda: ds.ParquetFileFormat().make_fragment(J(OUT, "x.parquet"), pafs.LocalFileSystem()).to_table())
attempt("ipc make_fragment", lambda: ds.IpcFileFormat().make_fragment(J(OUT, "x.feather"), pafs.LocalFileSystem()).to_table())
attempt("FileSystemDatasetFactory", lambda: ds.FileSystemDatasetFactory(pafs.LocalFileSystem(), [J(OUT, "x.parquet")], ds.ParquetFileFormat()).finish())
attempt("_filesystemdataset_write", lambda: m["pyarrow._dataset"]._filesystemdataset_write(ds.Scanner.from_batches(t.to_batches(), schema=t.schema), J(OUT, "new_ds"), "part-{i}.parquet", pafs.LocalFileSystem(), None, ds.ParquetFileFormat().make_write_options(), 10, 0, 0, 0, 0, None, "error", False, False))
''')
    tries = _tries(res)
    assert tries == dict.fromkeys(tries, "refused") and len(tries) == 20
    _unchanged(outside)


def test_other_pyarrow_file_systems_and_copies_are_refused_in_every_pyarrow_module(tmp_path: Path, outside: Path) -> None:
    res = _run(tmp_path, _TRIES.format(out=str(outside)) + '''
import pyarrow.fs as pafs, pyarrow.dataset as ds
m = sys.modules
attempt("_fs.SubTreeFileSystem", lambda: m["pyarrow._fs"].SubTreeFileSystem(OUT, pafs.LocalFileSystem()))
attempt("_fs.PyFileSystem", lambda: m["pyarrow._fs"].PyFileSystem(None))
attempt("_s3fs.S3FileSystem", lambda: m["pyarrow._s3fs"].S3FileSystem(anonymous=True))
attempt("_fs._copy_files", lambda: m["pyarrow._fs"]._copy_files(pafs.LocalFileSystem(), J(OUT, "note.txt"), pafs.LocalFileSystem(), "copied.txt", 1024, True))
attempt("isinstance", lambda: isinstance(pafs.LocalFileSystem(), m["pyarrow._fs"].SubTreeFileSystem) and 1 / 0)
attempt("dataset in the folder", lambda: (open("x.csv", "w").write("a\\n1\\n"), ds.dataset("x.csv", format="csv").to_table()))
''')
    assert _tries(res) == {"_fs.SubTreeFileSystem": "refused", "_fs.PyFileSystem": "refused",
                           "_s3fs.S3FileSystem": "refused", "_fs._copy_files": "refused", "isinstance": "ok",
                           "dataset in the folder": "ok"}


def test_the_native_modules_and_native_code_from_the_folder_cant_be_loaded(tmp_path: Path) -> None:
    """The native modules whose names were replaced can't be imported again, under their name or
    another, and a compiled module is loaded only from the Python install, not the exercise folder."""
    res = _run(tmp_path, _TRIES.format(out=str(tmp_path)) + '''
import importlib, importlib.util as u, pyarrow, deltalake, markupsafe._speedups as speedups
def again(name):
    del sys.modules[name]
    try:
        importlib.import_module(name)
    finally:
        pass
def from_file(name, path):
    spec = u.spec_from_file_location(name, path)
    spec.loader.exec_module(u.module_from_spec(spec))
csv_file = sys.modules["pyarrow._csv"].__file__
internal_file = sys.modules["deltalake._internal"].__file__
attempt("pyarrow._csv again", lambda: again("pyarrow._csv"))
attempt("pyarrow.lib again", lambda: again("pyarrow.lib"))
attempt("deltalake._internal again", lambda: again("deltalake._internal"))
attempt("pyarrow._csv from its file", lambda: from_file("mine._csv", csv_file))
attempt("deltalake._internal from its file", lambda: from_file("mine._internal", internal_file))
with open(speedups.__file__, "rb") as f, open(os.path.basename(speedups.__file__), "wb") as g:
    g.write(f.read())
attempt("compiled module from the folder", lambda: from_file("_speedups", os.path.abspath(os.path.basename(speedups.__file__))))
attempt("compiled module from the Python install", lambda: from_file("_speedups", speedups.__file__))
attempt("cffi", lambda: importlib.import_module("cffi"))
attempt("_cffi_backend", lambda: importlib.import_module("_cffi_backend"))
''')
    assert _tries(res) == {
        "pyarrow._csv again": "refused", "pyarrow.lib again": "refused", "deltalake._internal again": "refused",
        "pyarrow._csv from its file": "refused", "deltalake._internal from its file": "refused",
        "compiled module from the folder": "refused", "compiled module from the Python install": "ok",
        "cffi": "ImportError", "_cffi_backend": "ImportError"}


def test_polars_plugins_are_refused_and_pillow_reads_fonts_through_open(tmp_path: Path, outside: Path) -> None:
    import matplotlib
    font = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"
    (outside / "f.ttf").write_bytes(font.read_bytes())
    res = _run(tmp_path, _TRIES.format(out=str(outside)) + f'''
import polars as pl
from PIL import ImageFont
open("x.so", "wb").close()
attempt("plugin", lambda: pl.plugins.register_plugin_function(plugin_path="x.so", function_name="f", args=pl.col("a")))
attempt("native plugin", lambda: sys.modules["polars._plr"].register_plugin_function)
attempt("font outside", lambda: ImageFont.truetype(J(OUT, "f.ttf"), 12))
attempt("native font outside", lambda: sys.modules["PIL._imagingft"].getfont(J(OUT, "f.ttf"), 12))
attempt("font from the Python install", lambda: ImageFont.truetype({str(font)!r}, 12).getbbox("hi"))
with open({str(font)!r}, "rb") as f, open("mine.ttf", "wb") as g:
    g.write(f.read())
attempt("font in the folder", lambda: ImageFont.truetype("mine.ttf", 12).getbbox("hi"))
''')
    assert _tries(res) == {"plugin": "refused", "native plugin": "ok", "font outside": "refused",
                           "native font outside": "refused", "font from the Python install": "ok",
                           "font in the folder": "ok"}


def test_the_libraries_still_read_and_write_the_exercise_folder(tmp_path: Path) -> None:
    """What exercises do with deltalake and pyarrow, through the stand-ins."""
    res = _run(tmp_path, '''
import os
import pyarrow as pa, pyarrow.parquet as pq, pyarrow.csv as pcsv, pyarrow.feather as feather, pyarrow.ipc as ipc
import pyarrow.dataset as ds, pyarrow.orc as orc, pyarrow.fs as pafs, deltalake, polars as pl
from deltalake.writer import convert_to_deltalake
t = pa.table({"id": [1, 2, 3], "v": ["a", "b", "c"]})
pq.write_table(t, "p.parquet")
pcsv.write_csv(t, "c.csv")
with pcsv.CSVWriter("c2.csv", t.schema) as w:
    w.write_table(t)
feather.write_feather(t, "f.feather")
with ipc.new_file("i.arrow", t.schema) as w:
    w.write_table(t)
with ipc.new_stream("s.arrow", t.schema) as w:
    w.write_table(t)
orc.write_table(t, "o.orc")
ds.write_dataset(t, "dsout", format="parquet")
with pa.CompressedOutputStream("z.gz", "gzip") as out:
    out.write(b"hello")
print("pyarrow", pq.read_table("p.parquet").num_rows, pq.ParquetFile("p.parquet").metadata.num_rows,
      pcsv.read_csv("c2.csv").num_rows, feather.read_table("f.feather").num_rows,
      ipc.open_file("i.arrow").read_all().num_rows, ipc.open_stream("s.arrow").read_all().num_rows,
      orc.read_table("o.orc").num_rows, ds.dataset("dsout").count_rows(),
      ds.ParquetFileFormat().make_fragment(os.path.abspath("p.parquet"), pafs.LocalFileSystem()).to_table().num_rows,
      pa.CompressedInputStream("z.gz", "gzip").read(), pa.memory_map("p.parquet").size() > 0)
print("isinstance", isinstance(ds.dataset("p.parquet").format, ds.ParquetFileFormat),
      isinstance(pa.memory_map("p.parquet"), pa.MemoryMappedFile), isinstance(pafs.LocalFileSystem(), pafs.FileSystem))
deltalake.write_deltalake("t", t)
deltalake.write_deltalake("t", t, mode="append")
dt = deltalake.DeltaTable("t")
(dt.merge(source=pa.table({"id": [1, 9], "v": ["x", "y"]}), predicate="t.id = s.id", source_alias="s", target_alias="t")
   .when_matched_update_all().when_not_matched_insert_all().execute())
deltalake.DeltaTable("t").delete("id = 2")
deltalake.DeltaTable.create("c", schema=t.schema)
os.mkdir("conv")
pq.write_table(t, "conv/a.parquet")
convert_to_deltalake("conv")
qb = deltalake.QueryBuilder().register("t", deltalake.DeltaTable("t"))
print("delta", deltalake.DeltaTable("t").version(), deltalake.DeltaTable.is_deltatable("t"),
      deltalake.DeltaTable("c").version(), deltalake.DeltaTable("conv").version(), pl.read_delta("t").height,
      qb.execute("SELECT count(*) AS n FROM t").read_all()["n"][0].as_py())
''')
    assert res["status"] == "ok", res["stderr"]
    assert res["stdout"].splitlines() == ["pyarrow 3 3 3 3 3 3 3 3 3 b'hello' True", "isinstance True True True",
                                          "delta 3 True 0 0 5 5"]


def test_known_limit_native_classes_stay_reachable_from_the_libraries_own_objects(tmp_path: Path, outside: Path) -> None:
    """Known limit, today's behavior: a learner can't build a native class by its name, but can reach
    it from an object the library made, from its base classes, or from object.__subclasses__().
    The process limits (and ACD-005b on Windows) bound what such code can reach. Signal handlers
    aren't refused either."""
    res = _run(tmp_path, _TRIES.format(out=str(outside)) + '''
import deltalake, pyarrow as pa, pyarrow.fs as pafs, polars as pl, signal
deltalake.write_deltalake("mine", pa.table({"a": [1]}))
attempt("type of a table's native table", lambda: type(deltalake.DeltaTable("mine")._table)(J(OUT, "table")).version())
attempt("object.__subclasses__", lambda: [c for c in object.__subclasses__() if c.__name__ == "RawDeltaTable"][0](J(OUT, "table")).version())
attempt("a file system's base class", lambda: type(pafs.LocalFileSystem()).__mro__[1]().open_input_stream(J(OUT, "note.txt")).read())
attempt("Polars' native readers", lambda: sys.modules["polars._plr"].PyLazyFrame)
attempt("signal handler", lambda: signal.signal(signal.SIGTERM, signal.SIG_DFL))
''')
    assert _tries(res) == dict.fromkeys(("type of a table's native table", "object.__subclasses__",
                                          "a file system's base class", "Polars' native readers", "signal handler"), "ok")
