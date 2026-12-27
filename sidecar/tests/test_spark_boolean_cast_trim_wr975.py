"""WR-975: text cast to a boolean is trimmed first, as Spark does.

Spark trims the bytes up to space (and DEL) from both ends of text before it reads a boolean
(UTF8String.trimAll), so CAST(' true' AS BOOLEAN) is true. Here Spark SQL silently answered NULL and
Databricks SQL stopped with CAST_INVALID_INPUT. Answers are Spark 3.5.5's, with ANSI off for Spark SQL and
on for Databricks SQL; text that is still no boolean keeps Spark's NULL or error, which names the text as
written."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from fabric_desktop.notebook import Kernel

DIALECTS = ("spark", "databricks")


@pytest.fixture(scope="module")
def session():
    opened = local_sql.DuckDBSession(SessionConfig("nb"))
    yield opened
    opened.close()


def _rows(session, text: str, dialect: str) -> object:
    result = session.execute(CellRequest(f"SELECT {text}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue"))
    return [row[0] for row in output.get("rows")]


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize(("text", "want"), [
    ("CAST(' true' AS BOOLEAN)", True),
    ("CAST('true ' AS BOOLEAN)", True),
    ("CAST(' t ' AS BOOLEAN)", True),
    ("CAST(' 1 ' AS BOOLEAN)", True),
    ("CAST(' 0' AS BOOLEAN)", False),
    ("' NO '::boolean", False),
    ("boolean(' yes')", True),
    ("CAST(chr(9) || 'true' || chr(10) AS BOOLEAN)", True),
    ("CAST(chr(13) || 'no' || chr(13) AS BOOLEAN)", False),
    ("CAST(chr(1) || 'yes' || chr(2) AS BOOLEAN)", True),
    ("CAST(chr(127) || 'no' AS BOOLEAN)", False),
    ("CAST(chr(11) || 'false' AS BOOLEAN)", False),
    ("CAST(CAST(' false' AS STRING) AS BOOLEAN)", False),
    ("CAST(CAST(CAST(' true' || '' AS BOOLEAN) AS STRING) AS BOOLEAN)", True),
    ("try_cast(' yes ' AS BOOLEAN)", True),
    ("CAST(map('k', CAST(' y' AS BOOLEAN)) AS STRING)", "{k -> true}"),
])
def test_padded_text_reads_as_the_boolean_spark_gives(session, dialect: str, text: str, want: object) -> None:
    assert _rows(session, text, dialect) == [want]


@pytest.mark.parametrize("dialect", DIALECTS)
def test_a_column_of_padded_text_reads_as_spark(session, dialect: str) -> None:
    answer = _rows(session, "CAST(v AS BOOLEAN) FROM VALUES (' true'), ('no '), (chr(9) || 'Y'), (NULL) AS t(v)",
                   dialect)
    assert answer == [True, False, True, None]


@pytest.mark.parametrize("text", ["' tru'", "'  '", "chr(160) || 'true'", "'tr ue'", "chr(133) || 'true'"])
def test_text_that_is_still_no_boolean_is_null_in_spark_sql(session, text: str) -> None:
    assert _rows(session, f"CAST({text} AS BOOLEAN)", "spark") == [None]
    assert _rows(session, f"try_cast({text} AS BOOLEAN)", "databricks") == [None]


@pytest.mark.parametrize(("text", "shown"), [("' tru'", " tru"), ("'  '", "  ")])
def test_text_that_is_still_no_boolean_stops_in_databricks_naming_it_as_written(session, text: str, shown: str) -> None:
    for query in (f"CAST({text} AS BOOLEAN)", f"CAST(v AS BOOLEAN) FROM VALUES ({text}) AS t(v)"):
        answer = _rows(session, query, "databricks")
        assert isinstance(answer, str) and "[CAST_INVALID_INPUT]" in answer and f"'{shown}'" in answer, answer


@pytest.mark.parametrize("dialect", DIALECTS)
def test_numbers_and_booleans_cast_as_before(session, dialect: str) -> None:
    assert _rows(session, "CAST(x AS BOOLEAN) FROM VALUES (1), (0), (NULL) AS t(x)", dialect) == [True, False, None]
    assert _rows(session, "CAST(2.5 AS BOOLEAN)", dialect) == [True]
    assert _rows(session, "CAST(CAST(' true' AS BOOLEAN) AS BOOLEAN)", dialect) == [True]


@pytest.mark.parametrize("dialect", DIALECTS)
def test_nested_casts_grow_the_sql_linearly(session, dialect: str) -> None:
    def size(depth: int) -> int:
        query = "v"
        for _ in range(depth):
            query = f"CAST(CAST({query} AS BOOLEAN) AS STRING)"
        return len(session._sql(f"SELECT {query} FROM VALUES (' true') AS t(v)", dialect))
    sizes = [size(d) for d in (2, 4, 6)]
    assert sizes[2] - sizes[1] <= 1.5 * (sizes[1] - sizes[0]) + 50, sizes


def test_dataframe_cast_to_boolean_trims_text() -> None:
    out = Kernel().run(
        "from pyspark.sql import functions as F\n"
        "from pyspark.sql.types import BooleanType\n"
        "df = spark.createDataFrame([(' true',), ('no ',), (' tru',), (None,)], 'v string')\n"
        "print(df.select(F.col('v').cast('boolean').alias('b'), F.col('v').cast(BooleanType())).collect())\n"
        "print(df.select(F.col('v').cast('boolean')).columns)\n"
        "print(spark.createDataFrame([(1,), (0,)], 'x int').select(F.col('x').cast('boolean')).collect())")
    text = "".join(o.get("text", "") + str(o.get("evalue", "")) for o in out["outputs"])
    assert out["status"] == "ok", text
    assert ("[Row(b=True, v=True), Row(b=False, v=False), Row(b=None, v=None), Row(b=None, v=None)]\n"
            "['v']\n[Row(x=True), Row(x=False)]") in text
