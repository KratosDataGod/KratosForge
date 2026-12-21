"""PySpark functions that DuckDB's Spark API lacks, added to this PC's F as calls to the Spark SQL function of the
same meaning (WR-1051). Each case's column name, type and rows are Spark 4.0.1's answer, with the session time
zone UTC (checked on Spark 3.5.3 too: same answers where 3.5 has the function). Before, each of these raised
AttributeError on this PC."""
import ast

import pytest


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    session = Kernel().namespace["spark"]
    session.conf.set("spark.sql.session.timeZone", "UTC")
    return session


@pytest.fixture
def F(spark):
    from pyspark.sql import functions
    return functions


@pytest.fixture
def df(spark):
    return spark.sql("""SELECT 5 AS n, 2.5D AS d, 'a,b' AS s, '{"k": 2, "m": [1,2]}' AS j, array(1,2,3) AS a,
        map('x', 1) AS m, TIMESTAMP'2024-01-02 03:04:05' AS ts, DATE'2024-01-02' AS dt""")


# Hyperbolic functions: DuckDB calls the C library, whose last digit can differ by one unit by platform.
LIBM = {"acosh", "asinh", "atanh", "cosh", "sinh", "tanh", "expm1"}

AGGREGATES = ("try_sum", "try_avg", "regr", "approx")

