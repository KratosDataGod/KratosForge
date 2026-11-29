"""Mutation-testing kills for kernel_proc.py (docs/quality/mutation-testing.md, batch 578): renamed
guests, requests that hand back the process's answer, the reader reaping its own tree, the guard flag
sent with the lakehouse, a debugged cell's time limit, another notebook's poll, and ps without /proc."""

from __future__ import annotations

import io
import os

import pytest

from fabric_desktop import kernel_proc as kp
from fabric_desktop.kernel_proc import ProcessKernel


def test_renaming_the_notebook_running_the_cell_renames_the_owner():
    k = ProcessKernel()
    k._owner, k._owner_name = "Sales", "Sales"
    assert k.rename_guest("Sales", "Sales 2") == {"renamed": False}  # no process to tell
    assert (k._owner, k._owner_name) == ("Sales 2", "Sales 2")


def test_renaming_another_notebook_leaves_the_owner_as_it_is():
    k = ProcessKernel()
    k._owner, k._owner_name = "Sales", "Sales"
    assert k.rename_guest("Costs", "Costs 2") == {"renamed": False}
    assert (k._owner, k._owner_name) == ("Sales", "Sales")


def _answering():
    k = ProcessKernel()
    asked = []

    def request(name, **kw):
        asked.append((name, kw))
        return {"answer": name}
    k._request = request  # type: ignore[method-assign]
    k.alive = lambda: True  # type: ignore[method-assign]
    return k, asked


def test_a_frames_profile_is_the_processs_answer():
    k, asked = _answering()
    assert k.frame_profile("df") == {"answer": "frame_profile"}
    assert asked == [("frame_profile", {"timeout": kp.DOWNLOAD_SECONDS, "spawn": False, "frame": "df"})]
    assert k.frame_query_profile("df") == {"answer": "frame_query_profile"}


def test_the_proof_log_is_the_processs_answer():
    k, asked = _answering()
    assert k.proof_log() == {"answer": "proof_log"}
    assert k.finish_proof(["m"]) == {"answer": "finish_proof"}
    assert asked == [("proof_log", {}), ("finish_proof", {"modules": ["m"]})]


class _Running:
    def poll(self):
        return None


def test_a_rename_with_a_running_process_is_the_processs_answer():
    k, asked = _answering()
    k._proc = _Running()  # type: ignore[assignment]
    assert k.rename_guest("Sales", "Sales 2") == {"answer": "rename_guest"}
    assert k.forget_guest("Sales 2") == {"answer": "forget_guest"}
    assert asked == [("rename_guest", {"spawn": False, "old": "Sales", "new": "Sales 2"}),
                     ("forget_guest", {"spawn": False, "notebook": "Sales 2"})]


def test_a_prod_change_from_a_thread_outside_the_cell_is_asked_under_no_notebook(monkeypatch):
    asked = []

    def guard(*args):
        asked.append(args)
        return "Prod: ask first."
    monkeypatch.setattr(kp.lakehouse, "prod_guard", guard)
    k = ProcessKernel()
    assert k._prod_refusal("write", "WS1", "Prod WS", "sales", no_cell=True) == "Prod: ask first."
    assert asked == [("write", "WS1", "Prod WS", "sales", kp.lakehouse.NO_CELL)]
    monkeypatch.setattr(kp.lakehouse, "prod_guard", None)
    assert k._prod_refusal("write", "WS1", "Prod WS", "sales", no_cell=True) is None


class _Ended:
    def __init__(self):
        self.stdout = io.StringIO("")
        self.stdin = self.stderr = None

    def wait(self):
        return 1


class _FakeTree:
    def __init__(self, proc):
        self.proc, self.reaped = proc, 0

    def reap(self):
        self.reaped += 1


def test_the_reader_reaps_its_own_process_tree_once_the_process_ends():
    k = ProcessKernel()
    proc = _Ended()
    k._tree = _FakeTree(proc)  # type: ignore[assignment]
    k._read(proc)  # type: ignore[arg-type]
    assert k._tree.reaped == 1


def test_the_reader_of_an_older_process_leaves_the_new_tree_alone():
    k = ProcessKernel()
    k._tree = _FakeTree(_Ended())  # type: ignore[assignment]
    k._read(_Ended())  # type: ignore[arg-type]
    assert k._tree.reaped == 0
    k._tree = None
    k._read(_Ended())  # type: ignore[arg-type]  # no tree: nothing to reap


def test_tables_are_said_to_be_guarded_only_when_a_guard_or_a_check_is_set(monkeypatch):
    monkeypatch.setattr(kp.lakehouse, "_attached", None)
    monkeypatch.setattr(kp.lakehouse, "write_guard", None)
    k, asked = _answering()
    k.write_check = None
    k._sync_lakehouse()
    assert asked == [("attach", {"context": None, "guard": False})]
    k.write_check = lambda *a: None
    k._sync_lakehouse()
    assert asked[-1] == ("attach", {"context": None, "guard": True})
    k.write_check = None
    monkeypatch.setattr(kp.lakehouse, "write_guard", lambda *a: None)
    k._sync_lakehouse()
    assert asked[-1] == ("attach", {"context": None, "guard": True})


def test_a_cell_started_plainly_runs_with_its_time_limit_and_not_stepped(monkeypatch):
    monkeypatch.setattr(kp.lakehouse, "_attached", None)
    k, asked = _answering()
    k.start("x = 1")
    name, kw = asked[-1]
    assert name == "start" and kw["step"] is False and kw["breakpoints"] == []
    assert k._started_at is not None


def test_another_notebook_polling_before_any_process_sees_the_session_idle():
    k = ProcessKernel()
    k._owner = "Sales"  # its cell ran last; this poll comes from another notebook, with no process yet
    assert k.poll() == {"status": "idle", "execution_count": 0, "version": 0, "seconds": 0, "outputs": []}


class _Gone:
    def poll(self):
        return 1


def test_a_proof_is_unbound_only_in_a_running_process():
    k, asked = _answering()
    k.unbind_proof()  # no process yet
    k._proc = _Gone()  # type: ignore[assignment]
    k.unbind_proof()  # it has ended
    assert asked == []
    k._proc = _Running()  # type: ignore[assignment]
    k.unbind_proof()
    assert asked == [("unbind_proof", {})]


@pytest.mark.skipif(not os.path.exists("/bin/ps"), reason="ps is how macOS lists processes")
def test_without_proc_the_parent_links_come_from_ps(monkeypatch):
    class NoProc:
        def __init__(self, *a):
            pass

        def is_dir(self):
            return False
    monkeypatch.setattr(kp, "Path", NoProc)
    pairs = kp._parents()
    assert (os.getpid(), os.getppid()) in pairs


@pytest.mark.parametrize("debug", [{"breakpoints": [1]}, {"step": True}])
def test_a_debugged_cell_runs_without_the_cell_time_limit(monkeypatch, debug):
    monkeypatch.setattr(kp.lakehouse, "_attached", None)
    k, asked = _answering()
    k.start("x = 1", **debug)
    assert asked[-1][0] == "start"
    assert k._started_at is None  # time paused counts as running, so no limit is timed
