"""df.write and SQL INSERT on this PC never drop an option and write more than asked (QA-001).

Each test writes real local Delta tables through lakehouse.write_table, so what is checked is
the table afterwards, not which call was made."""

import os

import pyarrow as pa
import pytest
from deltalake import DeltaTable, write_deltalake

from fabric_desktop import delta_history
from fabric_desktop import lakehouse, onelake
from fabric_desktop import publish as publish_mod
from fabric_desktop.notebook import Kernel


@pytest.fixture
def lake(tmp_path, monkeypatch):
    root = tmp_path / "Tables"
    monkeypatch.setattr(onelake.TableRef, "uri", property(lambda self: (root / self.schema / self.table).as_posix()))
    monkeypatch.setattr(publish_mod, "storage_options", lambda token, *_a, **_k: {})
    monkeypatch.setattr(lakehouse, "storage_options", lambda token, *_a, **_k: {})
    lakehouse.attach(lakehouse.Attached("ws1", "lh1", "Sales", lambda: "tok", tmp_path))
    write_deltalake(str(root / "dbo" / "sales"), pa.table({"id": [1, 2, 3], "region": ["EU", "US", "EU"]}))
    yield root
    lakehouse.attach(None)


def rows(lake, table="sales"):
    return sorted(DeltaTable(str(lake / "dbo" / table)).to_pyarrow_table().to_pylist(), key=lambda r: r["id"])


def run(code):
    out = Kernel().run("df = spark.createDataFrame([(9, 'EU')], ['id', 'region'])\n" + code)
    text = "".join(o.get("text", "") + str(o.get("evalue", "")) for o in out["outputs"])
    return out["status"], text


ORIGINAL = [{"id": 1, "region": "EU"}, {"id": 2, "region": "US"}, {"id": 3, "region": "EU"}]


@pytest.mark.parametrize("option, value", [("path", "abfss://elsewhere"), ("txnAppId", "x")])
def test_an_option_that_isnt_honored_is_refused_and_the_table_is_untouched(lake, option, value):
    status, text = run(f"df.write.mode('overwrite').option({option!r}, {value!r}).saveAsTable('dbo.sales')")
    assert status == "error" and option.lower() in text.lower().replace(" ", "")
    assert rows(lake) == ORIGINAL


def _partitioned(lake):
    """A table Fabric wrote partitioned by region."""
    write_deltalake(str(lake / "dbo" / "parts"), pa.table({"id": [1, 2, 3], "region": ["EU", "US", None]}),
                    partition_by=["region"])


@pytest.mark.parametrize("setter", [
    "spark.conf.set('spark.sql.sources.partitionOverwriteMode', 'dynamic')\nw = df.write",
    "spark.conf.set('spark.sql.sources.partitionOverwriteMode', 'DYNAMIC')\nw = df.write",
    "spark.sql(\"SET spark.sql.sources.partitionOverwriteMode=dynamic\")\nw = df.write",
    ("from pyspark.sql import SparkSession\n"
     "SparkSession.builder.config('spark.sql.sources.partitionOverwriteMode', 'dynamic').getOrCreate()\nw = df.write"),
    "w = df.write.option('partitionOverwriteMode', 'dynamic')",
    "w = df.write.options(partitionOverwriteMode='dynamic')",
])
def test_dynamic_partition_overwrite_replaces_only_the_partitions_written(lake, setter):
    _partitioned(lake)
    version = DeltaTable(str(lake / "dbo" / "parts")).version()
    status, text = run(setter + "\nw.mode('overwrite').saveAsTable('dbo.parts')")  # df is (9, 'EU')
    assert status == "ok", text
    assert rows(lake, "parts") == [{"id": 2, "region": "US"}, {"id": 3, "region": None}, {"id": 9, "region": "EU"}]
    assert DeltaTable(str(lake / "dbo" / "parts")).version() == version + 1


