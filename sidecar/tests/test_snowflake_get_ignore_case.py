"""WR-331: GET_IGNORE_CASE in a Snowflake SQL cell on this PC, and REDUCE's limit on DuckDB 1.5. The page's own
examples are value checks in snowflake_sql_parity.py; these are the edges around them."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf


def _value(code):
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    return duckdb.connect().execute(translation.duckdb_sql).fetchone()[0]


@pytest.mark.parametrize("code, want", [
    ("""SELECT get_ignore_case(parse_json('{"aa":1, "aA":2, "Aa":3, "AA":4}'), 'AA')::INT""", 4),  # exact first
    ("""SELECT get_ignore_case(parse_json('{"Name":"Joe"}'), 'nAmE')::VARCHAR""", "Joe"),
    ("""SELECT get_ignore_case(parse_json('{"a/b~c":5}'), 'A/B~C')::INT""", 5),  # / and ~ in a key
    ("""SELECT get_ignore_case(parse_json('{"$x":6}'), '$X')::INT""", 6),  # not read as a path
    ("""SELECT get_ignore_case(parse_json('{"é":1}'), 'É')::INT""", 1),
    ("""SELECT get_ignore_case(get_ignore_case(parse_json('{"A":{"B":7}}'), 'a'), 'b')::INT""", 7),
    ("""SELECT get_ignore_case(parse_json('{"N":{"x":8}}'), 'n'):x::INT""", 8),
    ("""SELECT is_null_value(get_ignore_case(parse_json('{"a":null}'), 'A'))""", True),  # a JSON null stays one
    ("""SELECT get_ignore_case(parse_json('{"a":1}'), 'b')""", None),
    ("""SELECT get_ignore_case(parse_json('[1, 2]'), 'a')""", None),  # not an OBJECT
    ("""SELECT get_ignore_case(parse_json('"text"'), 'a')""", None),
    ("SELECT get_ignore_case(NULL, 'a')", None),
    ("""SELECT get_ignore_case(parse_json('{"a":1}'), NULL)""", None),
])
def test_get_ignore_case_reads_the_matching_key(code, want):
    assert _value(code) == want


def test_get_ignore_case_reads_each_row():
    code = ("SELECT listagg(get_ignore_case(parse_json(j), k)::VARCHAR, ',') WITHIN GROUP (ORDER BY n) FROM VALUES "
            """(1, '{"A":"x"}', 'a'), (2, '{"b":"y"}', 'B'), (3, '{"c":"z"}', 'd') AS t(n, j, k)""")
    assert _value(code) == "x,y"


def test_reduce_with_an_accumulator_of_another_type_stops_loudly():
    """DuckDB 1.5's LIST_REDUCE keeps its accumulator in the elements' type, so this stops with its error, where
    Snowflake gives [4, 3, 2, 1]. It never gives a wrong value."""
    if duckdb.__version__.startswith("1."):
        with pytest.raises(duckdb.Error):
            _value("SELECT reduce([1, 2, 3, 4], [], (acc, val) -> array_prepend(acc, val))")


@pytest.mark.parametrize("code, want", [
    ("""SELECT count(*) FROM (SELECT parse_json(j) v FROM VALUES ('{"h":"a"}'), ('{"h":"b"}') AS t(j)) WHERE v:h = 'a'""", 1),
    ("""SELECT count(*) FROM (SELECT parse_json('{"p":"4345"}') v) WHERE v:p = '4345'""", 1),  # not the number 4345
    ("""SELECT count(*) FROM (SELECT parse_json('{"p":4345}') v) WHERE v:p = 4345""", 1),
    ("""SELECT count(*) FROM (SELECT parse_json('{"h":"w.c"}') v) WHERE 'w.c' = v:h""", 1),
    ("""SELECT count(*) FROM (SELECT parse_json('{"h":"w.c"}') v) WHERE v:h <> 'x'""", 1),
    ("""SELECT count(*) FROM (SELECT parse_json('{"h":"é"}') v) WHERE v:h = 'é'""", 1),
])
def test_a_variant_compared_with_text_compares_its_string(code, want):
    """WR-331: DuckDB read the text as JSON, so '4345' matched no VARIANT string and 'w.c' stopped the query."""
    assert _value(code) == want


@pytest.mark.parametrize("url", ["http://h.com/?a=1&a=2", "http://h.com/?tag=x&tag=y&b=1", "http://h.com/?a=1&&b=2",
                                 "http://h.com/?a=1&", "http://h.com/?", "http://h.com/?=1"])
def test_parse_url_stops_on_a_query_snowflake_documents_no_object_for(url):
    """WR-331 review: a repeated name or an empty part stopped with DuckDB's "Map keys must be unique" or gave a ""
    key. Snowflake's page shows no object for these, so it stops by name, or gives {"error": ...} with permissive."""
    with pytest.raises(duckdb.Error, match="query of the URL repeats a name or has an empty part"):
        _value(f"SELECT parse_url('{url}')")
    assert "query of the URL" in _value(f"SELECT parse_url('{url}', 1):error::VARCHAR")


@pytest.mark.parametrize("url, want", [("http://h.com/?a=1&b=2", '{"a":"1","b":"2"}'), ("http://h.com/?a", '{"a":null}'),
                                       ("http://h.com/?a=&b=x=y", '{"a":"","b":"x=y"}'), ("http://h.com/", None)])
def test_parse_url_reads_a_plain_query(url, want):
    assert _value(f"SELECT parse_url('{url}'):parameters::VARCHAR") == want


@pytest.mark.parametrize("code, want", [
    ("""SELECT count(*) FROM (SELECT parse_json('{"h":"4345"}') v) WHERE v:h IN ('a', '4345')""", 1),
    ("""SELECT count(*) FROM (SELECT parse_json('{"h":"w.c"}') v) WHERE v:h NOT IN ('w.c')""", 0),
    ("""SELECT count(*) FROM (SELECT parse_json('{"h":4345}') v) WHERE v:h IN ('4345')""", 0),
])
def test_a_variant_in_a_list_of_text_compares_its_string(code, want):
    """WR-331 review: v:h IN ('a', 'b') read each text as JSON and stopped on 'a'."""
    assert _value(code) == want
