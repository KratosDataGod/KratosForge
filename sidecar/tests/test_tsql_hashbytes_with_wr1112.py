"""#4116 (HASHBYTES, WR-1032) and #4120 (WR-1111 binary CONVERT, WR-1112 CHAR(n) padding) together: a CHAR(n) column
is hashed padded, as a warehouse holds it, and the hash converts to hex text with styles 1 and 2."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("hash1112") / "app" / "local-data")
    e = local.engine(local.create("Hashes")["id"])
    e.execute("CREATE TABLE dbo.t (c CHAR(5), s VARCHAR(10))", dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES ('ab', 'abc')", dialect="tsql")
    yield e
    local.close_all()


def one(engine, sql):
    [[value]] = [list(r) for r in engine.execute(sql, dialect="tsql")["rows"]]
    return value


def test_a_char_column_is_hashed_padded(engine):
    assert one(engine, "SELECT CASE WHEN HASHBYTES('MD5', c) = HASHBYTES('MD5', 'ab   ') THEN 1 ELSE 0 END FROM dbo.t") == 1


SHA2_256_OF_ABC = "BA7816BF8F01CFEA414140DE5DAE2223B00361A396177A9CB410FF61F20015AD"  # pragma: allowlist secret


@pytest.mark.parametrize("style, want", [(2, SHA2_256_OF_ABC), (1, "0x" + SHA2_256_OF_ABC)])
def test_a_hash_converts_to_hex_text(engine, style, want):
    assert one(engine, f"SELECT CONVERT(VARCHAR(66), HASHBYTES('SHA2_256', s), {style}) FROM dbo.t") == want


def test_a_hash_cast_to_a_sized_varbinary_is_refused_by_name(engine):
    with pytest.raises(ValueError, match="This T-SQL can't be run on the local engine"):
        engine.execute("SELECT CAST(HASHBYTES('MD5', 'abc') AS VARBINARY(4))", dialect="tsql")