def test_in_a_proof_a_dynamic_overwrite_keeps_the_other_partitions_of_the_proofs_copy(lake, tmp_path, monkeypatch):
    """The proof's copy starts from the pinned version, so it ends as the real write would leave the table."""
    from fabric_desktop.proof_runtime import ProofRuntime
    _partitioned(lake)
    version = DeltaTable(str(lake / "dbo" / "parts")).version()
    rt = ProofRuntime({"id": "d1", "pins": {"dbo.parts": version}}, "pc").bind(tmp_path)
    monkeypatch.setattr(lakehouse, "proof", rt)
    monkeypatch.setattr(lakehouse, "proof_exempt_thread", None)
    try:
        status, text = run("df.write.option('partitionOverwriteMode', 'dynamic').mode('overwrite').saveAsTable('dbo.parts')\n"
                           # A second one replaces US in the proof's copy, which kept the table's partitioning.
                           "spark.createDataFrame([(8, 'US')], ['id', 'region']).write"
                           ".option('partitionOverwriteMode', 'dynamic').mode('overwrite').saveAsTable('dbo.parts')")
    finally:
        rt.restore()
    assert status == "ok", text
    assert DeltaTable(str(lake / "dbo" / "parts")).version() == version  # the shared table is untouched
    copy = DeltaTable(rt.sandbox_table("dbo.parts")).to_pyarrow_table().to_pylist()
    assert sorted(copy, key=lambda r: r["id"]) == [{"id": 3, "region": None}, {"id": 8, "region": "US"},
                                                   {"id": 9, "region": "EU"}]
    assert DeltaTable(rt.sandbox_table("dbo.parts")).metadata().partition_columns == ["region"]


def test_dynamic_overwrite_of_a_null_partition_and_with_insert_into(lake):
    _partitioned(lake)
    status, text = run("spark.conf.set('spark.sql.sources.partitionOverwriteMode', 'dynamic')\n"
                       "spark.createDataFrame([(7, None)], 'id long, region string').write.insertInto('dbo.parts', overwrite=True)")
    assert status == "ok", text
    assert rows(lake, "parts") == [{"id": 1, "region": "EU"}, {"id": 2, "region": "US"}, {"id": 7, "region": None}]


def test_dynamic_overwrite_of_a_table_without_partitions_replaces_it_as_in_delta(lake):
    status, text = run("spark.conf.set('spark.sql.sources.partitionOverwriteMode', 'dynamic')\n"
                       "df.write.mode('overwrite').saveAsTable('dbo.sales')")
    assert status == "ok", text
    assert rows(lake) == [{"id": 9, "region": "EU"}]


def test_dynamic_overwrite_with_no_rows_or_overwrite_schema(lake):
    _partitioned(lake)
    status, text = run("spark.conf.set('spark.sql.sources.partitionOverwriteMode', 'dynamic')\n"
                       "df.limit(0).write.mode('overwrite').saveAsTable('dbo.parts')")
    assert status == "ok" and "replaced no partitions" in text, text
    status, text = run("df.write.mode('overwrite').option('partitionOverwriteMode', 'dynamic')"
                       ".option('overwriteSchema', 'true').saveAsTable('dbo.parts')")
    assert status == "error" and "overwriteSchema can't go with a dynamic partition overwrite" in text
    assert len(rows(lake, "parts")) == 3


@pytest.mark.parametrize("code", [
    "spark.conf.set('spark.sql.sources.partitionOverwriteMode', 'sometimes')",
    "df.write.option('partitionOverwriteMode', 'sometimes')",
])
def test_a_partition_overwrite_mode_other_than_static_or_dynamic_is_refused(lake, code):
    status, text = run(code)
    assert status == "error" and "static or dynamic" in text


def test_static_overwrite_still_replaces_the_whole_table(lake):
    _partitioned(lake)
    status, text = run("spark.conf.set('spark.sql.sources.partitionOverwriteMode', 'static')\n"
                       "df.write.mode('overwrite').saveAsTable('dbo.parts')")
    assert status == "ok", text
    assert rows(lake, "parts") == [{"id": 9, "region": "EU"}]


def test_options_given_as_keywords_are_checked_too(lake):
    status, _ = run("df.write.saveAsTable('dbo.sales', mode='overwrite', txnAppId='x')")
    assert status == "error" and rows(lake) == ORIGINAL
    status, _ = run("df.write.options(txnAppId='x').mode('overwrite').saveAsTable('dbo.sales')")
    assert status == "error" and rows(lake) == ORIGINAL


