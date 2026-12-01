"""The PySpark DataFrame API coverage list: every public method of PySpark 3.5's DataFrame, Column,
GroupedData, reader, writer, na and stat has a status, each one marked as running passes all its
documented examples here, and docs/spark-dataframe-api.md is up to date."""

from __future__ import annotations

import re
from pathlib import Path

import duckdb
import pytest

from fabric_desktop import spark_api, spark_api_coverage, spark_coverage

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def rows():
    return spark_api_coverage.coverage()


def test_the_list_is_pyspark_35s_and_has_every_class():
    data = spark_api_coverage.load()
    assert spark_api.SPARK_VERSION.startswith("3.5")  # the list is PySpark 3.5's: capture it again on a change
    assert {m["class"] for m in data} == set(spark_api_coverage.CLASSES)
    names = {(m["class"], m["name"]) for m in data}
    assert len(names) == len(data) > 150
    for wanted in (("DataFrame", "select"), ("DataFrame", "join"), ("Column", "alias"), ("GroupedData", "agg"),
                   ("DataFrameReader", "parquet"), ("DataFrameWriter", "saveAsTable")):
        assert wanted in names


def test_every_method_has_one_status(rows):
    assert [(r["class"], r["name"]) for r in rows] == [(m["class"], m["name"]) for m in spark_api_coverage.load()]
    assert {r["status"] for r in rows} <= set(spark_coverage.STATUSES)


def test_a_method_marked_as_running_has_examples_with_spark_s_results(rows):
    data = {(m["class"], m["name"]): m for m in spark_api_coverage.load()}
    running = [r for r in rows if r["status"] == "runs"]
    assert running
    for r in running:
        method = data[(r["class"], r["name"])]
        assert method["examples"] and any("outcome" in e for e in method["examples"]), r


# Methods PySpark documents only through another call: dropna and fillna with df.na.drop and df.na.fill.
_DOCUMENTED_THROUGH = {("DataFrame", "dropna"), ("DataFrame", "fillna")}


def test_a_method_marked_as_running_is_called_by_an_example_whose_result_compares(rows):
    """A method's examples that only set up (the capture leaves out those marked +SKIP) check nothing:
    one of them must call the method, and one must give a result to compare."""
    data = {(m["class"], m["name"]): m for m in spark_api_coverage.load()}
    for r in rows:
        key = (r["class"], r["name"])
        if r["status"] != "runs" or key in _DOCUMENTED_THROUGH:
            continue
        examples = data[key]["examples"]
        assert any(re.search(rf"\b{r['name']}\b", e["source"]) for e in examples), key
        assert any(e.get("outcome") for e in examples), key


def test_an_api_object_is_told_by_what_it_does_not_its_class_name():
    assert spark_api_coverage.outcome(None, "  x  \n") == {"printed": "  x"}
    assert spark_api_coverage.outcome(3, "") == {"value": 3}

    class Reader:
        def load(self): ...
        def option(self): ...
        def table(self): ...
    assert spark_api_coverage.outcome(Reader(), "") == {"value": {"kind": "DataFrameReader"}}
    assert spark_api_coverage.outcome(Reader, "") == {"value": {"class": "DataFrameReader"}}


def test_what_the_docs_say_runs_still_runs(rows):
    page = (ROOT / "docs" / "spark-dataframe-api.md").read_text(encoding="utf-8")
    documented = set()
    for section in re.split(r"^## ", page, flags=re.M)[1:]:
        cls = section.splitlines()[0].strip()
        documented |= {(cls, n) for n in re.findall(r"^\| `([^`]+)` \| Runs \|", section, re.M)}
    assert documented
    now = {(r["class"], r["name"]) for r in rows if r["status"] == "runs"}
    assert documented <= now, f"no longer run as in Spark: {sorted(documented - now)}"


def _pinned_duckdb() -> str:
    [pin] = re.findall(r"^duckdb==(\S+)", (ROOT / "sidecar" / "constraints.txt").read_text(encoding="utf-8"), re.M)
    return pin


