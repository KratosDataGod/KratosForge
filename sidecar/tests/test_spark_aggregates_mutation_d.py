"""Mutation tests for spark_aggregates' WR-188 and WR-189 code (docs/quality/mutation/batch-816.md): _is_list
reads only a list literal, _list_double_wrapper gives the aggregate back unless the whole F.expr cast to DOUBLE is
around it, and a percentile_cont of mixed intervals is refused by its own name."""
import pytest
import sqlglot
from sqlglot import exp

from fabric_desktop import spark_aggregates
from fabric_desktop.engines import local_sql as ls
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from fabric_desktop.spark_aggregates import MIXED_INTERVALS
from fabric_desktop.spark_decimals import _bare_lambdas

CAST = "(lambda kf_cast: CAST(kf_cast AS DOUBLE))"


def _median(text: str) -> exp.Expr:
    """The median call in ``text``, read as the DataFrame rewrite reads DuckDB's text."""
    return sqlglot.parse_one("SELECT " + _bare_lambdas(text), read="duckdb").find(exp.Median)


def test_is_list_only_for_a_list_literal():
    assert spark_aggregates._is_list(sqlglot.parse_one("[0.25, 0.75]", read="duckdb"))
    assert spark_aggregates._is_list(exp.Anonymous(this="list_value", expressions=[exp.Literal.number(1)]))
    assert not spark_aggregates._is_list(exp.Anonymous(this="other", expressions=[exp.Literal.number(1)]))
    assert not spark_aggregates._is_list(exp.column("list_value"))
    assert not spark_aggregates._is_list(None)


def test_list_double_wrapper_finds_the_whole_cast():
    top = _median(f"list_transform(main.list_value(median(x)), {CAST})[1]")
    wrapper = spark_aggregates._list_double_wrapper(top)
    assert isinstance(wrapper, exp.Bracket) and wrapper is not top


@pytest.mark.parametrize("text", [
    f"foo(main.list_value(median(x)), {CAST})[1]",  # not list_transform
    "list_transform(main.list_value(median(x)), (lambda y: CAST(y AS DOUBLE)))[1]",  # not kf_cast
    f"list_transform(main.list_value(median(x)), {CAST})",  # no [1]
    f"abs(list_transform(main.list_value(median(x)), {CAST}))",  # inside another call, not a [1]
])
def test_list_double_wrapper_gives_the_aggregate_back_otherwise(text):
    top = _median(text)
    assert spark_aggregates._list_double_wrapper(top) is top


@pytest.mark.parametrize("statement", ["median(x)", "[median(x)]", "SELECT [median(x)]"])
def test_list_double_wrapper_of_a_call_with_little_around_it(statement):
    # an aggregate on its own, in a list on its own, or in a list in a select list: no wrapper, and no error
    top = sqlglot.parse_one(statement, read="duckdb").find(exp.Median)
    assert spark_aggregates._list_double_wrapper(top) is top


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    s = ls.DuckDBAdapter().open_session(SessionConfig("nb"))
    yield s
    s.close()


def test_percentile_cont_of_mixed_intervals_is_refused_by_its_name(session):
    result = session.execute(CellRequest("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY x) FROM VALUES "
                                         "(INTERVAL '1' MONTH), (INTERVAL '2' DAY) AS t(x)", "sql", dialect="spark"))
    assert result.status == "error"
    assert MIXED_INTERVALS.format(name="percentile_cont") in result.outputs[-1]["evalue"]
