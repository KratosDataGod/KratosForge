"""skewness, kurtosis, corr and array_agg over a window, as Spark gives them (WR-1060). This engine writes Spark's
skewness and kurtosis as a CASE over several DuckDB aggregates, and DuckDB takes OVER and FILTER only on an
aggregate call, so skewness(x) OVER (...) and F.kurtosis("x").over(w) stopped with a parser error. Each aggregate
in the CASE now takes the window. corr is Spark's too: NULL for fewer than two pairs or no spread, where DuckDB
gives NaN. F.skewness, F.corr and F.array_agg go through the same SQL as spark.sql on every DuckDB, where DuckDB
1.x's Spark API gave its sample skewness, NaN and NULLs in the list. Answers are Spark 3.5.3's (4.0.1 gives the
same) on the rows below."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

DATA = [(1, "a", 1.0), (2, "a", 1.0), (3, "b", 2.5), (4, "b", None), (5, "a", 4.0)]
WINDOWS = (
    "SELECT id, skewness(x) OVER (ORDER BY id), kurtosis(x) OVER (PARTITION BY g), corr(x, id) OVER "
    "(ORDER BY id ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) FROM {rows} ORDER BY id"
)
ROWS = "VALUES (1, 'a', 1.0D), (2, 'a', 1.0D), (3, 'a', 4.0D), (4, 'a', 2.0D) AS t(id, g, x)"
SEVEN = (
    "(SELECT * FROM VALUES (1, 'a', 1.0D), (2, 'a', 1.0D), (3, 'a', 4.0D), (4, 'a', 2.0D), (5, 'b', 3.0D), "
    "(6, 'b', 3.0D), (7, 'b', 5.0D) AS t(id, g, x))"
)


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
    return namespace


def _values(ns, column):
    query = f"df.select('id', ({column}).alias('m')).orderBy('id').collect()"
    return [r.m for r in eval(query, ns)]  # noqa: S307 - the test's own columns


@pytest.mark.parametrize(
    ("column", "expected"),
    [
        (
            'F.skewness("x").over(w)',
            [0.7071067811865476, 0.7071067811865476, None, None, 0.7071067811865476],
        ),
        ('F.kurtosis("x").over(w)', [-1.5, -1.5, None, None, -1.5]),
        (
            'F.corr("x", "id").over(w)',
            [0.9707253433941508, 0.9707253433941508, None, None, 0.9707253433941508],
        ),
    ],
)
def test_dataframe_over_a_window(ns, column, expected):
    assert _values(ns, column) == pytest.approx(expected)


def test_dataframe_array_agg_over_a_window_leaves_out_nulls(ns):
    assert _values(ns, 'F.array_agg("x").over(w)') == [
        [1.0, 1.0, 4.0],
        [1.0, 1.0, 4.0],
        [2.5],
        [2.5],
        [1.0, 1.0, 4.0],
    ]


def test_dataframe_skewness_in_a_group_is_sparks(ns):
    """The population skewness, not DuckDB's sample one."""
    query = "df.groupBy('g').agg(F.skewness('x').alias('m')).orderBy('g').collect()"
    rows = eval(query, ns)  # noqa: S307 - the test's own query
    assert [r.m for r in rows] == [pytest.approx(0.7071067811865476), None]


