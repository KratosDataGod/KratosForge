"""Mutation tests for spark_windows' WR-195 text helpers (docs/quality/mutation/batch-814.md): _close skips
quoted text and says -1 when a bracket or quote is left open, and _first_aggregate finds the first aggregate
call (with its FILTER) only where its name stands on its own."""
from fabric_desktop import spark_windows


def test_close_skips_a_quoted_closing_bracket():
    assert spark_windows._close("(a ')' b)", 0) == 9
    text = "COALESCE(list(x) FILTER (WHERE x <> ')'), main.list_value())"
    assert spark_windows.over_wrapped(text, "w") == (
        "COALESCE(list(x) FILTER (WHERE x <> ')') OVER (w), main.list_value())")


def test_close_reads_a_doubled_quote_as_part_of_the_literal():
    assert spark_windows._close("('a'')' b)", 0) == 10
    assert spark_windows._close("('a''' b)", 0) == 9


def test_close_says_minus_one_when_nothing_closes():
    assert spark_windows._close("(a", 0) == -1
    # an open quote doesn't send the scan back to the start of the text
    assert spark_windows._close("x)(a 'b)", 2) == -1
    # nor to a quote before the bracket
    assert spark_windows._close("'(a 'b)", 1) == -1
    assert spark_windows._close("(a 'b)", 0) == -1


def test_first_aggregate_at_the_start_of_the_text():
    assert spark_windows._first_aggregate("sum(x)") == (0, 6)
    assert spark_windows._first_aggregate("sum(x) + y") == (0, 6)


def test_first_aggregate_skips_a_name_that_is_part_of_another():
    assert spark_windows._first_aggregate(".sum(x)") is None
    assert spark_windows._first_aggregate("main.sum(x)") is None
    assert spark_windows._first_aggregate("main.sum(x) + count(y)") == (14, 22)


def test_first_aggregate_with_its_filter():
    assert spark_windows._first_aggregate("sum(x) FILTER (WHERE y) + 1") == (0, 23)


def test_first_aggregate_left_open_is_none():
    assert spark_windows._first_aggregate("sum(x") is None
    assert spark_windows._first_aggregate("sum(x) FILTER (WHERE y") is None
