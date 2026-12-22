"""PySpark's higher-order functions over a Python lambda (WR-1053): F.transform, which raised NotImplementedError
on this PC, and filter, exists, forall, aggregate, reduce, zip_with, transform_keys, transform_values, map_filter,
map_zip_with and array_sort with a comparator, which DuckDB's Spark API lacks. Each case's column name, type and
rows are Spark 4.0.1's answer (3.5.3 answers the same, but names reduce as aggregate)."""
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
def df(spark):
    return spark.sql("""SELECT 5 AS n, array(1,2,3) AS a, array(4,5,6) AS b, array('p','q') AS s, map('x',1,'y',2) AS m,
        array(array(1,2), array(3)) AS aa,
        array(named_struct('p', 1, 'q', 'u'), named_struct('p', 2, 'q', 'v')) AS st""")


CASES = [
    ('transform', 'F.transform("a", lambda x: x * 2)',
     'transform(a, lambdafunction((namedlambdavariable() * 2), namedlambdavariable()))',
     'array<int>', '[([2, 4, 6],)]'),
    ('transform_i', 'F.transform("a", lambda x, i: x + i)',
     'transform(a, lambdafunction((namedlambdavariable() + namedlambdavariable()), namedlambdavariable(), namedlambdavariable()))',
     'array<int>', '[([1, 3, 5],)]'),
    ('transform_when', 'F.transform("a", lambda x: F.when(x > 1, x).otherwise(F.lit(0)))',
     'transform(a, lambdafunction(CASE WHEN (namedlambdavariable() > 1) THEN namedlambdavariable() ELSE 0 END, namedlambdavariable()))',
     'array<int>', '[([0, 2, 3],)]'),
    ('transform_str', 'F.transform("s", lambda x: F.upper(x))',
     'transform(s, lambdafunction(upper(namedlambdavariable()), namedlambdavariable()))',
     'array<string>', "[(['P', 'Q'],)]"),
    ('transform_outer', 'F.transform("a", lambda x: x + F.col("n"))',
     'transform(a, lambdafunction((namedlambdavariable() + n), namedlambdavariable()))',
     'array<int>', '[([6, 7, 8],)]'),
    ('transform_nested', 'F.transform("aa", lambda r: F.transform(r, lambda x: x * 10))',
     'transform(aa, lambdafunction(transform(namedlambdavariable(), lambdafunction((namedlambdavariable() * 10), namedlambdavariable())), namedlambdavariable()))',
     'array<array<int>>', '[([[10, 20], [30]],)]'),
    ('filter', 'F.filter("a", lambda x: x > 1)',
     'filter(a, lambdafunction((namedlambdavariable() > 1), namedlambdavariable()))',
     'array<int>', '[([2, 3],)]'),
    ('filter_i', 'F.filter("a", lambda x, i: i > 0)',
     'filter(a, lambdafunction((namedlambdavariable() > 0), namedlambdavariable(), namedlambdavariable()))',
     'array<int>', '[([2, 3],)]'),
    ('exists', 'F.exists("a", lambda x: x > 2)',
     'exists(a, lambdafunction((namedlambdavariable() > 2), namedlambdavariable()))',
     'boolean', '[(True,)]'),
    ('forall', 'F.forall("a", lambda x: x > 0)',
     'forall(a, lambdafunction((namedlambdavariable() > 0), namedlambdavariable()))',
     'boolean', '[(True,)]'),
    ('aggregate', 'F.aggregate("a", F.lit(0), lambda acc, x: acc + x)',
     'aggregate(a, 0, lambdafunction((namedlambdavariable() + namedlambdavariable()), namedlambdavariable(), namedlambdavariable()), lambdafunction(namedlambdavariable(), namedlambdavariable()))',
     'int', '[(6,)]'),
    ('aggregate_finish', 'F.aggregate("a", F.lit(0), lambda acc, x: acc + x, lambda acc: acc * 10)',
     'aggregate(a, 0, lambdafunction((namedlambdavariable() + namedlambdavariable()), namedlambdavariable(), namedlambdavariable()), lambdafunction((namedlambdavariable() * 10), namedlambdavariable()))',
     'int', '[(60,)]'),
    ('aggregate_double', 'F.aggregate("a", F.lit(0.0), lambda acc, x: acc + x)',
     'aggregate(a, 0.0, lambdafunction((namedlambdavariable() + namedlambdavariable()), namedlambdavariable(), namedlambdavariable()), lambdafunction(namedlambdavariable(), namedlambdavariable()))',
     'double', '[(6.0,)]'),
    ('reduce', 'F.reduce("a", F.lit(0), lambda acc, x: acc + x)',
     'reduce(a, 0, lambdafunction((namedlambdavariable() + namedlambdavariable()), namedlambdavariable(), namedlambdavariable()), lambdafunction(namedlambdavariable(), namedlambdavariable()))',
     'int', '[(6,)]'),
    ('zip_with', 'F.zip_with("a", "b", lambda x, y: x * y)',
     'zip_with(a, b, lambdafunction((namedlambdavariable() * namedlambdavariable()), namedlambdavariable(), namedlambdavariable()))',
     'array<int>', '[([4, 10, 18],)]'),
    ('zip_with_concat', 'F.zip_with("s", "s", lambda x, y: F.concat(x, y))',
     'zip_with(s, s, lambdafunction(concat(namedlambdavariable(), namedlambdavariable()), namedlambdavariable(), namedlambdavariable()))',
     'array<string>', "[(['pp', 'qq'],)]"),
    ('transform_keys', 'F.transform_keys("m", lambda k, v: F.upper(k))',
     'transform_keys(m, lambdafunction(upper(namedlambdavariable()), namedlambdavariable(), namedlambdavariable()))',
     'map<string,int>', "[({'X': 1, 'Y': 2},)]"),
    ('transform_values', 'F.transform_values("m", lambda k, v: v * 10)',
     'transform_values(m, lambdafunction((namedlambdavariable() * 10), namedlambdavariable(), namedlambdavariable()))',
     'map<string,int>', "[({'x': 10, 'y': 20},)]"),
    ('map_filter', 'F.map_filter("m", lambda k, v: v > 1)',
     'map_filter(m, lambdafunction((namedlambdavariable() > 1), namedlambdavariable(), namedlambdavariable()))',
     'map<string,int>', "[({'y': 2},)]"),
    ('map_zip_with', 'F.map_zip_with("m", "m", lambda k, v1, v2: v1 + v2)',
     'map_zip_with(m, m, lambdafunction((namedlambdavariable() + namedlambdavariable()), namedlambdavariable(), namedlambdavariable(), namedlambdavariable()))',
     'map<string,int>', "[({'x': 2, 'y': 4},)]"),
    ('array_sort_cmp', 'F.array_sort("a", lambda x, y: F.when(x < y, 1).when(x > y, -1).otherwise(0))',
     'array_sort(a, lambdafunction(CASE WHEN (namedlambdavariable() < namedlambdavariable()) THEN 1 WHEN (namedlambdavariable() > namedlambdavariable()) THEN -1 ELSE 0 END, namedlambdavariable(), namedlambdavariable()))',
     'array<int>', '[([3, 2, 1],)]'),
]


