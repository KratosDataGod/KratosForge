"""WR-833: the TPC-H data notebook's write cell keeps the generated data when a Prod write waits for its typed
name. Its finally deleted the data and closed the DuckDB connection on any stop, so after the person typed the
name, the app's rerun of the cell failed with "Connection already closed" and spent the one-run allowance.
Any other stop, and a finished write, still delete it. The cell runs here with a stand-in connection and
lakehouse: nothing generates TPC-H data or reaches a lakehouse."""

from __future__ import annotations

import time

import pytest

from fabric_desktop import benchmark
from fabric_desktop.lakehouse import ProdConfirmNeeded


class _Result:
    def fetch_record_batch(self, rows):
        return iter(())


class _Con:
    def sql(self, query):
        return _Result()


class _Lakehouse:
    def __init__(self, stop: Exception | None):
        self.stop, self.written = stop, []

    def write_table(self, reader, name):
        if self.stop is not None:
            raise self.stop
        self.written.append(name)


def _cell(stop: Exception | None) -> tuple[_Lakehouse, list[int], dict]:
    """The write cell's namespace as the generate cell leaves it, with stand-ins."""
    cleaned: list[int] = []
    lakehouse = _Lakehouse(stop)
    namespace = {
        "TABLES": ["region", "nation"],
        "con": _Con(),
        "batch_rows": 10,
        "lakehouse": lakehouse,
        "clean_up": lambda: cleaned.append(1),
        "table_name": lambda s, t: f"{s}.{t}",
        "schema": "tpch",
        "time": time,
    }
    return lakehouse, cleaned, namespace


def test_a_prod_write_waiting_for_its_typed_name_keeps_the_data_for_the_rerun():
    lakehouse, cleaned, namespace = _cell(
        ProdConfirmNeeded("Type the workspace's name to write to Prod.")
    )
    with pytest.raises(ProdConfirmNeeded):
        exec(benchmark._WRITE, namespace)  # noqa: S102 - the notebook's own cell
    assert cleaned == []
    lakehouse.stop = (
        None  # the rerun after the typed name writes every table, then deletes the data
    )
    exec(benchmark._WRITE, namespace)  # noqa: S102 - the notebook's own cell
    assert lakehouse.written == ["tpch.region", "tpch.nation"] and cleaned == [1]


@pytest.mark.parametrize(
    "stop", [PermissionError("no access"), RuntimeError("upload failed")]
)
def test_any_other_stop_still_deletes_the_data(stop):
    _, cleaned, namespace = _cell(stop)
    with pytest.raises(type(stop)):
        exec(benchmark._WRITE, namespace)  # noqa: S102 - the notebook's own cell
    assert cleaned == [1]


def test_a_finished_write_deletes_the_data():
    lakehouse, cleaned, namespace = _cell(None)
    exec(benchmark._WRITE, namespace)  # noqa: S102 - the notebook's own cell
    assert lakehouse.written == ["tpch.region", "tpch.nation"] and cleaned == [1]


def test_a_data_notebook_added_before_this_change_is_still_the_benchmark():
    """A notebook added earlier keeps its write cell (benchmark_notebooks leaves it as it is), so Side by side
    still takes it as the benchmark: only that one earlier cell, not any edit."""
    cells = benchmark.notebooks()[benchmark.DATA_NOTEBOOK]
    older = [
        dict(c, source=benchmark._WRITE_BEFORE_WR833.strip("\n"))
        if c.get("source", "").strip() == benchmark._WRITE.strip()
        else c
        for c in cells
    ]
    assert older != cells
    assert benchmark.is_benchmark(benchmark.DATA_NOTEBOOK, cells)
    assert benchmark.is_benchmark(benchmark.DATA_NOTEBOOK, older)
    edited = [
        dict(c, source=c["source"] + "\nprint(1)")
        if c is not cells[0] and c.get("source", "").strip() == benchmark._WRITE.strip()
        else c
        for c in cells
    ]
    assert not benchmark.is_benchmark(benchmark.DATA_NOTEBOOK, edited)