def test_overwrite_keeps_the_schema_unless_overwriteSchema(lake):
    new = "spark.createDataFrame([(1, 2.5)], ['id', 'amount']).write.mode('overwrite')"
    status, text = run(f"{new}.saveAsTable('dbo.sales')")
    assert status == "error" and "overwriteSchema" in text
    assert rows(lake) == ORIGINAL
    status, text = run(f"{new}.option('overwriteSchema', 'true').saveAsTable('dbo.sales')")
    assert status == "ok", text
    assert rows(lake) == [{"id": 1, "amount": 2.5}]


@pytest.mark.parametrize("data, mode, kind", [
    ("[(1.7, 'EU')], ['id', 'region']", "overwrite", "id is a floating-point number here but a whole number"),
    ("[(1, 5)], ['id', 'region']", "overwrite", "region is a whole number here but text"),
    ("[(1.7, 'EU')], ['id', 'region']", "append", "id is a floating-point number here but a whole number"),
])
def test_a_column_type_change_is_refused_unless_overwriteSchema(lake, data, mode, kind):
    """HD-040 (DI-8): Delta in Fabric refuses a changed column type; writing it here would cast
    silently, and 1.7 would land in the table as 1."""
    write = f"spark.createDataFrame({data}).write.mode({mode!r})"
    status, text = run(f"{write}.saveAsTable('dbo.sales')")
    assert status == "error" and kind in text and "Nothing was written" in text
    assert rows(lake) == ORIGINAL
    status, text = run(f"{write}.option('mergeSchema', 'true').saveAsTable('dbo.sales')")
    assert status == "error" and kind in text and rows(lake) == ORIGINAL  # mergeSchema only adds columns
    if mode == "overwrite":
        status, text = run(f"{write}.option('overwriteSchema', 'true').saveAsTable('dbo.sales')")
        assert status == "ok", text
        assert len(rows(lake)) == 1


def test_a_narrower_type_of_the_same_kind_still_writes(lake):
    status, text = run("spark.sql('SELECT CAST(4 AS INT) AS id, \\'US\\' AS region')"
                       ".write.mode('append').saveAsTable('dbo.sales')")
    assert status == "ok", text
    assert rows(lake)[-1] == {"id": 4, "region": "US"}


def test_same_columns_overwrite_as_before(lake):
    status, text = run("df.write.mode('overwrite').saveAsTable('dbo.sales')")
    assert status == "ok", text
    assert rows(lake) == [{"id": 9, "region": "EU"}]


def test_mergeSchema_adds_a_column_on_append(lake):
    code = "spark.createDataFrame([(4, 'US', 7.0)], ['id', 'region', 'amount']).write.mode('append')"
    status, text = run(f"{code}.saveAsTable('dbo.sales')")
    assert status == "error" and "mergeSchema" in text and rows(lake) == ORIGINAL
    status, text = run(f"{code}.option('mergeSchema', True).saveAsTable('dbo.sales')")
    assert status == "ok", text
    assert rows(lake)[-1] == {"id": 4, "region": "US", "amount": 7.0} and rows(lake)[0]["amount"] is None


def test_insertInto_appends_by_position_and_keeps_the_schema(lake):
    status, text = run("spark.createDataFrame([(5, 'APAC')], ['n', 'r']).write.insertInto('dbo.sales')")
    assert status == "ok", text
    assert rows(lake) == ORIGINAL + [{"id": 5, "region": "APAC"}]
    status, text = run("spark.createDataFrame([(6, 'US')], ['n', 'r']).write.insertInto('dbo.sales', overwrite=True)")
    assert status == "ok", text
    assert rows(lake) == [{"id": 6, "region": "US"}]


def test_insertInto_needs_an_existing_table_with_as_many_columns(lake):
    status, text = run("df.write.insertInto('dbo.missing')")
    assert status == "error" and "saveAsTable" in text
    status, text = run("spark.createDataFrame([(1,)], ['id']).write.insertInto('dbo.sales')")
    assert status == "error" and "position" in text and rows(lake) == ORIGINAL


@pytest.mark.parametrize("sql", ["INSERT OVERWRITE dbo.sales PARTITION (region = 'EU') SELECT 9 AS id",
                                 "INSERT INTO dbo.sales REPLACE WHERE region = 'EU' SELECT 9 AS id, 'EU' AS region"])
