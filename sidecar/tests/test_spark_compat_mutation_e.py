"""Mutation test for spark_compat.py's install of the PySpark functions DuckDB's Spark API lacks (WR-1051, #4077).
It kills the survivor that docs/quality/mutation/batch-878.md describes: DuckDB's own length, octet_length, instr
and levenshtein still answer an int as Spark does, while the ones spark_functions_more adds are left as they are."""
import pytest


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


def test_duckdbs_own_length_functions_answer_an_int_as_spark_does():
    from fabric_desktop.notebook import Kernel
    spark = Kernel().namespace["spark"]
    from pyspark.sql import functions as F  # the kernel puts pyspark in place
    frame = spark.sql("SELECT 'abc' AS s, 'abd' AS t").select(
        F.length("s"), F.octet_length("s"), F.instr("s", "c"), F.levenshtein("s", "t"), F.bit_length("s"))
    assert [kind for _, kind in frame.dtypes] == ["int"] * 5
    assert [tuple(r) for r in frame.collect()] == [(3, 3, 3, 1, 24)]
