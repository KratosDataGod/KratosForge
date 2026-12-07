"""Every strict xfail names the story or issue that will fix it (WR-612, tests/conftest.py): a strict xfail
pins a known bug, and its reason says where the fix is tracked, so collection stops on one that doesn't."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests import conftest


def _config(xfail_strict=False):
    return SimpleNamespace(getini=lambda name: xfail_strict if name == "xfail_strict" else None)


def _item(nodeid, *marks):
    return SimpleNamespace(nodeid=nodeid, iter_markers=lambda name=None: (m for m in marks if m.name == name))


@pytest.mark.parametrize("reason", ["WR-147, bug: round() of a double", "pinned by PB-045", "EA-016 says so",
                                    "fixed in DuckDB 2.0.1 (#3318)"])
def test_a_strict_xfail_that_names_a_story_or_issue_passes(reason):
    mark = pytest.mark.xfail(strict=True, reason=reason).mark
    assert not conftest.unnamed_strict_xfail(mark, False)
    conftest.pytest_collection_modifyitems(None, _config(), [_item("tests/test_x.py::test_y", mark)])


@pytest.mark.parametrize("reason", ["", "bug: round() of a double", "SHA-256 differs", "WR147", "issue 12",
                                    "UTF-8 text"])
def test_a_strict_xfail_that_names_none_stops_collection(reason):
    mark = pytest.mark.xfail(strict=True, reason=reason).mark
    assert conftest.unnamed_strict_xfail(mark, False)
    named = _item("tests/test_x.py::test_named", pytest.mark.xfail(strict=True, reason="WR-1").mark)
    with pytest.raises(pytest.UsageError, match=r"1 strict xfail\(s\) name no story(.|\n)*test_x.py::test_y"):
        conftest.pytest_collection_modifyitems(None, _config(), [named, _item("tests/test_x.py::test_y", mark)])


def test_a_conditional_strict_xfail_needs_a_name_even_where_its_condition_is_false():
    # it is strict on the DuckDB where the condition holds, so it is checked on every DuckDB
    assert conftest.unnamed_strict_xfail(pytest.mark.xfail(False, strict=True, reason="bug on DuckDB 2").mark, False)


def test_the_ini_default_decides_when_the_mark_doesnt_say():
    mark = pytest.mark.xfail(reason="bug").mark
    assert not conftest.unnamed_strict_xfail(mark, False)
    assert conftest.unnamed_strict_xfail(mark, True)
    assert not conftest.unnamed_strict_xfail(pytest.mark.xfail(strict=False, reason="bug").mark, True)


def test_a_non_strict_xfail_and_other_marks_are_left_alone():
    assert not conftest.unnamed_strict_xfail(pytest.mark.xfail(reason="flaky upstream").mark, False)
    assert not conftest.unnamed_strict_xfail(pytest.mark.skip(reason="no Windows").mark, True)