def test_sql_insert_into_part_of_a_table_is_refused(lake, sql):
    out = Kernel().run(f"spark.sql({sql!r})")
    assert out["status"] == "error"
    assert rows(lake) == ORIGINAL


def test_sql_insert_matches_columns_by_position_like_spark(lake):
    k = Kernel()
    out = k.run("spark.sql(\"INSERT INTO dbo.sales SELECT 7 AS region_code, 'NA' AS id\")")
    assert out["status"] == "ok", out
    assert rows(lake)[-1] == {"id": 7, "region": "NA"}
    out = k.run("spark.sql(\"INSERT INTO dbo.sales (region, id) SELECT 'SA', 8\")")
    assert out["status"] == "ok", out
    assert rows(lake)[-1] == {"id": 8, "region": "SA"}
    out = k.run("spark.sql(\"INSERT OVERWRITE dbo.sales SELECT 1 AS a, 'x' AS b\")")
    assert out["status"] == "ok", out
    assert rows(lake) == [{"id": 1, "region": "x"}]


def test_layout_options_are_accepted_with_a_note(lake):
    status, text = run("df.write.mode('append').option('optimizeWrite', 'true').saveAsTable('dbo.sales')")
    assert status == "ok" and "file layout" in text
    assert len(rows(lake)) == 4


def test_csv_files_keep_the_header_option_and_refuse_others(lake, tmp_path):
    out = tmp_path / "out.csv"
    status, text = run(f"df.write.option('header', 'true').csv({str(out)!r})")
    assert status == "ok", text
    assert next(out.glob("part-*.csv")).read_text().strip() == "id,region\n9,EU"
    status, text = run(f"df.write.csv({str(tmp_path / 'plain.csv')!r})")  # no header unless asked, as in Spark
    assert next((tmp_path / "plain.csv").glob("part-*.csv")).read_text().strip() == "9,EU"
    status, text = run(f"df.write.option('escapeQuotes', 'false').csv({str(tmp_path / 'b.csv')!r})")
    assert status == "error" and "escapequotes" in text.lower()


def test_read_schema_is_applied_or_refused(tmp_path):
    data = tmp_path / "p.csv"
    data.write_bytes(b"id,amount\n1,2.50\n2,oops\n")
    k = Kernel()
    out = k.run("from pyspark.sql.types import StructType, StructField, IntegerType, DoubleType\n"
                "s = StructType([StructField('key', IntegerType()), StructField('value', DoubleType())])\n"
                f"spark.read.schema(s).csv({str(data)!r}, header=True).collect()")
    assert out["status"] == "ok", out
    # Names and types from the schema, by position; a value that doesn't fit is null (PERMISSIVE).
    assert out["outputs"][-1]["text"] == "[Row(key=1, value=2.5), Row(key=2, value=None)]"
    out = k.run("spark.read.schema(s).table('dbo.sales')")
    assert out["status"] == "error" and "cast the columns after reading" in str(out["outputs"])
    out = k.run(f"spark.read.schema('key INT, value DOUBLE').csv({str(data)!r}, header=True).collect()")
    assert out["outputs"][-1]["text"] == "[Row(key=1, value=2.5), Row(key=2, value=None)]"  # a DDL string, as in Spark
    out = k.run("spark.read.schema(42)")
    assert out["status"] == "error" and "a StructType or a DDL string" in str(out["outputs"])


def test_a_table_written_in_one_cell_is_read_as_it_is_now_in_the_next(lake):
    # spark kept each table as it was when first read, so a later read missed the session's own writes.
    k = Kernel()
    count = lambda: k.run("print(spark.table('dbo.sales').count(), spark.sql('SELECT count(*) FROM dbo.sales').first()[0])")
    assert count()["outputs"][-1]["text"].split() == ["3", "3"]
    assert k.run("spark.createDataFrame([(9, 'EU')], ['id', 'region']).write.mode('append').saveAsTable('dbo.sales')")["status"] == "ok"
    assert count()["outputs"][-1]["text"].split() == ["4", "4"]
    # INSERT ... VALUES writes through the lakehouse too, rather than failing on the registered table.
    out = k.run("spark.sql(\"INSERT INTO dbo.sales VALUES (10, 'US'), (11, 'EU')\")")
    assert out["status"] == "ok", out
    assert count()["outputs"][-1]["text"].split() == ["6", "6"]
    assert [r["id"] for r in rows(lake)] == [1, 2, 3, 9, 10, 11]
    # Time travel still reads the version asked for.
    out = k.run("print(spark.sql('SELECT count(*) FROM dbo.sales VERSION AS OF 0').first()[0])")
    assert out["outputs"][-1]["text"].strip() == "3", out


