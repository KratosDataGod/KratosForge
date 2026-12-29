"""nblint: the edges the first tests left open (mutation batch 680)."""

from fabric_desktop import nblint

UNDEFINED = "undefined-name"


def _names(problems):
    return [p["message"].removeprefix("No cell of this notebook defines ").split(",", 1)[0]
            for p in problems if p["rule_id"] == UNDEFINED]


def _undefined(cells, cell, source=None):
    return _names(nblint.lint(cells[cell] if source is None else source, cells, cell))


def test_a_cell_index_outside_the_notebook_or_cells_that_are_not_text_get_nothing():
    assert nblint.lint("print(nope)", ["print(nope)"], 1) == []
    assert nblint.lint("print(nope)", ["print(nope)"], -1) == []
    assert nblint.lint("print(nope)", ("print(nope)",), 0) == []
    assert nblint.lint("print(nope)", [1, "print(nope)"], 1) == []
    assert nblint.lint("print(nope)", ["x = 1", "print(nope)"], 1) != []


def test_the_editor_s_unsaved_text_replaces_the_cell_it_is_for():
    # The saved cell 1 still binds old_name; the text being edited no longer does.
    cells = ["x = 1", "old_name = 2", "y = 3"]
    assert _undefined(cells, 1, "print(old_name, x, y)") == ["old_name"]
    assert _undefined(cells, 0, "print(old_name, x, y)") == ["x"]


def test_a_cell_exactly_at_the_size_limit_is_still_checked_and_one_character_more_is_not():
    head = "print(nope)\n"
    at_limit = head + "#" * (64_000 - len(head))  # the limit as a number, so the test doesn't move with it
    assert _undefined([at_limit], 0) == ["nope"]
    over = at_limit + "#"
    assert nblint.lint(over, [over], 0) == []


def test_practice_rules_run_up_to_the_notebook_size_limit_and_not_past_it():
    cell = "rows = df.collect()"
    filler = "#" * (1_000_000 - len(cell))
    rules = [p["rule_id"] for p in nblint.lint(cell, ["df = 1", cell, filler[len("df = 1"):]], 1)]
    assert "NB003" in rules
    rules = [p["rule_id"] for p in nblint.lint(cell, ["df = 1", cell, filler[len("df = 1"):] + "#"], 1)]
    assert "NB003" not in rules


def test_at_most_a_hundred_problems_are_given_first_by_place():
    cell = "\n".join(f"print(missing_{n})" for n in range(101))
    problems = nblint.lint(cell, [cell], 0)
    assert len(problems) == nblint.MAX_PROBLEMS == 100
    assert problems[-1]["line"] == 100 and _names(problems)[-1] == "missing_99"


def test_names_a_global_statement_a_type_parameter_or_a_type_alias_binds_are_defined():
    cells = [
        "def f():\n    global set_elsewhere\n    return set_elsewhere",
        "def g[T](x):\n    return T",
        "class Box[S]:\n    item: int = 0\n    kind = S",
        "type Alias = int\nprint(Alias)",
    ]
    for n in range(len(cells)):
        assert _undefined(cells, n) == [], n


def test_a_type_alias_value_is_lazy_so_its_names_are_not_reported():
    assert _undefined(["type Alias = list[NotYet]"], 0) == []
    assert _undefined(["Alias = list[NotYet]"], 0) == ["NotYet"]


def test_a_bare_except_is_a_probe_but_an_unrelated_handler_is_not():
    assert _undefined(["try:\n    maybe\nexcept:\n    pass"], 0) == []
    assert _undefined(["try:\n    maybe\nexcept Exception:\n    pass"], 0) == []
    assert _undefined(["try:\n    maybe\nexcept BaseException:\n    pass"], 0) == []
    assert _undefined(["try:\n    maybe\nexcept ValueError:\n    pass"], 0) == ["maybe"]
    assert _undefined(["try:\n    maybe\nexcept (ValueError, KeyError):\n    pass"], 0) == ["maybe"]


def test_a_line_magic_inside_a_python_cell_binds_the_words_on_its_own_line():
    assert _undefined(["%sql -o outframe SELECT 1", "print(outframe)"], 1) == []
    # Under %%pyspark the lines are counted from the cell's top, so the magic's own line is the one read.
    cells = ["%%pyspark\nx = 1\n%sql -o outframe SELECT 1", "print(outframe, x)"]
    assert _undefined(cells, 1) == []


def test_a_practice_finding_is_underlined_only_in_its_own_cell():
    cells = ["rows = df.collect()", "df = 1"]
    assert [p["rule_id"] for p in nblint.lint(cells[1], cells, 1)] == []
    assert "NB003" in [p["rule_id"] for p in nblint.lint(cells[0], cells, 0)]


def test_a_rule_that_knows_only_the_line_underlines_that_line_s_code_without_its_indent():
    cell = "df = 1\nif True:\n    df.count()\n    df.count()\n    df.count()   "
    (found,) = [p for p in nblint.lint(cell, [cell], 0) if p["rule_id"] == "NB011"]
    assert (found["line"], found["col"], found["end_line"], found["end_col"]) == (5, 4, 5, 14)
    assert found["severity"] == "info" and found["source"] == "Best practices"