CASES = [
    ('create_map', 'F.create_map(F.lit("x"), "n", F.lit("y"), F.col("n") + 1)',
     'map(x, n, y, (n + 1))', 'map<string,int>', "[({'x': 5, 'y': 6},)]"),
    ('create_map_list', 'F.create_map([F.lit("x"), "n"])',
     'map(x, n)', 'map<string,int>', "[({'x': 5},)]"),
    ('named_struct', 'F.named_struct(F.lit("p"), "n", F.lit("q"), "s")',
     'named_struct(p, n, q, s)', 'struct<p:int,q:string>', "[(Row(p=5, q='a,b'),)]"),
    ('map_keys', 'F.map_keys("m")',
     'map_keys(m)', 'array<string>', "[(['x'],)]"),
    ('map_values', 'F.map_values("m")',
     'map_values(m)', 'array<int>', '[([1],)]'),
    ('map_entries', 'F.map_entries("m")',
     'map_entries(m)', 'array<struct<key:string,value:int>>', "[([Row(key='x', value=1)],)]"),
    ('map_from_arrays', 'F.map_from_arrays(F.array(F.lit("p"), F.lit("q")), F.array(F.lit(1), F.lit(2)))',
     'map_from_arrays(array(p, q), array(1, 2))', 'map<string,int>', "[({'p': 1, 'q': 2},)]"),
    ('map_from_entries', 'F.map_from_entries(F.array(F.expr("struct(\'p\', 1)")))',
     'map_from_entries(array(struct(p, 1)))', 'map<string,int>', "[({'p': 1},)]"),
    ('map_contains_key', 'F.map_contains_key("m", "x")',
     'map_contains_key(m, x)', 'boolean', '[(True,)]'),
    ('str_to_map', 'F.str_to_map(F.lit("a:1,b:2"))',
     'str_to_map(a:1,b:2, ,, :)', 'map<string,string>', "[({'a': '1', 'b': '2'},)]"),
    ('str_to_map3', 'F.str_to_map(F.lit("a=1;b=2"), F.lit(";"), F.lit("="))',
     'str_to_map(a=1;b=2, ;, =)', 'map<string,string>', "[({'a': '1', 'b': '2'},)]"),
    ('array_except', 'F.array_except("a", F.array(F.lit(2)))',
     'array_except(a, array(2))', 'array<int>', '[([1, 3],)]'),
    ('typeof', 'F.typeof("d")',
     'typeof(d)', 'string', "[('double',)]"),
    ('make_date', 'F.make_date(F.lit(2020), "n", F.lit(2))',
     'make_date(2020, n, 2)', 'date', '[(datetime.date(2020, 5, 2),)]'),
    ('make_timestamp_ntz', 'F.make_timestamp_ntz(F.lit(2020), F.lit(1), F.lit(2), F.lit(3), F.lit(4), F.lit(5))',
     'make_timestamp_ntz(2020, 1, 2, 3, 4, 5)', 'timestamp_ntz', '[(datetime.datetime(2020, 1, 2, 3, 4, 5),)]'),
    ('date_from_unix_date', 'F.date_from_unix_date(F.lit(19000))',
     'date_from_unix_date(19000)', 'date', '[(datetime.date(2022, 1, 8),)]'),
    ('dateadd', 'F.dateadd("dt", 3)',
     'date_add(dt, 3)', 'date', '[(datetime.date(2024, 1, 5),)]'),
    ('dateadd_col', 'F.dateadd("dt", "n")',
     'date_add(dt, n)', 'date', '[(datetime.date(2024, 1, 7),)]'),
    ('to_unix_timestamp', 'F.to_unix_timestamp("ts")',
     'to_unix_timestamp(ts, yyyy-MM-dd HH:mm:ss)', 'bigint', '[(1704164645,)]'),
    ('to_unix_timestamp_fmt', 'F.to_unix_timestamp(F.lit("2024-01-02"), F.lit("yyyy-MM-dd"))',
     'to_unix_timestamp(2024-01-02, yyyy-MM-dd)', 'bigint', '[(1704153600,)]'),
    ('current_timezone', 'F.current_timezone()',
     'current_timezone()', 'string', "[('UTC',)]"),
    ('try_add', 'F.try_add("n", F.lit(2147483647))',
     'try_add(n, 2147483647)', 'int', '[(None,)]'),
    ('try_subtract', 'F.try_subtract("n", F.lit(1))',
     'try_subtract(n, 1)', 'int', '[(4,)]'),
    ('try_multiply', 'F.try_multiply("n", F.lit(2147483647))',
     'try_multiply(n, 2147483647)', 'int', '[(None,)]'),
    ('try_divide', 'F.try_divide("n", F.lit(0))',
     'try_divide(n, 0)', 'double', '[(None,)]'),
    ('try_divide2', 'F.try_divide("n", F.lit(2))',
     'try_divide(n, 2)', 'double', '[(2.5,)]'),
    ('try_sum', 'F.try_sum("n")',
     'try_sum(n)', 'bigint', '[(5,)]'),
    ('try_avg', 'F.try_avg("n")',
     'try_avg(n)', 'double', '[(5.0,)]'),
    ('try_element_at', 'F.try_element_at("a", F.lit(5))',
     'try_element_at(a, 5)', 'int', '[(None,)]'),
    ('try_to_number', 'F.try_to_number(F.lit("12.5"), F.lit("99.9"))',
     'try_to_number(12.5, 99.9)', 'decimal(3,1)', "[(Decimal('12.5'),)]"),
    ('to_number', 'F.to_number(F.lit("12.5"), F.lit("99.9"))',
     'to_number(12.5, 99.9)', 'decimal(3,1)', "[(Decimal('12.5'),)]"),
    ('to_char', 'F.to_char("d", F.lit("999.99"))',
     'to_char(d, 999.99)', 'string', "[('  2.50',)]"),
    ('to_varchar', 'F.to_varchar("d", F.lit("999.99"))',
     'to_char(d, 999.99)', 'string', "[('  2.50',)]"),
    ('position', 'F.position(F.lit("b"), "s")',
     'position(b, s, 1)', 'int', '[(3,)]'),
    ('position3', 'F.position(F.lit("b"), "s", F.lit(1))',
     'position(b, s, 1)', 'int', '[(3,)]'),
    ('replace', 'F.replace("s", F.lit(","), F.lit(";"))',
     'replace(s, ,, ;)', 'string', "[('a;b',)]"),
    ('replace2', 'F.replace("s", F.lit(","))',
     'replace(s, ,, )', 'string', "[('ab',)]"),
    ('overlay', 'F.overlay(F.lit("Spark SQL"), F.lit("XX"), 2, 3)',
     'overlay(Spark SQL, XX, 2, 3)', 'string', "[('SXXk SQL',)]"),
    ('overlay3', 'F.overlay(F.lit("Spark SQL"), F.lit("XX"), 7)',
     'overlay(Spark SQL, XX, 7, -1)', 'string', "[('Spark XXL',)]"),
    ('regexp_instr', 'F.regexp_instr("s", F.lit("b"))',
     'regexp_instr(s, b, 0)', 'int', '[(3,)]'),
    ('regexp_instr_idx', 'F.regexp_instr("s", F.lit("(b)"), 1)',
     'regexp_instr(s, (b), 1)', 'int', '[(3,)]'),
    ('elt', 'F.elt(F.lit(2), F.lit("p"), F.lit("q"))',
     'elt(2, p, q)', 'string', "[('q',)]"),
    ('url_encode', 'F.url_encode(F.lit("a b&c"))',
     'url_encode(a b&c)', 'string', "[('a+b%26c',)]"),
    ('url_decode', 'F.url_decode(F.lit("a+b%26c"))',
     'url_decode(a+b%26c)', 'string', "[('a b&c',)]"),
    ('sha', 'F.sha(F.lit("abc"))',
     'sha(abc)', 'string', "[('a9993e364706816aba3e25717850c26c9cd0d89d',)]"),  # pragma: allowlist secret (SHA-1 of 'abc', the FIPS test vector)
    ('decode', 'F.decode(F.encode(F.lit("abc"), "UTF-8"), "UTF-8")',
     'decode(encode(abc, UTF-8), UTF-8)', 'string', "[('abc',)]"),
    ('soundex', 'F.soundex(F.lit("Robert"))',
     'soundex(Robert)', 'string', "[('R163',)]"),
    ('rlike', 'F.rlike("s", F.lit("a.*"))',
     'RLIKE(s, a.*)', 'boolean', '[(True,)]'),
    ('parse_url', 'F.parse_url(F.lit("http://a.com/p?q=1"), F.lit("QUERY"))',
     'parse_url(http://a.com/p?q=1, QUERY)', 'string', "[('q=1',)]"),
    ('parse_url_key', 'F.parse_url(F.lit("http://a.com/p?q=1"), F.lit("QUERY"), F.lit("q"))',
     'parse_url(http://a.com/p?q=1, QUERY, q)', 'string', "[('1',)]"),
    ('json_object_keys', 'F.json_object_keys("j")',
     'json_object_keys(j)', 'array<string>', "[(['k', 'm'],)]"),
    ('pmod', 'F.pmod(F.lit(-7), 3)',
     'pmod(-7, 3)', 'int', '[(2,)]'),
    ('pmod_cols', 'F.pmod("n", F.lit(3))',
     'pmod(n, 3)', 'int', '[(2,)]'),
    ('hypot', 'F.hypot(F.lit(3), 4)',
     'HYPOT(3, 4)', 'double', '[(5.0,)]'),
    ('acosh', 'F.acosh("d")',
     'ACOSH(d)', 'double', '[(1.566799236972411,)]'),
    ('asinh', 'F.asinh("d")',
     'ASINH(d)', 'double', '[(1.6472311463710958,)]'),
    ('atanh', 'F.atanh(F.lit(0.5))',
     'ATANH(0.5)', 'double', '[(0.5493061443340548,)]'),
    ('cosh', 'F.cosh("d")',
     'COSH(d)', 'double', '[(6.132289479663686,)]'),
    ('sinh', 'F.sinh("d")',
     'SINH(d)', 'double', '[(6.0502044810397875,)]'),
    ('tanh', 'F.tanh("d")',
     'TANH(d)', 'double', '[(0.9866142981514303,)]'),
    ('sec', 'F.sec("d")',
     'SEC(d)', 'double', '[(-1.2482156514688179,)]'),
    ('expm1', 'F.expm1("d")',
     'EXPM1(d)', 'double', '[(11.182493960703473,)]'),
    ('rint', 'F.rint("d")',
     'rint(d)', 'double', '[(2.0,)]'),
    ('toDegrees', 'F.toDegrees("d")',
     'DEGREES(d)', 'double', '[(143.2394487827058,)]'),
    ('toRadians', 'F.toRadians("d")',
     'RADIANS(d)', 'double', '[(0.04363323129985824,)]'),
    ('negate', 'F.negate("n")',
     'negative(n)', 'int', '[(-5,)]'),
    ('bitwise_not', 'F.bitwise_not("n")',
     '~n', 'int', '[(-6,)]'),
    ('bitwiseNOT', 'F.bitwiseNOT("n")',
     '~n', 'int', '[(-6,)]'),
    ('bit_count', 'F.bit_count("n")',
     'bit_count(n)', 'int', '[(2,)]'),
    ('bit_get', 'F.bit_get("n", F.lit(0))',
     'bit_get(n, 0)', 'tinyint', '[(1,)]'),
    ('getbit', 'F.getbit("n", F.lit(2))',
     'getbit(n, 2)', 'tinyint', '[(1,)]'),
    ('bit_length', 'F.bit_length("s")',
     'bit_length(s)', 'int', '[(24,)]'),
    ('width_bucket', 'F.width_bucket("d", F.lit(0), F.lit(10), 4)',
     'width_bucket(d, 0, 10, 4)', 'bigint', '[(2,)]'),
    ('approx_percentile', 'F.approx_percentile("n", 0.5)',
     'approx_percentile(n, 0.5, 10000)', 'int', '[(5,)]'),
    ('approx_percentile_list', 'F.approx_percentile("n", [0.25, 0.5], 100)',
     'approx_percentile(n, array(0.25, 0.5), 100)', 'array<int>', '[([5, 5],)]'),
    ('regr_count', 'F.regr_count("d", "n")',
     'regr_count(d, n)', 'bigint', '[(1,)]'),
    ('regr_r2', 'F.regr_r2("d", "n")',
     'regr_r2(d, n)', 'double', '[(None,)]'),
    ('regr_avgx', 'F.regr_avgx("d", "n")',
     'regr_avgx(d, n)', 'double', '[(5.0,)]'),
    ('regr_sxx', 'F.regr_sxx("d", "n")',
     'regr_sxx(d, n)', 'double', '[(0.0,)]'),
]


