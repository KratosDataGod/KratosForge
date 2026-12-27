"""The parameter.yml regex worker (deploy_regex.py, WR-528): tests from mutation testing
(docs/quality/mutation/batch-812.md).

Group 1 of each match is replaced literally, wherever the match and the group sit; a match whose group 1
didn't take part is left as it was (but still counted).
"""

from __future__ import annotations

import io
import json
import sys
import warnings
from types import SimpleNamespace

from fabric_desktop.deploy_regex import main, replace_group_one


def test_group_one_at_the_start_of_the_text_is_replaced():
    assert replace_group_one("(a)b", False, "z", [["k", "ab"]]) == [["k", "zb", 1]]


def test_group_one_inside_a_match_that_starts_later():
    # the match starts at 2 and group 1 at 4: the parts before and after the group are kept
    got = replace_group_one("x-(aa)-y", False, "Q", [["f", "..x-aa-y..x-aa-y"]])
    assert got == [["f", "..x-Q-y..x-Q-y", 2]]


def test_a_match_without_group_one_is_left_as_it_was():
    got = replace_group_one("k(v)?;", False, "Z", [["a", "k;kv;"], ["b", "k;"]])
    assert got == [["a", "k;kZ;", 2], ["b", "k;", 1]]


def test_files_with_no_match_are_left_out():
    assert replace_group_one("(q)", False, "z", [["a", "none"], ["b", "q"]]) == [["b", "z", 1]]


def test_ignore_case_and_no_flags():
    assert replace_group_one("(abc)", True, "z", [["a", "ABC"]]) == [["a", "z", 1]]
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # an unknown flag (re.TEMPLATE) warns on Python 3.12
        assert replace_group_one("(abc)", False, "z", [["a", "ABC"]]) == []


def test_main_reads_stdin_and_writes_utf8_json(monkeypatch):
    job = {"pattern": "n=(\\w+)", "ignore_case": False, "value": "é", "files": [["0", "n=dev ü"]]}
    out = io.BytesIO()
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(job).encode("utf-8"))))
    monkeypatch.setattr(sys, "stdout", SimpleNamespace(buffer=out))
    main()
    assert json.loads(out.getvalue().decode("utf-8")) == {"results": [["0", "n=é ü", 1]]}