def test_older_versions_views_are_dropped_unless_a_dataframe_still_reads_them(lake):
    # Each new version of a table registered another view on the session's connection, and none were dropped.
    k = Kernel()
    views = "len(spark._views)"
    last = lambda out: out["outputs"][-1]["text"].strip().splitlines()[-1].split()
    out = k.run("before = spark.table('dbo.sales')\nbefore.createOrReplaceTempView('old')\n"
                "for i in range(5):\n"
                "    spark.createDataFrame([(100 + i, 'EU')], ['id', 'region']).write.mode('append').saveAsTable('dbo.sales')\n"
                "    n = spark.table('dbo.sales').count()\n"
                f"print(n, before.count(), spark.table('old').count(), {views})")
    assert out["status"] == "ok", out
    # 8 rows now; `before` and the temp view still read the version they were made from, so its view
    # stays, with the newest one; the four in between are dropped.
    assert last(out) == ["8", "3", "3", "2"]
    out = k.run("del before\nimport gc; gc.collect()\nspark.sql('DROP VIEW old')\n"
                "spark.createDataFrame([(200, 'US')], ['id', 'region']).write.mode('append').saveAsTable('dbo.sales')\n"
                f"print(spark.table('dbo.sales').count(), {views})")
    assert last(out) == ["9", "1"], out


def test_drop_and_truncate_of_a_lakehouse_table_stop_with_a_clear_message(lake):
    k = Kernel()
    out = k.run("spark.sql('DROP TABLE dbo.sales')")
    assert out["status"] == "error" and "DROP TABLE removes dbo.sales from the lakehouse, which runs in Fabric" in str(out), out
    out = k.run("spark.sql('TRUNCATE TABLE sales')")
    assert out["status"] == "error" and "TRUNCATE TABLE empties sales in place, which runs in Fabric" in str(out), out
    assert len(rows(lake)) == 3
    # DROP TABLE IF EXISTS of a table that isn't there changes nothing, and a temp view is still dropped.
    assert k.run("spark.sql('DROP TABLE IF EXISTS dbo.not_there')")["status"] == "ok"
    out = k.run("spark.range(2).createOrReplaceTempView('tmp')\nspark.sql('DROP TABLE tmp')\n"
                "print(spark.catalog.tableExists('tmp'))")
    assert out["status"] == "ok" and out["outputs"][-1]["text"].strip() == "False", out
    # The way round the message works: overwrite with no rows.
    out = k.run("spark.table('dbo.sales').limit(0).write.mode('overwrite').saveAsTable('dbo.sales')\n"
                "print(spark.table('dbo.sales').count())")
    assert out["outputs"][-1]["text"].strip().splitlines()[-1] == "0", out


# Files on this PC are written as Spark writes them: a folder of part files and _SUCCESS, following
# the save mode, so a second write never quietly replaces or drops the first.
def _parts(folder):
    return sorted(p.name for p in folder.rglob("part-*"))


@pytest.mark.parametrize("fmt", ["parquet", "csv", "json"])
def test_a_path_that_is_there_is_refused_by_default_and_kept(tmp_path, fmt):
    out = tmp_path / f"out.{fmt}"
    assert run(f"df.write.{fmt}({str(out)!r})")[0] == "ok"
    assert out.is_dir() and (out / "_SUCCESS").exists() and len(_parts(out)) == 1
    before = _parts(out)
    status, text = run(f"spark.createDataFrame([(1, 'US')], ['id', 'region']).write.{fmt}({str(out)!r})")
    assert status == "error" and "PATH_ALREADY_EXISTS" in text
    assert _parts(out) == before


