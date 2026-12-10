"""Tests leave the process as they found it: working folder, environment variables and time zone (WR-618,
tests/conftest.py). A change a test leaves behind fails that test, not a later one on the same worker; a
module, class or session fixture may hold a change for its tests and must put it back in its teardown."""

from __future__ import annotations

import os
import time

import pytest

from tests import conftest


def _state(cwd="/w", env=None, tz=("UTC", "UTC")):
    return {"cwd": cwd, "env": dict(env or {}), "tz": (tz, 0, 0)}


def test_nothing_changed_is_no_change():
    assert conftest._state_changes(_state(env={"A": "1"}), _state(env={"A": "1"})) == []


def test_each_kind_of_change_is_named():
    before, after = _state(env={"A": "1", "B": "2"}), _state(cwd="/x", env={"A": "9", "C": "3"}, tz=("CET", "CEST"))
    assert conftest._state_changes(before, after) == [
        "the working folder ('/w' -> '/x')", "environment variables A, B, C", "the time zone (UTC/UTC -> CET/CEST)"]


def test_what_a_wider_fixture_holds_is_left_out():
    before, after = _state(env={}), _state(cwd="/x", env={"HOME": "/h", "LEAK": "1"})
    assert conftest._state_changes(before, after, {"cwd", "env:HOME"}) == ["environment variables LEAK"]


def test_the_ignored_variable_never_counts():
    before = conftest._process_state()
    os.environ["PYTEST_CURRENT_TEST"] = "something else"
    assert conftest._state_changes(before, conftest._process_state()) == []


def test_the_live_state_reads_the_folder_environment_and_zone():
    state = conftest._process_state()
    assert state["cwd"] == os.getcwd() and state["tz"] == (time.tzname, time.timezone, time.altzone)
    assert "PYTEST_CURRENT_TEST" not in state["env"] and state["env"].get("PATH") == os.environ.get("PATH")


@pytest.fixture(scope="module")
def module_home():
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("FD_STATE_GUARD_MODULE", "held")
        yield


def test_a_module_fixture_may_hold_a_change_for_its_tests(module_home):
    assert os.environ["FD_STATE_GUARD_MODULE"] == "held"


def test_a_test_that_uses_monkeypatch_puts_it_back(monkeypatch, tmp_path):
    monkeypatch.setenv("FD_STATE_GUARD_FN", "1")
    monkeypatch.chdir(tmp_path)


def _run(hook, item, *args):
    """Drive one of conftest's hook wrappers as pytest does: up to the yield, then on with the hook's result."""
    step = hook(item, *args)
    next(step)
    with pytest.raises(StopIteration):
        step.send(None)


def test_a_leak_fails_the_test_that_left_it():
    item = type("Item", (), {"stash": pytest.Stash(), "nodeid": "t.py::test_leaks"})()
    _run(conftest.pytest_runtest_setup, item)
    os.environ["FD_STATE_GUARD_LEAK"] = "1"
    try:
        step = conftest.pytest_runtest_teardown(item, None)
        next(step)
        with pytest.raises(AssertionError, match="left environment variables FD_STATE_GUARD_LEAK changed"):
            step.send(None)
    finally:
        del os.environ["FD_STATE_GUARD_LEAK"]
    _run(conftest.pytest_runtest_setup, item)  # put back: no change, no failure
    _run(conftest.pytest_runtest_teardown, item, None)
