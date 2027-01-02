"""F.to_json writes its argument as Spark does, by the argument's type: a NULL struct field is left out ('{"s":"a"}',
not '{"x":null,"s":"a"}'), a decimal keeps its scale, and timestampFormat / ignoreNullFields are read. Before WR-1316
F.to_json was DuckDB's to_json, which wrote every NULL field. Expected answers were checked on Apache Spark 3.5.3 and
4.0.1 (the same answers)."""
import pytest


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


@pytest.fixture
def F(spark):
    from pyspark.sql import functions
    return functions


@pytest.fixture
def df(spark):
    # spark.sql VALUES, so DuckDB 1.5's createDataFrame of datetime values (a separate, loud gap) isn't needed
    return spark.sql(
        "SELECT * FROM VALUES (1, CAST(NULL AS INT), 'a', array(1, NULL), map('k', CAST(NULL AS INT)), "
        "TIMESTAMP'2024-01-02 03:04:05', 1.50BD), (2, 5, CAST(NULL AS STRING), CAST(NULL AS ARRAY<INT>), "
        "CAST(NULL AS MAP<STRING,INT>), CAST(NULL AS TIMESTAMP), CAST(NULL AS DECIMAL(3,2))) AS v(id, x, s, arr, m, ts, d)")


def _rows(frame):
    return [tuple(r) for r in frame.orderBy("id").collect()]


def test_null_struct_fields_left_out(df, F):
    got = df.select("id", F.to_json(F.struct("x", "s")))
    assert got.columns == ["id", "to_json(struct(x, s))"]
    assert [t for _, t in got.dtypes] == ["int", "string"]
    assert _rows(got) == [(1, '{"s":"a"}'), (2, '{"x":5}')]


def test_with_column_and_decimal_scale(df, F):
    assert _rows(df.withColumn("j", F.to_json(F.struct("x", "d"))).select("id", "j")) == [
        (1, '{"d":1.50}'), (2, '{"x":5}')]


def test_options(df, F):
    stamp = df.select("id", F.to_json(F.struct("ts"), {"timestampFormat": "yyyy/MM/dd"}).alias("o"))
    assert _rows(stamp) == [(1, '{"ts":"2024/01/02"}'), (2, "{}")]
    kept = df.select("id", F.to_json(F.struct("x"), {"IGNORENULLFIELDS": "false"}).alias("o"))  # any case, as Spark
    assert _rows(kept) == [(1, '{"x":null}'), (2, '{"x":5}')]


def test_arrays_maps_and_nesting(df, F):
    assert _rows(df.select("id", F.to_json("arr").alias("a"), F.to_json(F.col("m")).alias("b"))) == [
        (1, "[1,null]", '{"k":null}'), (2, None, None)]
    nested = F.struct(F.struct("x").alias("in"), F.lit(None).cast("int").alias("z"))
    assert _rows(df.select("id", F.to_json(nested).alias("n"))) == [(1, '{"in":{}}'), (2, '{"in":{"x":5}}')]
    assert _rows(df.select("id", F.to_json(F.array(F.struct("x"))).alias("q"))) == [(1, "[{}]"), (2, '[{"x":5}]')]


def test_in_a_filter(df, F):
    assert _rows(df.where(F.to_json(F.struct("x", "s")) == '{"x":5}').select("id")) == [(2,)]


def test_unread_option_stops_by_name(df, F):
    with pytest.raises(Exception, match="'pretty' option isn't read on this PC"):
        df.select(F.to_json(F.struct("x"), {"pretty": "true"})).collect()


def test_options_must_be_a_dict(df, F):
    with pytest.raises(TypeError, match="to_json's options take a dict"):
        F.to_json(F.struct("x"), "timestampFormat=yyyy")
