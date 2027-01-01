"""More PySpark functions DuckDB's Spark API lacks (WR-1054), and Spark SQL answers this PC gave differently. Each
case's column name, type and rows are Spark 4.0.1's, with the session time zone UTC (rows compared as values: this
PC's timestamps carry their UTC zone, and its binary values are bytes where PySpark's are bytearray).

Spark SQL fixes, which F's functions share: listagg and string_agg with no delimiter join with nothing (they gave
a comma); to_binary of one argument reads hex (it gave a text of bits); convert_timezone of two arguments converts
from the session time zone to a TIMESTAMP_NTZ (it failed on text and answered the other way on a timestamp);
dayname and monthname give Spark's short names (Tue, Jan); try_mod, nullifzero, zeroifnull, try_url_decode and
try_parse_url run; mask's column name shows its defaults."""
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
def W(spark):
    from pyspark.sql import Window
    return Window


@pytest.fixture
def df(spark):
    return spark.sql("""SELECT * FROM VALUES ('a', 1, 'p', TIMESTAMP_NTZ'2024-01-02 03:04:05'),
        ('a', 3, 'q', TIMESTAMP_NTZ'2024-01-02 03:04:05'), ('a', NULL, 'r', TIMESTAMP_NTZ'2024-01-02 03:04:05')
        AS t(g, x, s, ntz)""")


AGGREGATES = ("string_agg", "listagg")


def _rows(frame):
    return repr(sorted([tuple(r) for r in frame.collect()], key=repr)).replace(", tzinfo=<UTC>", "")