@pytest.mark.parametrize(("key", "code", "name", "kind", "rows"), CASES, ids=[c[0] for c in CASES])
def test_function_answers_as_spark(F, df, key, code, name, kind, rows):
    column = eval(code)  # noqa: S307  (fixed test text)
    frame = df.agg(column) if key.startswith(AGGREGATES) else df.select(column)
    assert frame.dtypes == [(name, kind)]
    got = [tuple(r) for r in frame.collect()]
    if key in LIBM:  # the C library's last digit differs by platform (Windows' UCRT vs glibc); Spark's JVM too
        assert got[0][0] == pytest.approx(ast.literal_eval(rows)[0][0], rel=1e-15, abs=0)
    else:
        assert repr(got) == rows


def test_function_can_be_aliased_and_used_in_a_filter(F, df):
    frame = df.select(F.try_divide("n", F.lit(2)).alias("half")).where(F.pmod("half", F.lit(2)) > 0)
    assert frame.columns == ["half"]
    assert [tuple(r) for r in frame.collect()] == [(2.5,)]


def test_a_value_where_a_column_is_needed_is_refused_as_pyspark_does(F):
    with pytest.raises(TypeError, match="NOT_COLUMN_OR_STR"):
        F.map_keys(5)


def test_xpath_is_refused_by_name(F, df):
    with pytest.raises(Exception, match="xpath"):
        df.select(F.xpath_string(F.lit("<a><b>x</b></a>"), F.lit("a/b"))).collect()


