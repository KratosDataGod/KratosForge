"""WR-1111: CAST and CONVERT to and from binary(n) and varbinary(n) give T-SQL's answers on the local engine, or stop
by name. Before, every CAST to VARBINARY(n) stopped with DuckDB's "Type 'BLOB' does not take any type parameters",
CONVERT(VARCHAR, b, 1) with a strftime error, and binary to an int with "Unimplemented type for cast".

The answers are Microsoft Learn's: cast-and-convert-transact-sql (Binary styles, and example H) and
binary-and-varbinary-transact-sql (Convert binary and varbinary data, 123456 as binary(4) and binary(2)). Each binary
answer is read back as text with style 1, which is itself one of the checks."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata import tsql


@pytest.fixture
def engine(tmp_path):
    data = LocalData(tmp_path / "local-data")
    e = data.engine(data.create("Binary")["id"])
    e.execute("CREATE TABLE dbo.t (id INT, name VARCHAR(10), b VARBINARY(8))", dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES (1, 'Name', 0x4E616D65), (2, NULL, NULL)", dialect="tsql")
    yield e
    data.close_all()


def _one(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


def _hex(engine, value_sql):
    return _one(engine, f"SELECT CONVERT(VARCHAR(MAX), {value_sql}, 1)")


def _error(engine, sql):
    with pytest.raises(Exception) as said:
        engine.execute(sql, dialect="tsql")
    return str(said.value)


# (value as T-SQL, its bytes as CONVERT style 1 writes them)
TO_BINARY = [
    ("CONVERT(BINARY(8), 'Name', 0)", "0x4E616D6500000000"),  # Learn example H: padded with zero bytes
    ("CONVERT(BINARY(4), '0x4E616D65', 1)", "0x4E616D65"),
    ("CONVERT(BINARY(4), '4E616D65', 2)", "0x4E616D65"),
    ("CONVERT(VARBINARY(10), '4e616d65', 2)", "0x4E616D65"),  # lower-case digits are hex digits too
    ("CONVERT(VARBINARY(2), '0x4E616D65', 1)", "0x4E61"),  # right truncated
    ("CAST('abc' AS VARBINARY(3))", "0x616263"),
    ("CAST('abcdef' AS VARBINARY(2))", "0x6162"),
    ("CAST('abcdef' AS BINARY(2))", "0x6162"),
    ("CAST('abc' AS VARBINARY(MAX))", "0x616263"),
    ("CAST('abc' AS VARBINARY)", "0x616263"),
    ("CAST('" + "a" * 40 + "' AS VARBINARY)", "0x" + "61" * 30),  # with no length, 30 bytes
    ("CAST('é' AS VARBINARY(4))", "0xC3A9"),  # a warehouse's varchar is UTF-8
    ("CAST(0x41 AS BINARY(3))", "0x410000"),
    ("CAST(0x41424344 AS VARBINARY(2))", "0x4142"),
    ("CAST(123456 AS BINARY(4))", "0x0001E240"),  # Learn's binary and varbinary page
    ("CAST(123456 AS BINARY(2))", "0xE240"),  # the leading bytes are cut
    ("CAST(123456 AS BINARY(6))", "0x00000001E240"),  # padded on the left
    ("CAST(123456 AS VARBINARY(8))", "0x0001E240"),  # varbinary is not padded
    ("CAST(-1 AS VARBINARY(4))", "0xFFFFFFFF"),
    ("CAST(CAST(-5 AS SMALLINT) AS VARBINARY(2))", "0xFFFB"),
    ("CAST(CAST(200 AS TINYINT) AS VARBINARY)", "0xC8"),
    ("CAST(CAST(-5 AS BIGINT) AS VARBINARY(8))", "0xFFFFFFFFFFFFFFFB"),
]


@pytest.mark.parametrize("value, written", TO_BINARY, ids=[v for v, _ in TO_BINARY])
def test_a_value_converted_to_binary_has_t_sqls_bytes(engine, value, written):
    assert _hex(engine, value) == written


# (T-SQL, the text it gives)
TO_TEXT = [
    ("SELECT CONVERT(CHAR(8), 0x4E616d65, 0)", "Name    "),  # Learn example H
    ("SELECT CONVERT(CHAR(8), 0x4E616d65, 1)", "0x4E616D"),  # 0x forces the cut
    ("SELECT CONVERT(CHAR(8), 0x4E616d65, 2)", "4E616D65"),
    ("SELECT CONVERT(VARCHAR(20), 0x4E616d65)", "Name"),
    ("SELECT CAST(0x4E616d65 AS VARCHAR(2))", "Na"),
    ("SELECT CONVERT(VARCHAR(20), b, 2) FROM dbo.t WHERE id = 1", "4E616D65"),
    ("SELECT CONVERT(CHAR(10), 0x4E61, 2)", "4E61      "),
    ("SELECT CAST(CAST('abc' AS VARBINARY(2)) AS VARCHAR(5))", "ab"),
]


@pytest.mark.parametrize("sql, text", TO_TEXT, ids=[s for s, _ in TO_TEXT])
def test_binary_converted_to_text_is_written_as_t_sql_writes_it(engine, sql, text):
    assert _one(engine, sql) == text


TO_INT = [
    ("SELECT CAST(0x0001E240 AS INT)", 123456),
    ("SELECT CAST(0xFFFFFFFF AS INT)", -1),
    ("SELECT CAST(0x010203040506 AS INT)", 0x03040506),  # the last 4 bytes
    ("SELECT CAST(0x0102 AS INT)", 258),  # fewer bytes: zeros in front
    ("SELECT CAST(0xFF AS TINYINT)", 255),  # a tinyint has no sign
    ("SELECT CAST(0x8000 AS SMALLINT)", -32768),
    ("SELECT CAST(0x8000000000000000 AS BIGINT)", -(2 ** 63)),
    ("SELECT CAST(CAST(-123456 AS VARBINARY(4)) AS INT)", -123456),  # the round trip Learn guarantees
    ("SELECT CAST(b AS INT) FROM dbo.t WHERE id = 1", 0x4E616D65),
]


@pytest.mark.parametrize("sql, number", TO_INT, ids=[s for s, _ in TO_INT])
def test_binary_converted_to_an_int_reads_its_last_bytes(engine, sql, number):
    assert _one(engine, sql) == number


def test_null_stays_null(engine):
    assert _one(engine, "SELECT CAST(NULL AS VARBINARY(2))") is None
    assert _one(engine, "SELECT CONVERT(VARBINARY(4), name, 2) FROM dbo.t WHERE id = 2") is None
    assert _one(engine, "SELECT CONVERT(VARCHAR(10), b, 1) FROM dbo.t WHERE id = 2") is None
    assert _one(engine, "SELECT CAST(b AS INT) FROM dbo.t WHERE id = 2") is None


@pytest.mark.parametrize("sql", [
    "SELECT CONVERT(VARBINARY(4), '0x4E6', 1)",  # an odd number of digits
    "SELECT CONVERT(VARBINARY(4), '4E616D65', 1)",  # style 1 needs 0x
    "SELECT CONVERT(VARBINARY(4), '0x4E', 2)",  # and style 2 takes none
    "SELECT CONVERT(VARBINARY(4), 'zz', 2)",
])
def test_text_that_isnt_hex_stops_as_t_sql_stops(engine, sql):
    assert _error(engine, sql) == "Msg 8114, Level 16: Error converting data type varchar to varbinary."
    assert _one(engine, sql.replace("CONVERT", "TRY_CONVERT")) is None


@pytest.mark.parametrize("sql, words", [
    ("SELECT CAST(N'é' AS VARBINARY(4))", "N'' text converted to varbinary(4) isn't carried yet"),
    ("SELECT CAST(1.5 AS VARBINARY(4))", "converting a decimal or float to varbinary(4) isn't carried yet"),
    ("SELECT CAST(0x41 AS DECIMAL(5, 2))", "converting binary to numeric(5, 2) isn't carried yet"),
    ("SELECT CAST(0x41 AS FLOAT)", "converting binary to float isn't carried yet"),
    ("SELECT CONVERT(VARCHAR(10), 0x41, 3)", "CONVERT style 3 from binary to text isn't a binary style"),
    ("SELECT CONVERT(VARBINARY(10), 'ab', 3)", "CONVERT style 3 to varbinary(10) isn't a binary style"),
])
def test_what_isnt_carried_is_refused_by_name(engine, sql, words):
    text = _error(engine, sql)
    assert text.startswith("This T-SQL can't be run on the local engine: ") and words in text, text


def _size(sql):
    return len(tsql.translate(sql))


@pytest.mark.parametrize("wrap", [
    "CONVERT(VARBINARY(MAX), CONVERT(VARCHAR(MAX), {}, 2), 2)",
    "CAST(CAST({} AS INT) AS VARBINARY(4))",
    "CONVERT(VARBINARY(MAX), '0x' + CONVERT(VARCHAR(MAX), {}, 2), 1)",
])
def test_nesting_grows_the_sql_linearly(wrap):
    sizes = []
    value = "0x4E616D65"
    for _ in range(6):
        value = wrap.format(value)
        sizes.append(_size(f"SELECT {value}"))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) <= 1.2 * min(steps), sizes


def test_nested_conversions_round_trip(engine):
    value = "0x4E616D65"
    for _ in range(4):
        value = f"CONVERT(VARBINARY(MAX), CONVERT(VARCHAR(MAX), {value}, 2), 2)"
    assert _hex(engine, value) == "0x4E616D65"


@pytest.mark.parametrize("sql, size", [
    ("SELECT DATALENGTH(CAST('abcdef' AS VARBINARY(4)))", 4),  # the bytes left after the cut
    ("SELECT DATALENGTH(CAST('ab' AS BINARY(6)))", 6),  # padded
    ("SELECT DATALENGTH(CAST(1 AS VARBINARY(8)))", 4),  # an int's 4 bytes
    ("SELECT DATALENGTH(CONVERT(VARBINARY(MAX), '0x4E61', 1))", 2),
    ("SELECT DATALENGTH(0x4E616D65)", 4),
    ("SELECT DATALENGTH(b) FROM dbo.t WHERE id = 1", 4),
])
def test_datalength_of_a_binary_value_counts_its_bytes(engine, sql, size):
    # Warehouse B's HASHBYTES work found DATALENGTH of a varbinary(n) cast refused by the size check
    assert _one(engine, sql) == size


def test_datalength_of_binary_null_is_null(engine):
    assert _one(engine, "SELECT DATALENGTH(b) FROM dbo.t WHERE id = 2") is None
