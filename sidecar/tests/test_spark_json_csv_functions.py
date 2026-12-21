"""F.from_json, F.schema_of_json, F.from_csv and F.schema_of_csv, which DuckDB's Spark API lacks, as the Spark SQL
functions this PC already runs (WR-1052). Each case's column name, type and rows are Spark 4.0.1's answer (Spark
3.5.3 answers the same). A schema can be DDL text, a DataType or a Column; options a dict. from_csv now reads the
sep (delimiter) option, in SQL too."""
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
def T(spark):
    from pyspark.sql import types
    return types


@pytest.fixture
def df(spark):
    return spark.sql("""SELECT 5 AS n, 'a,b' AS s, '{"k": 2, "m": [1,2]}' AS j""")


CASES = [
    ('fj_ddl', 'F.from_json("j", "k INT, m ARRAY<INT>")',
     'from_json(j)', 'struct<k:int,m:array<int>>', '[(Row(k=2, m=[1, 2]),)]'),
    ('fj_struct', 'F.from_json("j", T.StructType([T.StructField("k", T.IntegerType()), T.StructField("m", T.ArrayType(T.IntegerType()))]))',
     'from_json(j)', 'struct<k:int,m:array<int>>', '[(Row(k=2, m=[1, 2]),)]'),
    ('fj_field', 'F.from_json("j", "k INT, m ARRAY<INT>").k',
     'from_json(j).k', 'int', '[(2,)]'),
    ('fj_getfield', 'F.from_json("j", "k INT").getField("k")',
     'from_json(j).k', 'int', '[(2,)]'),
    ('fj_array', 'F.from_json(F.lit("[1,2]"), T.ArrayType(T.IntegerType()))',
     'from_json([1,2])', 'array<int>', '[([1, 2],)]'),
    ('fj_opts', 'F.from_json("j", "k INT", {"mode": "PERMISSIVE"})',
     'from_json(j)', 'struct<k:int>', '[(Row(k=2),)]'),
    ('fj_lit_schema', 'F.from_json("j", F.lit("k INT"))',
     'from_json(j)', 'struct<k:int>', '[(Row(k=2),)]'),
    ('fj_schema_of', 'F.from_json("j", F.schema_of_json(F.lit("{\\"k\\": 1}")))',
     'from_json(j)', 'struct<k:bigint>', '[(Row(k=2),)]'),
    ('fj_nested', 'F.from_json(F.lit("{\\"a\\":{\\"b\\":1}}"), "a STRUCT<b: BIGINT>")',
     'from_json({"a":{"b":1}})', 'struct<a:struct<b:bigint>>', '[(Row(a=Row(b=1)),)]'),
    ('fj_struct_ts', 'F.from_json(F.lit("{\\"d\\": \\"2024-01-02\\"}"), T.StructType([T.StructField("d", T.DateType())]))',
     'from_json({"d": "2024-01-02"})', 'struct<d:date>', '[(Row(d=datetime.date(2024, 1, 2)),)]'),
    ('fj_decimal', 'F.from_json(F.lit("{\\"x\\": 1.25}"), T.StructType([T.StructField("x", T.DecimalType(5, 2))]))',
     'from_json({"x": 1.25})', 'struct<x:decimal(5,2)>', "[(Row(x=Decimal('1.25')),)]"),
    ('fj_bad', 'F.from_json(F.lit("{bad"), "k INT")',
     'from_json({bad)', 'struct<k:int>', '[(Row(k=None),)]'),
    ('soj', 'F.schema_of_json(F.lit("[{\\"a\\":1.5}]"))',
     'schema_of_json([{"a":1.5}])', 'string', "[('ARRAY<STRUCT<a: DOUBLE>>',)]"),
    ('soj_str', 'F.schema_of_json("{\\"a\\": 1}")',
     'schema_of_json({"a": 1})', 'string', "[('STRUCT<a: BIGINT>',)]"),
    ('fc', 'F.from_csv(F.lit("1,2.5"), "a INT, b DOUBLE")',
     'from_csv(1,2.5)', 'struct<a:int,b:double>', '[(Row(a=1, b=2.5),)]'),
    ('fc_lit', 'F.from_csv(F.lit("1,2.5"), F.lit("a INT, b DOUBLE"))',
     'from_csv(1,2.5)', 'struct<a:int,b:double>', '[(Row(a=1, b=2.5),)]'),
    ('fc_opts', 'F.from_csv(F.lit("1;2.5"), "a INT, b DOUBLE", {"sep": ";"})',
     'from_csv(1;2.5)', 'struct<a:int,b:double>', '[(Row(a=1, b=2.5),)]'),
    ('tj_struct', 'F.to_json(F.struct("n", "s"))',
     'to_json(struct(n, s))', 'string', '[(\'{"n":5,"s":"a,b"}\',)]'),
]


@pytest.mark.parametrize(("key", "code", "name", "kind", "rows"), CASES, ids=[c[0] for c in CASES])
def test_function_answers_as_spark(F, T, df, key, code, name, kind, rows):
    frame = df.select(eval(code))  # noqa: S307  (fixed test text)
    assert frame.dtypes == [(name, kind)]
    assert repr([tuple(r) for r in frame.collect()]) == rows


def test_from_json_read_as_a_map_is_named_entries_as_in_spark(F, T, df):
    frame = df.select(F.from_json("j", T.MapType(T.StringType(), T.StringType())))
    assert frame.dtypes == [("entries", "map<string,string>")]
    assert [tuple(r) for r in frame.collect()] == [({"k": "2", "m": "[1,2]"},)]