def test_the_docs_page_is_up_to_date(rows):
    if duckdb.__version__ != _pinned_duckdb():
        pytest.skip("the page shows the pinned DuckDB's statuses; the next major only has to keep what runs")
    page = (ROOT / "docs" / "spark-dataframe-api.md").read_text(encoding="utf-8")
    assert page == spark_api_coverage.markdown(rows), (
        "docs/spark-dataframe-api.md is stale: run `python -m fabric_desktop.spark_api_coverage` in sidecar/ "
        "and commit it")


def test_the_docs_link_the_list():
    assert "spark-dataframe-api.md" in (ROOT / "docs" / "engines.md").read_text(encoding="utf-8")


def test_the_readme_counts_match_spark_api_coverage():
    from collections import Counter

    counts = Counter((r["area"], r["state"]) for r in spark_api.coverage())
    frame = {state: n for (area, state), n in counts.items() if area == "DataFrame"}
    session = {state: n for (area, state), n in counts.items() if area == "SparkSession"}
    parts = [f"{frame.get('works', 0)} work",
             f"{frame.get('no-op', 0)} are accepted and do nothing on one PC (such as `cache` and `repartition`)",
             f"{frame.get('Fabric', 0)} run only in Fabric"]
    if frame.get("missing"):
        parts.append(f"{frame['missing']} aren't built yet")
    listed = ", ".join(parts[:-1]) + " and " + parts[-1]
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert (f"Of PySpark's {sum(frame.values())} DataFrame methods, {listed}. "
            f"{session.get('works', 0)} of SparkSession's {sum(session.values())} work.") in readme


def test_an_alias_is_checked_with_its_method_s_examples_each_call_renamed():
    data = {(m["class"], m["name"]): m for m in spark_api_coverage.load()}
    for (cls, name), target in spark_api_coverage.ALIASES.items():
        examples, source = data[(cls, name)]["examples"], data[(cls, target)]["examples"]
        assert [e.get("outcome") for e in examples] == [e.get("outcome") for e in source]
        assert any(f".{name}(" in e["source"] and f".{target}(" not in e["source"] for e in examples), name


def test_a_written_example_replaces_one_spark_could_not_compare():
    data = {(m["class"], m["name"]): m for m in spark_api_coverage.load()}
    for key, examples in spark_api_coverage.WRITTEN.items():
        method = data[key]
        assert method["examples"] == examples and "varying" not in method and "spark_error" not in method
        assert any(re.search(rf"\b{key[1]}\b", e["source"]) for e in examples), key


def test_pandas_on_spark_is_refused_by_name():
    from fabric_desktop.notebook import Kernel
    result = Kernel().run("spark.range(1).to_pandas_on_spark()")
    assert result["status"] != "ok"
    error = next(o for o in result["outputs"] if o.get("type") == "error")
    assert error["ename"] == "NotImplementedError" and "toPandas()" in error["evalue"]


@pytest.mark.parametrize(("code", "words"), [
    ("spark.range(1).to_koalas()", "toPandas()"),
    ("spark.range(1).sql_ctx", "df.sparkSession"),
    ("spark.range(1).dropDuplicatesWithinWatermark()", "watermark"),
    ("spark.read.jdbc('jdbc:sqlserver://db', 'dbo.t')", "JDBC"),
    ("spark.range(1).write.jdbc('jdbc:sqlserver://db', 'dbo.t')", "JDBC"),
])
def test_what_runs_only_in_fabric_is_refused_by_name(code, words):
    from fabric_desktop.notebook import Kernel
    result = Kernel().run(code)
    error = next(o for o in result["outputs"] if o.get("type") == "error")
    assert error["ename"] == "NotImplementedError" and words in error["evalue"], error


def test_a_watermark_on_a_batch_frame_is_dropped_and_on_a_stream_refused(tmp_path):
    """As Spark: EliminateEventTimeWatermark drops a batch frame's watermark; a stream here keeps no state."""
    from fabric_desktop.notebook import Kernel
    k = Kernel()
    result = k.run("from pyspark.sql import functions as F\n"
                   "df = spark.range(3).withColumn('t', F.current_timestamp())\n"
                   "print(df.withWatermark('t', '10 minutes').count())")
    assert result["status"] == "ok" and any("3" in o.get("text", "") for o in result["outputs"]), result
    folder = (tmp_path / "in").as_posix()
    result = k.run(f"spark.range(2).write.parquet({folder!r})\n"
                   "from pyspark.sql.types import StructType, StructField, LongType\n"
                   f"s = spark.readStream.schema(StructType([StructField('id', LongType())])).parquet({folder!r})\n"
                   "s.withWatermark('id', '1 minute')")
    error = next(o for o in result["outputs"] if o.get("type") == "error")
    assert error["ename"] == "NotImplementedError" and "withWatermark runs in Fabric" in error["evalue"], error


