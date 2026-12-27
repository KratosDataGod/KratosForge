"""Kill tests for spark_stream.py (docs/quality/mutation/batch-661.md).

withWatermark on a stream, and dropDuplicatesWithinWatermark on any frame, are refused by name. On a
batch frame withWatermark gives the frame back, but only for a column name and a delay given as text.
"""

from __future__ import annotations

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fabric_desktop.notebook import Kernel
from tests.test_spark_stream import lake  # noqa: F401 - a fixture


@pytest.fixture
def k(lake):  # noqa: F811
    return Kernel()


def _error(result):
    return next(o for o in result["outputs"] if o.get("type") == "error")


def test_a_watermark_on_a_stream_is_refused_by_name(k, tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    pq.write_table(pa.table({"id": [1, 2]}), folder / "one.parquet")
    result = k.run("from pyspark.sql.types import StructType, StructField, LongType\n"
                   f"s = spark.readStream.schema(StructType([StructField('id', LongType())])).parquet({folder.as_posix()!r})\n"
                   "s.withWatermark('id', '1 minute')")
    error = _error(result)
    assert error["ename"] == "NotImplementedError" and "withWatermark runs in Fabric" in error["evalue"], error


def test_drop_duplicates_within_watermark_is_refused_by_name(k):
    error = _error(k.run("spark.range(3).dropDuplicatesWithinWatermark()"))
    assert error["ename"] == "NotImplementedError", error
    assert error["evalue"].startswith("dropDuplicatesWithinWatermark runs in Fabric: a stream on this PC"), error


@pytest.mark.parametrize("args", ["1, '10 minutes'", "'id', 10"])
def test_a_watermark_on_a_batch_frame_takes_a_column_name_and_a_delay_as_text(k, args):
    error = _error(k.run(f"spark.range(3).withWatermark({args})"))
    assert error["ename"] == "TypeError" and "takes the event time column's name" in error["evalue"], error


def test_a_watermark_on_a_batch_frame_gives_the_frame_back(k):
    result = k.run("print(spark.range(3).withWatermark('id', '10 minutes').count())")
    assert result["status"] == "ok" and "3" in "".join(o.get("text", "") for o in result["outputs"]), result