@pytest.mark.parametrize(("key", "code", "name", "kind", "rows"), CASES, ids=[c[0] for c in CASES])
def test_function_answers_as_spark(F, df, key, code, name, kind, rows):
    frame = df.select(eval(code, {"F": F}))  # noqa: S307  (fixed test text; its lambdas look F up here)
    assert frame.dtypes == [(name, kind)]
    assert repr([tuple(r) for r in frame.collect()]) == rows


def test_a_struct_field_in_the_lambda_gives_spark_values(F, df):
    frame = df.select(F.filter("st", lambda r: r.p > 1).alias("f"), F.transform("st", lambda r: r["q"]).alias("t"))
    assert frame.dtypes == [("f", "array<struct<p:int,q:string>>"), ("t", "array<string>")]
    assert [tuple(r.asDict().values()) for r in frame.collect()[0]["f"]] == [(2, "v")]
    assert frame.collect()[0]["t"] == ["u", "v"]


def test_lambda_in_where_and_with_column(F, df):
    frame = df.withColumn("big", F.filter("a", lambda x: x >= F.col("n") - 3)).where(F.exists("a", lambda x: x == 3))
    assert [tuple(r) for r in frame.select("big").collect()] == [([2, 3],)]


def test_a_lambda_with_the_wrong_number_of_arguments_is_refused(F):
    with pytest.raises(ValueError, match="takes a function of 2 argument"):
        F.zip_with("a", "b", lambda x: x)
    with pytest.raises(ValueError, match="takes a function of 1 or 2 argument"):
        F.transform("a", lambda x, i, j: x)