def test_from_json_with_a_struct_field_name_that_needs_quotes(F, T, spark):
    frame = spark.sql("""SELECT '{"a b": 1}' AS j""").select(
        F.from_json("j", T.StructType([T.StructField("a b", T.LongType())])).alias("r"))
    assert frame.dtypes == [("r", "struct<a b:bigint>")]
    assert frame.collect()[0][0][0] == 1


def test_from_csv_sep_option_in_sql_too(spark):
    frame = spark.sql("SELECT from_csv('1;2.5', 'a INT, b DOUBLE', map('sep', ';')) AS r, "
                      "from_csv('1|2', 'a INT, b INT', map('delimiter', '|', 'mode', 'PERMISSIVE')) AS q")
    assert [tuple(r) for r in frame.collect()] == [((1, 2.5), (1, 2))]
    assert spark.sql("SELECT from_csv('1;2', 'a INT, b INT', map('sep', ';'))").columns == ["from_csv(1;2)"]


@pytest.mark.parametrize("options", ["map('mode', 'FAILFAST')", "map('nullValue', 'NA')", "map('sep', ';;')"])
def test_from_csv_option_this_pc_does_not_read_is_refused_by_name(spark, options):
    with pytest.raises(Exception, match="from_csv's .* option isn't read on this PC"):
        spark.sql(f"SELECT from_csv('1;2', 'a INT, b INT', {options})").collect()


def test_schema_of_csv_is_refused_with_the_sql_reason(F, df):
    with pytest.raises(Exception, match="schema_of_csv"):
        df.select(F.schema_of_csv(F.lit("1,abc"))).collect()


def test_a_schema_or_options_of_the_wrong_kind_is_refused_as_spark_does(F, df):
    with pytest.raises(TypeError, match="schema takes a DataType"):
        F.from_json("j", 5)
    with pytest.raises(TypeError, match="options takes a dict"):
        F.from_json("j", "k INT", ["mode"])


@pytest.mark.parametrize("schema", ["mapping INT", "map_x INT"])
def test_a_struct_field_whose_name_starts_with_map_is_not_named_entries(F, df, schema):
    assert df.select(F.from_json("j", schema)).columns == ["from_json(j)"]  # Spark 4.0.1's name


def test_map_text_with_spaces_is_named_entries_and_keeps_its_key_type(F, T, df):
    assert df.select(F.from_json("j", " map < string, int >")).dtypes == [("entries", "map<string,int>")]
    from fabric_desktop.spark_functions_more import _ddl
    assert _ddl("from_json", T.MapType(T.StringType(), T.LongType())) == "MAP<string, bigint>"
    assert _ddl("from_json", T.MapType(T.IntegerType(), T.StringType())) == "MAP<int, string>"


def test_from_csv_takes_no_struct_type_as_pyspark(F, T, df):
    schema = T.StructType([T.StructField("a", T.IntegerType()), T.StructField("b", T.StringType())])
    with pytest.raises(TypeError, match=r"from_csv\(\)'s schema takes DDL text .*NOT_COLUMN_OR_STR"):
        F.from_csv("s", schema)


def test_from_csv_reads_struct_ddl_text_as_spark(F, df):
    frame = df.select(F.from_csv(F.lit("1,x"), "STRUCT<a: INT, b: STRING>"))
    assert frame.dtypes == [("from_csv(1,x)", "struct<a:int,b:string>")]
    assert [tuple(r) for r in frame.collect()] == [((1, "x"),)]


@pytest.mark.parametrize("key", ["SEP", "Delimiter"])
def test_from_csv_option_names_ignore_case_as_spark(F, key):
    frame = F.from_csv(F.lit("1;2"), F.lit("a INT, b INT"), {key: ";"})
    from pyspark.sql import SparkSession
    assert [tuple(r) for r in SparkSession.builder.getOrCreate().range(1).select(frame).collect()] == [((1, 2),)]


def test_from_csv_single_backslash_sep_is_refused(spark):
    with pytest.raises(Exception, match="from_csv's 'sep' option isn't read on this PC"):
        spark.sql("SELECT from_csv('1\\\\2', 'a INT, b INT', map('sep', '\\\\'))").collect()


def test_boolean_option_is_written_as_pyspark_sends_it():
    from fabric_desktop.spark_functions_more import _options
    assert _options("from_json", {"allowComments": True, "x": False}) == "map('allowComments', 'true', 'x', 'false')"


def test_struct_field_name_with_a_backtick(F, T, spark):
    frame = spark.sql("""SELECT '{"a`b": 1}' AS j""").select(
        F.from_json("j", T.StructType([T.StructField("a`b", T.LongType())])).alias("r"))
    assert frame.dtypes == [("r", "struct<a`b:bigint>")]
    assert frame.collect()[0][0][0] == 1


def test_from_json_map_with_int_keys_is_refused_as_spark(F, T, df):
    with pytest.raises(Exception, match="from_json reads a MAP with STRING keys"):
        df.select(F.from_json("j", T.MapType(T.IntegerType(), T.LongType()))).collect()


@pytest.mark.parametrize(("schema", "text", "kind", "value"), [
    ("map INT", '{"map": 1}', "struct<map:int>", (1,)),
    ("map MAP<STRING,INT>", '{"map": {"a": 1}}', "struct<map:map<string,int>>", ({"a": 1},)),
    ("struct STRING, array INT", '{"struct": "s", "array": 2}', "struct<struct:string,array:int>", ("s", 2)),
])
def test_a_field_named_as_a_type_reads_as_spark(spark, schema, text, kind, value):
    """Spark 4.0.1 reads a field named map, struct or array; sqlglot read 'map INT' as a type only in part."""
    frame = spark.sql(f"SELECT from_json('{text}', '{schema}') AS r")
    assert frame.dtypes == [("r", kind)]
    assert tuple(frame.collect()[0][0]) == value
