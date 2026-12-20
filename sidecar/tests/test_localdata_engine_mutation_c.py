"""Mutation batch 852 (docs/quality/mutation/batch-852.md), aimed at #3974 (WR-746) in localdata/engine.py: an
OSError raised while a T-SQL result streams is put in SQL Server's words only when its text is DuckDB's own error.
An error of the system's own, or an interrupt, goes on as it was."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata import engine as engine_module

# An OS error whose text happens to hold words the T-SQL translation would change: DuckDB's "Did you mean" hint
# for one of its system tables, here inside a file name. The text isn't DuckDB's own error, so it stays whole.
_OWN = "[Errno 2] Failed to open local file '/data/Did you mean \"pg_old\"?.parquet'"


@pytest.fixture
def engine(tmp_path):
    local = LocalData(tmp_path / "app" / "local-data")
    yield local.engine(local.create("Streaming errors")["id"])
    local.close_all()


@pytest.mark.parametrize("sql", ["SELECT 1", "SELECT 1; SELECT 2"])
def test_an_os_error_of_its_own_goes_on_word_for_word(engine, monkeypatch, sql):
    raised = OSError(_OWN)

    def failing(*_args, **_kwargs):
        raise raised

    monkeypatch.setattr(engine_module, "_collect", failing)
    with pytest.raises(OSError) as caught:
        engine.execute(sql, dialect="tsql")
    assert caught.value is raised
    assert str(caught.value) == _OWN