def test_a_lambda_that_does_not_give_a_column_is_refused(F):
    with pytest.raises(TypeError, match="must give a Column"):
        F.transform("a", lambda x: 1)
    with pytest.raises(TypeError, match="takes a Python function"):
        F.transform("a", "x -> x")


def test_array_sort_without_a_comparator_is_as_before(F, df):
    frame = df.select(F.array_sort(F.array(F.lit(3), F.lit(1), F.lit(2))))
    assert frame.columns[0].startswith("array_sort(array(3, 1, 2)")
    assert frame.collect()[0][0] == [1, 2, 3]


def test_each_higher_order_function_keeps_pyspark_parameter_names(F):
    import inspect
    expected = {"transform": ["col", "f"], "aggregate": ["col", "initialValue", "merge", "finish"],
                "zip_with": ["left", "right", "f"], "map_zip_with": ["col1", "col2", "f"],
                "array_sort": ["col", "comparator"]}
    for name, params in expected.items():
        assert list(inspect.signature(getattr(F, name)).parameters) == params, name


def test_a_user_column_named_like_a_lambda_variable_is_not_shadowed(F, spark):
    frame = spark.sql("SELECT array(1, 2) AS a, 10 AS fdl0, 20 AS fdl1")
    got = frame.select(F.transform("a", lambda x: x + F.col("fdl0") + F.col("fdl1")).alias("r")).collect()
    assert got[0][0] == [31, 32]


def test_a_parameter_with_a_default_counts_as_pyspark_counts_it(F, spark):
    frame = spark.sql("SELECT array(1, 2, 3) AS a")
    assert frame.select(F.transform("a", lambda x, y=3: x + y)).collect()[0][0] == [1, 3, 5]  # PySpark 4.0.1


def test_varargs_lambda_is_refused_as_pyspark(F):
    with pytest.raises(ValueError, match=r"can't take \*args or \*\*kwargs"):
        F.transform("a", lambda *xs: xs[0])


def test_nested_transforms_each_with_an_index(F, spark):
    frame = spark.sql("SELECT array(array(1, 2), array(3)) AS n")
    got = frame.select(F.transform("n", lambda r, i: F.transform(r, lambda x, j: x * 100 + i * 10 + j))).collect()
    assert got[0][0] == [[100, 201], [310]]  # PySpark 4.0.1


@pytest.mark.parametrize(("make", "want"), [
    (lambda F: F.transform("a", lambda x, i: x * 100 + i * 10), [100, 210, 320]),
    (lambda F: F.filter("a", lambda x, i: x * 2 > i * 3), [1, 2]),
])
def test_an_index_in_arithmetic_beside_a_decimal_column(F, spark, make, want):
    """A frame with a DECIMAL column runs Spark's decimal and int arithmetic rules over the select, which read the
    two-variable lambda: it stopped with a parser error (Fifth's review)."""
    frame = spark.sql("SELECT 1.5 AS d, array(1, 2, 3) AS a")
    assert frame.select(make(F).alias("r")).collect()[0][0] == want  # PySpark 4.0.1's answers


def test_a_two_variable_lambda_beside_a_decimal_column_keeps_the_rest_of_the_select(F, spark):
    """The decimal rules leave a column with a two-variable lambda as DuckDB wrote it (sqlglot's read and write
    lost struct and cast names in it) and still retype the frame's other columns."""
    frame = spark.sql("SELECT 1.5 AS d, 7 AS i, array(1, 2, 3) AS a").select(
        F.array(F.col("d").cast("string"), F.transform("a", lambda x, i: x + i).cast("string")).alias("r"),
        (F.col("d") * F.col("d")).alias("dd"))
    assert frame.dtypes == [("r", "array<string>"), ("dd", "decimal(5,2)")]  # PySpark 4.0.1's types
    assert [tuple(r) for r in frame.collect()] == [(["1.5", "[1, 3, 5]"], __import__("decimal").Decimal("2.25"))]
