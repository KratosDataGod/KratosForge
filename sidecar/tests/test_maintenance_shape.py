"""maintenance._shape: a table's row count and column fingerprint from its Delta log (OE-012)."""

from __future__ import annotations

import json
import types

import deltalake
import polars as pl

from fabric_desktop import maintenance


class _Actions:
    def __init__(self, **cols):
        self.cols = cols
        self.column_names = list(cols)
        self.num_rows = len(next(iter(cols.values()))) if cols else 0

    def column(self, name):
        return types.SimpleNamespace(to_pylist=lambda: self.cols[name])


def _table(*fields, features=None):
    schema = json.dumps({"type": "struct", "fields": [{"name": n, "type": t, "nullable": True, "metadata": {}}
                                                      for n, t in fields]})
    return types.SimpleNamespace(schema=lambda: types.SimpleNamespace(to_json=lambda: schema),
                                 protocol=lambda: types.SimpleNamespace(reader_features=features))


T = _table(("id", "long"), ("Name", "string"))


def test_rows_add_up_each_files_count_and_an_empty_table_has_none():
    assert maintenance._shape(T, _Actions(num_records=[3, 4]))[0] == 7
    assert maintenance._shape(T, _Actions())[0] == 0


def test_a_file_without_a_count_or_without_the_column_gives_no_count():
    assert maintenance._shape(T, _Actions(num_records=[3, None]))[0] is None
    assert maintenance._shape(T, _Actions(size_bytes=[1]))[0] is None


def test_a_table_that_allows_deletion_vectors_gives_no_count():
    dv = _table(("id", "long"), features=["deletionVectors"])
    assert maintenance._shape(dv, _Actions(num_records=[3, 4]))[0] is None
    assert maintenance._shape(_table(("id", "long"), features=["columnMapping"]), _Actions(num_records=[3]))[0] == 3
    unreadable = types.SimpleNamespace(schema=T.schema, protocol=lambda: 1 / 0)
    assert maintenance._shape(unreadable, _Actions(num_records=[3]))[0] is None


def test_a_real_table_with_deletion_vectors_in_its_protocol_gives_no_count(tmp_path):
    deltalake.write_deltalake(str(tmp_path), pl.DataFrame({"a": [1, 2, 3]}).to_arrow())
    assert maintenance.health(str(tmp_path), local=True)["rows"] == 3
    log = tmp_path / "_delta_log"
    (log / "00000000000000000001.json").write_text(json.dumps({"protocol": {
        "minReaderVersion": 3, "minWriterVersion": 7, "readerFeatures": ["deletionVectors"],
        "writerFeatures": ["deletionVectors"]}}) + "\n" + json.dumps({"commitInfo": {"timestamp": 1,
                                                                                    "operation": "SET TBLPROPERTIES"}}) + "\n")
    h = maintenance.health(str(tmp_path), local=True)
    assert h["rows"] is None and h["schema_fp"]


def test_the_fingerprint_ignores_column_order_and_case_but_not_types():
    a = maintenance._shape(T, _Actions())
    b = maintenance._shape(_table(("name", "string"), ("ID", "long")), _Actions())
    c = maintenance._shape(_table(("id", "string"), ("Name", "string")), _Actions())
    assert a[1] == b[1] != c[1] and a[2] == 2


def test_a_schema_that_cant_be_read_gives_no_fingerprint():
    broken = types.SimpleNamespace(schema=lambda: types.SimpleNamespace(to_json=lambda: "not json"),
                                   protocol=lambda: types.SimpleNamespace(reader_features=None))
    assert maintenance._shape(broken, _Actions(num_records=[1])) == (1, None, None)
