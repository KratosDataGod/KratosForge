"""WR-153: DataFrame.explain takes its arguments as PySpark 3.5 does and prints each plan under Spark's
heading for the mode. The plans are DuckDB's; codegen, which shows Spark's generated Java, is refused."""
from __future__ import annotations

import contextlib
import io

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(scope="module")
def spark(tmp_path_factory):
    import os
    home = str(tmp_path_factory.mktemp("home"))
    old = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "HOME")}
    os.environ.update(LOCALAPPDATA=home, HOME=home)
    yield Kernel().namespace["spark"]
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


@pytest.fixture
def df(spark):
    return spark.createDataFrame([(14, "Tom"), (23, "Alice")], ["age", "name"]).filter("age > 15")


def _printed(df, *args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        df.explain(*args, **kwargs)
    return out.getvalue()


def _headings(text):
    return [line for line in text.splitlines() if line.startswith("== ")]


@pytest.mark.parametrize("args, kwargs, headings", [
    ((), {}, ["== Physical Plan =="]),
    ((False,), {}, ["== Physical Plan =="]),
    (("simple",), {}, ["== Physical Plan =="]),
    ((), {"mode": "formatted"}, ["== Physical Plan =="]),
    ((True,), {}, ["== Parsed Logical Plan ==", "== Analyzed Logical Plan ==", "== Optimized Logical Plan ==",
                   "== Physical Plan =="]),
    ((), {"mode": "EXTENDED"}, ["== Parsed Logical Plan ==", "== Analyzed Logical Plan ==",
                                "== Optimized Logical Plan ==", "== Physical Plan =="]),
    (("cost",), {}, ["== Optimized Logical Plan ==", "== Physical Plan =="]),
])
def test_each_mode_prints_spark_s_headings(df, args, kwargs, headings):
    text = _printed(df, *args, **kwargs)
    assert _headings(text) == headings
    assert text.startswith(headings[0] + "\n") and text.count("\n\n\n") == 0


def test_the_analyzed_plan_starts_with_the_schema_as_spark_writes_it(df):
    lines = _printed(df, True).splitlines()
    assert lines[lines.index("== Analyzed Logical Plan ==") + 1] == "age: bigint, name: string"


def test_each_section_holds_a_plan_and_the_physical_one_is_duckdb_s(df):
    text = _printed(df, True)
    sections = text.strip("\n").split("\n\n")
    assert len(sections) == 4 and all(len(s.splitlines()) > 1 for s in sections)
    assert sections[-1].split("\n", 1)[1] == df.relation.explain().strip("\n")


def test_explain_output_is_put_back_as_it_was(spark, df):
    con = spark.conn
    con.execute("SET explain_output = 'optimized_only'")
    try:
        _printed(df, True)
        assert con.execute("SELECT current_setting('explain_output')").fetchall()[0][0].lower() == "optimized_only"
    finally:
        con.execute("SET explain_output = 'physical_only'")
    _printed(df, "cost")
    assert con.execute("SELECT current_setting('explain_output')").fetchall()[0][0].lower() == "physical_only"


def test_codegen_is_refused_by_name(df):
    with pytest.raises(NotImplementedError, match="codegen.*runs in Fabric"):
        df.explain("codegen")
    with pytest.raises(NotImplementedError, match="codegen"):
        df.explain(mode="CodeGen")


@pytest.mark.parametrize("args, kwargs, error, words", [
    ((True, "cost"), {}, "PySparkValueError", "[CANNOT_SET_TOGETHER] extended and mode should not be set together."),
    ((1,), {}, "PySparkTypeError", "[NOT_BOOL_OR_STR] Argument `extended` should be a bool or str, got int."),
    ((), {"mode": 1}, "PySparkTypeError", "[NOT_STR] Argument `mode` should be a str, got int."),
    (("plan",), {}, "IllegalArgumentException",
     "Unknown explain mode: plan. Accepted explain modes are 'simple', 'extended', 'codegen', 'cost', 'formatted'."),
])
def test_bad_arguments_stop_as_pyspark_stops_them(df, args, kwargs, error, words):
    with pytest.raises(Exception) as caught:
        df.explain(*args, **kwargs)
    assert type(caught.value).__name__ == error and words in str(caught.value)
