"""WR-933: Databricks SQL (ANSI on) types CASE, if, coalesce, nvl, nvl2 and UNION with text among numbers as Spark's
AnsiTypeCoercion does: a whole number with text is a BIGINT, a decimal or a floating-point number with text a
DOUBLE, and the text is cast as Spark's CAST casts it. DuckDB kept the number's own type, so
COALESCE(CAST(NULL AS DECIMAL(5,2)), '1.234') was 1.23, nvl(CAST(NULL AS INT), '2.5') was 3 where Spark stops,
and '3000000000' among INTs stopped where Spark gives the BIGINT.

Expected values: tests/fixtures/spark_ansi_text_branches.json, captured from Apache Spark 4.0.1 with
spark.sql.ansi.enabled true (Spark 3.5.3 gives the same). Spark SQL in a notebook (ANSI off, as Fabric) gives
text there, as before.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal  # noqa: F401 - eval of the captured reprs
from pathlib import Path

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig
from fabric_desktop.notebook import Kernel

CASES = json.loads(
    (Path(__file__).parent / "fixtures" / "spark_ansi_text_branches.json").read_text(
        encoding="utf-8"
    )
)
SETUP = (
    "CREATE OR REPLACE TEMP VIEW kf_t AS SELECT * FROM VALUES (CAST(NULL AS DECIMAL(5,2)), CAST(NULL AS INT), "
    "'1.234', CAST(NULL AS DOUBLE), CAST(NULL AS SMALLINT)), (CAST(1.5 AS DECIMAL(5,2)), 7, '3000000000', 2.5D, "
    "CAST(3 AS SMALLINT)) AS t(d, i, s, f, h)"
)


@pytest.fixture(scope="module")
def session():
    s = local_sql.DuckDBSession(SessionConfig("ansi-text-branches"))
    s._con.execute(s._sql(SETUP, "databricks"))
    yield s
    s.close()


def _value(text: str):
    return eval(text, {"Decimal": Decimal, "datetime": __import__("datetime")})  # noqa: S307 - our own fixture


@pytest.mark.parametrize("query", list(CASES), ids=[q[7:60] for q in CASES])
def test_as_spark_with_ansi(session, query):
    want = CASES[query]
    if "error" in want:
        # the whole code, its subclass too
        with pytest.raises(Exception, match=re.escape(want["error"])):
            session._con.sql(session._sql(query, "databricks")).fetchall()
        return
    got = session._con.sql(session._sql(query, "databricks")).fetchall()
    assert [list(r) for r in got] == [[_value(v) for v in row] for row in want["rows"]]


def test_a_notebook_keeps_text_with_ansi_off():
    spark = Kernel().namespace["spark"]
    row = spark.sql(
        "SELECT typeof(COALESCE(CAST(NULL AS DECIMAL(5,2)), '1.234')) t, "
        "COALESCE(CAST(NULL AS DECIMAL(5,2)), '1.234') v"
    ).collect()[0]
    assert (row.t, row.v) == ("string", "1.234")
