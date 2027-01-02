"""A cell's declared dependencies ("Depends on…", PB-085) are saved in its metadata under fabric_desktop
and read back, so the dependency graph keeps them between launches. Values a hand edit made are dropped,
never refused, so the notebook still opens."""

from __future__ import annotations

from fabric_desktop import depgraph
from fabric_desktop import notebook as N
from tests.cpu_time import gc_paused


def test_depends_on_round_trips_through_the_cell_metadata():
    md = N._cell_metadata({"depends_on": ["a1", "b2"], "breakpoints": [2]})
    assert md["fabric_desktop"] == {"breakpoints": [2], "depends_on": ["a1", "b2"]}
    assert N._cell_meta(md) == {"breakpoints": [2], "depends_on": ["a1", "b2"]}


def test_nothing_is_written_when_no_cell_is_declared():
    assert N._cell_metadata({"depends_on": []}) == {}
    assert N._cell_metadata({}) == {}
    assert "depends_on" not in N._cell_meta({"fabric_desktop": {"depends_on": []}})


def test_hand_edited_values_are_dropped_and_repeats_kept_once():
    assert N.depends_on_meta("a1") == []
    assert N.depends_on_meta(None) == []
    assert N.depends_on_meta(["a1", 5, None, "a1", "bad id", "x" * 65, "", "b-2_c"]) == ["a1", "b-2_c"]
    assert N.depends_on_meta([f"c{i}" for i in range(N.MAX_DEPENDS_ON + 5)]) == [f"c{i}" for i in range(N.MAX_DEPENDS_ON)]
    assert N._cell_meta({"fabric_desktop": {"depends_on": {"a1": True}}}) == {}


def test_a_saved_notebook_keeps_the_declaration_and_the_graph_reads_it():
    cells = [{"type": "code", "cell_id": "c1", "source": "x = 1"},
             {"type": "code", "cell_id": "c2", "source": "y = 2", "meta": {"depends_on": ["c1"]}}]
    loaded = N.from_ipynb(N.to_ipynb(cells, None))["cells"]
    assert loaded[1]["meta"]["depends_on"] == ["c1"]
    g = depgraph.graph(loaded)
    assert [e["source"] for e in g["cells"][1]["upstream"]] == ["declared"]


def test_a_huge_hand_edited_list_is_read_quickly():
    import time
    with gc_paused():
        started = time.thread_time()
        out = N.depends_on_meta([f"c{i}" for i in range(200_000)])
        assert out == [f"c{i}" for i in range(N.MAX_DEPENDS_ON)] and time.thread_time() - started < 0.5


def test_an_id_ending_in_a_line_break_is_dropped():
    assert N.depends_on_meta(["c1\n", "c2"]) == ["c2"]