def test_every_added_function_is_on_F_and_keeps_its_pyspark_parameter_names(F):
    import inspect

    from fabric_desktop import spark_functions_more
    for name, fn in spark_functions_more.functions().items():
        assert hasattr(F, name), name
        assert list(inspect.signature(getattr(F, name)).parameters) == list(inspect.signature(fn).parameters), name


def _nested(F, kind, depth):
    column = F.col("d") if kind == "width_bucket" else F.col("s")
    for _ in range(depth):
        column = (F.width_bucket(column, F.lit(0), F.lit(10), 5) if kind == "width_bucket"
                  else F.overlay(column.cast("string"), F.lit("x"), 1, 1))
    return column


@pytest.mark.parametrize("kind", ["width_bucket", "overlay"])
def test_nesting_grows_the_sql_linearly(F, df, kind):
    """A column the translation reads more than once goes in once (spark.sql binds it so too), so each level adds
    about the same SQL, not a multiple of it."""
    from fabric_desktop import spark_compat
    sizes = {depth: len(spark_compat._col_sql(_nested(F, kind, depth))) for depth in (2, 4, 8)}
    assert sizes[8] - sizes[4] < 2.5 * (sizes[4] - sizes[2]), sizes
    assert df.select(_nested(F, kind, 8)).collect()[0][0] == (2 if kind == "width_bucket" else "x,b")


