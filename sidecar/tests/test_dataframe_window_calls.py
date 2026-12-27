"""``.over(w)`` takes one aggregate or window function call, as in Spark (WR-934). Spark stops on anything else:
an aggregate inside other SQL, F.expr("sum(x) + 1").over(w) or (F.sum("x") + 1).over(w), is MISSING_GROUP_BY, and
SQL with no aggregate, F.expr("upper(g)").over(w), is UNSUPPORTED_EXPR_FOR_WINDOW; DuckDB stopped with a parser
error, or answered F.expr("sum(x) AS s").over(w). F.expr's DISTINCT inside a quantile or collect_list is refused
as spark.sql refuses it (DISTINCT_WINDOW_FUNCTION_UNSUPPORTED), where it answered. Codes and answers are Spark
4.0.1's and 3.5.3's on the rows below."""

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
    namespace["df"] = namespace["spark"].createDataFrame(
        DATA, "id int, g string, x double"
    )
    namespace["w"] = namespace["W"].partitionBy("g")
    namespace["o"] = namespace["W"].partitionBy("g").orderBy("id")
    return namespace


def _rows(ns, column):
    query = f"df.select('id', ({column}).alias('m')).orderBy('id').collect()"
    return [r.m for r in eval(query, ns)]  # noqa: S307 - the test's own columns


REFUSED = [
    ('F.expr("sum(x) + 1").over(w)', "MISSING_GROUP_BY", "sum(x) + 1"),
    ('F.expr("abs(sum(x))").over(w)', "MISSING_GROUP_BY", "abs(sum(x))"),
    ('F.expr("coalesce(sum(x), 0)").over(w)', "MISSING_GROUP_BY", None),
    ('F.expr("-sum(x)").over(w)', "MISSING_GROUP_BY", None),
    ('F.expr("cast(sum(x) as int)").over(w)', "MISSING_GROUP_BY", None),
    ('F.expr("sum(x) * avg(x)").over(w)', "MISSING_GROUP_BY", None),
    ('F.expr("sum(x) AS s").over(w)', "MISSING_GROUP_BY", "sum(x) AS s"),
    ('F.expr("percentile(DISTINCT x, 0.5) AS p").over(w)', "MISSING_GROUP_BY", None),
    ('(F.sum("x") + 1).over(w)', "MISSING_GROUP_BY", None),
    ('F.expr("x + 1").over(w)', "UNSUPPORTED_EXPR_FOR_WINDOW", "x + 1"),
    ('F.expr("x").over(w)', "UNSUPPORTED_EXPR_FOR_WINDOW", None),
    ('F.expr("upper(g)").over(w)', "UNSUPPORTED_EXPR_FOR_WINDOW", "upper(g)"),
    (
        'F.expr("percentile(DISTINCT x, 0.5)").over(w)',
        "DISTINCT_WINDOW_FUNCTION_UNSUPPORTED",
        "percentile()",
    ),
    (
        'F.expr("median(DISTINCT x)").over(w)',
        "DISTINCT_WINDOW_FUNCTION_UNSUPPORTED",
        "median()",
    ),
    (
        'F.expr("percentile_approx(DISTINCT x, 0.5)").over(w)',
        "DISTINCT_WINDOW_FUNCTION_UNSUPPORTED",
        "percentile_approx()",
    ),
    (
        'F.expr("collect_list(DISTINCT x)").over(w)',
        "DISTINCT_WINDOW_FUNCTION_UNSUPPORTED",
        "collect_list()",
    ),
    (
        'F.expr("count(DISTINCT x)").over(w)',
        "DISTINCT_WINDOW_FUNCTION_UNSUPPORTED",
        None,
    ),
    ('F.countDistinct("x").over(w)', "DISTINCT_WINDOW_FUNCTION_UNSUPPORTED", None),
]


@pytest.mark.parametrize(
    ("column", "code", "named"), REFUSED, ids=[c[0] for c in REFUSED]
)
def test_refused_as_spark(ns, column, code, named):
    with pytest.raises(ValueError, match=rf"\[{code}\]") as caught:
        _rows(ns, column)
    assert "Parser Error" not in str(caught.value)
    if named is not None:  # the notebook's own text, not its DuckDB rewrite
        assert str(caught.value).startswith(named)


def test_refusals_say_what_to_do(ns):
    with pytest.raises(ValueError) as inside:
        _rows(ns, 'F.expr("sum(x) + 1").over(w)')
    assert 'such as F.expr("sum(x)").over(w) + 1' in str(inside.value)
    with pytest.raises(ValueError) as plain:
        _rows(ns, 'F.expr("x + 1").over(w)')
    assert str(plain.value).endswith(
        "Drop .over(w), or put it on an aggregate such as F.max(...) instead."
    )


ANSWERED = [
    ('F.expr("first(x)").over(w)', [1.0, 1.0, 2.5, 2.5]),
    ('F.expr("sum(x)").over(w)', [2.0, 2.0, 2.5, 2.5]),
    ('F.expr("median(x)").over(w)', [1.0, 1.0, 2.5, 2.5]),
    ('F.expr("percentile(x, 0.5)").over(w)', [1.0, 1.0, 2.5, 2.5]),
    ('F.expr("count_if(x > 1)").over(w)', [0, 0, 1, 1]),
    ('F.expr("collect_list(x)").over(w)', [[1.0, 1.0], [1.0, 1.0], [2.5], [2.5]]),
    ('F.expr("row_number()").over(o)', [1, 2, 1, 2]),
    ('F.expr("lag(x)").over(o)', [None, 1.0, None, 2.5]),
    ('F.expr("first_value(x) IGNORE NULLS").over(o)', [1.0, 1.0, 2.5, 2.5]),
    ('F.expr("first(x, true)").over(o)', [1.0, 1.0, 2.5, 2.5]),
    ('F.expr("last_value(x) IGNORE NULLS").over(o)', [1.0, 1.0, 2.5, 2.5]),
    ('F.expr("count_if(x > 1)").over(o)', [0, 0, 1, 1]),
    ('F.median("x").over(w)', [1.0, 1.0, 2.5, 2.5]),
    ('F.collect_set("x").over(w)', [[1.0], [1.0], [2.5], [2.5]]),
    ('F.expr("sum(x)").over(w) + 1', [3.0, 3.0, 3.5, 3.5]),
]


@pytest.mark.parametrize(("column", "expected"), ANSWERED, ids=[c[0] for c in ANSWERED])
def test_one_call_still_runs(ns, column, expected):
    assert _rows(ns, column) == expected


@pytest.mark.parametrize(
    "column",
    [
        'F.skewness("x").over(w)',
        'F.kurtosis("x").over(w)',
        'F.array_agg("x").over(w)',
        'F.corr("x", "id").over(w)',
    ],
)
def test_engine_wrapped_aggregates_are_not_called_spark_refusals(ns, column):
    """Spark runs these over a window; this engine's own CASE or COALESCE around them isn't the notebook's
    expression, so whatever happens here must not say Spark refuses them (Security, WR-934)."""
    try:
        _rows(ns, column)
    except Exception as e:  # noqa: BLE001 - DuckDB's own error is still allowed here
        assert "MISSING_GROUP_BY" not in str(e)