CASES = [
    ('ts_seconds', 'F.timestamp_seconds(F.lit(1230219000))',
     'timestamp_seconds(1230219000)', 'timestamp',
     '[(datetime.datetime(2008, 12, 25, 15, 30),), (datetime.datetime(2008, 12, 25, 15, 30),), (datetime.datetime(2008, 12, 25, 15, 30),)]'),
    ('ts_millis', 'F.timestamp_millis(F.lit(1230219000123))',
     'timestamp_millis(1230219000123)', 'timestamp',
     '[(datetime.datetime(2008, 12, 25, 15, 30, 0, 123000),), (datetime.datetime(2008, 12, 25, 15, 30, 0, 123000),), (datetime.datetime(2008, 12, 25, 15, 30, 0, 123000),)]'),
    ('ts_micros', 'F.timestamp_micros(F.lit(1230219000123123))',
     'timestamp_micros(1230219000123123)', 'timestamp',
     '[(datetime.datetime(2008, 12, 25, 15, 30, 0, 123123),), (datetime.datetime(2008, 12, 25, 15, 30, 0, 123123),), (datetime.datetime(2008, 12, 25, 15, 30, 0, 123123),)]'),
    ('make_ts', 'F.make_timestamp(F.lit(2014), F.lit(12), F.lit(28), F.lit(6), F.lit(30), F.lit(45.887))',
     'make_timestamp(2014, 12, 28, 6, 30, 45.887)', 'timestamp',
     '[(datetime.datetime(2014, 12, 28, 6, 30, 45, 887000),), (datetime.datetime(2014, 12, 28, 6, 30, 45, 887000),), (datetime.datetime(2014, 12, 28, 6, 30, 45, 887000),)]'),
    ('make_ts_tz', 'F.make_timestamp(F.lit(2014), F.lit(12), F.lit(28), F.lit(6), F.lit(30), F.lit(45.887), F.lit("CET"))',
     'make_timestamp(2014, 12, 28, 6, 30, 45.887, CET)', 'timestamp',
     '[(datetime.datetime(2014, 12, 28, 5, 30, 45, 887000),), (datetime.datetime(2014, 12, 28, 5, 30, 45, 887000),), (datetime.datetime(2014, 12, 28, 5, 30, 45, 887000),)]'),
    ('make_ts_ltz', 'F.make_timestamp_ltz(F.lit(2014), F.lit(12), F.lit(28), F.lit(6), F.lit(30), F.lit(45.887))',
     'make_timestamp_ltz(2014, 12, 28, 6, 30, 45.887)', 'timestamp',
     '[(datetime.datetime(2014, 12, 28, 6, 30, 45, 887000),), (datetime.datetime(2014, 12, 28, 6, 30, 45, 887000),), (datetime.datetime(2014, 12, 28, 6, 30, 45, 887000),)]'),
    ('make_dt', 'F.make_dt_interval(F.lit(1), F.lit(12), F.lit(30), F.lit(1.001001))',
     'make_dt_interval(1, 12, 30, 1.001001)', 'interval day to second',
     '[(datetime.timedelta(days=1, seconds=45001, microseconds=1001),), (datetime.timedelta(days=1, seconds=45001, microseconds=1001),), (datetime.timedelta(days=1, seconds=45001, microseconds=1001),)]'),
    ('make_dt_none', 'F.make_dt_interval()',
     'make_dt_interval(0, 0, 0, 0)', 'interval day to second',
     '[(datetime.timedelta(0),), (datetime.timedelta(0),), (datetime.timedelta(0),)]'),
    ('nth_value', 'F.nth_value("x", 2).over(W.partitionBy("g").orderBy("x"))',
     'nth_value(x, 2) OVER (PARTITION BY g ORDER BY x ASC NULLS FIRST RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)', 'int',
     '[(1,), (1,), (None,)]'),
    ('first_value', 'F.first_value("x").over(W.partitionBy("g").orderBy("x"))',
     'first_value(x) OVER (PARTITION BY g ORDER BY x ASC NULLS FIRST RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)', 'int',
     '[(None,), (None,), (None,)]'),
    ('last_value_ign', 'F.last_value("x", True).over(W.partitionBy("g").orderBy("x"))',
     'last_value(x) OVER (PARTITION BY g ORDER BY x ASC NULLS FIRST RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)', 'int',
     '[(1,), (3,), (None,)]'),
    ('mask', 'F.mask(F.lit("AbCD123-@$#"))',
     'mask(AbCD123-@$#, X, x, n, NULL)', 'string',
     "[('XxXXnnn-@$#',), ('XxXXnnn-@$#',), ('XxXXnnn-@$#',)]"),
    ('mask_args', 'F.mask(F.lit("AbCD123-@$#"), F.lit("Q"), F.lit("q"), F.lit("d"), F.lit("o"))',
     'mask(AbCD123-@$#, Q, q, d, o)', 'string',
     "[('QqQQdddoooo',), ('QqQQdddoooo',), ('QqQQdddoooo',)]"),
    # a later argument alone: the ones before it take PySpark's defaults, not its place (Fifth, WR-1054)
    ('mask_lower', 'F.mask(F.lit("Ab-12"), lowerChar=F.lit("y"))',
     'mask(Ab-12, X, y, n, NULL)', 'string', "[('Xy-nn',), ('Xy-nn',), ('Xy-nn',)]"),
    ('mask_digit', 'F.mask(F.lit("Ab-12"), digitChar=F.lit("D"))',
     'mask(Ab-12, X, x, D, NULL)', 'string', "[('Xx-DD',), ('Xx-DD',), ('Xx-DD',)]"),
    ('mask_other', 'F.mask(F.lit("Ab-12"), otherChar=F.lit("o"))',
     'mask(Ab-12, X, x, n, o)', 'string', "[('Xxonn',), ('Xxonn',), ('Xxonn',)]"),
    ('convert_tz', 'F.convert_timezone(None, F.lit("Asia/Hong_Kong"), F.lit("2018-03-13 06:18:23"))',
     'convert_timezone(current_timezone(), Asia/Hong_Kong, 2018-03-13 06:18:23)', 'timestamp_ntz',
     '[(datetime.datetime(2018, 3, 13, 14, 18, 23),), (datetime.datetime(2018, 3, 13, 14, 18, 23),), (datetime.datetime(2018, 3, 13, 14, 18, 23),)]'),
    ('convert_tz3', 'F.convert_timezone(F.lit("America/Los_Angeles"), F.lit("UTC"), F.col("ntz"))',
     'convert_timezone(America/Los_Angeles, UTC, ntz)', 'timestamp_ntz',
     '[(datetime.datetime(2024, 1, 2, 11, 4, 5),), (datetime.datetime(2024, 1, 2, 11, 4, 5),), (datetime.datetime(2024, 1, 2, 11, 4, 5),)]'),
    ('try_to_binary', 'F.try_to_binary(F.lit("xyz"), F.lit("hex"))',
     'try_to_binary(xyz, hex)', 'binary',
     '[(None,), (None,), (None,)]'),
    ('try_mod', 'F.try_mod(F.lit(7), F.lit(0))',
     'try_mod(7, 0)', 'int',
     '[(None,), (None,), (None,)]'),
    ('dayname', 'F.dayname(F.lit("2024-01-02").cast("date"))',
     'dayname(CAST(2024-01-02 AS DATE))', 'string',
     "[('Tue',), ('Tue',), ('Tue',)]"),
    ('monthname', 'F.monthname(F.lit("2024-01-02").cast("date"))',
     'monthname(CAST(2024-01-02 AS DATE))', 'string',
     "[('Jan',), ('Jan',), ('Jan',)]"),
    ('nullifzero', 'F.nullifzero(F.lit(0))',
     'nullifzero(0)', 'int',
     '[(None,), (None,), (None,)]'),
    ('try_url_decode', 'F.try_url_decode(F.lit("a%2"))',
     'try_url_decode(a%2)', 'string',
     '[(None,), (None,), (None,)]'),
    ('try_parse_url', 'F.try_parse_url(F.lit("http://a.com/p?q=1"), F.lit("QUERY"), F.lit("q"))',
     'try_parse_url(http://a.com/p?q=1, QUERY, q)', 'string',
     "[('1',), ('1',), ('1',)]"),
    ('timestamp_add', 'F.timestamp_add("DAY", F.lit(3), F.col("ntz"))',
     'timestampadd(DAY, 3, ntz)', 'timestamp_ntz',
     '[(datetime.datetime(2024, 1, 5, 3, 4, 5),), (datetime.datetime(2024, 1, 5, 3, 4, 5),), (datetime.datetime(2024, 1, 5, 3, 4, 5),)]'),
    ('string_agg', 'F.string_agg("s", F.lit(","))',
     'string_agg(s, ,)', 'string',
     "[('p,q,r',)]"),
    ('listagg', 'F.listagg("s")',
     'listagg(s, NULL)', 'string',
     "[('pqr',)]"),
]


