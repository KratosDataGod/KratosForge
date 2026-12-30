"""map_from_entries of an array holding a NULL entry, as Spark 3.5.3 answers it (WR-1362).

Spark gives NULL for such an array; DuckDB stopped the whole query with "Map keys can not be NULL". A NULL key in
an entry still stops, as it does in Spark."""

from __future__ import annotations

import pytest

from fabric_desktop.notebook import Kernel

ROWS = (
    "FROM VALUES (array(named_struct('k','a','v',1))), "
    "(array(named_struct('k','b','v',2), CAST(NULL AS STRUCT<k:STRING,v:INT>))), (NULL) AS t(e)"
)


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


def test_a_null_entry_gives_null(spark):
    df = spark.sql(f"SELECT map_from_entries(e) AS m {ROWS}")
    assert df.dtypes == [("m", "map<string,int>")]
    assert [r.m for r in df.collect()] == [{"a": 1}, None, None]


def test_literal_entries_answer_as_spark(spark):
    row = spark.sql(
        "SELECT map_from_entries(array(named_struct('k','a','v',1), CAST(NULL AS STRUCT<k:STRING,v:INT>))) a, "
        "map_from_entries(array(named_struct('k','a','v',CAST(NULL AS INT)))) b"
    ).collect()[0]
    assert tuple(row) == (None, {"a": None})


def test_a_null_key_still_stops(spark):
    with pytest.raises(Exception, match="(?i)null"):
        spark.sql(
            "SELECT map_from_entries(array(named_struct('k',CAST(NULL AS STRING),'v',1)))"
        ).collect()