@pytest.fixture(scope="module", params=["spark", "databricks"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        assert result.status == "ok", output
        return output.get("rows")

    yield run
    session.close()


@pytest.mark.parametrize(
    ("code", "want"),
    [
        (
            WINDOWS.format(rows=ROWS),
            [
                [1, None, -1.0, None],
                [2, None, -1.0, None],
                [3, 0.7071067811865476, -1.0, 1.0],
                [4, 0.816496580927726, -1.0, -1.0],
            ],
        ),
        (
            f"SELECT skewness(x) FILTER (WHERE id > 1), kurtosis(x) FILTER (WHERE id > 0) FROM {ROWS}",
            [[0.38180177416060623, -1.0]],
        ),
        (
            "SELECT corr(x, id), corr(x, id) FILTER (WHERE id > 1) FROM VALUES (1, 1.0D), (2, 3.0D), (3, 2.0D) AS t(id, x)",
            [[0.5, -1.0]],
        ),
        ("SELECT corr(x, id) FROM VALUES (1, 2.5D) AS t(id, x)", [[None]]),
        (
            "SELECT corr(x, id) FROM VALUES (1, CAST(NULL AS DOUBLE)) AS t(id, x)",
            [[None]],
        ),
        (
            "SELECT skewness(x), kurtosis(x) FROM VALUES (1, 1.0D), (2, 1.0D) AS t(id, x)",
            [[None, None]],
        ),
    ],
)
def test_sql_as_spark(run, code, want):
    got = run(code)
    assert len(got) == len(want)
    for row, expected in zip(got, want, strict=True):
        assert [
            float(v) if isinstance(v, str) and v not in ("None", "null") else v
            for v in row
        ] == pytest.approx(expected)


@pytest.mark.parametrize(
    ("code", "want"),
    [
        (  # Spark 3.5.3: a named window and HAVING
            f"SELECT id, kurtosis(x) OVER w FROM {ROWS} WINDOW w AS (ORDER BY id) ORDER BY id",
            [[1, None], [2, None], [3, -1.5], [4, -1.0]],
        ),
        (
            (
                f"SELECT g, skewness(x) FILTER (WHERE id > 1), avg(CAST(x AS DECIMAL(10,2))) FROM {ROWS} GROUP BY g "
                "HAVING corr(x, id) FILTER (WHERE id > 0) IS NOT NULL"
            ),
            [["a", 0.38180177416060623, "2.000000"]],
        ),
        (  # two SELECTs of a UNION each name a window: DuckDB 1.x refused a name used twice (Fourth)
            (
                f"SELECT id, skewness(x) OVER (PARTITION BY g) FROM {SEVEN} UNION ALL "
                f"SELECT id, kurtosis(x) OVER (ORDER BY id) FROM {SEVEN} ORDER BY 1, 2"
            ),
            [
                [1, None],
                [1, 0.816496580927726],
                [2, None],
                [2, 0.816496580927726],
                [3, -1.5],
                [3, 0.816496580927726],
                [4, -1.0],
                [4, 0.816496580927726],
                [5, -1.3719723183391002],
                [5, 0.7071067811865469],
                [6, -1.3884297520661155],
                [6, 0.7071067811865469],
                [7, -1.15323675871435],
                [7, 0.7071067811865469],
            ],
        ),
        (  # DISTINCT stays on the aggregates that read the FILTER's rows (Fourth)
            (
                f"SELECT g, skewness(DISTINCT x) FILTER (WHERE x > 1), kurtosis(DISTINCT x) FILTER (WHERE id > 1) "
                f"FROM {SEVEN} GROUP BY g ORDER BY g"
            ),
            [["a", 0.0, -1.5], ["b", 0.0, -2.0]],
        ),
    ],
)
def test_sql_named_window_having_and_decimals_as_spark(run, code, want):
    got = run(code)
    assert len(got) == len(want)
    for row, expected in zip(got, want, strict=True):
        for value, wanted in zip(row, expected, strict=True):
            if isinstance(wanted, float):
                assert float(value) == pytest.approx(wanted, abs=1e-4)
            else:
                assert value == wanted


def _nested(kind: str, depth: int) -> str:
    inner = "1"
    for _ in range(depth):
        if kind == "filter":
            inner = f"(SELECT skewness(x) FILTER (WHERE x > {inner}) FROM t)"
        else:
            inner = f"(SELECT max(s) FROM (SELECT corr(x, y) OVER (PARTITION BY x > {inner}) s FROM t))"
    return f"SELECT {inner}"


@pytest.mark.parametrize("kind", ["filter", "over"])
def test_a_filter_or_window_is_read_once_so_nesting_grows_linearly(kind):
    """The FILTER or OVER around a CASE of several aggregates is written once, not once per aggregate: copied
    onto each of skewness's 7 aggregates, each level of nesting made the SQL about 7 times longer (Security)."""
    from fabric_desktop import sql

    sizes = [
        len(sql.duckdb_sql(sql.parse(_nested(kind, d), "spark")[0])) for d in (2, 4, 8)
    ]
    assert sizes[2] - sizes[1] <= 1.5 * 2 * (sizes[1] - sizes[0]), sizes


def test_constant_corr_is_null(run):
    """Spark 3.5.3's answer; Spark 4's ANSI default stops with DIVIDE_BY_ZERO instead."""
    query = "SELECT corr(x, id) FROM VALUES (1, 1.0D), (2, 1.0D) AS t(id, x)"
    assert run(query) == [[None]]


def test_dataframe_skewness_of_two_and_three_values(ns):
    """Spark gives 0.0 for two different values, and sqrt(n) * m3 / m2^1.5 for 1, 2, 4 (Fourth, WR-1060)."""
    spark = ns["spark"]
    two = spark.createDataFrame([(1.0,), (3.0,)], "x double")
    three = spark.createDataFrame([(1.0,), (2.0,), (4.0,)], "x double")
    assert two.agg(ns["F"].skewness("x")).collect()[0][0] == 0.0
    assert three.agg(ns["F"].skewness("x")).collect()[0][0] == pytest.approx(
        0.38180177416060485
    )
