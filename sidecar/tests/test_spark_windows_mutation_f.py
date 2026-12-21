"""Mutation batch 874 (docs/quality/mutation/batch-874.md): spark_windows.py on the lines #4067 (WR-1060) changed.
``is_aggregate`` reads a call sqlglot doesn't know as an aggregate only when DuckDB names it one, so a rewrite that
holds other such calls next to its aggregate (bitmap_construct_agg's text conversion around BITSTRING_AGG) puts
OVER on the aggregate alone."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture(scope="module", params=["spark", "databricks"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        assert result.status == "ok", output
        return output.get("rows")

    yield run
    session.close()


def test_bitmap_construct_agg_over_a_window(run):
    # Spark 3.5.3: values 1 and 2 set two bits in group a, 5 sets one in group b
    assert run("SELECT id, bitmap_count(bitmap_construct_agg(i) OVER (PARTITION BY g)) FROM VALUES (1, 'a', 1), "
               "(2, 'a', 2), (3, 'b', 5) AS t(id, g, i) ORDER BY id") == [[1, 2], [2, 2], [3, 1]]