@pytest.mark.parametrize("fmt", ["parquet", "csv", "json"])
def test_append_adds_a_part_file_beside_the_first(tmp_path, fmt):
    out = tmp_path / f"out.{fmt}"
    assert run(f"df.write.{fmt}({str(out)!r})")[0] == "ok"
    status, text = run(f"spark.createDataFrame([(1, 'US')], ['id', 'region']).write.mode('append').{fmt}({str(out)!r})\n"
                       f"print(sorted(r[0] for r in spark.read.{fmt}({str(out)!r}).collect()))")
    assert status == "ok", text
    assert len(_parts(out)) == 2
    assert text.strip().splitlines()[-1] in ("[1, 9]", "['1', '9']")  # CSV reads every column as a string


def test_ignore_leaves_a_folder_and_overwrite_replaces_it(tmp_path):
    out = tmp_path / "out.parquet"
    assert run(f"df.write.parquet({str(out)!r})")[0] == "ok"
    status, text = run(f"spark.createDataFrame([(1, 'US')], ['id', 'region']).write.mode('ignore').parquet({str(out)!r})")
    assert status == "ok" and "Note" not in text  # silently, as in Spark
    assert run(f"print(spark.read.parquet({str(out)!r}).collect())")[1].count("id=9") == 1
    status, text = run(f"spark.createDataFrame([(1, 'US')], ['id', 'region']).write.mode('overwrite')"
                       f".parquet({str(out)!r})\nprint(spark.read.parquet({str(out)!r}).collect())")
    assert status == "ok" and "id=1" in text and "id=9" not in text
    assert len(_parts(out)) == 1


def test_overwrite_never_deletes_a_folder_a_spark_write_didnt_make(tmp_path):
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "notes.txt").write_text("keep me")
    status, text = run(f"df.write.mode('overwrite').parquet({str(mine)!r})")
    assert status == "error" and "notes.txt" in text and "didn't delete anything" in text
    assert (mine / "notes.txt").read_text() == "keep me"
    (mine / "notes.txt").unlink()
    (mine / "sub").mkdir()
    status, text = run(f"df.write.mode('overwrite').parquet({str(mine)!r})")
    assert status == "error" and "sub" in text and (mine / "sub").is_dir()
    (mine / "sub").rmdir()
    for name in ("part-1 of my thesis.docx", "part-numbers.xlsx", ".notes.crc"):
        (mine / name).write_text("keep me")
        status, text = run(f"df.write.mode('overwrite').parquet({str(mine)!r})")
        assert status == "error" and name in text and (mine / name).read_text() == "keep me", text
        (mine / name).unlink()


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="needs symlinks")
def test_overwrite_never_deletes_through_a_link(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "keep.txt").write_text("keep me")
    out = tmp_path / "out"
    status, _ = run(f"df.write.parquet({str(out)!r})")
    assert status == "ok"
    for name in ("k=v", "linked"):  # a link inside the folder, under any name
        try:
            (out / name).symlink_to(target, target_is_directory=True)
        except OSError:
            pytest.skip("this account can't make symlinks")
        status, text = run(f"df.write.mode('overwrite').parquet({str(out)!r})")
        assert status == "error" and "a link" in text and name in text, text
        assert (out / name).is_symlink() and (target / "keep.txt").exists()
        (out / name).unlink()
    link = tmp_path / "link"  # the path itself a link
    link.symlink_to(target, target_is_directory=True)
    status, text = run(f"df.write.mode('overwrite').parquet({str(link)!r})")
    assert status == "error" and "is a link" in text and "didn't delete anything" in text, text
    assert link.is_symlink() and (target / "keep.txt").exists()


def test_partition_by_writes_a_folder_per_value_and_reads_back(tmp_path):
    out = tmp_path / "parts"
    code = ("spark.createDataFrame([(1, 'a b'), (2, 'x/y'), (3, None)], ['id', 'k'])"
            f".write.partitionBy('k').parquet({str(out)!r})\n"
            f"print(sorted(spark.read.parquet({str(out)!r}).collect()))\n"
            f"print(spark.read.parquet({str(out / 'k=a b')!r}).columns)")
    status, text = run(code)
    assert status == "ok", text
    assert sorted(p.name for p in out.iterdir()) == ["_SUCCESS", "k=__HIVE_DEFAULT_PARTITION__", "k=a b", "k=x%2Fy"]
    lines = text.strip().splitlines()
    assert lines[-2] == "[Row(id=1, k='a b'), Row(id=2, k='x/y'), Row(id=3, k=None)]"
    assert lines[-1] == "['id']"  # one partition's folder has no partition column, as in Spark


