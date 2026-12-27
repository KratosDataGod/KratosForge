"""WR-621: the notebook check keeps each cell's syntax tree by its text (fabric_run._parse), bounded by source
size, not by count. A tree holds about 100 times its source, so a count-bounded cache let a few saves of one
very large cell keep hundreds of MB alive."""

from __future__ import annotations

import ast
import gc
import tracemalloc

import pytest

from fabric_desktop import fabric_run


@pytest.fixture(autouse=True)
def empty_cache():
    def clear():
        with fabric_run._parsed_lock:
            fabric_run._parsed.clear()
            fabric_run._walks.clear()
            fabric_run._parsed_chars = 0
    clear()
    yield
    clear()


def _cell(n: int, size: int) -> str:
    line = f"df_{n} = spark.read.table('t{n}').filter('x > 1')\n"
    return line * (size // len(line) + 1)


def test_an_unchanged_cell_is_parsed_once_and_its_walk_reused():
    code = "x = 1\nprint(x)\n"
    tree = fabric_run._parse(code)
    assert fabric_run._parse(code) is tree
    assert fabric_run._walked(tree) is fabric_run._walked(tree)
    assert list(fabric_run._walked(tree)) == list(ast.walk(tree))


def test_a_cell_too_big_to_keep_is_parsed_each_time_and_kept_nowhere():
    code = _cell(0, fabric_run._PARSE_KEEP_CELL + 1)
    tree = fabric_run._parse(code)
    assert isinstance(tree, ast.AST) and fabric_run._parse(code) is not tree
    assert fabric_run._parsed_chars == 0 and not fabric_run._parsed and not fabric_run._walks
    assert list(fabric_run._walked(tree)) == list(ast.walk(tree))


def test_what_is_kept_stays_under_the_character_budget_least_recent_out_first():
    cells = [_cell(n, 10_000) for n in range(2 * fabric_run._PARSE_KEEP_TOTAL // 10_000)]
    for code in cells:
        fabric_run._parse(code)
    assert fabric_run._parsed_chars <= fabric_run._PARSE_KEEP_TOTAL
    assert fabric_run._parsed_chars == sum(map(len, fabric_run._parsed))
    assert cells[0] not in fabric_run._parsed and cells[-1] in fabric_run._parsed
    assert len(fabric_run._walks) == len(fabric_run._parsed)


def test_saves_of_a_very_large_cell_dont_add_up():
    """Each save edits the big cell, so each check reads a new text. What the first check leaves held (other
    caches, imports) is the baseline; four more saves add nothing to it."""
    big = _cell(0, 300_000)  # well over _PARSE_KEEP_CELL; about 30 MB of tree each time

    def check(edit: int) -> None:
        fabric_run.compute_check([{"type": "code", "source": big + f"# edit {edit}\n"}], None)
    tracemalloc.start()
    try:
        check(0)
        gc.collect()
        first, _ = tracemalloc.get_traced_memory()
        for edit in range(1, 5):
            check(edit)
        gc.collect()
        after, _ = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert not fabric_run._parsed and not fabric_run._walks
    assert after - first < 2_000_000, f"{(after - first) / 1e6:.1f} MB more held after four more saves"


def test_a_cell_that_isnt_python_is_kept_as_its_error():
    err = fabric_run._parse("def (")
    assert isinstance(err, SyntaxError) and fabric_run._parse("def (") is err
    assert fabric_run._walks == {}
