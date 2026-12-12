"""Mutation batch 802 (docs/quality/mutation/batch-802.md): spark_aggregates' WR-371 percentage checks.
_constant reads a constant percentage through parentheses, casts, a minus sign, an array and + - * /, and
gives None for what it can't read; check_percentages names the function and the first value out of range."""
from __future__ import annotations

import pytest
import sqlglot
from sqlglot import exp

from fabric_desktop import spark_aggregates
from fabric_desktop.spark_aggregates import _constant, check_percentages


def _value(text: str) -> exp.Expression:
    return sqlglot.parse_one(f"SELECT {text}", read="spark").selects[0]


@pytest.mark.parametrize("text, want", [
    ("0.5", [0.5]),
    ("(0.5)", [0.5]),
    ("CAST(0.5 AS DOUBLE)", [0.5]),
    ("TRY_CAST(0.5 AS DOUBLE)", [0.5]),
    ("NULL", [None]),
    ("'0.25'", [0.25]),
    ("-0.5", [-0.5]),
    ("-(0.5)", [-0.5]),
    ("-NULL", [None]),
    ("array(0.1, 0.2)", [0.1, 0.2]),
    ("array(0.1, NULL)", [0.1, None]),
    ("0.25 + 0.5", [0.75]),
    ("1 - 0.25", [0.75]),
    ("0.25 * 3", [0.75]),
    ("3 / 4", [0.75]),
    ("1 / 0", [None]),
    ("NULL + 1", [None]),
    ("1 - NULL", [None]),
])
def test_constant_reads_a_constant_percentage(text, want):
    assert _constant(_value(text)) == want


@pytest.mark.parametrize("text", [
    "'half'", "n", "-n", "-array(0.1, 0.2)", "array(0.1, n)", "array(array(0.1, 0.2))", "abs(0.5)",
    "n + 1", "1 + n", "array(0.1, 0.2) + 1", "1 * array(0.1, 0.2)",
])
def test_constant_is_none_for_what_it_does_not_read(text):
    assert _constant(_value(text)) is None


def _check(sql: str) -> None:
    check_percentages(sqlglot.parse_one(sql, read="spark"))


@pytest.mark.parametrize("sql", [
    "SELECT percentile(n, 0.0) FROM t", "SELECT percentile(n, 1.0) FROM t",
    "SELECT percentile(n, array(0.0, 1.0)) FROM t", "SELECT percentile_cont(1) WITHIN GROUP (ORDER BY n) FROM t",
    "SELECT percentile(n, abs(2.0)) FROM t",  # not read here: DuckDB answers as before
])
def test_a_percentage_from_0_to_1_or_one_not_read_here_passes(sql):
    _check(sql)


def test_the_first_value_out_of_range_is_named():
    with pytest.raises(ValueError, match=r"^percentile\(\) takes a percentage from 0\.0 to 1\.0, and this call "
                                         r"gives it 2\.0, so nothing ran"):
        _check("SELECT percentile(n, array(2.0, 3.0)) FROM t")
    with pytest.raises(ValueError, match=r"gives it -0\.5, so"):
        _check("SELECT percentile(n, array(0.5, -0.5, 2.0)) FROM t")


def test_null_in_an_array_and_a_column_stop_by_name():
    with pytest.raises(ValueError, match=r"^percentile_approx\(\)'s percentage is NULL, so nothing ran"):
        _check("SELECT percentile_approx(n, array(0.5, NULL)) FROM t")
    with pytest.raises(ValueError, match=r"^percentile_disc\(\)'s percentage reads a column \(n\), so nothing ran"):
        _check("SELECT percentile_disc(n) WITHIN GROUP (ORDER BY n) FROM t")


def test_the_name_as_written_is_used_when_known():
    node = exp.Quantile(this=exp.column("n"), quantile=exp.Literal.number(2))
    node.meta["fd_spark_name"] = "APPROX_PERCENTILE"
    with pytest.raises(ValueError, match=r"^approx_percentile\(\) takes a percentage"):
        check_percentages(exp.select(node))


def test_a_percentile_cont_outside_within_group_or_without_a_percentage_is_left():
    check_percentages(exp.select(exp.PercentileCont(this=exp.Literal.number(2))))
    check_percentages(exp.select(exp.PercentileDisc(this=exp.column("n"))))
    check_percentages(exp.select(exp.Quantile(this=exp.column("n"))))


def test_spark_aggregate_results_checks_the_percentages():
    with pytest.raises(ValueError, match=r"^percentile\(\) takes a percentage"):
        spark_aggregates.spark_aggregate_results(sqlglot.parse_one("SELECT percentile(n, 1.5) FROM t", read="spark"))
