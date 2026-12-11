"""WR-793: PARSE and TRY_PARSE read whole-number text with zeros after the decimal separator into an integer type,
as Fabric Warehouse does: TRY_PARSE('12.0' AS int) is 12 (checked by the coordinator 12-07). Other decimals for an
integer type ('12.5', '12.') stay refused by name: .NET may round or refuse them.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("parse") / "app" / "local-data")
    return local.engine(local.create("Parse")["id"])


def one(engine, sql):
    return engine.execute(f"SELECT {sql} AS v", dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql, want", [
    ("TRY_PARSE('12.0' AS int)", 12),
    ("PARSE('12.0' AS int)", 12),
    ("TRY_PARSE('12.000' AS bigint)", 12),
    ("TRY_PARSE('-1,234.00' AS bigint)", -1234),
    ("TRY_PARSE('+7.0' AS smallint)", 7),
    ("TRY_PARSE(' 12.0 ' AS tinyint)", 12),
    ("TRY_PARSE('-0.0' AS int)", 0),
    ("TRY_PARSE('12,0' AS int USING 'de-DE')", 12),
    ("TRY_PARSE('1.234,00' AS int USING 'de-DE')", 1234),
    ("TRY_PARSE('12.000' AS int USING 'de-DE')", 12000),  # '.' groups thousands in de-DE
    ("TRY_PARSE('99999999999.0' AS int)", None),  # too big: NULL, as before
    ("TRY_PARSE('300.0' AS tinyint)", None),
    ("TRY_PARSE('12' AS int)", 12),
])
def test_whole_number_text_with_zero_decimals(engine, sql, want):
    assert one(engine, sql) == want


def test_a_column_of_text(engine):
    r = engine.execute("SELECT TRY_PARSE(t AS int) AS v FROM (VALUES (1, '12.0'), (2, '5'), (3, NULL), (4, 'x')) "
                       "s(id, t) ORDER BY id", dialect="tsql")
    assert r["rows"] == [[12], [5], [None], [None]]


def test_parse_of_text_too_big_is_tsqls_error(engine):
    with pytest.raises(Exception, match="99999999999"):
        one(engine, "PARSE('99999999999.0' AS int)")


@pytest.mark.parametrize("sql", ["TRY_PARSE('12.5' AS INT)", "TRY_PARSE('12.' AS INT)", "PARSE('12.01' AS INT)",
                                 "TRY_PARSE('.0' AS INT)", "TRY_PARSE('12.0' AS INT USING 'de-DE')"])
def test_other_decimals_for_an_integer_stay_refused(engine, sql):
    with pytest.raises(Exception) as caught:
        one(engine, sql)
    assert "on the local engine" in str(caught.value), str(caught.value)
