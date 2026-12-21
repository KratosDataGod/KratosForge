"""WR-177: Spark SQL's percentile(x, p, frequency) counts each value frequency times. sqlglot read it as
quantile(x, p) and dropped the frequency, so the answer was silently wrong (1 and 2 with frequencies 1 and 2
gave 1.5 where Spark gives 2.0). Until it can be counted, a frequency other than Spark's default 1 is refused
by name. Found by Fifth's review of WR-172 (#3615)."""
from __future__ import annotations

import pytest

from fabric_desktop import databricks_coverage, sql


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture(scope="module")
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


V = "FROM VALUES (1, 1), (2, 2) AS t(a, f)"
REFUSED = r"percentile\(\) with a frequency"


@pytest.mark.parametrize("value", [
    "percentile(a, 0.5, f)",
    "percentile(a, array(0.5, 0.25), f)",
    "percentile(a, (0.5), f)",
    "percentile(a, 0.5, 2)",
    "percentile(a, 0.5, 1 + f)",
    "PERCENTILE(a, 0.5, f) FILTER (WHERE a > 0)",
    "percentile(a, 0.5, f) OVER ()",
])
def test_a_frequency_is_refused_by_name(spark, value):
    with pytest.raises(Exception, match=REFUSED):
        spark.sql(f"SELECT {value} {V}").collect()


def test_every_path_refuses_it(spark):
    from pyspark.sql import functions as F
    query = f"SELECT percentile(a, 0.5, f) {V}"
    with pytest.raises(Exception, match=REFUSED):
        sql.run(query)
    with pytest.raises(Exception, match=REFUSED):
        databricks_coverage.run(query, databricks_coverage.connect())
    with pytest.raises(Exception, match=REFUSED):
        spark.sql(f"SELECT * {V}").select(F.expr("percentile(a, 0.5, f)")).collect()


@pytest.mark.parametrize(("value", "want"), [
    ("percentile(a, 0.5)", 1.5),
    ("percentile(a, 0.5, 1)", 1.5),  # Spark's default frequency, as in the column name it gives
    ("percentile(a, 0.5) + percentile(f, 0.5, 1)", 3.0),
    ("percentile_approx(a, 0.5, 100)", 1),  # its third argument is an accuracy
    ("percentile_cont(0.5) WITHIN GROUP (ORDER BY a)", 1.5),
])
def test_what_spark_reads_the_same_still_runs(spark, value, want):
    assert spark.sql(f"SELECT {value} AS v {V}").collect()[0][0] == want


def test_a_name_or_text_called_percentile_is_left_alone(spark):
    rows = spark.sql("SELECT 'percentile(a, 0.5, f)' AS percentile, `percentile` FROM (SELECT 1 AS `percentile`)")
    assert rows.collect()[0][0] == "percentile(a, 0.5, f)"


def test_the_builder_gives_the_local_session_before_install():
    # a probe that imports spark_local and asks the builder, with no kernel's install(), got DuckDB's own session
    import subprocess
    import sys
    code = ("from fabric_desktop import spark_local\n"
            "s = spark_local.LocalSparkSession.builder.appName('a').getOrCreate()\n"
            "print(type(s).__name__, s is spark_local.session())\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=120)
    assert out.stdout.split() == ["LocalSparkSession", "True"]


@pytest.mark.parametrize("frequency", ["", ", 2"])
def test_the_check_reads_deep_nesting_in_one_pass(frequency):
    # it walked from each percentile( to its closing bracket: 8000 nested calls took 15 s, quadratic
    import gc
    import time

    from fabric_desktop.sql_dialects import _check_tokens
    n = 8000
    sql = "SELECT " + "percentile(" * n + "x" + f", 0.5{frequency})" * n
    collecting = gc.isenabled()
    gc.disable()  # a full collection of a long test run's heap would count as this thread's CPU time
    try:
        started = time.thread_time()  # CPU time on this thread: other suites sharing the CPU do not count
        if frequency:
            with pytest.raises(Exception, match=REFUSED):
                _check_tokens(sql, "spark")
        else:
            _check_tokens(sql, "spark")
        spent = time.thread_time() - started
    finally:
        if collecting:
            gc.enable()
    assert spent < 5  # about 0.2 s on Linux; the quadratic walk took 15 s
