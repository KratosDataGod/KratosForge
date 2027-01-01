"""WR-1033: JSON_MODIFY on the local engine gives the answers Microsoft Learn's pages show.

Microsoft Learn's JSON_MODIFY page (read 2026-12-27) lists Warehouse in Microsoft Fabric, and Fabric's "JSON functions
in Fabric Data Warehouse" page prints its answers as compact text. No Fabric Warehouse was called. The cases named
"docs example" are those pages' examples; the rest follow the page's lax and strict table and STRING_ESCAPE's escape
table. Every query reads only its own values, so tests/tsql_coverage.py can run each check on its own.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata.tsql_json_modify import escaped, modify

_INFO = '{"name":"John","skills":["C#","SQL"]}'

# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("JSON_MODIFY updates a nested value (docs example)",
     """SELECT JSON_MODIFY('{"location":{"lat":40.78,"lon":-73.9654}}', '$.location.lat', 40.7829)""",
     '{"location":{"lat":40.7829,"lon":-73.9654}}'),
    ("JSON_MODIFY deletes with NULL in lax mode (docs example)",
     """SELECT JSON_MODIFY('{"name":"Central Park","tags":["park","outdoor"]}', '$.tags', NULL)""",
     '{"name":"Central Park"}'),
    ("JSON_MODIFY append (docs example)", """SELECT JSON_MODIFY('{"tags":["park"]}', 'append $.tags', 'outdoor')""",
     '{"tags":["park","outdoor"]}'),
    ("JSON_MODIFY strict NULL writes null (docs example)",
     """SELECT JSON_MODIFY('{"tags":["park","outdoor"]}', 'strict $.tags', NULL)""", '{"tags":null}'),
    ("JSON_MODIFY adds JSON_QUERY's JSON as JSON (docs example)",
     """SELECT JSON_MODIFY('{"name":"Central Park"}', '$.tags', JSON_QUERY('["park","outdoor"]'))""",
     '{"name":"Central Park","tags":["park","outdoor"]}'),
    ("JSON_MODIFY three updates in one (docs example)",
     (f"SELECT JSON_MODIFY(JSON_MODIFY(JSON_MODIFY('{_INFO}', '$.name', 'Mike'), '$.surname', 'Smith'), "
      "'append $.skills', 'Azure')"), '{"name":"Mike","skills":["C#","SQL","Azure"],"surname":"Smith"}'),
    ("JSON_MODIFY escapes text that looks like JSON (docs example)",
     f"""SELECT JSON_MODIFY('{_INFO}', '$.skills', '["C#","T-SQL","Azure"]')""",
     '{"name":"John","skills":"[\\"C#\\",\\"T-SQL\\",\\"Azure\\"]"}'),
    ("JSON_MODIFY renames a key (docs example)",
     ("""SELECT JSON_MODIFY(JSON_MODIFY('{"price":49.99}', '$.Price', CAST(JSON_VALUE('{"price":49.99}', '$.price') """
      """AS NUMERIC(4, 2))), '$.price', NULL)"""), '{"Price":49.99}'),
    ("JSON_MODIFY increments a value (docs example)",
     ("""SELECT JSON_MODIFY('{"click_count":173}', '$.click_count', CAST(JSON_VALUE('{"click_count":173}', """
      """'$.click_count') AS INT) + 1)"""), '{"click_count":174}'),
    ("JSON_MODIFY lax NULL on a missing property changes nothing",
     """SELECT JSON_MODIFY('{"a":1}', '$.b', NULL)""", '{"a":1}'),
    ("JSON_MODIFY of a NULL document is NULL", "SELECT JSON_MODIFY(NULL, '$.a', 1)", None),
    ("JSON_MODIFY keeps the rest of the text as written",
     """SELECT JSON_MODIFY('{"a": 1.50, "b": "x\\/y"}', '$.b', 'z')""", '{"a": 1.50, "b": "z"}'),
    ("JSON_MODIFY escapes a slash and a quote in text",
     """SELECT JSON_MODIFY('{"a":1}', '$.a', 'x/y"z')""", '{"a":"x\\/y\\"z"}'),
    ("JSON_MODIFY of an array element", "SELECT JSON_MODIFY('[1,2,3]', '$[1]', 5)", "[1,5,3]"),
    ("JSON_MODIFY of a quoted key", """SELECT JSON_MODIFY('{"a b":1}', '$."a b"', 2)""", '{"a b":2}'),
    ("JSON_MODIFY on a column", """SELECT JSON_MODIFY(j, '$.a', 'x') FROM (VALUES ('{"a":1}')) v(j)""", '{"a":"x"}'),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("json_modify") / "app" / "local-data")
    yield local.engine(local.create("JsonModify")["id"])
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_answer(engine, sql, want):
    assert first(engine, sql) == want


def test_an_update_writes_a_json_column(engine):
    """Learn's example F: UPDATE ... SET jsonCol = JSON_MODIFY(jsonCol, ...)."""
    engine.execute("CREATE TABLE dbo.employee (id INT, info VARCHAR(200))", dialect="tsql")
    try:
        engine.execute("""INSERT INTO dbo.employee VALUES (17, '{"info":{"address":{"town":"Paris"}}}'), """
                       """(18, '{"info":{"address":{"town":"Rome"}}}')""", dialect="tsql")
        engine.execute("UPDATE dbo.employee SET info = JSON_MODIFY(info, '$.info.address.town', 'London') "
                       "WHERE id = 17", dialect="tsql")
        rows = engine.execute("SELECT info FROM dbo.employee ORDER BY id", dialect="tsql")["rows"]
        assert rows == [['{"info":{"address":{"town":"London"}}}'], ['{"info":{"address":{"town":"Rome"}}}']]
    finally:
        engine.execute("DROP TABLE dbo.employee", dialect="tsql")


