"""Databricks SQL reply checks that the batch 598 mutation run showed no test in its set pinned
(docs/quality/mutation/batch-598.md). No warehouse: the checks are called on hand-made replies."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import databricks_sql as dbsql


def _reply(total):
    return {"manifest": {"schema": {"columns": [{"name": "a", "type_name": "INT"}]}, "total_row_count": total}}


@pytest.mark.parametrize("total", [None, 0, 1, 25])
def test_a_whole_row_count_of_zero_or_more_is_read(total):
    dbsql._check_manifest(_reply(total))


@pytest.mark.parametrize("total", [-1, True, False, "2", 2.0])
def test_a_row_count_that_isnt_a_whole_number_of_zero_or_more_is_refused(total):
    with pytest.raises(dbsql.DatabricksError, match="described it in a way"):
        dbsql._check_manifest(_reply(total))


@pytest.mark.parametrize("value", [1, 1.5, True, ["x"], {"a": 1}])
def test_a_value_that_isnt_text_is_refused_by_name(value):
    manifest = {"schema": {"columns": [{"name": "a", "type_name": "STRING"}]}}
    with pytest.raises(dbsql.DatabricksError, match="isn't text"):
        dbsql.to_table(manifest, [[value]])
    with pytest.raises(dbsql.DatabricksError, match="isn't text"):
        dbsql.whole_table(manifest, [["ok"], [value]])


def test_text_and_null_values_are_kept():
    manifest = {"schema": {"columns": [{"name": "a", "type_name": "STRING"}]}}
    assert dbsql.to_table(manifest, [["x"], [None]]).column("a").to_pylist() == ["x", None]
