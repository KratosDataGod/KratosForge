"""Tests that kill the spark_local.py mutants batch 651 found surviving (docs/quality/mutation/batch-651.md)."""

from __future__ import annotations

import dataclasses
import math

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from deltalake import DeltaTable, write_deltalake

from fabric_desktop import databricks_volumes as volumes
from fabric_desktop import lakehouse
from fabric_desktop import spark_local as sl
from fabric_desktop.notebook import Kernel
from tests.test_spark_writer import lake  # noqa: F401 - a fixture


def run(code):
    out = Kernel().run(code)
    return out["status"], "".join(o.get("text", "") + str(o.get("evalue", "")) for o in out["outputs"])


# ---- reads


def test_a_volume_read_of_a_missing_path_is_refused_and_a_write_or_a_read_of_a_file_there_is_not(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("USERNAME", "ana")
    volumes.create("default", "v")
    here = tmp_path / "appdata" / "FabricDesktop" / "volumes" / "main" / "default" / "v"
    (here / "a.csv").write_bytes(b"id\n1\n")
    assert sl._volume_path("/Volumes/main/default/v/a.csv").samefile(here / "a.csv")
    new = sl._volume_path("/Volumes/main/default/v/new", write=True)
    assert new.name == "new" and new.parent.samefile(here)
    with pytest.raises(FileNotFoundError, match=r"\[PATH_NOT_FOUND\] Path does not exist: /Volumes/main/default/v/none\."):
        sl._volume_path("/Volumes/main/default/v/none")
    assert sl._volume_path(str(tmp_path / "a.csv")) is None


def test_files_named_one_by_one_get_no_partition_column_from_their_folder(tmp_path):
    folder = tmp_path / "k=1"
    folder.mkdir()
    for name in ("a.parquet", "b.parquet"):
        pq.write_table(pa.table({"id": [1]}), str(folder / name))
    df = sl.session().read.parquet(str(folder / "a.parquet"), str(folder / "b.parquet"))
    assert df.columns == ["id"] and df.count() == 2


def test_a_file_read_after_a_folder_read_on_the_same_reader_still_reads(tmp_path):
    folder = tmp_path / "data"
    (folder / "p=1").mkdir(parents=True)
    (folder / "p=1" / "part.csv").write_bytes(b"id\n1\n")
    single = tmp_path / "one.csv"
    single.write_bytes(b"id\n7\n")
    reader = sl.session().read.option("header", "true")
    assert reader.csv(str(folder)).count() == 1
    df = reader.csv(str(single))
    assert df.columns == ["id"] and [r["id"] for r in df.collect()] in (["7"], [7])


def test_parquet_of_several_paths_refuses_one_with_no_data_files(tmp_path):
    good = tmp_path / "good"
    good.mkdir()
    pq.write_table(pa.table({"id": [1]}), str(good / "a.parquet"))
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(sl._NoDataFiles):
        sl.session().read.parquet(str(good), str(empty))


# ---- writes


def test_a_csv_null_value_is_written_into_each_null(tmp_path):
    df = sl.session().createDataFrame([(1, None), (None, "b")], "id int, name string")
    out = tmp_path / "out"
    df.write.option("nullValue", "NA").option("header", "true").csv(str(out))
    text = b"".join(p.read_bytes() for p in sorted(out.glob("part-*")))
    assert sorted(text.decode().splitlines()) == sorted(["id,name", "1,NA", "NA,b"])


def test_binary_has_a_kind_of_its_own():
    assert sl._kind(pa.binary()) == "binary" and sl._kind(pa.large_binary()) == "binary"
    assert sl._kind(pa.string()) == "text"


def test_replace_where_with_overwrite_schema_keeps_the_table_schema_without_merge_schema(lake):  # noqa: F811
    status, text = run("df = spark.createDataFrame([(9, 'EU', 'x')], ['id', 'region', 'extra'])\n"
                       "df.write.mode('overwrite').option('replaceWhere', \"region = 'EU'\")"
                       ".option('overwriteSchema', 'true').saveAsTable('sales')")
    assert "doesn't apply with replaceWhere" in text
    assert [f.name for f in DeltaTable(str(lake / "dbo" / "sales")).schema().fields] == ["id", "region"]


# ---- tables and the catalog


def test_optimize_with_and_without_a_partition_filter(lake, monkeypatch):  # noqa: F811
    uri = str(lake / "dbo" / "parts")
    for region in ("EU", "EU", "US", "US"):
        write_deltalake(uri, pa.table({"id": [1], "region": [region]}), mode="append", partition_by=["region"])
    monkeypatch.setattr(lakehouse, "maintenance_guard", lambda op, ws, t: None)
    status, text = run("from delta.tables import DeltaTable\n"
                       "r = DeltaTable.forName(spark, 'parts').optimize().where(\"region = 'EU'\").executeCompaction()\n"
                       "print(r.collect()[0]['metrics']['numFilesRemoved'])")
    assert status == "ok", text
    assert text.splitlines()[-1] == "2"
    assert len(DeltaTable(uri).file_uris()) == 3
    status, text = run("from delta.tables import DeltaTable\n"
                       "r = DeltaTable.forName(spark, 'parts').optimize().executeCompaction()\n"
                       "print(r.collect()[0]['metrics']['numFilesRemoved'])")
    assert status == "ok", text
    assert len(DeltaTable(uri).file_uris()) == 2


def test_list_tables_of_another_schema_is_empty_on_a_lakehouse_without_schemas(lake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(lakehouse, "_attached", dataclasses.replace(lakehouse._attached, schemas_enabled=lambda: False))
    monkeypatch.setattr(sl, "_list_dirs", lambda directory: [{"name": "sales", "is_dir": True}])
    assert run("print([t.name for t in spark.catalog.listTables('crm')])") == ("ok", "[]\n")
    assert run("print([t.name for t in spark.catalog.listTables('Sales')])") == ("ok", "['sales']\n")


# ---- SQL joins on column names


@pytest.fixture
def joined():
    s = sl.session()
    s.sql("CREATE OR REPLACE TEMP VIEW l AS SELECT * FROM (VALUES (1, 'a'), (2, 'b')) t(k, x)")
    s.sql("CREATE OR REPLACE TEMP VIEW r AS SELECT * FROM (VALUES (2, 'y'), (3, 'z')) t(k, y)")
    return s


def test_a_using_join_puts_its_key_first_once(joined):
    df = joined.sql("SELECT * FROM r JOIN l USING (k)")
    assert df.columns == ["k", "y", "x"]
    assert [tuple(row) for row in df.collect()] == [(2, "y", "b")]


@pytest.mark.parametrize("how, want", [
    ("RIGHT", [(2, "b", "y"), (3, None, "z")]),
    ("FULL", [(1, "a", None), (2, "b", "y"), (3, None, "z")]),
])
def test_an_outer_using_join_takes_the_key_from_the_side_that_has_it(joined, how, want):
    df = joined.sql(f"SELECT * FROM l {how} JOIN r USING (k)")
    assert df.columns == ["k", "x", "y"]
    assert sorted(tuple(row) for row in df.collect()) == want


def test_a_semi_join_using_gives_the_left_columns(joined):
    df = joined.sql("SELECT * FROM l LEFT SEMI JOIN r USING (k)")
    assert df.columns == ["k", "x"] and [tuple(row) for row in df.collect()] == [(2, "b")]


# ---- createDataFrame and the query profile


def test_a_nan_beside_other_values_stays_nan_with_a_schema():
    rows = sl.session().createDataFrame([(float("nan"), 1, "a")], "f double, n int, s string").collect()
    f, n, s = rows[0]
    assert math.isnan(f) and (n, s) == (1, "a")


def test_an_empty_profile_has_no_rows_and_no_memory():
    got = sl._read_profile({})
    assert (got["rows"], got["peak_memory"], got["seconds"], got["steps"]) == (0, 0, 0.0, [])


def test_a_natural_join_puts_the_shared_column_first(joined):
    joined.sql("CREATE OR REPLACE TEMP VIEW l2 AS SELECT * FROM (VALUES ('a', 1), ('b', 2)) t(x, k)")
    joined.sql("CREATE OR REPLACE TEMP VIEW r2 AS SELECT * FROM (VALUES ('y', 2), ('z', 3)) t(y, k)")
    df = joined.sql("SELECT * FROM l2 NATURAL JOIN r2")
    assert df.columns == ["k", "x", "y"]
    assert [tuple(row) for row in df.collect()] == [(2, "b", "y")]


def test_a_full_join_using_puts_the_coalesced_key_first(joined):
    joined.sql("CREATE OR REPLACE TEMP VIEW l2 AS SELECT * FROM (VALUES ('a', 1), ('b', 2)) t(x, k)")
    joined.sql("CREATE OR REPLACE TEMP VIEW r2 AS SELECT * FROM (VALUES ('y', 2), ('z', 3)) t(y, k)")
    df = joined.sql("SELECT * FROM l2 FULL JOIN r2 USING (k)")
    assert df.columns == ["k", "x", "y"]
    assert sorted(tuple(row) for row in df.collect()) == [(1, "a", None), (2, "b", "y"), (3, None, "z")]


def test_a_second_full_join_using_coalesces_the_key_the_first_one_made(joined):
    joined.sql("CREATE OR REPLACE TEMP VIEW m AS SELECT * FROM (VALUES (4, 'w')) t(k, z)")
    df = joined.sql("SELECT * FROM l FULL JOIN r USING (k) FULL JOIN m USING (k)")
    assert df.columns == ["k", "x", "y", "z"]
    assert sorted(tuple(row) for row in df.collect()) == [
        (1, "a", None, None), (2, "b", "y", None), (3, None, "z", None), (4, None, None, "w")]


# ---- reads without mergeSchema, and maintenance with Preview features off


def test_parquet_files_with_different_columns_are_read_by_the_first_ones_unless_merge_schema(tmp_path):
    pq.write_table(pa.table({"id": [1]}), str(tmp_path / "a.parquet"))
    pq.write_table(pa.table({"id": [2], "extra": ["x"]}), str(tmp_path / "b.parquet"))
    paths = (str(tmp_path / "a.parquet"), str(tmp_path / "b.parquet"))
    assert sl.session().read.parquet(*paths).columns == ["id"]
    assert sl.session().read.option("mergeSchema", "true").parquet(*paths).columns == ["id", "extra"]


def test_maintenance_with_preview_features_off_names_the_statement(monkeypatch):
    monkeypatch.setattr(lakehouse, "_setting", lambda key, default: False if key == "show_preview" else default)
    assert sl.sql_refusal("\n  optimize sales") == (
        "blocked", "runs OPTIMIZE, which your organization's policy turns off on this PC")
