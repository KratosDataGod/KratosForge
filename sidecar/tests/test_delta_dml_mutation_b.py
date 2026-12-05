"""MERGE, UPDATE and DELETE paths that the batch 557 re-score showed no test checked: a parsed statement is
neither schema-evolving nor T-SQL until its caller says so, and whether a change needs the one-match check is a
plain True or False."""

from __future__ import annotations

import pyarrow as pa
from deltalake import DeltaTable, write_deltalake

from fabric_desktop import delta_dml as D


def test_a_parsed_statement_doesnt_evolve_the_schema_or_read_as_t_sql():
    for sql in ("MERGE INTO t USING s ON t.id = s.id WHEN NOT MATCHED THEN INSERT *",
                "UPDATE t SET a = 1", "DELETE FROM t WHERE a = 1"):
        change = D.parse(sql)
        assert change.schema_evolution is False and change.tsql is False


def test_insert_star_keeps_the_tables_columns_unless_the_schema_evolves(tmp_path):
    for evolve, want in ((False, ["id", "spend"]), (True, ["id", "spend", "note"])):
        path = tmp_path / f"c{evolve}"
        write_deltalake(str(path), pa.table({"id": [1, 2], "spend": [1.0, 2.0]}))
        change = D.parse("MERGE INTO c t USING s ON t.id = s.id WHEN NOT MATCHED THEN INSERT *")
        change.schema_evolution = evolve
        out = D.apply(change, DeltaTable(str(path)), pa.table({"id": [3], "spend": [3.0], "note": ["x"]}),
                      ["id", "spend", "note"])
        assert out["rows_inserted"] == 1
        assert [f.name for f in DeltaTable(str(path)).schema().fields] == want


def test_needing_one_match_is_true_or_false():
    assert D.needs_one_match(D.parse("UPDATE t SET a = 1")) is False
    assert D.needs_one_match(D.parse("MERGE INTO t USING s ON t.id = s.id WHEN NOT MATCHED THEN INSERT *")) is False
    assert D.needs_one_match(D.parse("MERGE INTO t USING s ON t.id = s.id WHEN MATCHED THEN DELETE")) is False
    assert D.needs_one_match(D.parse("MERGE INTO t USING s ON t.id = s.id WHEN MATCHED THEN UPDATE SET *")) is True
