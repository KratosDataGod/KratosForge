"""WR-334: VARIANT values compare as Snowflake compares them: numbers as numbers, strings by their text, false
before true, JSON null equal to itself. DuckDB compared their JSON text, so 10 < 9 was true and MAX of 10, 9 and 100
was 9, a silent wrong answer. Snowflake documents no order between types, so a comparison that mixes them stops by
name (SFN-086); = and <> call them unequal."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf

O = ("(SELECT parse_json('{\"a\":10,\"b\":9,\"c\":100,\"f\":9.5,\"g\":10.0,\"big\":9007199254740993,"
     "\"big2\":9007199254740992,\"s\":\"b\",\"t\":\"a\",\"e\":\"\\u00e9\",\"x\":true,\"y\":false,\"n\":null,"
     "\"m\":null,\"arr\":[1],\"arr2\":[1],\"obj\":{\"k\":1}}') o)")


def _value(code: str):
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    return duckdb.connect().execute(translation.duckdb_sql).fetchall()


@pytest.mark.parametrize("condition, want", [
    ("o:a < o:b", False), ("o:a > o:b", True), ("o:c > o:a", True), ("o:a <= o:g", True), ("o:a = o:g", True),
    ("o:a <> o:g", False), ("o:f < o:a", True), ("o:big > o:big2", True), ("o:big = o:big2", False),
    ("o:a > 5", True), ("o:a > 9.5", True), ("o:a < -1", False), ("o:a = 10", True), ("o:a = 10.0", True),
    ("o:s > o:t", True), ("o:s = 'b'", True), ("o:e = 'é'", True), ("o:s < 'c'", True),
    ("o:x > o:y", True), ("o:x = true", True), ("o:n = o:m", True), ("o:n < o:m", False),
    ("o:arr = o:arr2", True), ("o:arr <> o:obj", True),
    ("o:a = o:s", False), ("o:a <> 's'", True), ("o:a = '10'", False),  # different types are unequal
    ("o:a BETWEEN 9 AND 11", True), ("o:c BETWEEN o:b AND o:a", False), ("o:s BETWEEN 'a' AND 'c'", True),
    ("o:missing > 1", None), ("o:missing = o:a", None),  # SQL NULL
])
def test_variants_compare_as_in_snowflake(condition, want):
    assert _value(f"SELECT {condition} FROM {O}") == [(want,)]


@pytest.mark.parametrize("condition", ["o:a < o:s", "o:a > '5'", "o:x > 1", "o:n < 1", "o:arr < o:arr2",
                                       "o:obj > o:obj", "o:a BETWEEN 1 AND 'z'", "greatest(o:a, o:s)"])
def test_an_order_between_types_snowflake_doesnt_document_stops_by_name(condition):
    with pytest.raises(duckdb.Error, match="SFN-086 VARIANT values of different types compared"):
        _value(f"SELECT {condition} FROM {O}")


@pytest.mark.parametrize("code, want", [
    (f"SELECT greatest(o:a, o:b, o:c)::INT, least(o:a, o:b, o:c)::INT FROM {O}", (100, 9)),
    (f"SELECT greatest(o:a, o:f)::FLOAT, least(o:a, 9.75)::FLOAT FROM {O}", (10.0, 9.75)),
    (f"SELECT greatest(o:s, o:t)::VARCHAR, least(o:x, o:y)::BOOLEAN FROM {O}", ("b", False)),
    (f"SELECT greatest(o:a, o:missing), least(o:missing, o:b) FROM {O}", (None, None)),
])
def test_greatest_and_least_pick_as_snowflake_does(code, want):
    assert _value(code) == [want]


T = "FROM (SELECT parse_json(x) v, g FROM VALUES {} AS t(x, g))"


@pytest.mark.parametrize("rows, want", [
    ("('10', 1), ('9', 1), ('100', 1), (NULL, 1)", ("100", "9")),
    ("('9.5', 1), ('10', 1), ('-1', 1)", ("10", "-1")),
    ("('\"b\"', 1), ('\"a\"', 1), ('\"B\"', 1)", ('"b"', '"B"')),
    ("('true', 1), ('false', 1)", ("true", "false")),
    ("('null', 1), ('null', 1)", ("null", "null")),
    ("(NULL, 1)", (None, None)),
])
def test_min_and_max_pick_as_snowflake_does(rows, want):
    assert _value(f"SELECT max(v), min(v) {T.format(rows)}") == [want]


def test_min_and_max_work_per_group():
    rows = "('10', 1), ('9', 1), ('\"x\"', 2), ('\"y\"', 2)"
    assert _value(f"SELECT g, max(v) {T.format(rows)} GROUP BY g ORDER BY g") == [(1, "10"), (2, '"y"')]


@pytest.mark.parametrize("rows", ["('1', 1), ('\"a\"', 1)", "('1', 1), ('null', 1)", "('[1]', 1), ('[2]', 1)"])
def test_min_or_max_of_a_group_that_mixes_types_stops_by_name(rows):
    with pytest.raises(duckdb.Error, match="SFN-086"):
        _value(f"SELECT max(v) {T.format(rows)}")


@pytest.mark.parametrize("code", [
    "SELECT max(v) OVER () FROM (SELECT parse_json('1') v)",
    "SELECT max(v) FILTER (WHERE true) FROM (SELECT parse_json('1') v)",
])
def test_min_or_max_of_a_variant_over_a_window_or_filter_is_refused_by_name(code):
    translation = sf.translate(code)
    assert not translation.runnable and "MAX of a VARIANT over a window or with FILTER" in translation.first_refusal()


def test_a_cast_side_or_a_typed_column_is_left_to_its_type():
    assert _value(f"SELECT o:a::INT > 5, o:s::VARCHAR > 'a' FROM {O}") == [(True, True)]
    assert _value("SELECT count(*) FROM (SELECT 10 n) WHERE n > 9") == [(1,)]


def _nest(k: int, name: str) -> str:
    e = "parse_json('1')"
    for _ in range(k):
        e = f"{name}({e}, parse_json('2'), parse_json('3'))"
    return e


@pytest.mark.parametrize("code, want", [
    (f"SELECT {_nest(12, 'greatest')}::int", [(3,)]),
    (f"SELECT {_nest(12, 'least')}::int", [(1,)]),
    (f"SELECT {_nest(12, 'greatest')} > 2", [(True,)]),
    (f"SELECT max({_nest(12, 'greatest')})::int FROM (SELECT 1)", [(3,)]),
    (f"SELECT {_nest(12, 'greatest')} BETWEEN 1 AND 3", [(True,)]),
    ("SELECT greatest(" + ", ".join(f"parse_json('{i}')" for i in range(100)) + ")::int", [(99,)]),
])
def test_a_deep_or_wide_greatest_stays_small(code, want):
    """Each level adds a fixed amount: an outer GREATEST took copies of its inner calls before they were rewritten,
    which a later rewrite repeated at every level (12 levels in MAX were tens of MB), and a flat call nested one
    comparison per argument, hitting the depth cap at 100."""
    import time
    start = time.process_time()
    translation = sf.translate(code)
    assert time.process_time() - start < 5
    assert translation.runnable, translation.first_refusal()
    assert len(translation.duckdb_sql) < 200_000
    assert duckdb.connect().execute(translation.duckdb_sql).fetchall() == want


V = "(SELECT parse_json(x) v, n FROM VALUES ('10', 1), ('9', 2), ('100', 3), (NULL, 4), ('9.5', 5) AS t(x, n))"


@pytest.mark.parametrize("order, want", [
    ("v", [2, 5, 1, 3, 4]),  # SQL NULL last, as Snowflake's default for ASC
    ("v DESC", [4, 3, 1, 5, 2]),  # and first for DESC
    ("v DESC NULLS LAST", [3, 1, 5, 2, 4]),
    ("v NULLS FIRST", [4, 2, 5, 1, 3]),
])
def test_order_by_a_variant_orders_numbers_as_numbers(order, want):
    assert [r[0] for r in _value(f"SELECT n FROM {V} ORDER BY {order}")] == want


def test_order_by_a_position_or_an_alias_of_a_variant_too():
    assert _value(f"SELECT v FROM {V} ORDER BY 1 LIMIT 3") == [("9",), ("9.5",), ("10",)]
    assert _value(f"SELECT v AS w FROM {V} ORDER BY w DESC LIMIT 1") == [(None,)]


def test_order_by_a_variant_string_and_boolean():
    rows = "('\"b\"'), ('\"a\"'), ('\"B\"')"
    assert _value(f"SELECT v FROM (SELECT parse_json(x) v FROM VALUES {rows} AS t(x)) ORDER BY v") == [
        ('"B"',), ('"a"',), ('"b"',)]
    assert _value("SELECT v FROM (SELECT parse_json(x) v FROM VALUES ('true'), ('false') AS t(x)) ORDER BY v") == [
        ("false",), ("true",)]


def test_listagg_within_group_orders_by_a_variant_as_numbers():
    assert _value(f"SELECT listagg(n, ',') WITHIN GROUP (ORDER BY v) FROM {V}") == [("2,5,1,3,4",)]


@pytest.mark.parametrize("code", [
    "SELECT v FROM (SELECT parse_json(x) v FROM VALUES ('1'), ('\"a\"') AS t(x)) ORDER BY v",
    "SELECT listagg(x, ',') WITHIN GROUP (ORDER BY v) FROM (SELECT parse_json(x) v, x FROM VALUES ('1'), ('\"a\"') AS t(x))",
    "SELECT v FROM (SELECT parse_json(x) v FROM VALUES ('[1]'), ('[2]') AS t(x)) ORDER BY v",
])
def test_order_by_variants_of_different_types_stops_by_name(code):
    with pytest.raises(duckdb.Error, match="SFN-086"):
        _value(code)


@pytest.mark.parametrize("code, says", [
    (f"SELECT row_number() OVER (ORDER BY v) FROM {V}", "ORDER BY a VARIANT in a window"),
    (f"SELECT DISTINCT v FROM {V} ORDER BY v", "ORDER BY a VARIANT with SELECT DISTINCT"),
])
def test_order_by_a_variant_where_it_isnt_rewritten_is_refused_by_name(code, says):
    translation = sf.translate(code)
    assert not translation.runnable and says in translation.first_refusal()


def test_order_by_a_typed_column_is_unchanged():
    assert _value(f"SELECT n FROM {V} ORDER BY n DESC LIMIT 2") == [(5,), (4,)]


TS = "(SELECT parse_json(x) v FROM VALUES ('{\"a\":\"10\"}'), ('{\"a\":\"9\"}'), ('{\"a\":\"100\"}') AS t(x))"
NS = "(SELECT parse_json(x) v FROM VALUES ('{\"a\":10}'), ('{\"a\":9}'), ('{\"a\":100}') AS t(x))"


def test_order_by_variant_strings_that_look_like_numbers_sorts_them_as_text():
    assert _value(f"SELECT v:a::string FROM {TS} ORDER BY v:a") == [("10",), ("100",), ("9",)]
    assert _value(f"SELECT v:a::string FROM {TS} ORDER BY v:a DESC") == [("9",), ("100",), ("10",)]


def test_order_by_an_alias_of_a_variant_sorts_by_value():
    assert _value(f"SELECT v:a AS x FROM {NS} ORDER BY x") == [("9",), ("10",), ("100",)]


@pytest.mark.parametrize("code", [
    f"(SELECT v:a FROM {NS}) ORDER BY 1",
    f"SELECT v:a FROM {NS} UNION SELECT v:a FROM {NS} ORDER BY 1",
    f"SELECT v:a AS x FROM {NS} UNION ALL SELECT v:a FROM {NS} ORDER BY x",
])
def test_order_by_a_variant_of_a_bracketed_query_or_union_is_refused_by_name(code):
    translation = sf.translate(code)
    assert not translation.runnable and translation.statements[0].notes[0].id == "SFX-087"


def test_array_agg_of_a_variant_path_runs_and_orders_by_value():
    """ARRAY_AGG(v:a) is written with a FILTER that DuckDB read as v -> ('$.a' IS NOT NULL) and stopped."""
    def listed(code: str) -> str:
        return str(_value(code)[0][0]).replace(" ", "")
    assert listed(f"SELECT array_agg(v:a)::string FROM {NS}") == "[10,9,100]"
    assert listed(f"SELECT array_agg(v:a) WITHIN GROUP (ORDER BY v:a)::string FROM {NS}") == "[9,10,100]"


def test_nested_array_agg_within_group_translates_in_linear_time():
    """Each level wrote its sort keys twice (sql.py's ordered_sql) and sqlglot wrote the ARRAY_AGG again for its
    NULL filter, so 5 nested levels took minutes to translate."""
    import time
    table = "(SELECT parse_json(x) v FROM VALUES ('{\"a\":1,\"b\":2}'), ('{\"a\":0,\"b\":5}') AS t(x))"
    inner = "v:a"
    for _ in range(8):
        inner = f"(SELECT ARRAY_AGG(v:b) WITHIN GROUP (ORDER BY {inner})[0] FROM {table})"
    start = time.process_time()
    translation = sf.translate(f"SELECT {inner}")
    assert time.process_time() - start < 5
    assert translation.runnable and len(translation.duckdb_sql) < 20_000
    assert duckdb.connect().execute(translation.duckdb_sql).fetchall() == [("2",)]


def test_an_aggregate_inside_an_aggregate_is_refused_by_name_at_once():
    """ARRAY_AGG(ARRAY_AGG(...)) nested 12 deep: Snowflake refuses an aggregate inside another, and rewriting
    each level copied the one inside, so it took a minute and wrote megabytes before it was refused."""
    import time
    inner = "x"
    for _ in range(12):
        inner = f"ARRAY_AGG({inner}) WITHIN GROUP (ORDER BY x)"
    start = time.process_time()
    translation = sf.translate(f"SELECT {inner} FROM (SELECT parse_json('1') x)")
    assert time.process_time() - start < 2
    assert not translation.runnable
    note = translation.statements[0].notes[0]
    assert note.id == "SFX-000" and "ARRAY_AGG inside ARRAY_AGG" in note.reason


@pytest.mark.parametrize("code", [
    "SELECT SUM(SUM(n)) OVER () FROM (SELECT 1 n) GROUP BY n",
    "SELECT ARRAY_AGG(m) FROM (SELECT MAX(n) m FROM (SELECT 1 n))",
    "SELECT MAX(n) FROM (SELECT 1 n) HAVING COUNT(*) > (SELECT COUNT(*) FROM (SELECT 1 n))",
])
def test_an_aggregate_over_a_window_or_in_a_subquery_still_runs(code):
    assert sf.translate(code).runnable


def test_array_agg_of_a_subquery_nest_is_written_once_per_level():
    """ARRAY_AGG's NULL filter wrote its value twice, so a value holding a subquery with the next ARRAY_AGG
    doubled per level: 14 levels wrote over a megabyte. NULLs are now taken out of the list afterwards."""
    import time
    table = "(SELECT parse_json(x) v FROM VALUES ('1'), ('2') AS t(x))"
    inner = "v"
    for _ in range(14):
        inner = f"(SELECT ARRAY_AGG({inner}) WITHIN GROUP (ORDER BY v) FROM {table})"
    start = time.process_time()
    translation = sf.translate(f"SELECT {inner}")
    assert time.process_time() - start < 5
    assert translation.runnable and len(translation.duckdb_sql) < 40_000


def test_array_agg_leaves_out_nulls_and_gives_an_empty_array_for_only_nulls():
    assert _value("SELECT ARRAY_AGG(x) WITHIN GROUP (ORDER BY x DESC) FROM VALUES (1), (NULL), (3) AS t(x)") \
        == _value("SELECT ARRAY_CONSTRUCT(3, 1)")
    assert _value("SELECT ARRAY_AGG(x) FROM VALUES (NULL), (NULL) AS t(x)") == _value("SELECT ARRAY_CONSTRUCT()")


@pytest.mark.parametrize("code", [
    "SELECT ARRAY_AGG(x) FROM VALUES (1), (2) AS t(x) WHERE x > 5",
    "SELECT ARRAY_AGG(1) FROM VALUES (1), (2) AS t(x) WHERE x > 5",
    "SELECT ARRAY_AGG(x) WITHIN GROUP (ORDER BY x) FROM VALUES (1), (2) AS t(x) WHERE x > 5",
    "SELECT ARRAY_AGG(DISTINCT x) FROM VALUES (1), (2) AS t(x) WHERE x > 5",
    "SELECT ARRAY_AGG(PARSE_JSON(x):a) FROM VALUES ('{\"a\":1}') AS t(x) WHERE false",
])
def test_array_agg_of_no_rows_is_an_empty_array(code):
    """WR-340: Snowflake's ARRAY_AGG of no rows is an empty array; DuckDB's array_agg gave NULL."""
    assert _value(code) == _value("SELECT ARRAY_CONSTRUCT()")


def test_array_agg_over_an_empty_window_frame_is_an_empty_array():
    code = "SELECT ARRAY_AGG(x) OVER (ORDER BY x ROWS BETWEEN 5 PRECEDING AND 4 PRECEDING) FROM VALUES (1), (2) AS t(x)"
    assert _value(code) == _value("SELECT ARRAY_CONSTRUCT() UNION ALL SELECT ARRAY_CONSTRUCT()")


# WR-337: FLATTEN's VALUE is a VARIANT, as Snowflake documents ("VALUE: The value of the element of the flattened
# array/object"); json_each's value column wasn't typed, so MAX and ORDER BY of it went by the JSON text
F = "TABLE(FLATTEN(INPUT => PARSE_JSON('[10, 9, 100]'))) f"


@pytest.mark.parametrize("code, want", [
    (f"SELECT max(f.value)::int FROM {F}", [(100,)]),
    (f"SELECT min(f.value)::int FROM {F}", [(9,)]),
    ("SELECT max(value)::int FROM TABLE(FLATTEN(INPUT => PARSE_JSON('[10, 9, 100]')))", [(100,)]),
    (f"SELECT f.value::int FROM {F} ORDER BY f.value", [(9,), (10,), (100,)]),
    (f"SELECT f.value::int FROM {F} WHERE f.value > 9 ORDER BY 1", [(10,), (100,)]),
    ("SELECT f.value::int FROM (SELECT PARSE_JSON('[3, 1]') v) t, LATERAL FLATTEN(input => t.v) f ORDER BY f.value",
     [(1,), (3,)]),
    ("SELECT f.value::string FROM TABLE(FLATTEN(INPUT => PARSE_JSON('[\"a\"]'))) f", [("a",)]),
])
def test_flatten_value_is_a_variant(code, want):
    assert _value(code) == want


def test_max_of_flatten_values_of_different_types_stops_by_name():
    with pytest.raises(duckdb.Error, match="SFN-086"):
        _value("SELECT max(f.value) FROM TABLE(FLATTEN(INPUT => PARSE_JSON('[1, \"a\"]'))) f")
