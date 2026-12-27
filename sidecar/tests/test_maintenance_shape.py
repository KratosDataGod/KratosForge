"""maintenance._shape: a table's row count and column fingerprint from its Delta log (OE-012)."""

from __future__ import annotations

import json
import types

from fabric_desktop import maintenance


class _Actions:
    def __init__(self, **cols):
        self.cols = cols
        self.column_names = list(cols)
        self.num_rows = len(next(iter(cols.values()))) if cols else 0

    def column(self, name):
        return types.SimpleNamespace(to_pylist=lambda: self.cols[name])


def _table(*fields):
    schema = json.dumps({"type": "struct", "fields": [{"name": n, "type": t, "nullable": True, "metadata": {}}
                                                      for n, t in fields]})
    return types.SimpleNamespace(schema=lambda: types.SimpleNamespace(to_json=lambda: schema))


T = _table(("id", "long"), ("Name", "string"))


def test_rows_add_up_each_files_count_and_an_empty_table_has_none():
    assert maintenance._shape(T, _Actions(num_records=[3, 4]))[0] == 7
    assert maintenance._shape(T, _Actions())[0] == 0


def test_a_file_without_a_count_or_without_the_column_gives_no_count():
    assert maintenance._shape(T, _Actions(num_records=[3, None]))[0] is None
    assert maintenance._shape(T, _Actions(size_bytes=[1]))[0] is None


def test_a_deletion_vector_on_any_file_gives_no_count():
    dv = _Actions(num_records=[3, 4], **{"deletion_vector.storage_type": [None, "u"],
                                         "deletion_vector.cardinality": [None, 2]})
    assert maintenance._shape(T, dv)[0] is None
    clean = _Actions(num_records=[3, 4], **{"deletion_vector.storage_type": [None, None]})
    assert maintenance._shape(T, clean)[0] == 7


def test_the_fingerprint_ignores_column_order_and_case_but_not_types():
    a = maintenance._shape(T, _Actions())
    b = maintenance._shape(_table(("name", "string"), ("ID", "long")), _Actions())
    c = maintenance._shape(_table(("id", "string"), ("Name", "string")), _Actions())
    assert a[1] == b[1] != c[1] and a[2] == 2


def test_a_schema_that_cant_be_read_gives_no_fingerprint():
    broken = types.SimpleNamespace(schema=lambda: types.SimpleNamespace(to_json=lambda: "not json"))
    assert maintenance._shape(broken, _Actions(num_records=[1])) == (1, None, None)
