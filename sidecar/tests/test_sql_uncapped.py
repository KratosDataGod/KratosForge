"""Mutation testing batch 176 (docs/quality/mutation-testing.md): the Spark SQL translation to DuckDB
(sql.py), every mutant. Each test pins a behavior a surviving mutant changed without any other test
that could run in the mutator's copy noticing. The value-checked tests (test_spark_*_values.py) also
read docs/, which that copy doesn't have, so they couldn't stand in for these. Every query runs on
DuckDB here, as a translated cell does."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import duckdb
import pytest

from fabric_desktop import sql


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect()
    connection.execute("SET TimeZone = 'UTC'")   # as translated cells run (engines/local_sql)
    yield connection
    connection.close()


@pytest.fixture(autouse=True)
def _utc_session():
    """Each test writes its SQL for a session in UTC: another test file's notebook may leave the process's
    active session in a zone that changes its clocks (spark_time_zone.current_gaps)."""
    from fabric_desktop import spark_time_zone

    with spark_time_zone.for_session(object()):
        yield


def one(con, query: str):
    """The first value of a Spark SQL query run on DuckDB."""
    return con.execute(sql.duckdb_sql(sql.parse(query)[0])).fetchone()[0]


# ---- from_json: its options, dates and times, and arrays and maps

@pytest.mark.parametrize("mode", ["DROPMALFORMED", "dropMalformed"])
def test_from_json_refuses_dropmalformed_in_any_case(con, mode):
    with pytest.raises(ValueError, match="doesn't take the DROPMALFORMED mode"):
        one(con, f"""SELECT from_json('{{"a": 1}}', 'a INT', map('mode', '{mode}'))""")


def test_from_json_reads_an_unknown_mode_as_permissive_and_failfast_in_any_case(con):
    assert one(con, """SELECT from_json('{"a": x}', 'a INT', map('mode', 'whatever'))""") == {"a": None}
    assert one(con, """SELECT from_json('{"a": 1}', 'a INT', map('Mode', 'permissive'))""") == {"a": 1}
    with pytest.raises(duckdb.Error, match="MALFORMED_RECORD_IN_PARSING"):
        one(con, """SELECT from_json('{"a": x}', 'a INT', map('mode', 'failfast'))""")


def test_from_json_takes_a_reading_option_only_at_its_default(con):
    assert one(con, """SELECT from_json('{"a": 1}', 'a INT', map('allowComments', ' FALSE '))""") == {"a": 1}
    assert one(con, """SELECT from_json('{"a": 1}', 'a INT', map('prefersDecimal', 'true'))""") == {"a": 1}
    with pytest.raises(ValueError, match="'allowComments' option isn't read"):
        one(con, """SELECT from_json('{"a": 1}', 'a INT', map('allowComments', 'true'))""")
    with pytest.raises(ValueError, match="'noSuchOption' option isn't read"):
        one(con, """SELECT from_json('{"a": 1}', 'a INT', map('noSuchOption', 'x'))""")


def test_from_json_reads_dates_and_times_with_and_without_formats(con):
    assert one(con, """SELECT from_json('{"d": "2024-01-05"}', 'd DATE')""") == {"d": dt.date(2024, 1, 5)}
    assert one(con, """SELECT from_json('{"t": "2024-01-05 10:11:12"}', 't TIMESTAMP')""") == {
        "t": dt.datetime(2024, 1, 5, 10, 11, 12, tzinfo=dt.timezone.utc)}
    assert one(con, """SELECT from_json('{"d": "05/01/2024"}', 'd DATE', map('dateFormat', 'dd/MM/yyyy'))""") == {
        "d": dt.date(2024, 1, 5)}
    assert one(con, """SELECT from_json('{"t": "05/01/2024 10:11"}', 't TIMESTAMP',
                                        map('timestampFormat', 'dd/MM/yyyy HH:mm'))""") == {
        "t": dt.datetime(2024, 1, 5, 10, 11, tzinfo=dt.timezone.utc)}
    # A timestamp is read by timestampFormat, never by dateFormat; a date by dateFormat only.
    assert one(con, """SELECT from_json('{"t": "2024-01-05 10:11:12"}', 't TIMESTAMP',
                                        map('dateFormat', 'dd/MM/yyyy'))""") == {
        "t": dt.datetime(2024, 1, 5, 10, 11, 12, tzinfo=dt.timezone.utc)}
    assert one(con, """SELECT from_json('{"d": "2024-01-05"}', 'd DATE', map('timestampFormat', 'dd/MM/yyyy'))""") == {
        "d": dt.date(2024, 1, 5)}


def test_from_json_dates_that_dont_read(con):
    with pytest.raises(duckdb.Error, match="PARSE_DATETIME_BY_NEW_PARSER"):
        one(con, """SELECT from_json('{"d": "2024-02-30"}', 'd DATE')""")
    assert one(con, """SELECT from_json('{"d": "soon"}', 'd DATE')""") == {"d": None}
    # With an all-number format, text without a digit is NULL; other text that doesn't match is refused.
    assert one(con, """SELECT from_json('{"d": "soon"}', 'd DATE', map('dateFormat', 'dd/MM/yyyy'))""") == {"d": None}
    with pytest.raises(duckdb.Error, match="dateFormat 'dd/MM/yyyy' doesn't match"):
        one(con, """SELECT from_json('{"d": "2024-01-05"}', 'd DATE', map('dateFormat', 'dd/MM/yyyy'))""")
    with pytest.raises(duckdb.Error, match="dateFormat 'dd MMM yyyy' doesn't match"):
        one(con, """SELECT from_json('{"d": "soon"}', 'd DATE', map('dateFormat', 'dd MMM yyyy'))""")


def test_from_json_arrays_and_maps(con):
    assert one(con, """SELECT from_json('{"a": [1, 2]}', 'a ARRAY<INT>')""") == {"a": [1, 2]}
    assert one(con, """SELECT from_json('{"a": [1, "x"]}', 'a ARRAY<INT>')""") == {"a": None}
    assert one(con, """SELECT from_json('{"a": {"x": 1, "y": 2}}', 'a MAP<STRING, INT>')""") == {"a": {"x": 1, "y": 2}}
    assert one(con, """SELECT from_json('{"a": {"x": 1, "y": "z"}}', 'a MAP<STRING, INT>')""") == {"a": None}
    assert one(con, """SELECT from_json('[1, 2]', 'ARRAY<INT>')""") == [1, 2]
    assert one(con, """SELECT from_json('{"s": {"v": 1, "w": 2}}', 's STRUCT<v: INT, w: INT>')""") == {"s": {"v": 1, "w": 2}}
    assert one(con, """SELECT from_json('{"x": [1]}', 'MAP<STRING, ARRAY<INT>>')""") == {"x": [1]}
    assert one(con, """SELECT from_json('{"a": ["2024-01-05"]}', 'a ARRAY<DATE>')""") == {"a": [dt.date(2024, 1, 5)]}


def test_from_json_failfast_stops_on_a_part_that_fails_and_takes_nulls(con):
    assert one(con, """SELECT from_json('{"a": [1, null], "m": null}', 'a ARRAY<INT>, m MAP<STRING, INT>',
                                        map('mode', 'FAILFAST'))""") == {"a": [1, None], "m": None}
    for bad in ('{"a": [1, "x"]}', '{"m": {"k": "x"}}', '{"s": {"v": "x"}}'):
        with pytest.raises(duckdb.Error, match="MALFORMED_RECORD_IN_PARSING"):
            one(con, f"""SELECT from_json('{bad}', 'a ARRAY<INT>, m MAP<STRING, INT>, s STRUCT<v: INT>',
                                          map('mode', 'FAILFAST'))""")


def test_from_json_keeps_a_record_that_doesnt_read_in_its_corrupt_record_field(con):
    schema = "'a INT, _corrupt_record STRING'"
    assert one(con, f"""SELECT from_json('{{"a": 1}}', {schema})""") == {"a": 1, "_corrupt_record": None}
    assert one(con, f"""SELECT from_json('{{"a": [1]}}', {schema})""") == {"a": None, "_corrupt_record": '{"a": [1]}'}
    assert one(con, """SELECT from_json('{"a": "x"}', 'a INT, bad STRING', map('columnNameOfCorruptRecord', 'bad'))""") == {
        "a": None, "bad": '{"a": "x"}'}


# ---- schema_of_json's options, and how it merges a whole number with a decimal

def test_schema_of_json_reads_its_options_and_widens_a_whole_number_to_decimal_20_0(con):
    assert one(con, """SELECT schema_of_json('{"a": 1.5}', map('prefersDecimal', 'true'))""") == "STRUCT<a: DECIMAL(2,1)>"
    assert one(con, """SELECT schema_of_json('{"a": 1.5}')""") == "STRUCT<a: DOUBLE>"
    # BIGINT is DECIMAL(20,0) beside a decimal: 20 whole digits and 1 place.
    assert one(con, """SELECT schema_of_json('[1, 1.5]', map('prefersDecimal', 'true'))""") == "ARRAY<DECIMAL(21,1)>"
    assert sql.schema_of_json('[1.5, 1]', options={"prefersDecimal": "true"}) == "ARRAY<DECIMAL(21,1)>"


# ---- streaming a result

def test_a_streamed_result_comes_in_batches_of_50000_rows():
    assert sql.BATCH_ROWS == 50_000
    with sql.Stream("SELECT * FROM range(120000)") as result:
        assert [b.num_rows for b in result] == [50_000, 50_000, 20_000]


# ---- spellings read as timestampdiff

def test_timediff_is_timestampdiff_only_in_databricks_sql():
    assert sql.diff_spellings("SELECT timediff(HOUR, a, b), datediff(DAY, a, b)") == \
        "SELECT timediff(HOUR, a, b), timestampdiff(DAY, a, b)"
    assert sql.diff_spellings("SELECT timediff(HOUR, a, b)", databricks=True) == "SELECT timestampdiff(HOUR, a, b)"


# ---- bround: half-even, at places on either side of the point

@pytest.mark.parametrize(("query", "value"), [
    ("bround(2.5, 0)", 2), ("bround(3.5, 0)", 4), ("bround(-2.5, 0)", -2), ("bround(2.25, 1)", 2.2),
    ("bround(2.35, 1)", 2.4), ("bround(25, -1)", 20), ("bround(35, -1)", 40), ("bround(250.0, -2)", 200)])
def test_bround_is_half_even_at_any_places(con, query, value):
    assert float(one(con, f"SELECT {query}")) == value


# ---- format_number's places, and map lambdas of the wrong shape

def test_format_number_writes_places_after_a_whole_number_only_when_asked(con):
    assert one(con, "SELECT format_number(1234, 2)") == "1,234.00"
    assert one(con, "SELECT format_number(1234, 0)") == "1,234"


@pytest.mark.parametrize("call", ["map_filter(map(1, 2, 3, 4), k -> k > 2)", "map_filter(map(1, 2), 5, (k, v) -> v > 2)"])
def test_a_map_lambda_of_the_wrong_shape_is_left_for_duckdb_to_refuse(con, call):
    assert one(con, "SELECT map_filter(map(1, 2, 3, 4), (k, v) -> v > 2)") == {3: 4}
    with pytest.raises(duckdb.CatalogException, match="map_filter does not exist"):
        one(con, f"SELECT {call}")


# ---- where sorts put NULL (sqlglot 30.24 and later say which Spark sort it was), and JSON paths

@pytest.mark.parametrize(("query", "value"), [
    ("sort_array(array(2, NULL, 1))", [None, 1, 2]), ("sort_array(array(2, NULL, 1), false)", [2, 1, None]),
    ("array_sort(array(2, NULL, 1))", [1, 2, None]), ("array_sort(array(2, 3, 1), (a, b) -> b - a)", [3, 2, 1])])
def test_sorts_put_null_where_spark_does(con, query, value):
    assert one(con, f"SELECT {query}") == value


def test_a_json_path_in_double_quoted_brackets_is_read_only_for_databricks(con):
    assert sql.spark_json_path('$["a"]') is None and sql.spark_json_path('$["a"]', databricks=True) == '$."a"'
    assert one(con, """SELECT get_json_object('{"a": 1}', '$["a"]')""") is None
    assert one(con, """SELECT get_json_object('{"a": 1}', '$.a')""") == "1"


# ---- whole-number casts: try_cast gives NULL past the type's range, Databricks SQL's CAST stops

def test_a_whole_number_past_the_type_is_null_for_try_and_stops_for_ansi(con):
    assert con.execute("SELECT " + sql.spark_integer_cast("300", "TINYINT", "TINYINT", "try")).fetchone() == (None,)
    assert con.execute("SELECT " + sql.spark_integer_cast("300", "TINYINT", "TINYINT", "legacy")).fetchone() == (44,)
    with pytest.raises(duckdb.ConversionException, match="out of range"):
        con.execute("SELECT " + sql.spark_integer_cast("300", "TINYINT", "TINYINT", "ansi")).fetchone()
    assert one(con, "SELECT try_cast(300 AS TINYINT)") is None


# ---- casts of a whole number that may be past the type: row_number and the like

def test_a_cast_of_row_number_to_a_narrower_type_keeps_small_counts(con):
    q = "SELECT CAST(row_number() OVER (ORDER BY id) AS TINYINT) AS r FROM range(3) t(id) ORDER BY id"
    assert [r for (r,) in con.execute(sql.duckdb_sql(sql.parse(q)[0])).fetchall()] == [1, 2, 3]


# Found as a bug in batch 176; fixed on main in #3150.
def test_a_cast_of_row_number_past_tinyint_wraps_as_in_spark(con):
    q = "SELECT CAST(row_number() OVER (ORDER BY id) AS TINYINT) AS r FROM range(300) t(id) ORDER BY id DESC LIMIT 1"
    assert con.execute(sql.duckdb_sql(sql.parse(q)[0])).fetchone() == (44,)


# ---- a whole number cast to binary is its big-endian bytes, as wide as its type

@pytest.mark.parametrize(("value", "hex_"), [
    ("CAST(1 AS TINYINT)", "01"), ("CAST(1 AS SMALLINT)", "0001"), ("CAST(1 AS INT)", "00000001"),
    ("CAST(-1 AS BIGINT)", "FFFFFFFFFFFFFFFF"), ("1", "00000001")])
def test_a_whole_number_cast_to_binary_has_its_types_width(con, value, hex_):
    assert one(con, f"SELECT hex(CAST({value} AS BINARY))") == hex_


@pytest.mark.parametrize(("text", "options", "schema"), [
    ('{"a": 1, "b": true, "c": 1.5, "d": NaN}', {"primitivesAsString": "true"},
     "STRUCT<a: STRING, b: STRING, c: STRING, d: STRING>"),
    ('{"d": NaN}', {}, "STRUCT<d: DOUBLE>"),
    ('[NaN, 1.5]', {"prefersDecimal": "true"}, "ARRAY<DOUBLE>"),      # a decimal beside a double is a double
    ('[1.5, "x"]', {"prefersDecimal": "true"}, "ARRAY<STRING>"),      # beside text, text
    ('[NaN, "x"]', {}, "ARRAY<STRING>"),
])
def test_schema_of_json_infers_as_spark(text, options, schema):
    assert sql.schema_of_json(text, options=options) == schema


def test_schema_of_json_quotes_names_that_need_it_and_all_of_them_for_databricks():
    assert sql.schema_of_json('{"a b": 1, "ab": 2}') == "STRUCT<`a b`: BIGINT, ab: BIGINT>"
    assert sql.schema_of_json('{"ab": 1}', quote_all=True) == "STRUCT<`ab`: BIGINT>"


def test_schema_of_json_options_in_sql(con):
    assert one(con, """SELECT schema_of_json('{"a": 1}', map('primitivesAsString', 'true'))""") == "STRUCT<a: STRING>"
    assert one(con, """SELECT schema_of_json('{"a": 1}', map('allowComments', ' False '))""") == "STRUCT<a: BIGINT>"
    with pytest.raises(ValueError, match="'allowComments' option isn't read"):
        one(con, "SELECT schema_of_json('{}', map('allowComments', 'true'))")
    with pytest.raises(ValueError, match="'mode' option isn't read"):
        one(con, "SELECT schema_of_json('{}', map('mode', 'x'))")
    with pytest.raises(ValueError, match="must be written out as map"):
        one(con, "SELECT schema_of_json('{}', map('mode', 1))")


# ---- timestampdiff counts whole units

@pytest.mark.parametrize(("unit", "count"), [
    ("MICROSECOND", 48518055123456), ("MILLISECOND", 48518055123), ("SECOND", 48518055), ("MINUTE", 808634),
    ("HOUR", 13477), ("DAY", 561), ("WEEK", 80), ("MONTH", 18), ("QUARTER", 6), ("YEAR", 1)])
def test_timestampdiff_counts_whole_units(con, unit, count):
    assert one(con, f"SELECT timestampdiff({unit}, TIMESTAMP'2020-01-01 00:00:00', "
                    "TIMESTAMP'2021-07-15 13:14:15.123456')") == count


@pytest.mark.parametrize(("unit", "end"), [
    ("MICROSECOND", "2020-01-01 00:00:00.000001"), ("MILLISECOND", "2020-01-01 00:00:00.001"),
    ("SECOND", "2020-01-01 00:00:01"), ("MINUTE", "2020-01-01 00:01:00"), ("HOUR", "2020-01-01 01:00:00"),
    ("DAY", "2020-01-02 00:00:00"), ("WEEK", "2020-01-08 00:00:00")])
def test_timestampdiff_counts_one_whole_unit_exactly(con, unit, end):
    assert one(con, f"SELECT timestampdiff({unit}, TIMESTAMP'2020-01-01 00:00:00', TIMESTAMP'{end}')") == 1


# ---- unix_timestamp, slice, months_between and substring (spark_substring, which the DataFrame API uses too)

def _rewritten(con, query: str):
    import sqlglot

    return con.execute(sql.spark_substring(sqlglot.parse_one(query, read="spark")).sql("duckdb")).fetchone()[0]


def test_unix_timestamp_keeps_quoted_text_in_its_pattern_as_text(con):
    assert _rewritten(con, r"SELECT unix_timestamp('2024-01-05T10:11', 'yyyy-MM-dd\'T\'HH:mm')") == 1704449460
    assert _rewritten(con, r"SELECT unix_timestamp('2024-01-05 at 10', 'yyyy-MM-dd \'at\' HH')") == 1704448800


def test_slice_refuses_index_0_and_a_negative_length_from_columns(con):
    assert one(con, "SELECT slice(a, 2, n) FROM (SELECT array(1, 2, 3) AS a, 1 AS n)") == [2]
    with pytest.raises(duckdb.Error, match="The index 0 is invalid"):
        one(con, "SELECT slice(a, i, 1) FROM (SELECT array(1, 2, 3) AS a, 0 AS i)")
    with pytest.raises(duckdb.Error, match="length must be greater than or equal to 0"):
        one(con, "SELECT slice(a, 1, n) FROM (SELECT array(1, 2, 3) AS a, -1 AS n)")


def test_months_between_rounds_to_8_digits_unless_told_not_to(con):
    span = "TIMESTAMP'2024-03-15 10:00:00', TIMESTAMP'2024-01-01 00:00:00'"
    assert one(con, f"SELECT months_between({span})") == 2.46505376
    assert one(con, f"SELECT months_between({span}, false)") == pytest.approx(2.46505376344086, abs=1e-12)
    assert one(con, f"SELECT months_between({span}, false)") != 2.46505376


def test_a_substring_with_a_negative_length_is_empty_and_rewritten_once():
    import sqlglot

    once = sql.spark_substring(sqlglot.parse_one("SELECT substring(s, 1, n) FROM t", read="spark"))
    twice = sql.spark_substring(once)
    assert twice.sql("duckdb").count("< 0 THEN") == 1


def test_to_char_keeps_its_spark_name_on_its_own_and_inside_a_call():
    import sqlglot

    assert sql.spark_name(sqlglot.parse_one("to_char(5, '9')", read="spark")) == "to_char(5, '9')"
    assert sql.spark_name(sqlglot.parse_one("upper(to_char(5, '9'))", read="spark")) == "upper(to_char(5, '9'))"


# ---- what is refused before anything runs

def test_a_query_nested_too_deeply_is_a_value_error(monkeypatch):
    from fabric_desktop import sql_dialects

    with pytest.raises(ValueError) as err:
        sql.parse("SELECT " + "(" * 3000 + "1" + ")" * 3000)
    assert str(err.value) == sql_dialects.TOO_DEEP  # said as it is, not as a query it "could not read"

    def deep(statement):  # the rewrites recurse too: run out of stack there, and it is the same refusal
        raise RecursionError

    monkeypatch.setattr(sql, "spark_fixes", deep)
    with pytest.raises(ValueError, match="nested too deeply"):
        sql.parse("SELECT 1")


@pytest.mark.parametrize("call", ["current_user()", "user()", "session_user()", "version()"])
def test_session_functions_are_refused_by_name(con, call):
    with pytest.raises(ValueError, match=r"can't run on this PC the way it runs in Fabric"):
        one(con, f"SELECT {call}")


@pytest.mark.parametrize(("schema", "message"), [
    ("'STRUCT<INT>'", "must name each field with its type"),
    ("'STRUCT<a: INT, INT>'", "must name each field with its type"),
    ("1", "must be written out as text"),
    ("s", "must be written out as text"),
    ("'a'", "has no fields"),
])
def test_from_json_refuses_a_schema_it_cant_read(con, schema, message):
    with pytest.raises(ValueError, match=message):
        one(con, f"SELECT from_json('{{}}', {schema}) FROM (SELECT 'a INT' AS s)")


@pytest.mark.parametrize("options", ["map('mode', m)", "named_struct('mode', 'x')"])
def test_from_json_options_must_be_written_out(con, options):
    with pytest.raises(ValueError, match="must be written out as map"):
        one(con, f"SELECT from_json('{{}}', 'a INT', {options}) FROM (SELECT 'x' AS m)")


def test_lambda_arguments_named_like_keywords_stay_names(con):
    assert one(con, "SELECT zip_with(array(1, 2), array(3, 4), (left, right) -> left + right)") == [4, 6]
    assert one(con, "SELECT zip_with(array(1), array(2), (x, y) -> x + length('x'))") == [2]


# ---- more from_json and schema_of_json refusals, str_to_map

def test_from_json_names_the_function_its_format_is_read_as(con):
    with pytest.raises(ValueError, match="to_timestamp can't read 'G'"):
        one(con, """SELECT from_json('{"d": "x"}', 'd TIMESTAMP', map('timestampFormat', 'yyyy-MM-dd G'))""")
    with pytest.raises(ValueError, match="to_date can't read 'G'"):
        one(con, """SELECT from_json('{"d": "x"}', 'd DATE', map('dateFormat', 'yyyy-MM-dd G'))""")


def test_from_json_needs_its_corrupt_record_field_to_be_a_string(con):
    with pytest.raises(ValueError, match="Declare _corrupt_record as STRING"):
        one(con, """SELECT from_json('{"a": 1}', 'a INT, _corrupt_record INT')""")


def test_from_json_failfast_stops_on_a_struct_field_inside_an_array(con):
    with pytest.raises(duckdb.Error, match="MALFORMED_RECORD_IN_PARSING"):
        one(con, """SELECT from_json('{"a": [{"v": "x"}]}', 'a ARRAY<STRUCT<v: INT>>', map('mode', 'FAILFAST'))""")


def test_schema_of_json_with_prefers_decimal_stops_on_a_number_with_no_places():
    with pytest.raises(ValueError, match="stops in Spark on 1E[+]5"):
        sql.schema_of_json("[1e5]", options={"prefersDecimal": "true"})
    assert sql.schema_of_json("[1e5]") == "ARRAY<DOUBLE>"


def test_str_to_map_splits_pairs_and_keys(con):
    assert one(con, "SELECT str_to_map('a:1,b:2')") == {"a": "1", "b": "2"}


# ---- text joined to other values, and casts of literals past the type

@pytest.mark.parametrize(("query", "value"), [
    ("'x' || CAST(1e20 AS DOUBLE)", "x1.0E20"), ("'x' || ('y' || CAST(1e20 AS DOUBLE))", "xy1.0E20"),
    ("'x' || (CAST(1e20 AS DOUBLE))", "x1.0E20"), ("concat(CAST(1e20 AS DOUBLE), 'x')", "1.0E20x"),
    ("concat('x', CAST(1e20 AS DOUBLE), NULL)", None)])
def test_text_joined_to_a_double_writes_it_as_spark(con, query, value):
    assert one(con, f"SELECT {query}") == value


def test_a_literal_past_tinyint_wraps_as_in_spark(con):
    assert con.execute(sql.duckdb_sql(sql.parse("SELECT CAST(300 AS TINYINT), CAST(-300 AS TINYINT)")[0])).fetchone() == (44, -44)
    assert one(con, "SELECT typeof(array(CAST('1.9' AS INT), 2.5))") == one(con, "SELECT typeof(array(1, 2.5))")


# ---- names, time travel, DESCRIBE HISTORY, and results

def test_unix_timestamp_refuses_a_pattern_letter_strptime_cant_read(con):
    with pytest.raises(ValueError, match=r"unix_timestamp can't read part of its format \(%Y QQ\)"):
        _rewritten(con, "SELECT unix_timestamp('2024', 'yyyy QQ')")


@pytest.mark.parametrize(("expression", "name"), [
    ("NOT (a IS NULL)", "(a IS NOT NULL)"), ("NOT a", "(NOT a)"), ("-a", "(- a)"), ("-(a + 1)", "(- (a + 1))")])
def test_spark_names_of_not_and_minus(expression, name):
    import sqlglot

    assert sql.spark_name(sqlglot.parse_one(expression, read="spark")) == name


@pytest.mark.parametrize(("query", "point"), [
    ("SELECT * FROM t VERSION AS OF 3", "v3"), ("SELECT * FROM t TIMESTAMP AS OF '2024-01-01'", "t2024-01-01"),
    ("SELECT * FROM t TIMESTAMP AS OF current_date()", "tCURRENT_DATE")])
def test_a_time_travel_point_is_read_off_the_table(query, point):
    import sqlglot
    from sqlglot import exp

    table = sqlglot.parse_one(query, read="spark").find(exp.Table)
    assert sql._time_travel(table) == point and table.args.get("version") is None


def test_only_as_of_time_travel_is_read():
    import sqlglot
    from sqlglot import exp

    table = sqlglot.parse_one("SELECT * FROM t FOR TIMESTAMP FROM '2024' TO '2025'", read="spark").find(exp.Table)
    with pytest.raises(ValueError, match="Only VERSION AS OF and TIMESTAMP AS OF"):
        sql._time_travel(table)


def test_only_describe_history_becomes_a_query_over_the_log(con):
    for statement in sql.parse("DESCRIBE t", dialect="duckdb") + sql.parse("SELECT 1"):
        assert sql.history_query(statement, con, {}) is statement


def test_a_translation_that_runs_out_of_stack_is_a_value_error():
    class Deep:
        def find_all(self, *types):  # no window keys to rewrite (DuckDB 2)
            return iter(())

        def sql(self, *args, **kwargs):
            raise RecursionError

    with pytest.raises(ValueError, match="nested too deeply"):
        sql.duckdb_sql(Deep())


def test_a_result_is_read_with_to_arrow_table_when_it_has_one():
    import pyarrow as pa

    table = pa.table({"a": [1]})
    result = type("Result", (), {"description": [("a",)], "to_arrow_table": lambda self: table})()
    assert sql._arrow(result) is table


def test_a_query_whose_last_statement_has_no_result_streams_nothing(monkeypatch):
    monkeypatch.setattr(sql, "_execute", lambda query, dialect, sandbox: (duckdb.connect(), None))
    with sql.Stream("anything") as result:
        assert result.schema is None and list(result) == []
    table, total = sql.head("anything")
    assert table.num_columns == 0 and total == 0


# ---- Spark's date functions: NULL for text that isn't a date, and int results

@pytest.mark.parametrize(("query", "value"), [
    ("to_date('not a date')", None), ("typeof(year(DATE'2024-01-01'))", "int"),
    ("typeof(weekday(DATE'2024-01-01'))", "int"), ("weekday(DATE'2024-01-01')", 0),
    ("typeof(datediff(DATE'2024-01-02', DATE'2024-01-01'))", "int")])
def test_date_functions_answer_as_spark(con, query, value):
    assert one(con, f"SELECT {query}") == value


# ---- FAILFAST through nested arrays and maps, and other refusals

@pytest.mark.parametrize(("text", "schema", "value"), [
    ('[1, 2]', "ARRAY<INT>", [1, 2]), ('{"k": 1}', "MAP<STRING, INT>", {"k": 1}),
    ('{"a": [[1], [2]]}', "a ARRAY<ARRAY<INT>>", {"a": [[1], [2]]}),
    ('{"m": {"k": {"v": 1}}}', "m MAP<STRING, STRUCT<v: INT>>", {"m": {"k": {"v": 1}}})])
def test_from_json_failfast_reads_what_reads(con, text, schema, value):
    assert one(con, f"SELECT from_json('{text}', '{schema}', map('mode', 'FAILFAST'))") == value


@pytest.mark.parametrize(("text", "schema"), [
    ('{"a": [[1], ["x"]]}', "a ARRAY<ARRAY<INT>>"), ('{"m": {"k": {"v": "x"}}}', "m MAP<STRING, STRUCT<v: INT>>")])
def test_from_json_failfast_stops_on_a_part_deep_inside(con, text, schema):
    with pytest.raises(duckdb.Error, match="MALFORMED_RECORD_IN_PARSING"):
        one(con, f"SELECT from_json('{text}', '{schema}', map('mode', 'FAILFAST'))")


def test_schema_of_json_with_prefers_decimal_stops_on_1e1_too():
    with pytest.raises(ValueError, match="stops in Spark on 1E[+]1"):
        sql.schema_of_json("[1e1]", options={"prefersDecimal": "true"})


def test_schema_of_json_takes_its_json_as_text_only(con):
    with pytest.raises(ValueError, match="takes JSON written out as text"):
        one(con, "SELECT schema_of_json(1)")


@pytest.mark.parametrize(("query", "value"), [
    ("-CAST(128 AS TINYINT)", -128), ("-CAST(2147483648 AS INT)", -2147483648), ("hex(binary('abc'))", "616263")])
def test_negated_casts_and_binary(con, query, value):
    assert one(con, f"SELECT {query}") == value


# ---- datediff with a unit, range(), remainders, dates from text, names and NULLS LAST

@pytest.mark.parametrize(("query", "rows"), [
    # whole hours elapsed, not hour boundaries crossed (DuckDB's date_diff would say 1)
    ("SELECT datediff(HOUR, TIMESTAMP'2024-01-01 00:59:00', TIMESTAMP'2024-01-01 01:00:00')", [(0,)]),
    ("SELECT id FROM range(3)", [(0,), (1,), (2,)]), ("SELECT r.id FROM range(3) AS r", [(0,), (1,), (2,)]),
    ("SELECT range FROM range(2)", [(0,), (1,)]), ("SELECT x.range FROM (SELECT 1 AS range) x, range(2)", [(1,), (1,)]),
    ("SELECT 5 % 0, 5 div 0, 5 % 2", [(None, None, 1)]),
    ("SELECT date_add('not a date', 1), last_day('x'), unix_date('x')", [(None, None, None)]),
    ("SELECT get_json_object('{\"a\": 2}', 1)", [(None,)]),
    ("SELECT g FROM VALUES (1), (NULL), (2) AS t(g) ORDER BY g NULLS LAST", [(1,), (2,), (None,)]),
    ("SELECT g FROM VALUES (1), (NULL), (2) AS t(g) ORDER BY g ASC NULLS LAST", [(1,), (2,), (None,)]),
    ("SELECT g FROM VALUES (1), (NULL), (2) AS t(g) ORDER BY g", [(None,), (1,), (2,)])])
def test_queries_answer_as_spark(con, query, rows):
    assert con.execute(sql.duckdb_sql(sql.parse(query)[0])).fetchall() == rows


def test_to_unix_timestamp_is_named_in_its_refusal(con):
    with pytest.raises(ValueError, match="to_unix_timestamp can't read 'G'"):
        one(con, "SELECT to_unix_timestamp('2024', 'yyyy G')")


@pytest.mark.parametrize(("query", "name"), [
    ("SELECT * FROM `dbo.sales`", "`dbo.sales`"), ("SELECT * FROM lh.`a``b`", "lh.`a``b`"), ("SELECT * FROM dbo.sales", "dbo.sales")])
def test_a_table_name_keeps_a_part_with_a_dot_or_backtick_whole(query, name):
    import sqlglot
    from sqlglot import exp

    assert sql.table_name(sqlglot.parse_one(query, read="spark").find(exp.Table)) == name


def test_lambdas_are_written_with_lambda_for_duckdb_2():
    assert "LIST_TRANSFORM([1, 2], LAMBDA x : x + 1)" in sql.duckdb_sql(sql.parse("SELECT transform(array(1, 2), x -> x + 1)")[0])


@pytest.mark.parametrize(("query", "dialect", "rows"), [
    # DuckDB's own date_diff counts boundaries crossed: only Spark SQL's spellings are timestampdiff
    ("SELECT date_diff('hour', TIMESTAMP '2024-01-01 00:59:00', TIMESTAMP '2024-01-01 01:00:00')", "duckdb", [(1,)]),
    ("SELECT datediff(DAY, TIMESTAMP'2024-01-01 23:00:00', TIMESTAMP'2024-01-02 01:00:00')", "spark", [(0,)]),
    ("SELECT date_diff(DAY, TIMESTAMP'2024-01-01 23:00:00', TIMESTAMP'2024-01-02 01:00:00')", "spark", [(0,)]),
    ("SELECT range.range FROM range(2)", "spark", [(0,), (1,)])])
def test_spellings_by_dialect_and_range_read_as_range(con, query, dialect, rows):
    assert con.execute(sql.duckdb_sql(sql.parse(query, dialect=dialect)[0])).fetchall() == rows


# ---- cast functions, typed literals, and Databricks SQL's from_json

def test_cast_functions_cast_as_spark(con):
    rows = con.execute(sql.duckdb_sql(sql.parse("SELECT bigint('1.9'), tinyint('5'), smallint('7'), decimal('1.5')")[0])).fetchall()
    assert rows == [(1, 5, 7, 2)]


def test_a_bad_date_literal_stops_as_in_spark(con):
    with pytest.raises(duckdb.ConversionException, match="out of range"):
        one(con, "SELECT DATE '2026-13-01'")
    assert one(con, "SELECT CAST('2026-13-01' AS DATE)") is None   # a cast with ANSI off is NULL


# Found as a bug in batch 176; fixed on main in #3150.
def test_a_bad_timestamp_literal_stops_as_in_spark(con):
    with pytest.raises(duckdb.Error):
        one(con, "SELECT TIMESTAMP '2026-13-01 00:00:00'")


class _Session:
    pass


@pytest.mark.xfail(strict=True, reason="Bug (batch 176; #3150 holds only in UTC): in a session time zone that changes "
                                       "its clocks, a bad TIMESTAMP typed literal gives NULL (spark_time_zone reads "
                                       "the literal with TRY_CAST), where Spark stops on it "
                                       "([INVALID_TYPED_LITERAL]). Fixed on branch claude/project-thread-2nq9j6-json-ts")
def test_a_bad_timestamp_literal_stops_in_a_zone_that_changes_its_clocks(con):
    from fabric_desktop import spark_time_zone

    session = _Session()
    spark_time_zone.session_zone(session, "America/New_York")
    with spark_time_zone.for_session(session), pytest.raises(duckdb.Error):
        one(con, "SELECT TIMESTAMP '2026-13-01 00:00:00'")


def _databricks(con, query: str):
    from fabric_desktop import sql_dialects

    statement = sql_dialects.parse(query, read="databricks")[0]
    return con.execute(sql.duckdb_sql(sql.spark_fixes(statement, databricks=True))).fetchone()[0]


def test_databricks_from_json_reads_a_bare_decimal_as_decimal_10_0(con):
    assert _databricks(con, """SELECT from_json('{"a": 1.5}', 'a DECIMAL')""") == {"a": 2}
    assert _databricks(con, """SELECT from_json('{"a": 12345678901}', 'a DECIMAL')""") == {"a": None}
    assert _databricks(con, """SELECT from_json('{"a": 1.456}', 'a DECIMAL(5,2)')""") == {"a": Decimal("1.46")}
    assert _databricks(con, """SELECT from_json('{"a": [1, 2]}', 'a ARRAY<INT>')""") == {"a": [1, 2]}


def test_schema_of_json_merges_decimals_by_whole_digits_and_places():
    assert sql.schema_of_json("[1.5, 12.25]", options={"prefersDecimal": "true"}) == "ARRAY<DECIMAL(4,2)>"
    assert sql.schema_of_json("[NaN, [1]]") == "ARRAY<STRING>"


@pytest.mark.parametrize(("query", "rows"), [
    ("SELECT first_value(x) IGNORE NULLS OVER (ORDER BY i) FROM VALUES (1, NULL), (2, 5), (3, 6) AS t(i, x)",
     [(None,), (5,), (5,)]),
    ("SELECT first(x, true) OVER (ORDER BY i) FROM VALUES (1, NULL), (2, 5), (3, 6) AS t(i, x)", [(None,), (5,), (5,)]),
    ("SELECT last(x) IGNORE NULLS FROM VALUES (1, 5), (2, NULL) AS t(i, x)", [(5,)])])
def test_first_and_last_ignoring_nulls_in_windows_and_groups(con, query, rows):
    assert con.execute(sql.duckdb_sql(sql.parse(query)[0])).fetchall() == rows


# ---- survivors of the run on the module after #3150 and #3151

def rows(con, query: str):
    return con.execute(sql.duckdb_sql(sql.parse(query)[0])).fetchall()


@pytest.mark.parametrize("query", ["", ";", "  ", "-- only a comment"])
def test_an_empty_query_is_refused_by_name(query):
    with pytest.raises(ValueError, match="^The query is empty.$"):
        sql.parse(query)


def test_head_keeps_1000_rows_by_default_and_counts_them_all():
    table, total = sql.head("SELECT id FROM range(5000)")
    assert (table.num_rows, total) == (1000, 5000)


def test_head_takes_only_what_is_left_of_the_limit_from_a_later_batch():
    table, total = sql.head("SELECT id FROM range(120000)", limit=60000)  # batches of 50,000 rows
    assert (table.num_rows, total) == (60000, 120000)
    assert table.column("id")[-1].as_py() == 59999


def test_range_with_spark_s_number_of_partitions_leaves_it_out(con):
    assert rows(con, "SELECT id FROM range(0, 3, 1, 2)") == [(0,), (1,), (2,)]


def test_range_with_five_arguments_is_left_for_duckdb_to_refuse(con):
    with pytest.raises(duckdb.BinderException):
        rows(con, "SELECT id FROM range(0, 3, 1, 2, 9)")


def test_three_argument_diff_spellings_become_timestampdiff_and_two_argument_datediff_stays():
    assert sql.diff_spellings("SELECT datediff(DAY, a, b), datediff(a, b), date_diff(HOUR, f(a, b), c)") == \
        "SELECT timestampdiff(DAY, a, b), datediff(a, b), timestampdiff(HOUR, f(a, b), c)"


def test_format_number_takes_up_to_18_places(con):
    assert one(con, "SELECT format_number(1.5, 18)") == "1." + "5".ljust(18, "0")
    with pytest.raises(ValueError, match="more than 18 decimal places"):
        one(con, "SELECT format_number(1.5, 19)")


def test_format_number_of_a_decimal_to_no_places_has_no_point(con):
    assert one(con, "SELECT format_number(CAST(1234.5 AS DECIMAL(10, 1)), 0)") == "1,234"   # half-even


@pytest.mark.parametrize(("day", "expected"), [
    ("MONDAY", dt.date(2026, 11, 30)), ("SU", dt.date(2026, 11, 29)), ("tue", dt.date(2026, 12, 1)),
    ("Wednesday", dt.date(2026, 11, 25)), ("XX", None)])
def test_next_day_reads_spark_s_day_names(con, day, expected):
    assert one(con, f"SELECT next_day(DATE'2026-11-24', '{day}')") == expected   # a Tuesday


def test_next_day_reads_text_as_a_date(con):
    assert one(con, "SELECT next_day('2026-11-24', 'TU')") == dt.date(2026, 12, 1)


def test_trunc_and_date_trunc_take_their_own_units(con):
    utc = dt.timezone.utc
    assert rows(con, "SELECT trunc(DATE'2026-11-24', 'DAY'), date_trunc('DAY', TIMESTAMP'2026-11-24 10:30:00'), "
                     "trunc(DATE'2026-11-24', 'MON'), date_trunc('MON', TIMESTAMP'2026-11-24 10:30:00'), "
                     "date_trunc('YY', TIMESTAMP'2026-11-24 10:30:00')") == [(
        None, dt.datetime(2026, 11, 24, tzinfo=utc), dt.date(2026, 11, 1), dt.datetime(2026, 11, 1, tzinfo=utc),
        dt.datetime(2026, 1, 1, tzinfo=utc))]


@pytest.mark.parametrize(("query", "expected"), [
    ("SELECT CAST(CAST(128 AS INT) AS TINYINT)", -128), ("SELECT CAST(CAST(-129 AS INT) AS TINYINT)", 127),
    ("SELECT CAST(CAST(32768 AS BIGINT) AS SMALLINT)", -32768)])
def test_a_cast_of_a_wider_cast_wraps_as_in_spark(con, query, expected):
    assert one(con, query) == expected


def test_a_cast_of_a_column_to_tinyint_wraps_as_in_spark(con):
    assert rows(con, "SELECT CAST(x AS TINYINT) FROM VALUES (300), (100), (-129) t(x)") == [(44,), (100,), (127,)]


def test_to_timestamp_of_a_column_is_a_timestamp_with_a_time_zone(con):
    result = con.execute(sql.duckdb_sql(sql.parse(
        "SELECT to_timestamp(s) AS t FROM VALUES ('2026-01-01 00:00:00') v(s)")[0]))
    assert str(result.description[0][1]) == "TIMESTAMP WITH TIME ZONE"
    assert result.fetchall() == [(dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc),)]


def test_a_cast_to_timestamp_stays_a_timestamp_without_a_time_zone_name(con):
    result = con.execute(sql.duckdb_sql(sql.parse("SELECT CAST(s AS TIMESTAMP) AS t FROM VALUES ('2026-01-01') v(s)")[0]))
    assert result.fetchall() == [(dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc),)]


def test_days_added_to_a_date_on_either_side_are_a_date_and_hours_a_timestamp(con):
    assert rows(con, "SELECT INTERVAL 2 DAY + DATE'2026-01-01', typeof(INTERVAL 2 DAY + DATE'2026-01-01'), "
                     "DATE'2026-01-01' + INTERVAL 2 HOUR") == [
        (dt.date(2026, 1, 3), "date", dt.datetime(2026, 1, 1, 2, 0))]


def test_unix_timestamp_of_text_without_a_format_reads_the_year(con):
    assert one(con, "SELECT unix_timestamp('2026-01-01 00:00:00')") == 1767225600


def test_slice_from_index_1_and_of_length_0(con):
    assert rows(con, "SELECT slice(array(1, 2, 3), 1, 2), slice(array(1, 2, 3), 1, 0), slice(array(1, 2, 3), 2, 0)") \
        == [([1, 2], [], [])]


def test_order_by_nulls_last_then_another_column(con):
    assert sql.duckdb_sql(sql.parse("SELECT x FROM t ORDER BY x NULLS LAST, y")[0]) == \
        "SELECT x FROM t ORDER BY x NULLS LAST, y NULLS FIRST"


@pytest.mark.parametrize(("schema", "message"), [
    ("`a INT", "couldn't be read here"), ("a DECIMAL(", "must name each field with its type")])
def test_from_json_says_when_its_schema_cannot_be_read(con, schema, message):
    with pytest.raises(ValueError, match=message):
        one(con, f"SELECT from_json('{{}}', '{schema}')")


@pytest.mark.xfail(strict=True, reason="Bug (batch 176, WR-118): sqlglot reads a schema Spark refuses by dropping "
                                       "what it can't read, so from_json gives a struct without the field b; Spark "
                                       "stops on it. Fixed on branch claude/project-thread-2nq9j6-json-ts")
@pytest.mark.parametrize("schema", ["a INT, b", "a INT b INT"])
def test_from_json_refuses_a_schema_with_a_field_it_cannot_read(con, schema):
    with pytest.raises(ValueError):
        one(con, f"""SELECT from_json('{{"a": 1, "b": 2}}', '{schema}')""")


def test_from_json_options_given_as_a_column_are_refused(con):
    with pytest.raises(ValueError, match="from_json's options must be written out"):
        one(con, "SELECT from_json(s, 'a INT', map_from_arrays(array('mode'), m)) "
                 "FROM VALUES ('{}', array('FAILFAST')) t(s, m)")
    with pytest.raises(ValueError, match="schema_of_json's options must be written out"):
        one(con, "SELECT schema_of_json('[1]', map_from_arrays(array('prefersDecimal'), m)) "
                 "FROM VALUES (array('true')) t(m)")


def test_a_cast_to_timestamp_of_an_expression_is_read_once(con):
    assert one(con, "SELECT CAST(concat('2026-01-01', ' 00:00:00') AS TIMESTAMP)") == \
        dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)


def test_from_json_of_an_array_of_structs_with_a_value_that_isnt_one(con):
    assert one(con, """SELECT from_json('[{"a":1}, 2]', 'ARRAY<STRUCT<a INT>>')""") is None
    with pytest.raises(duckdb.InvalidInputException, match="MALFORMED_RECORD_IN_PARSING"):
        one(con, """SELECT from_json('[{"a":1}, 2]', 'ARRAY<STRUCT<a INT>>', map('mode', 'FAILFAST'))""")


def test_format_number_with_a_pattern_is_refused_by_name(con):
    with pytest.raises(ValueError, match="format_number\\(\\) with a pattern can't run on this PC"):
        one(con, "SELECT format_number(1.5, '#.#')")


def test_format_number_of_a_decimal_and_of_a_whole_number(con):
    assert rows(con, "SELECT format_number(1234.5, 1), format_number(1234, 2)") == [("1,234.5", "1,234.00")]


def test_bround_rounds_half_to_even_at_its_places(con):
    assert rows(con, "SELECT bround(2.5), bround(3.5), bround(25, -1), bround(2.25, 1), bround(-2.5)") == [
        (Decimal("2"), Decimal("4"), 20, Decimal("2.2"), Decimal("-2"))]


def test_array_intersect_keeps_each_value_once_null_included(con):
    assert one(con, "SELECT array_intersect(array(1, 2, 2, NULL), array(2, NULL))") == [2, None]


def test_dayofweek_counts_from_sunday(con):
    assert one(con, "SELECT dayofweek(DATE'2026-11-24')") == 3   # a Tuesday


def test_a_double_cast_to_text_is_written_as_java_writes_it(con):
    assert rows(con, "SELECT CAST(1e20 AS STRING), CAST(1.5D AS STRING)") == [("1.0E20", "1.5")]


def test_a_unit_trunc_or_date_trunc_does_not_take_is_null_of_its_own_type(con):
    assert rows(con, "SELECT typeof(trunc(DATE'2026-11-24', 'DAY')), "
                     "typeof(date_trunc('XX', TIMESTAMP'2026-11-24 00:00:00'))") == [("date", "timestamp")]


@pytest.mark.parametrize(("query", "point"), [("SELECT * FROM sales@v3", "v3"), ("SELECT * FROM sales@V12", "v12")])
def test_a_databricks_version_after_at_is_read(query, point):
    from sqlglot import exp

    from fabric_desktop import sql_dialects

    assert sql._time_travel(sql_dialects.parse(query, read="databricks")[0].find(exp.Table)) == point


def test_a_databricks_cast_of_bad_text_names_spark_s_type(con):
    with pytest.raises(duckdb.InvalidInputException, match='cannot be cast to "INT" because it is malformed'):
        _databricks(con, "SELECT CAST('a' AS INT)")


def test_bround_with_places_written_as_an_expression(con):
    assert float(one(con, "SELECT bround(2.25, 1 + 0)")) == pytest.approx(2.2)   # a DOUBLE on DuckDB 1.5, a DECIMAL on 2


def test_format_number_with_thousands_of_digits_of_places_is_refused(con):
    with pytest.raises(ValueError, match="more than 18 decimal places"):
        one(con, "SELECT format_number(1.5, " + "1" * 5000 + ")")   # past what sqlglot's is_int reads


def test_to_unix_timestamp_of_text_without_a_format_reads_the_year(con):
    assert one(con, "SELECT to_unix_timestamp('2026-01-01 00:00:00')") == 1767225600


def test_from_json_reads_an_object_on_its_own_as_an_array_of_that_struct(con):
    assert one(con, """SELECT from_json('{"a": 1}', 'ARRAY<STRUCT<a INT>>')""") == [{"a": 1}]
    assert one(con, """SELECT from_json('{"a": 1}', 'ARRAY<INT>')""") is None


def test_databricks_try_divide_by_zero_is_null(con):
    assert _databricks(con, "SELECT try_divide(1, 0)") is None


def test_a_double_remainder_by_zero_is_null_not_nan(con):
    assert rows(con, "SELECT 5.0D % 0.0D, 5.0D % y, pmod(5.0D, 0.0D) FROM VALUES (0.0D) t(y)") == [(None, None, None)]