@pytest.mark.parametrize(("key", "code", "name", "kind", "rows"), CASES, ids=[c[0] for c in CASES])
def test_function_answers_as_spark(F, W, df, key, code, name, kind, rows):
    column = eval(code)  # noqa: S307  (fixed test text)
    frame = df.agg(column) if key in AGGREGATES else df.select(column)
    assert frame.dtypes == [(name, kind)]
    assert _rows(frame) == rows


@pytest.mark.parametrize(("query", "name", "kind", "rows"), [
    ("SELECT listagg(s) FROM t", "listagg(s, NULL)", "string", "[('pqr',)]"),
    ("SELECT string_agg(s) FROM t", "string_agg(s, NULL)", "string", "[('pqr',)]"),
    ("SELECT listagg(s, '-') FROM t", "listagg(s, -)", "string", "[('p-q-r',)]"),
    ("SELECT to_binary('616263')", "to_binary(616263)", "binary", "[(b'abc',)]"),
    ("SELECT to_binary('616')", "to_binary(616)", "binary", "[(b'\\x06\\x16',)]"),
    ("SELECT to_binary(NULL)", "to_binary(NULL)", "binary", "[(None,)]"),
    ("SELECT convert_timezone('Asia/Hong_Kong', '2018-03-13 06:18:23')",
     "convert_timezone(current_timezone(), Asia/Hong_Kong, 2018-03-13 06:18:23)", "timestamp_ntz",
     "[(datetime.datetime(2018, 3, 13, 14, 18, 23),)]"),
    ("SELECT dayname(DATE'2024-01-02')", "dayname(DATE '2024-01-02')", "string", "[('Tue',)]"),
    ("SELECT monthname(DATE'2024-01-02')", "monthname(DATE '2024-01-02')", "string", "[('Jan',)]"),
    ("SELECT try_mod(7, 0)", "try_mod(7, 0)", "int", "[(None,)]"),
    ("SELECT try_mod(-7, 3)", "try_mod(-7, 3)", "int", "[(-1,)]"),
    ("SELECT try_mod(7.5, 2)", "try_mod(7.5, 2)", "decimal(2,1)", "[(Decimal('1.5'),)]"),
    ("SELECT nullifzero(0)", "nullifzero(0)", "int", "[(None,)]"),
    ("SELECT zeroifnull(NULL)", "zeroifnull(NULL)", "int", "[(0,)]"),
    ("SELECT try_url_decode('a%2')", "try_url_decode(a%2)", "string", "[(None,)]"),
    ("SELECT try_url_decode('a%20b')", "try_url_decode(a%20b)", "string", "[('a b',)]"),
    ("SELECT try_parse_url('http://a.com/p?q=1', 'QUERY', 'q')", "try_parse_url(http://a.com/p?q=1, QUERY, q)",
     "string", "[('1',)]"),
    ("SELECT try_parse_url('inva lid://x', 'HOST')", "try_parse_url(inva lid://x, HOST)", "string", "[(None,)]"),
    ("SELECT mask('AbC1')", "mask(AbC1, X, x, n, NULL)", "string", "[('XxXn',)]"),
    ("SELECT mask('AbC1', 'Q')", "mask(AbC1, Q, x, n, NULL)", "string", "[('QxQn',)]"),
])
def test_spark_sql_answers_as_spark_4_0(spark, query, name, kind, rows):
    spark.sql("SELECT * FROM VALUES ('p'), ('q'), ('r') AS t(s)").createOrReplaceTempView("t")
    frame = spark.sql(query)
    assert frame.dtypes == [(name, kind)]
    assert repr([tuple(r) for r in frame.collect()]) == rows


def test_to_binary_of_text_that_is_not_hex_stops_as_spark_does(spark):
    with pytest.raises(Exception, match="CONVERSION_INVALID_INPUT"):
        spark.sql("SELECT to_binary('zz')").collect()


def test_listagg_keeps_distinct_and_its_order(spark):
    frame = spark.sql("SELECT listagg(DISTINCT s) WITHIN GROUP (ORDER BY s DESC) AS r "
                      "FROM VALUES ('p'), ('q'), ('p') AS t(s)")
    assert [tuple(r) for r in frame.collect()] == [("qp",)]


def test_nth_value_ignoring_nulls_points_to_the_sql_form(F):
    with pytest.raises(NotImplementedError, match="IGNORE NULLS"):
        F.nth_value("x", 2, True)


@pytest.mark.parametrize("call", ['F.sentences(F.lit("Hi there."))', 'F.current_database()',
                                  'F.make_ym_interval(F.lit(1))'])
def test_a_function_refused_in_sql_is_refused_with_its_reason(F, df, call):
    with pytest.raises(ValueError, match="can't run on this PC"):
        df.select(eval(call)).collect()  # noqa: S307  (fixed test text)
