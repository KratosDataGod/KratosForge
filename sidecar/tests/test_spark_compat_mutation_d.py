"""Kill tests for spark_compat.py (docs/quality/mutation/batch-848.md).

Column.cast of text to a whole number or to a decimal, as Spark 3.5 (ANSI off) answers it: ' 1.9' is 1 as an
int and 1.90 as a decimal(5,2), '1e2' is NULL as an int and 100.00 as a decimal, and text that is no number
is NULL. #3967 and #4003 put the FLOAT and BOOLEAN casts into the same branch of the cast.
"""

from __future__ import annotations

from fabric_desktop.notebook import Kernel


def test_text_cast_to_an_int_and_to_a_decimal_reads_as_spark() -> None:
    out = Kernel().run(
        "from pyspark.sql import functions as F\n"
        "from pyspark.sql.types import DecimalType, IntegerType\n"
        "df = spark.createDataFrame([('7',), (' 1.9',), ('1e2',), ('x',), (None,)], 'v string')\n"
        "rows = df.select(F.col('v').cast('int'), F.col('v').cast(IntegerType()),\n"
        "                 F.col('v').cast('decimal(5,2)'), F.col('v').cast(DecimalType(5, 2))).collect()\n"
        "print([tuple(None if x is None else str(x) for x in r) for r in rows])\n")
    text = "".join(o.get("text", "") + str(o.get("evalue", "")) for o in out["outputs"])
    assert out["status"] == "ok", text
    assert ("[('7', '7', '7.00', '7.00'), ('1', '1', '1.90', '1.90'), (None, None, '100.00', '100.00'), "
            "(None, None, None, None), (None, None, None, None)]") in text
