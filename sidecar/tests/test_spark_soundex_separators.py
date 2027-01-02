"""soundex reads a character after the first that isn't a letter A to Z (a digit, a space, an accented letter) as a
separator, as Spark does: soundex('a1') is A000 and soundex('b1b') is B100. Before WR-1312 a digit was kept as its
own code (A100) in F.soundex and spark.sql alike. Expected answers were checked on Apache Spark 3.5.3 and 4.0.1."""
import pytest


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


_EXPECTED = [("a1", "A000"), ("Robert", "R163"), ("Rupert", "R163"), ("Tymczak", "T522"), ("Pfister", "P236"),
             ("Ashcraft", "A261"), ("Honeyman", "H555"), ("1x", "1x"), ("", ""), ("a", "A000"), ("b1b", "B100"),
             ("bb", "B000"), ("A-B", "A100"), ("Jackson", "J250"), ("Lee", "L000"), ("x y z", "X200"),
             ("Bé1d", "B300"), ("ab12cd", "A123"), ("aaaaaaaa", "A000"), ("Washington", "W252"), ("Lloyd", "L300"),
             ("burroughs", "B620"), ("b,b", "B100"), ("H2O", "H000"), (None, None)]


@pytest.fixture
def words(spark):
    df = spark.createDataFrame([(w,) for w, _ in _EXPECTED], "w string")
    df.createOrReplaceTempView("sx")
    return df


def test_dataframe_soundex(words):
    from pyspark.sql import functions as F
    assert [tuple(r) for r in words.select("w", F.soundex("w")).collect()] == _EXPECTED


def test_spark_sql_soundex(spark, words):
    assert [tuple(r) for r in spark.sql("SELECT w, soundex(w) FROM sx").collect()] == _EXPECTED
