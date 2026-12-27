"""Mutation-testing follow-up for spark_map.py (docs/quality/mutation/batch-745.md).

Pins what surviving mutants changed: the grouping keys and the refusal of a grouping that is neither
a column nor an expression, the hidden key column's name when the DataFrame already has one, and
cogroup's groups (null keys kept, sorted keys, a function whose signature can't be read, a function
that returns something other than a DataFrame)."""

from types import SimpleNamespace

import pytest

from fabric_desktop import spark_map
from fabric_desktop.notebook import Kernel


@pytest.fixture(autouse=True)
def no_lakehouse(monkeypatch):
    from fabric_desktop import lakehouse
    monkeypatch.setattr(lakehouse, "_attached", None)


@pytest.fixture
def kernel():
    return Kernel()


def run(kernel, code):
    out = kernel.run(code)
    assert out["status"] == "ok", out
    return "".join(o.get("text", "") for o in out["outputs"]).strip()


@pytest.fixture
def frame():
    from duckdb.experimental.spark.sql import SparkSession
    spark = SparkSession.builder.getOrCreate()
    return spark.createDataFrame([(1, 10.0), (2, 20.0)], ["k", "v"])


def _gd(df, names, cols):
    """A stand-in GroupedData: its grouping names and its grouping, which may differ in length."""
    return SimpleNamespace(_df=df, _grouping_names=lambda: list(names),
                           _grouping=SimpleNamespace(_cols=list(cols)))


# ---- _keyed -------------------------------------------------------------------------------------------

def test_a_grouping_by_a_column_name_uses_that_column(frame):
    whole, keys, hidden = spark_map._keyed(_gd(frame, ['"k"'], ["k"]), "applyInPandas")
    assert keys == ["k"] and hidden == []
    assert list(whole.columns) == ["k", "v"]


def test_a_name_that_is_neither_a_column_nor_an_expression_is_refused_by_name(frame):
    with pytest.raises(ValueError, match="applyInPandas on this PC groups by columns and expressions on them, "
                                         "and nope is neither"):
        spark_map._keyed(_gd(frame, ["nope"], ["nope"]), "applyInPandas")


def test_the_refusal_leaves_out_the_relation_name_duckdb_gave(frame):
    with pytest.raises(ValueError, match=r"and nope is neither\. Add it"):
        spark_map._keyed(_gd(frame, ["relation_object_3fa9.nope"], ["x"]), "cogroup")


def test_a_name_without_an_expression_of_its_own_is_refused(frame):
    """More names than expressions: the extra name has none, so it is refused, not read past the end."""
    with pytest.raises(ValueError, match="nope is neither"):
        spark_map._keyed(_gd(frame, ["k", "nope"], ["k"]), "applyInPandas")


def test_an_expression_after_a_column_name_keeps_its_place(frame):
    """The expressions line up with the names: a column name takes a place (None) in them."""
    from duckdb.experimental.spark.sql import functions as F
    gd = _gd(frame, ["k", "(v % 2)"], ["k", F.col("v") % 2])
    whole, keys, hidden = spark_map._keyed(gd, "applyInPandas")
    assert keys == ["k", "__kf_group_key_1"] and hidden == ["__kf_group_key_1"]
    assert sorted(whole["__kf_group_key_1"].tolist()) == [0.0, 0.0]


def test_grouping_expressions_line_up_with_the_names():
    from duckdb.experimental.spark.sql import functions as F
    exprs = spark_map._grouping_exprs(SimpleNamespace(_grouping=SimpleNamespace(_cols=["a", None, F.col("b")])))
    assert len(exprs) == 2 and exprs[0] is None and exprs[1] is not None


def test_a_hidden_key_column_already_taken_gets_another_name(kernel):
    out = run(kernel, """
from pyspark.sql import functions as F
df = spark.createDataFrame([(1, "x"), (2, "y"), (3, "z")], ["v", "__kf_group_key_0"])
out = df.groupBy(F.col("v") % 2).applyInPandas(lambda p: p.assign(n=len(p)), "v long, __kf_group_key_0 string, n long")
print(sorted(tuple(r) for r in out.collect()))
""")
    assert out == "[(1, 'x', 2), (2, 'y', 1), (3, 'z', 2)]"


# ---- cogroup ------------------------------------------------------------------------------------------

COGROUP = """
import pandas as pd
left = spark.createDataFrame([(2, 20), (None, 0), (1, 10)], ["id", "a"])
right = spark.createDataFrame([(1, "x"), (None, "n")], ["id", "b"])
"""


def test_cogroup_keeps_a_null_key_and_calls_the_function_in_key_order(kernel):
    out = run(kernel, COGROUP + """
calls = []
def f(key, l, r):
    calls.append(key)
    return pd.DataFrame({"n": [len(l) + len(r)]})
left.groupBy("id").cogroup(right.groupBy("id")).applyInPandas(f, "n long").collect()
print([tuple(None if k is None else int(k) for k in key) for key in calls])
""")
    assert out == "[(1,), (2,), (None,)]"


def test_cogroup_a_function_whose_signature_cannot_be_read_gets_only_the_frames(kernel):
    out = run(kernel, COGROUP + """
class Sizes:
    __signature__ = "not a signature"  # inspect.signature raises TypeError
    def __call__(self, l, r):
        return pd.DataFrame({"n": [len(l) * 10 + len(r)]})
print(sorted(r.n for r in left.groupBy("id").cogroup(right.groupBy("id")).applyInPandas(Sizes(), "n long").collect()))
""")
    assert out == "[10, 11, 11]"


def test_cogroup_a_function_that_returns_no_dataframe_is_refused(kernel):
    out = kernel.run(COGROUP + "left.groupBy('id').cogroup(right.groupBy('id')).applyInPandas(lambda l, r: 1, 'n long')")
    assert out["status"] == "error"
    assert "cogroup's applyInPandas function must return a pandas DataFrame, not int" in out["outputs"][-1]["evalue"]
