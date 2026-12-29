"""Mutation batch 862: what ``.over(w)`` refuses before it runs (spark_windows.check_over, WR-934)
(docs/quality/mutation/batch-862.md). Spark stops on each column below too."""

from __future__ import annotations

import duckdb
import pytest

DATA = [(1, "a", 1.0), (2, "a", 1.0), (3, "b", 2.5), (4, "b", None)]


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture(scope="module")
def ns():
    from fabric_desktop.notebook import Kernel

    namespace = Kernel().namespace
    exec("from pyspark.sql import functions as F, Window as W", namespace)  # noqa: S102 - a fixed import
    namespace["df"] = namespace["spark"].createDataFrame(DATA, "id int, g string, x double")
    namespace["w"] = namespace["W"].partitionBy("g")
    return namespace


def _rows(ns, column):
    query = f"df.select('id', ({column}).alias('m')).orderBy('id').collect()"
    return [r.m for r in eval(query, ns)]  # noqa: S307 - the test's own columns


def test_an_aggregate_sqlglot_does_not_know_inside_other_sql_does_not_run(ns):
    """mean is an aggregate sqlglot reads as an unknown call. Inside ``+ 1`` it isn't one call, so OVER isn't put
    on it (check_over's last ``return False``), and it isn't called "not an aggregate" either, as an unknown call
    may be one."""
    with pytest.raises((ValueError, duckdb.Error)) as caught:
        _rows(ns, 'F.expr("mean(x) + 1").over(w)')
    assert "UNSUPPORTED_EXPR_FOR_WINDOW" not in str(caught.value)


def test_the_same_aggregate_alone_still_runs(ns):
    assert _rows(ns, 'F.expr("mean(x)").over(w)') == [1.0, 1.0, 2.5, 2.5]


def test_a_dataframe_column_is_shown_as_its_duckdb_sql(ns):
    """A DataFrame column has no Spark SQL of its own here, so the message shows its DuckDB SQL: a quoted name
    in double quotes, not Spark's backticks."""
    with pytest.raises(ValueError, match=r"UNSUPPORTED_EXPR_FOR_WINDOW") as caught:
        _rows(ns, '(F.col("my col") + 1).over(w)')
    assert str(caught.value).startswith('("my col" + 1)')
    assert "`" not in str(caught.value)