def test_text_writes_one_string_column_and_refuses_more(tmp_path):
    out = tmp_path / "t"
    status, text = run(f"spark.createDataFrame([('a',), ('b',)], ['v']).write.text({str(out)!r})\n"
                       f"print(sorted(r.value for r in spark.read.text({str(out)!r}).collect()))")
    assert status == "ok" and text.strip().splitlines()[-1] == "['a', 'b']", text
    status, text = run(f"df.write.text({str(tmp_path / 'u')!r})")
    assert status == "error" and "UNSUPPORTED_DATA_TYPE" in text


def test_orc_is_refused_by_name(tmp_path):
    status, text = run(f"df.write.orc({str(tmp_path / 'o')!r})")
    assert status == "error" and "ORC" in text and not (tmp_path / "o").exists()


def test_an_empty_folder_reads_as_spark_says(tmp_path):
    (tmp_path / "empty").mkdir()
    status, text = run(f"spark.read.parquet({str(tmp_path / 'empty')!r})")
    assert status == "error" and "UNABLE_TO_INFER_SCHEMA" in text


def test_an_unknown_mode_is_refused_before_a_file_is_written(tmp_path):
    out = tmp_path / "out.parquet"
    status, text = run(f"df.write.mode('upsert').parquet({str(out)!r})")
    assert status == "error" and "Unknown save mode" in text and not out.exists()


@pytest.mark.parametrize("code", ["df.write.format('parquet').save()", "df.write.format('csv').save()",
                                  "spark.read.format('csv').load()", "spark.read.format('delta').load()",
                                  "spark.read.load()"])
def test_save_and_load_without_a_path_say_what_they_need(lake, code):
    status, text = run(code)
    assert status == "error"
    assert "Give save a path" in text or "Give load a path" in text


def test_save_and_load_take_the_path_option_as_spark_does(lake, tmp_path):
    out = (tmp_path / "out.parquet").as_posix()
    status, text = run(f"df.write.format('parquet').option('path', {out!r}).save()\n"
                       f"print(spark.read.format('parquet').option('path', {out!r}).load().count())")
    assert status == "ok", text
    assert text.strip().endswith("1")
    status, text = run("df.write.format('delta').mode('append').option('path', 'Tables/dbo/sales').save()\n"
                       "print(spark.read.format('delta').option('path', 'Tables/dbo/sales').load().count())")
    assert status == "ok", text
    assert text.strip().endswith("4")
    assert len(rows(lake)) == 4


@pytest.mark.parametrize("write", ["df.write.mode('append').option('path', 'Files/elsewhere').saveAsTable('dbo.sales')",
                                   "df.write.option('path', 'Files/elsewhere').insertInto('dbo.sales')"])
def test_a_table_write_with_a_path_option_is_still_refused(lake, write):
    status, text = run(write)
    assert status == "error" and "external table" in text, text
    assert rows(lake) == ORIGINAL


@pytest.mark.parametrize("code", ["df.write.format('delta').mode('append').option('path', 'Files/x').save('Tables/dbo/sales')",
                                  "spark.read.format('delta').option('path', 'Files/x').load('Tables/dbo/sales')"])
def test_a_path_option_and_a_path_argument_together_are_refused_as_in_spark(lake, code):
    status, text = run(code)
    assert status == "error" and "Give the path once" in text, text
    assert rows(lake) == ORIGINAL


def test_a_predicate_goes_only_with_an_overwrite(lake):
    with pytest.raises(ValueError, match="predicate goes with mode='overwrite'"):
        lakehouse.write_table(pa.table({"id": [1]}), "dbo.sales", mode="append", predicate="id = 1")


def test_a_dynamic_overwrite_keeps_no_fingerprint_so_a_later_overwrite_is_never_skipped(lake):
    from fabric_desktop.publish import ROWS_KEY
    _partitioned(lake)
    status, text = run("df.write.mode('overwrite').option('partitionOverwriteMode', 'dynamic').saveAsTable('dbo.parts')")
    assert status == "ok", text
    assert ROWS_KEY not in delta_history.history(DeltaTable(str(lake / "dbo" / "parts")), 1)[0]
