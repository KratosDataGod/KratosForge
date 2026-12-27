"""check_cache: a notebook's checks worked out once per request (Validate notebook at scale)."""

from __future__ import annotations

from fabric_desktop import check_cache


def _counted():
    calls: list[tuple] = []

    @check_cache.once(follows=("load",))
    def check(cells, lakehouse=None, load=None):
        calls.append((len(cells), lakehouse, load))
        return {"cells": [dict(c) for c in cells], "notes": []}

    return check, calls


def test_outside_a_scope_nothing_is_kept():
    check, calls = _counted()
    check([{"source": "x = 1"}])
    check([{"source": "x = 1"}])
    assert len(calls) == 2


def test_in_a_scope_the_same_arguments_are_worked_out_once_and_each_caller_gets_its_own_copy():
    check, calls = _counted()
    cells = [{"source": "x = 1"}]
    with check_cache.shared():
        first = check(cells, {"workspace_id": "w"})
        first["notes"].append("changed by the first caller")
        second = check(cells, lakehouse={"workspace_id": "w"})  # passed another way: the same arguments
        third = check([{"source": "x = 2"}], {"workspace_id": "w"})
    assert len(calls) == 2 and second == {"cells": cells, "notes": []} and third["cells"][0]["source"] == "x = 2"
    check(cells, {"workspace_id": "w"})  # the scope has ended
    assert len(calls) == 3


def test_a_loader_counts_only_when_a_cell_runs_something():
    check, calls = _counted()
    loader = {"a": 1}.get
    with check_cache.shared():
        check([{"source": "x = 1"}], None, loader)
        check([{"source": "x = 1"}], None, None)  # no cell runs anything: the loader can't change the result
        check([{"source": "%run Other"}], None, loader)
        check([{"source": "%run Other"}], None, None)  # the loader is what %run follows: worked out again
    assert [c[2] for c in calls] == [loader, loader, None]


def test_scopes_nest_into_the_outer_one():
    check, calls = _counted()
    with check_cache.shared():
        check([{"source": "x"}])
        with check_cache.shared():
            check([{"source": "x"}])
        check([{"source": "x"}])
    assert len(calls) == 1
