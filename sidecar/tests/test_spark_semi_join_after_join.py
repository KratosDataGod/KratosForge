"""A semi or anti join on column names keeps every column of the left, also columns the left got from an earlier
join with a projection of the same DataFrame as the right. DuckDB 1.5 dropped those (a.join(b.select('id', 'k'),
'id').join(b, 'id', 'left_semi') lost k) with no error; DuckDB 2.0 kept them. WR-1311. Expected answers were checked
on Apache Spark 3.5.3 and 4.0.1. A later join of that same frame on names answers too, with the right's columns again
(it stopped on the frame's name found twice once the semi/anti join named its right apart), and a column read
through the left frame (a.v) still resolves."""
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
def frames(spark):
    a = spark.createDataFrame([(1, "x"), (2, "y"), (3, "z")], "id int, v string")
    b = spark.createDataFrame([(1, 10, "p"), (2, 20, "q")], "id int, k int, s string")
    return a, b


def _seen(df):
    return df.columns, sorted(tuple(r) for r in df.collect())


@pytest.mark.parametrize("how", ["left_semi", "semi", "leftsemi"])
def test_semi_join_keeps_columns_from_the_earlier_join(frames, how):
    a, b = frames
    assert _seen(a.join(b.select("id", "k"), "id").join(b, "id", how)) == (
        ["id", "v", "k"], [(1, "x", 10), (2, "y", 20)])


@pytest.mark.parametrize("how", ["left_anti", "anti", "leftanti"])
def test_anti_join_keeps_columns_from_the_earlier_join(frames, how):
    a, b = frames
    assert _seen(a.join(b.select("id", "k"), "id", "left").join(b, "id", how)) == (["id", "v", "k"], [(3, "z", None)])


def test_semi_join_with_a_list_of_names_and_a_projected_right(frames):
    a, b = frames
    assert _seen(a.join(b.select("id", "k"), ["id"]).join(b.select("id"), ["id"], "semi")) == (
        ["id", "v", "k"], [(1, "x", 10), (2, "y", 20)])


def test_a_plain_semi_join_is_unchanged(frames):
    a, b = frames
    assert _seen(a.join(b, "id", "left_semi")) == (["id", "v"], [(1, "x"), (2, "y")])


def test_a_later_join_of_the_same_projection(frames):
    from pyspark.sql import functions as F
    a, b = frames
    projected = b.select("id", F.col("k"), F.col("s").alias("us"))
    df = a.join(projected, "id", "left").join(b, "id", "left_anti")
    assert _seen(df) == (["id", "v", "k", "us"], [(3, "z", None, None)])
    assert _seen(df.join(b.select("id", F.col("k"), F.col("s").alias("us")), "id", "inner")) == (
        ["id", "v", "k", "us", "k", "us"], [])
    assert _seen(df.join(b, "id", "left")) == (["id", "v", "k", "us", "k", "s"], [(3, "z", None, None, None, None)])


def test_columns_read_through_the_left_frame(frames):
    a, b = frames
    assert _seen(a.join(b, "id", "left_semi").select(a.v)) == (["v"], [("x",), ("y",)])
    assert _seen(a.join(b, "id", "anti").select(a["v"], "id")) == (["v", "id"], [("z", 3)])
