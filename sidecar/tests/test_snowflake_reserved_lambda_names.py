"""WR-353: a lambda variable in a Snowflake SQL cell named as this PC's own rewrites name theirs (__sf_once3,
__sf_len2, kf_x, fj_arg0) is refused by name. DIV0 and its kind are rewritten as they are read, into a lambda
named __sf_once and the call's height, so a person's lambda of that name was taken for it:
TRANSFORM([4, 6], __sf_once3 -> DIV0(__sf_once3, ABS(-2))) gave [1.0, 1.0] where Snowflake gives [2.0, 3.0]."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf

REFUSAL = "Names that start with kf_, fj_ or __sf_ are kept for this PC's own rewrites"


def _value(code):
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    return duckdb.connect().execute(translation.duckdb_sql).fetchone()[0]


@pytest.mark.parametrize("code", [
    "SELECT TRANSFORM([4, 6], __sf_once3 -> DIV0(__sf_once3, ABS(-2)))",  # the wrong answer this closes
    "SELECT TRANSFORM([4, 6], __sf_once3 -> __sf_once3 + 1)",
    "SELECT TRANSFORM([4, 6], __SF_ONCE3 -> DIV0NULL(__SF_ONCE3, ABS(-2)))",  # names are read without case
    "SELECT TRANSFORM(['ab'], __sf_len2 -> LENGTH(__sf_len2))",
    "SELECT TRANSFORM([1], __sf_value0 -> ZEROIFNULL(__sf_value0 + 1))",
    "SELECT TRANSFORM([1], kf_x -> kf_x + 1)",
    "SELECT TRANSFORM([1], KF_X -> KF_X + 1)",
    "SELECT TRANSFORM([1], _kf_x -> _kf_x + 1)",
    "SELECT TRANSFORM([1], fj_arg0 -> fj_arg0 + 1)",
    "SELECT TRANSFORM([1], (kf_v INT) -> kf_v + 1)",  # typed
    "SELECT FILTER([1, 2, 3], kf_e -> kf_e > 1)",
    "SELECT REDUCE([1, 2], 0, (acc, kf_a) -> acc + kf_a)",  # the second of two
    "SELECT REDUCE([1, 2], 0, (__sf_e, x) -> __sf_e + x)",  # the first of two
    "SELECT TRANSFORM([1], x -> TRANSFORM([x], kf_y -> kf_y))",  # nested inside another
    "SELECT n FROM (SELECT TRANSFORM([1], kf_x -> kf_x) AS n)",  # in a subquery
    "WITH c AS (SELECT FILTER([1], kf_x -> kf_x > 0) AS n) SELECT n FROM c",  # in a CTE
])
def test_a_reserved_lambda_variable_name_is_refused_by_name(code):
    translation = sf.translate(code)
    assert not translation.runnable
    assert REFUSAL in translation.first_refusal()
    # the lambda's own refusal, not the column-clash one that would also catch some of these
    assert "The lambda variable " in translation.first_refusal()


@pytest.mark.parametrize("code, want", [
    ("SELECT TRANSFORM([4, 6], x -> DIV0(x, ABS(-2)))", [2.0, 3.0]),  # the same query, renamed
    ("SELECT TRANSFORM([1], x -> DIV0(DIV0(x, ABS(-2)), ABS(-1)))", [0.5]),  # this PC's own lambdas inside one
    ("SELECT DIV0(DIV0(10, ABS(-2)), ABS(-1))", 5.0),
    ("SELECT NULLIFZERO(ZEROIFNULL(ABS(-3)))", 3),
    ("SELECT TRANSFORM([1], kfx -> kfx)", [1]),  # no underscore after kf: only a name
    ("SELECT TRANSFORM([1], sf_once3 -> sf_once3)", [1]),
    ("SELECT TRANSFORM([1], x_kf_ -> x_kf_)", [1]),
    ("SELECT kf_c FROM (SELECT 1 AS kf_c)", 1),  # a column, not a lambda variable
    ("SELECT TRANSFORM([1], x -> x + kf_c) FROM (SELECT 1 AS kf_c)", [2]),
])
def test_other_names_and_this_pcs_own_lambdas_run(code, want):
    assert _value(code) == want


CLASH = "Names that start with kf_, fj_ or __sf_ are kept for this PC's own rewrites, and this query needs that name"
MAP = "OBJECT_CONSTRUCT('a', 1)::MAP(VARCHAR, NUMBER)"


@pytest.mark.parametrize("code", [
    f"SELECT MAP_INSERT({MAP}, 'k', kf_a) FROM (SELECT 5 AS kf_a)",  # MAP_INSERT's own kf_a: a binder error before
    f"SELECT MAP_INSERT({MAP}, 'k', x), kf_a FROM (SELECT 5 AS x, 1 AS kf_a)",  # read elsewhere in the query
    f"SELECT MAP_INSERT({MAP}, 'k', x) FROM (SELECT 5 AS x, 1 AS KF_A)",
    "SELECT CEIL(kf_x, 1) FROM (SELECT 1.23 AS kf_x)",
    "SELECT DIV0(ABS(__sf_once3), ABS(2)) FROM (SELECT 4 AS __sf_once3)",  # DIV0's own name at that height
])
def test_a_column_named_as_a_lambda_the_rewrites_wrote_is_refused_by_name(code):
    translation = sf.translate(code)
    assert not translation.runnable
    assert CLASH in translation.first_refusal()


def test_a_table_column_named_as_a_rewrites_lambda_is_refused_by_name():
    """SELECT * or a view brings a column in without the query naming it: the session's tables are read too."""
    tables = {("main", "t"): (("x", "INTEGER"), ("kf_a", "INTEGER"))}
    translation = sf.translate(f"SELECT MAP_INSERT({MAP}, 'k', x) FROM t", tables)
    assert not translation.runnable
    assert "The column kf_a can't be read" in translation.first_refusal()


@pytest.mark.parametrize("code, want", [
    (f"SELECT MAP_INSERT({MAP}, 'k', x)['k']::INT FROM (SELECT 5 AS x)", 5),
    ("SELECT DIV0(ABS(__sf_once2), ABS(2)) FROM (SELECT 4 AS __sf_once2)", 2.0),  # not the name DIV0 wrote
    ("SELECT DIV0(DIV0(ABS(x), ABS(2)), ABS(1)) FROM (SELECT 4 AS x)", 2.0),  # DIV0's own names are its own
    ("SELECT LENGTH(LENGTH(x::VARCHAR)) FROM (SELECT 4 AS x)", 1),
    ("SELECT kf_c + 1 FROM (SELECT 1 AS kf_c)", 2),  # no rewrite writes a lambda here
])
def test_a_column_no_rewrite_needs_runs(code, want):
    assert _value(code) == want