def test_regexp_instr_nested_reads_its_argument_once(F, df):
    from fabric_desktop import spark_compat
    column, sizes = F.col("s"), []
    for _ in range(4):
        column = F.regexp_instr(column.cast("string"), F.lit("b")).cast("string")
        sizes.append(len(spark_compat._col_sql(column)))
    assert sizes[3] < 5 * sizes[0], sizes
    assert df.select(column).collect()[0][0] == "0"


def _window_nested(F, fn, depth):
    from pyspark.sql import Window
    calls = {"pmod": lambda c: F.pmod(c, F.lit(7)),
             "width_bucket": lambda c: F.width_bucket(c, F.lit(0), F.lit(10), F.lit(5)),
             "hypot": lambda c: F.hypot(c, c)}
    column = F.sum("n").over(Window.partitionBy("s"))
    for _ in range(depth):
        column = calls[fn](column)
    return column


def test_a_window_argument_read_once_by_the_call_nests_linearly(F, df):
    """pmod reads its first argument once, so a window there adds the same SQL at each level."""
    from fabric_desktop import spark_compat
    sizes = {depth: len(spark_compat._col_sql(_window_nested(F, "pmod", depth))) for depth in (2, 4, 8)}
    assert sizes[8] - sizes[4] < 2.5 * (sizes[4] - sizes[2]), sizes
    assert df.select(_window_nested(F, "pmod", 8)).collect()[0][0] == 5


@pytest.mark.parametrize("fn", ["width_bucket", "hypot"])
def test_a_window_argument_read_many_times_stops_by_name_past_the_cap(F, df, fn):
    """A window column can't be read once in a lambda, so it goes in at each place the call reads it: the size
    multiplies by depth, and past the cap the call stops by name instead of building megabytes of SQL."""
    from fabric_desktop import spark_compat, spark_functions_more
    sizes = []
    with pytest.raises(NotImplementedError, match=rf"F\.{fn}: a window or aggregate argument nested this deeply"):
        for depth in range(1, 9):
            sizes.append(len(spark_compat._col_sql(_window_nested(F, fn, depth))))
    assert len(sizes) >= 2 and max(sizes) <= spark_functions_more._PASTED_CAP, sizes
    assert df.select(_window_nested(F, fn, 2)).collect()[0][0] is not None


def test_a_literal_that_holds_the_column_marker_stays_a_literal(F, df):
    frame = df.select(F.replace(F.concat(F.col("s"), F.lit("q")), F.lit("a"), F.lit("x __fdc0__ x")).alias("r"),
                      F.replace("s", F.lit("__fdc0__")).alias("q"))
    assert [tuple(r) for r in frame.collect()] == [("x __fdc0__ x,bq", "a,b")]


def test_a_python_float_is_a_double_as_pyspark_lit_gives(F, df):
    frame = df.select(F.pmod("n", 2.5), F.hypot(F.lit(3.0), "d"))
    assert [kind for _, kind in frame.dtypes] == ["double", "double"]
    assert df.agg(F.approx_percentile("n", F.lit(0.5))).dtypes == [("approx_percentile(n, 0.5, 10000)", "int")]


@pytest.mark.parametrize("call", ["create_map(1, 2)", "elt(1)", "named_struct('a', 1)"])
def test_a_value_in_a_list_of_columns_is_refused_as_pyspark_does(F, call):
    with pytest.raises(TypeError, match="NOT_COLUMN_OR_STR"):
        eval(f"F.{call}")  # noqa: S307  (fixed test text)


def test_the_nested_window_stop_names_the_pyspark_function(F):
    from pyspark.sql import Window
    column = F.sum("n").over(Window.partitionBy("s"))
    with pytest.raises(NotImplementedError, match=r"^F\.to_varchar: "):  # its Spark SQL function is to_char
        for _ in range(8):
            column = F.to_varchar(column, F.lit("999")).cast("int")
