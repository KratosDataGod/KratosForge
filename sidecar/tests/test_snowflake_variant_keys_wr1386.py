"""WR-1386: how GET and [...] read a VARIANT by a key or an index, as Snowflake reads it.

* GET(v, 'b.c') reads the key "b.c". sqlglot wrote the path '$.b.c', which read v:b.c (the key "c" inside "b").
  '$x', '*' and '' were a path, every key, and the whole value.
* A key from a column ('b.c', '*', '', '~', 'a/b', '2') reads that one key too. DuckDB took a bare key with a
  '$' or '/' in front as a path, '*' as every key, and '' as the whole value.
* w[w[0]] and GET(w, w[0]): the index is a VARIANT. Snowflake reads a JSON number as a position and a JSON
  string as a key. DuckDB read JSON 2 as the key "2", so the answer was NULL.
* A fraction, GET(w, 1.2), w[1.5], w[n] with n NUMBER(5,1), is rounded to a position, and v[-1] on a VARIANT
  column is NULL. DuckDB stopped on these: json_extract and VARIANT take no DECIMAL index, and v[-1] became v[0].
  a[1.5] on an ARRAY column is rounded too.
"""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf

_SETUP = """CREATE TABLE t (x VARIANT, w VARIANT, a ARRAY, n NUMBER(5,1));
INSERT INTO t SELECT PARSE_JSON('{"b.c":1,"b":{"c":2},"$x":3,"a\\\\"q":4,"*":5,"":6,"2":7,"a/b":8,"~":9}'),
PARSE_JSON('[2,"x",7,"b.c",-1,1.0]'), ARRAY_CONSTRUCT(5, 6, 7), 1.7;
CREATE TABLE k (key VARCHAR, pos INT);
INSERT INTO k SELECT column1, column2 FROM VALUES ('b.c', 1), ('$x', 2), ('*', 3), ('', 4), ('2', 5), ('a/b', 6),
('~', 7), ('zz', 8), (NULL, 9);
"""


@pytest.fixture(scope="module")
def session() -> tuple[duckdb.DuckDBPyConnection, dict]:
    con = duckdb.connect()
    snowflake_udf.register(con)
    made = sf.translate(_SETUP)
    con.execute(made.duckdb_sql)
    return con, dict(made.tables)


def _one(session, sql: str) -> object:
    con, tables = session
    translation = sf.translate(sql, tables=tables)
    assert translation.runnable, translation.first_refusal()
    rows = con.execute(translation.duckdb_sql).fetchall()
    assert len(rows) == 1
    return rows[0][0]


def _number(value: object) -> object:
    return None if value is None else str(value).strip('"')


@pytest.mark.parametrize(("key", "want"), [
    ("b.c", "1"), ("$x", "3"), ('a"q', "4"), ("*", "5"), ("", "6"), ("2", "7"), ("a/b", "8"), ("~", "9"), ("zz", None),
])
def test_get_reads_the_literal_key_as_one_key(session, key: str, want: object) -> None:
    quoted = key.replace("'", "''")
    assert _number(_one(session, f"SELECT GET(x, '{quoted}') FROM t")) == want


def test_get_path_still_reads_a_path(session) -> None:
    assert _number(_one(session, "SELECT GET_PATH(x, 'b.c') FROM t")) == "2"
    assert _number(_one(session, 'SELECT x:"b.c" FROM t')) == "1"


def test_a_key_from_a_column_reads_that_one_key(session) -> None:
    con, tables = session
    sql = "SELECT k.pos, GET(t.x, k.key), t.x[k.key] FROM t, k ORDER BY k.pos"
    translation = sf.translate(sql, tables=tables)
    rows = [(pos, _number(get), _number(bracket)) for pos, get, bracket in con.execute(translation.duckdb_sql).fetchall()]
    want = ["1", "3", "5", "6", "7", "8", "9", None, None]
    assert rows == [(pos, value, value) for pos, value in enumerate(want, start=1)]


@pytest.mark.parametrize(("sql", "want"), [
    ("w[w[0]]", "7"),  # w[0] is 2
    ("GET(w, w[0])", "7"),
    ("x[w[3]]", "1"),  # w[3] is "b.c", a key
    ("w[w[4]]", None),  # -1
    ("w[w[5]]", "x"),  # 1.0
    ("GET(x, w[0])", None),  # a position in an object
    ("GET(w, w[1])", None),  # a key in an array
    ("w[w[w[0] - 2]]", "7"),
])
def test_a_variant_index_reads_a_number_as_a_position_and_text_as_a_key(session, sql: str, want: object) -> None:
    assert _number(_one(session, f"SELECT {sql} FROM t")) == want


@pytest.mark.parametrize(("sql", "want"), [
    ("GET(w, 1.2)", "x"), ("w[1.5]", "7"), ("w[1.4]", "x"), ("w[n]", "7"), ("w[-1]", None), ("GET(w, -1)", None),
    ("a[1.5]", "7"), ("a[-1]", None),
])
def test_a_fraction_is_rounded_and_a_negative_index_is_null(session, sql: str, want: object) -> None:
    assert _number(_one(session, f"SELECT {sql} FROM t")) == want


def test_a_key_read_by_a_variant_index_stays_one_read_per_level(session) -> None:
    # The key path holds the index by name inside the LIST_TRANSFORM, so nesting grows the SQL by a fixed step
    _, tables = session
    sqls = []
    for depth in range(3, 9):
        code = "0"
        for _ in range(depth):
            code = f"w[{code}]"
        sqls.append(sf.translate(f"SELECT {code} FROM t", tables=tables).duckdb_sql)
    assert len({len(b) - len(a) for a, b in zip(sqls, sqls[1:], strict=False)}) == 1