def test_every_method_that_differs_has_a_recorded_reason_and_every_reason_still_differs(rows):
    """WR-153: a method differing from Spark is fixed, refused by name, or kept with its reason in KEPT."""
    if duckdb.__version__ != _pinned_duckdb():
        pytest.skip("the reasons are for the pinned DuckDB's statuses")
    differing = {(r["class"], r["name"]) for r in rows if r["status"] == "differs"}
    assert differing - set(spark_api_coverage.KEPT) == set(), "a method differs with no reason in KEPT"
    assert set(spark_api_coverage.KEPT) - differing == set(), "a method in KEPT no longer differs: drop it"
    for r in rows:
        if (r["class"], r["name"]) in spark_api_coverage.KEPT:
            assert r["note"] == spark_api_coverage.KEPT[(r["class"], r["name"])][0]


def test_a_kept_reason_names_examples_that_exist_and_every_other_example_is_still_compared(monkeypatch):
    data = {(m["class"], m["name"]): m for m in spark_api_coverage.load()}
    for key, (_, sources) in spark_api_coverage.KEPT.items():
        assert set(sources) <= {e["source"] for e in data[key]["examples"]}, key
    # a difference after a kept one, which the reason doesn't cover, shows as it would without a reason
    method = {"class": "DataFrame", "name": "foreach", "examples": [
        {"source": "df.foreach(func)", "outcome": {}}, {"source": "1 + 1", "outcome": {"value": 3}}]}
    answers = iter([({"printed": "Tom"}, ""), ({"value": 2}, "")])
    monkeypatch.setattr(spark_api_coverage, "_run", lambda kernel, source: next(answers))
    status, note = spark_api_coverage.check(method, None)
    assert status == "differs" and note.startswith("`1 + 1`: ")
    answers = iter([({"printed": "Tom"}, ""), ({"value": 3}, "")])
    assert spark_api_coverage.check(method, None) == ("differs", spark_api_coverage.KEPT[("DataFrame", "foreach")][0])
    answers = iter([({}, ""), ({"value": 3}, "")])  # the kept example matching too: the method runs
    assert spark_api_coverage.check(method, None) == ("runs", "")


def test_a_kept_example_that_stops_shows_as_it_would_unless_it_is_refused_with_the_named_words(monkeypatch):
    method = {"class": "DataFrame", "name": "foreach", "examples": [{"source": "df.foreach(func)", "outcome": {}}]}
    monkeypatch.setattr(spark_api_coverage, "_run", lambda kernel, source: (None, "TypeError: boom"))
    assert spark_api_coverage.check(method, None) == ("fails", "`df.foreach(func)`: TypeError: boom")

    drop = '_ = spark.sql("DROP TABLE tab2")'
    method = {"class": "DataFrame", "name": "write", "examples": [{"source": drop, "outcome": {}}]}
    refused = "ValueError: " + spark_api_coverage.KEPT_REFUSALS[drop] + " Run the cell in Fabric."
    monkeypatch.setattr(spark_api_coverage, "_run", lambda kernel, source: (None, refused))
    assert spark_api_coverage.check(method, None) == ("differs", spark_api_coverage.KEPT[("DataFrame", "write")][0])
    monkeypatch.setattr(spark_api_coverage, "_run", lambda kernel, source: (None, "IO Error: disk full"))
    assert spark_api_coverage.check(method, None)[0] == "fails"


def test_each_named_refusal_is_a_kept_example():
    kept = {source for _, sources in spark_api_coverage.KEPT.values() for source in sources}
    assert set(spark_api_coverage.KEPT_REFUSALS) <= kept
