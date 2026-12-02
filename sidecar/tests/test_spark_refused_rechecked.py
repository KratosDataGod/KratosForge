"""WR-155: two refusals re-checked that now run with Spark's value: csv's nullValue option on write, and
groupBy(...).applyInPandas / cogroup on an expression rather than a column."""
from __future__ import annotations

import glob

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(autouse=True)
def no_lakehouse(monkeypatch):
    from fabric_desktop import lakehouse
    monkeypatch.setattr(lakehouse, "_attached", None)


@pytest.fixture(scope="module")
def kernel():
    return Kernel()


def run(kernel, code):
    out = kernel.run(code)
    assert out["status"] == "ok", out
    return "".join(o.get("text", "") for o in out["outputs"]).strip()


def _written(folder):
    (path,) = glob.glob(str(folder / "*.csv"))
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def test_null_value_writes_each_null_as_its_text_and_an_empty_string_stays_quoted(kernel, tmp_path):
    run(kernel, f"""df = spark.createDataFrame([(100, None, 1.5), (None, "", None), (5, "a,b", 2.0)],
                     "age INT, name STRING, v DOUBLE")
df.write.option("nullValue", "NA").mode("overwrite").csv({str(tmp_path / 'o')!r})""")
    assert _written(tmp_path / "o") == '100,NA,1.5\nNA,"",NA\n5,"a,b",2.0\n'


def test_with_no_null_value_a_null_is_empty_as_before(kernel, tmp_path):
    run(kernel, f"""spark.createDataFrame([(1, None), (2, "")], "a INT, s STRING").write.csv({str(tmp_path / 'p')!r})""")
    assert _written(tmp_path / "p") == '1,\n2,""\n'


def test_the_documented_example_reads_the_null_value_back_as_text(kernel, tmp_path):
    text = run(kernel, f"""df = spark.createDataFrame([(100, None)], "age INT, name STRING")
df.write.option("nullValue", "Hyukjin Kwon").mode("overwrite").format("csv").save({str(tmp_path / 'q')!r})
spark.read.schema(df.schema).format('csv').load({str(tmp_path / 'q')!r}).show()""")
    assert "|100|Hyukjin Kwon|" in text


def test_null_value_with_partition_by_and_options(kernel, tmp_path):
    run(kernel, f"""df = spark.createDataFrame([(1, None), (2, "x")], "k INT, s STRING")
df.write.options(nullValue="-", header=True).partitionBy("k").csv({str(tmp_path / 'r')!r})""")
    assert _written(tmp_path / "r" / "k=1") == "s\n-\n"
    assert _written(tmp_path / "r" / "k=2") == "s\nx\n"


def test_null_value_is_still_refused_for_another_format(kernel, tmp_path):
    out = kernel.run(f"""spark.range(1).write.option("nullValue", "NA").parquet({str(tmp_path / 's')!r})""")
    assert out["status"] == "error" and "nullvalue option isn't supported when writing parquet" in (
        out["outputs"][-1]["evalue"])


SETUP = """
import pandas as pd
from pyspark.sql.functions import ceil
df = spark.createDataFrame([(1, 1.0), (1, 2.0), (2, 3.0), (2, 5.0), (2, 10.0)], ("id", "v"))
"""


def test_apply_in_pandas_by_a_column_and_an_expression_matches_spark_s_example(kernel):
    text = run(kernel, SETUP + """seen = []
def sum_func(key, pdf):
    seen.append(list(pdf.columns) + [type(k).__name__ for k in key])
    return pd.DataFrame([key + (pdf.v.sum(),)])
out = df.groupby(df.id, ceil(df.v / 2)).applyInPandas(sum_func, schema="id long, `ceil(v / 2)` long, v double")
print(sorted(tuple(r) for r in out.collect()), {tuple(c) for c in seen})""")
    # ceil of a double is a bigint in Spark, so the key the function gets holds int64s, not (1, 1.0)
    assert text == "[(1, 1, 3.0), (2, 2, 3.0), (2, 3, 5.0), (2, 5, 10.0)] {('id', 'v', 'int64', 'int64')}"


def test_cogroup_by_an_expression_pairs_each_side_s_groups(kernel):
    text = run(kernel, SETUP + """other = spark.createDataFrame([(1, 2.0), (3, 9.0)], ("id", "w"))
def both(key, left, right):
    return pd.DataFrame([[int(key[0]), len(left), len(right), list(left.columns) == ["id", "v"]]])
out = df.groupby(df.id % 2).cogroup(other.groupby(other.id % 2)).applyInPandas(
    both, schema="k long, l long, r long, plain boolean")
print(sorted(tuple(r) for r in out.collect()))""")
    assert text == "[(0, 3, 0, True), (1, 2, 2, True)]"


def test_a_column_named_like_the_hidden_key_is_left_as_it_is(kernel):
    text = run(kernel, """import pandas as pd
d = spark.createDataFrame([(1, 7), (2, 7)], ("id", "__kf_group_key_0"))
out = d.groupby(d.id % 2).applyInPandas(lambda p: p, schema="id long, __kf_group_key_0 long")
print(sorted(tuple(r) for r in out.collect()))""")
    assert text == "[(1, 7), (2, 7)]"
