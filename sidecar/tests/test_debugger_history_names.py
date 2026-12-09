"""The debugger's Variables list leaves out IPython's history names (_, _i, _ii, _iii, _iN, _N) in a cell's
own frame, as Jupyter's variable inspector does, but still shows a name of the person's own such as _tmp,
a _ the notebook assigned itself, and every name in a function's frame (WR-521)."""

from __future__ import annotations

import time

import pytest

from fabric_desktop.kernel_proc import ProcessKernel
from fabric_desktop.notebook import Kernel


@pytest.fixture(params=["engine", "process"])
def kernel(request):
    k = Kernel() if request.param == "engine" else ProcessKernel()
    yield k
    if request.param == "process":
        k.close()


def paused(k, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snap = k.poll(-1, 0.3)
        if snap.get("paused") or snap["status"] != "running":
            return snap
    raise AssertionError("the cell neither paused nor finished")


def names(k, code, line):
    k.start(code, breakpoints=[line])
    p = paused(k)["paused"]
    shown = [v["name"] for v in p["variables"]]
    k.debug("continue")
    paused(k)
    return shown


def test_history_names_are_left_out_and_the_persons_own_names_shown(kernel):
    for _ in range(4):  # results and inputs enough for _, __, ___, _i.._iii, _1.. and _i1..
        kernel.run("41 + 1")
    shown = names(kernel, "_tmp = 1\n_id = 2\n_i9x = 3\n_1a = 4\nx = 5\ny = 6", 6)
    assert shown == ["_1a", "_i9x", "_id", "_tmp", "x"]


def test_an_underscore_the_notebook_assigned_shows(kernel):
    kernel.run("41 + 1")
    assert names(kernel, "_ = 'mine'\ny = 1", 2) == ["_"]


def test_a_function_frame_shows_its_own_history_like_names(kernel):
    kernel.run("41 + 1")
    code = "def f():\n    _i = 1\n    _2 = 2\n    _ = 3\n    return _i\nf()"
    assert names(kernel, code, 5) == ["_", "_2", "_i"]


def test_the_debugger_reads_the_marker_history_writes():
    from fabric_desktop import debugger, history
    assert debugger._HISTORY_LAST == history.LAST
