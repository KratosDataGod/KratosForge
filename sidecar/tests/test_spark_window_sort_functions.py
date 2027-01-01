"""The sort-order functions F.asc, F.desc, F.asc_nulls_first/last and F.desc_nulls_first/last order a window as
x.asc()/x.desc() do. Before WR-1055 every window ordered by one of them sorted ascending with NULLs first, so its
rankings, lag/lead, running sums and frames were wrong with no error. Expected answers were checked on Apache Spark
3.5.3 and 4.0.1."""
import pytest


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


@pytest.fixture
def F(spark):
    from pyspark.sql import functions
    return functions


@pytest.fixture
def W(spark):
    from pyspark.sql import Window
    return Window


@pytest.fixture
def df(spark):
    return spark.createDataFrame([(1, "a", 1), (2, "a", 2), (3, "a", None), (4, "b", 3), (5, "b", None), (6, "a", 3)],
                                 "id int, g string, x int")


def _rows(frame):
    return [tuple(r) for r in frame.orderBy("id").collect()]


@pytest.mark.parametrize(("order", "expected"), [
    ("asc", [3, 4, 1, 5, 2, 6]),
    ("desc", [4, 3, 5, 1, 6, 2]),
    ("asc_nulls_first", [3, 4, 1, 5, 2, 6]),
    ("asc_nulls_last", [1, 2, 5, 3, 6, 4]),
    ("desc_nulls_first", [6, 5, 1, 3, 2, 4]),
    ("desc_nulls_last", [4, 3, 5, 1, 6, 2]),
])
def test_row_number_follows_the_sort_function(df, F, W, order, expected):
    w = W.orderBy(getattr(F, order)("x"), "id")
    assert [r for _, r in _rows(df.select("id", F.row_number().over(w).alias("r")))] == expected


def test_the_function_takes_a_column_as_well_as_a_name(df, F, W):
    by_name = W.orderBy(F.desc("x"), "id")
    by_column = W.orderBy(F.desc(F.col("x")), "id")
    method = W.orderBy(F.col("x").desc(), "id")
    got = [_rows(df.select("id", F.row_number().over(w).alias("r"))) for w in (by_name, by_column, method)]
    assert got[0] == got[1] == got[2]


def test_running_sum_and_lag_over_a_descending_partition(df, F, W):
    w = W.partitionBy("g").orderBy(F.desc("x"))
    got = _rows(df.select("id", F.sum("id").over(w).alias("s"), F.lag("id").over(w).alias("l")))
    assert got == [(1, 9, 2), (2, 8, 6), (3, 12, 1), (4, 4, None), (5, 9, 4), (6, 6, None)]


def test_a_rows_frame_over_a_nulls_first_descending_order(df, F, W):
    w = W.orderBy(F.desc_nulls_first(F.col("x")), F.asc("id")).rowsBetween(-1, 0)
    got = _rows(df.select("id", F.collect_list("id").over(w).alias("c")))
    assert got == [(1, [2, 1]), (2, [6, 2]), (3, [3]), (4, [5, 4]), (5, [3, 5]), (6, [4, 6])]


def test_dataframe_order_by_still_sorts_with_the_functions(df, F):
    assert [r.id for r in df.orderBy(F.desc_nulls_first("x"), F.desc("id")).collect()] == [5, 3, 6, 4, 2, 1]


def test_a_value_that_is_not_a_column_stops_by_name(F):
    with pytest.raises(TypeError, match=r"F\.desc\(\) takes a Column or a column name.*Spark stops"):
        F.desc(1)
