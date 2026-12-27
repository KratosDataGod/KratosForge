"""round, bround, ceil and floor of a DOUBLE that another function gave, as Spark gives them (WR-938):
round(round(nan, 0), -1) is NaN (the inner round's rewrite kept no type, so DuckDB's ROUND made it 0.0), and
ceil(rint(nan)) is the BIGINT 0, ceil(rint(inf)) 9223372036854775807 (rint, sqrt, ln, pow and the like were
rewritten into SQL sqlglot can't type, so ceil kept DuckDB's DOUBLE). Expected values are Apache Spark 4.0.1's
(3.5.3 gives the same), with ANSI off in a notebook and on in Databricks SQL, where they are the same."""

from decimal import Decimal

import pytest

nan, inf = float("nan"), float("inf")
CASES = [
    ("SELECT round(round(CAST('NaN' AS DOUBLE), 0), -1)", (nan,)),
    ("SELECT bround(bround(CAST('NaN' AS DOUBLE), 0), -1)", (nan,)),
    ("SELECT round(CAST('NaN' AS DOUBLE), -1)", (nan,)),
    ("SELECT round(CAST('Infinity' AS DOUBLE), -1)", (inf,)),
    ("SELECT round(round(CAST('-Infinity' AS DOUBLE), 0), -2)", (-inf,)),
    ("SELECT round(round(CAST('Infinity' AS DOUBLE), 1), 2)", (inf,)),
    ("SELECT bround(CAST('NaN' AS DOUBLE), -1)", (nan,)),
    ("SELECT round(round(CAST('NaN' AS FLOAT), 0), -1)", (nan,)),
    (
        "SELECT ceil(rint(CAST('NaN' AS DOUBLE))), typeof(ceil(rint(CAST('NaN' AS DOUBLE))))",
        (0, "bigint"),
    ),
    (
        "SELECT ceil(rint(CAST('Infinity' AS DOUBLE))), typeof(ceil(rint(CAST('Infinity' AS DOUBLE))))",
        (9223372036854775807, "bigint"),
    ),
    (
        "SELECT floor(rint(CAST('-Infinity' AS DOUBLE))), typeof(floor(rint(CAST('-Infinity' AS DOUBLE))))",
        (-9223372036854775808, "bigint"),
    ),
    (
        "SELECT ceil(CAST('NaN' AS DOUBLE)), typeof(ceil(CAST('NaN' AS DOUBLE)))",
        (0, "bigint"),
    ),
    ("SELECT ceil(rint(2.5D)), typeof(ceil(rint(2.5D)))", (2, "bigint")),
    (
        "SELECT ceil(abs(CAST('NaN' AS DOUBLE))), typeof(ceil(abs(CAST('NaN' AS DOUBLE))))",
        (0, "bigint"),
    ),
    ("SELECT floor(sqrt(-1D)), typeof(floor(sqrt(-1D)))", (0, "bigint")),
    (
        "SELECT ceil(CAST('Infinity' AS DOUBLE) - 1), typeof(ceil(CAST('Infinity' AS DOUBLE) - 1))",
        (9223372036854775807, "bigint"),
    ),
    ("SELECT round(sqrt(2D), 3), typeof(round(sqrt(2D), 3))", (1.414, "double")),
    ("SELECT round(rint(2.5D), -1), bround(ln(10D), 4)", (0.0, 2.3026)),
    (
        "SELECT round(pow(2D, 0.5D), 2), round(log(2D, 10D), 5), round(expm1(1D), 6), round(log1p(1D), 6), round(hypot(3D, 4D), 0)",
        (1.41, 3.32193, 1.718282, 0.693147, 5.0),
    ),
    (
        "SELECT round(atan2(1D, 1D), 4), round(acos(0.5D), 4), round(asin(0.5D), 4), round(cot(1D), 4), round(sec(1D), 4), round(csc(1D), 4), round(e(), 3)",
        (0.7854, 1.0472, 0.5236, 0.6421, 1.8508, 1.1884, 2.718),
    ),
    (
        "SELECT CAST(sqrt(2D) AS STRING), CAST(rint(2.5D) AS STRING), CAST(map('k', sqrt(2D)) AS STRING)",
        ("1.4142135623730951", "2.0", "{k -> 1.4142135623730951}"),
    ),
    (
        "SELECT floor(ln(10D)), ceil(pow(2D, 0.5D)), floor(e()), ceil(expm1(1D)), typeof(floor(e()))",
        (2, 2, 2, 2, "bigint"),
    ),
    ("SELECT round(0.285D * 1, 2), round(sqrt(0.081225D), 2)", (0.29, 0.29)),
    ("SELECT ceil(sqrt(4D), 1), floor(rint(2.7D), -1)", (Decimal("2.0"), Decimal("0"))),
    (
        "SELECT ceil(log2(8D)), ceil(log10(1000D)), typeof(ceil(log10(1000D)))",
        (3, 3, "bigint"),
    ),
    (
        "SELECT sqrt(2D) * 2, typeof(sqrt(2D) + 1), rint(2.5D) + 1",
        (2.8284271247461903, "double", 3.0),
    ),
]


def _same(got, want):
    return len(got) == len(want) and all(
        (g != g and w != w) or (g == w and type(g) is type(w))
        for g, w in zip(got, want, strict=True)
    )


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture(scope="module")
def spark():
    from fabric_desktop.notebook import Kernel

    return Kernel().namespace["spark"]


@pytest.fixture(scope="module")
def databricks():
    from fabric_desktop.engines import local_sql
    from fabric_desktop.engines.contract import SessionConfig

    session = local_sql.DuckDBSession(SessionConfig("double-rounding"))
    yield session
    session.close()


@pytest.mark.parametrize(("query", "want"), CASES, ids=[q[7:70] for q, _ in CASES])
def test_a_notebook_as_spark(spark, query, want):
    assert _same(tuple(spark.sql(query).collect()[0]), want)


@pytest.mark.parametrize(("query", "want"), CASES, ids=[q[7:70] for q, _ in CASES])
def test_databricks_sql_as_spark(databricks, query, want):
    assert _same(
        databricks._con.sql(databricks._sql(query, "databricks")).fetchall()[0], want
    )