@pytest.mark.parametrize("sql, message", [
    ("""SELECT JSON_MODIFY('{"a":1}', 'strict $.b', 1)""", "Property cannot be found on the specified JSON path."),
    ("""SELECT JSON_MODIFY('{"a":1}', 'strict $.b', NULL)""", "Property cannot be found on the specified JSON path."),
    ("SELECT JSON_MODIFY('{bad', '$.a', 1)",
     "JSON text is not properly formatted. Unexpected character 'b' is found at position 1."),
    ("""SELECT JSON_MODIFY('{"a":1} x', '$.a', 1)""", "JSON text is not properly formatted"),
])
def test_tsqls_errors(engine, sql, message):
    with pytest.raises(Exception, match="^" + message.replace(".", r"\.").replace("(", r"\(")) as caught:
        engine.execute(sql, dialect="tsql")
    assert "Python" not in str(caught.value)


@pytest.mark.parametrize("sql, message", [
    ("SELECT JSON_MODIFY(j, p, 1) FROM (VALUES ('{}', '$.a')) v(j, p)", "JSON_MODIFY's path isn't mapped yet"),
    ("SELECT JSON_MODIFY(j, '$.a', x) FROM (VALUES ('{}', 1)) v(j, x)", "JSON_MODIFY's new value isn't mapped yet"),
    ("SELECT JSON_MODIFY('{}', '$.a', 1.5E0)", "JSON_MODIFY's new value isn't mapped yet"),
    ("SELECT JSON_MODIFY('{}', '$.a', CAST(1 AS BIT))", "JSON_MODIFY's new value isn't mapped yet"),
    ("SELECT JSON_MODIFY('{}', '$.a', CAST(1.5 AS DECIMAL(4, 1)) + 1)", "JSON_MODIFY's new value isn't mapped yet"),
    ("SELECT JSON_MODIFY('{}', 'nope', 1)", "JSON path is not properly formatted"),
    ("""SELECT JSON_MODIFY('{"a":[1]}', '$.a[*]', 1)""", "JSON path is not properly formatted"),
])
def test_what_isnt_carried_is_refused_before_it_runs(engine, sql, message):
    with pytest.raises(ValueError, match=message.replace("'", "'").replace(".", r"\.")):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, what", [
    ("""SELECT JSON_MODIFY('{"a": 1}', '$.b', 1)""", "adding a property to an object with spaces"),
    ("""SELECT JSON_MODIFY('{"a": 1, "b": 2}', '$.b', NULL)""", "deleting a property from an object with spaces"),
    ("""SELECT JSON_MODIFY('{"a":[1, 2]}', 'append $.a', 3)""", "appending to an array with spaces"),
    ("""SELECT JSON_MODIFY('{"a":1}', 'append $.a', 3)""", "appending to a property that isn't an array"),
    ("""SELECT JSON_MODIFY('{"a":[1]}', 'append $.a', NULL)""", "appending NULL"),
    ("""SELECT JSON_MODIFY('{"a":1}', '$.x.y', 1)""", "of a property whose parent object doesn't exist"),
    ("SELECT JSON_MODIFY('[1]', '$[3]', 1)", "adding an array element by its index"),
    ("SELECT JSON_MODIFY('[1]', '$[0]', NULL)", "deleting an array element with NULL"),
    ("""SELECT JSON_MODIFY('{"a":1}', '$', 'x')""", r"of the whole document \(\$\)"),
])
def test_what_a_warehouse_doesnt_document_is_refused_as_it_runs(engine, sql, what):
    with pytest.raises(Exception, match=f"JSON_MODIFY {what}.* isn't mapped yet") as caught:
        engine.execute(sql, dialect="tsql")
    assert "Python" not in str(caught.value)


