"""Mutation batch 860: localdata/tsql_uniques.py, a column whose tables give it only uniqueidentifier types
(WR-749, docs/quality/mutation/batch-860.md). Written as text, a uniqueidentifier is upper case in T-SQL."""

from __future__ import annotations

from fabric_desktop.localdata.tsql import translate

# One table names the type as DuckDB does, the other as T-SQL does: both are a uniqueidentifier
_COLUMNS = {"dbo": {"a": {"id": "UUID"}, "b": {"id": "UNIQUEIDENTIFIER", "n": "INTEGER"}}}


def test_a_column_typed_uuid_in_one_table_and_uniqueidentifier_in_another_is_upper_cased():
    [sql], _ = translate("SELECT CAST(a.id AS VARCHAR(36)) FROM dbo.a JOIN dbo.b ON a.id = b.id", _COLUMNS)
    assert "UPPER(" in sql.upper()


def test_a_column_typed_uniqueidentifier_alone_is_upper_cased():
    [sql], _ = translate("SELECT CAST(b.id AS VARCHAR(36)) FROM dbo.b", _COLUMNS)
    assert "UPPER(" in sql.upper()


def test_a_column_of_another_type_keeps_its_case():
    [sql], _ = translate("SELECT CAST(b.n AS VARCHAR(36)) FROM dbo.b", _COLUMNS)
    assert "UPPER(" not in sql.upper()
