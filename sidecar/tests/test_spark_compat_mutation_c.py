"""Mutation tests for spark_compat's F.percentile frequency (WR-188, docs/quality/mutation/batch-814.md): a
frequency that DuckDB writes back as (1) or CAST(1 AS INTEGER) is read as its number, 1, not as the whole text."""
import pytest
from duckdb.experimental.spark.sql.column import Column

from fabric_desktop import spark_compat


class _Written:
    """A stand-in for a DuckDB expression: only its text is read."""

    def __init__(self, text: str) -> None:
        self.text = text

    def __str__(self) -> str:
        return self.text


@pytest.mark.parametrize("text", ["1", "(1)", "CAST(1 AS INTEGER)", '(CAST(1 AS "INTEGER"))'])
def test_a_frequency_written_back_as_1_is_1(text):
    assert spark_compat._frequency_is_1(Column(_Written(text)))


@pytest.mark.parametrize("text", ["2", "(2)", "CAST(10 AS INTEGER)", "1.5", "x"])
def test_a_frequency_written_back_as_another_value_is_not_1(text):
    assert not spark_compat._frequency_is_1(Column(_Written(text)))


@pytest.fixture
def spark(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


def test_a_bracketed_literal_frequency_of_1_is_taken(spark):
    # DuckDB 2 writes F.expr("(1)") back as (1); Spark takes it as the frequency 1
    from pyspark.sql import functions as F
    df = spark.createDataFrame([(1,), (2,), (4,)], ["x"])
    assert df.agg(F.percentile("x", 0.5, F.expr("(1)"))).collect()[0][0] == 2.0