def test_an_update_of_a_value_keeps_spaces():
    assert modify('{ "a" : 1 ,\n "b": [ 1, 2 ] }', "$.b", "x", "text") == '{ "a" : 1 ,\n "b": "x" }'


def test_text_is_escaped_as_string_escape_escapes_it():
    """STRING_ESCAPE's table: quote, backslash, slash, the named control characters, and \\u00XX for the rest."""
    assert escaped('"\\/\b\f\n\r\t\x00\x1f') == '"\\"\\\\\\/\\b\\f\\n\\r\\t\\u0000\\u001f"'
    assert escaped("é😀") == '"é😀"'


def test_a_key_with_an_escape_is_found_by_its_text():
    assert modify('{"a\\/b":1}', '$."a/b"', "2", "number") == '{"a\\/b":2}'


def test_the_first_of_two_same_keys_is_changed():
    assert modify('{"a":1,"a":2}', "$.a", "3", "number") == '{"a":3,"a":2}'


def test_nested_calls_grow_linearly():
    """Each JSON_MODIFY reads its arguments once, so the SQL grows by a fixed amount for each level."""
    from fabric_desktop.localdata.tsql import translate
    sizes = []
    for depth in (1, 2, 4, 8):
        sql = "'{}'"
        for level in range(depth):
            sql = f"JSON_MODIFY({sql}, '$.k{level}', 1)"
        sizes.append(len(translate(f"SELECT {sql}", {})[0][0]))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert steps[1] <= 2 * steps[0] + 8 and steps[2] <= 4 * steps[0] + 16


# The function is registered by keep_try_cast, the hook every engine connection runs, so the Academy's SQL
# lab and the parity harness have it too, not only the app's engine.
def _modified(con):
    from fabric_desktop.localdata import tsql
    sql = tsql.translate("SELECT JSON_MODIFY('{\"a\":1}', '$.a', 2)", {})[0][0]
    return con.execute(sql).fetchone()[0]


def test_keep_try_cast_gives_a_connection_json_modify_once():
    import duckdb

    from fabric_desktop.duckdb_rows import keep_try_cast
    con = keep_try_cast(keep_try_cast(duckdb.connect()))  # twice: the second is a no-op, not an error
    assert _modified(con) == '{"a":2}'


def test_the_academy_sql_lab_has_json_modify():
    from fabric_desktop.academy import sqlprojlab
    assert _modified(sqlprojlab._connect()) == '{"a":2}'


def test_the_parity_harness_has_json_modify():
    from fabric_desktop import parity_harness
    case = {"dataset": {"table": "t", "columns": [["j", "string"]], "rows": [['{"a":1}']]},
            "dialects": {"tsql": {"statement": "SELECT JSON_MODIFY(j, '$.a', 2) AS j FROM t"}}}
    outcome, table = parity_harness._on_tsql(case)
    assert outcome == "ok", table
    assert table.column("j").to_pylist() == ['{"a":2}']


def test_spaces_around_the_path_are_read_in_linear_time():
    import time
    assert modify('{"a":1}', "  lax $.a  ", "2", "number") == '{"a":2}'
    began = time.perf_counter()
    with pytest.raises(ValueError, match="JSON path is not properly formatted"):
        modify('{"a":1}', "$" + " " * 200_000 + "x", "2", "number")  # quadratic backtracking took minutes here
    assert time.perf_counter() - began < 2


def test_json_nested_too_deeply_gives_t_sqls_words_not_pythons(engine):
    deep = "[" * 50_000
    with pytest.raises(ValueError, match="^JSON text is not properly formatted") as caught:
        modify(deep, "$.a", "1", "number")
    assert "RecursionError" not in str(caught.value)
    with pytest.raises(Exception, match="JSON text is not properly formatted") as caught:
        engine.execute(f"SELECT JSON_MODIFY('{deep}', '$.a', 1)", dialect="tsql")
    assert "RecursionError" not in str(caught.value) and ".py" not in str(caught.value)
