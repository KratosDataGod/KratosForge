"""Fuzz the local-run expression evaluator (orchestration/evaluate.py) with generated and damaged
expressions: every supported function called with random arguments of every type (empty lists, NaN,
infinity, numbers with hundreds of digits, dates at year 1 and 9999, lone surrogates, NUL), deep
nesting, and valid expressions cut short or with bytes changed. Each one must give a value or stop
with ExpressionError, never another exception, so a run shows the activity's own error."""

from __future__ import annotations

import json
import random
from datetime import datetime, timezone
from typing import Any

import pytest

from fabric_desktop.orchestration import evaluate as ev

ARGS = ["''", "'a'", "'abc'", "' '", "'\x00'", "'\ud800'", "'%'", "'@'", "'@{'", "'yyyy'", "'MM/dd/yyyy'", "'o'",
        "'Day'", "'Month'", "'Year'", "'Second'", "'UTC'", "'Pacific Standard Time'", "'Tokyo Standard Time'",
        "'2020-01-01T00:00:00Z'", "'0001-01-01T00:00:00+05:00'", "'9999-12-31T23:59:59-05:00'", "'9999-12-31'",
        "'0001-01-01'", "'03/15/2018 12:00:00'", "'not a date'", "'data:,a'", "'data:;base64,YQ=='", "'%ZZ'",
        "'YQ=='", "'[1,2]'", "'{\"a\":1}'", "'NaN'", "'1e999'", "'[[[[[['",
        "0", "1", "-1", "2", "1.5", "0.0", "100000", "100001", "1" + "0" * 400, "-" + "1" * 30,
        "true", "false", "null", "createarray()", "createarray(1,2,3)", "createarray(createarray())",
        "json('{}')", "json('{\"a\":[1]}')", "float('nan')", "float('inf')", "float('-inf')",
        "json('1e999')", "variables('s')", "variables('n')", "variables('list')", "pipeline().parameters.p",
        "item()", "activity('A').output", "utcnow()"]
NAMES = sorted(set(ev.FUNCTIONS) - {"guid"})


def _scope() -> ev.Scope:
    return ev.Scope(parameters={"p": "x", "list": [1, 2]}, variables={"s": "abc", "n": 3, "list": ["a", "b"]},
                    activities={"A": {"output": {"value": [1], "count": 1}, "status": "Succeeded"}},
                    system={"RunId": "r", "Pipeline": "p"}, items=[{"id": 1}],
                    now=lambda: datetime(2024, 2, 29, 12, 0, tzinfo=timezone.utc))


def _call(rnd: random.Random, depth: int) -> str:
    name = rnd.choice(NAMES)
    args = [(_call(rnd, depth + 1) if depth < 3 and rnd.random() < 0.3 else rnd.choice(ARGS))
            for _ in range(rnd.choice((0, 1, 1, 2, 2, 3, 4)))]
    text = f"{name}({', '.join(args)})"
    if rnd.random() < 0.15:
        text += rnd.choice(("[0]", "?.a", ".a", "[-1]", "['a']", "[1.5]", "?[9]"))
    return text


def _damaged(rnd: random.Random, text: str) -> str:
    kind = rnd.choice(("cut", "byte", "insert", "repeat"))
    i = rnd.randrange(len(text) + 1)
    if kind == "cut":
        return text[:i]
    if kind == "byte":
        return text[:i] + chr(rnd.randrange(0x30000) if rnd.random() < 0.2 else rnd.randrange(128)) + text[i + 1:]
    if kind == "insert":
        return text[:i] + rnd.choice(("(", ")", "[", "]", "'", ",", "?", ".", "@{", "}", "''")) + text[i:]
    return text[:i] * 2


def _expressions(seed: int, n: int) -> list[Any]:
    rnd = random.Random(seed)
    out: list[Any] = ["@" + "concat(" * 5000 + ")" * 5000, "@" + "createarray(" * 2000 + ")" * 2000,
                      "@" + "x" + "[0]" * 3000, "@json('" + "[" * 100_000 + "')", "@add(" + "9" * 5000 + ", 1)",
                      "@{" * 2000, "@" + "(" * 2000, "@@" + "{" * 5000]
    for _ in range(n):
        text = "@" + _call(rnd, 0)
        roll = rnd.random()
        if roll < 0.3:
            text = _damaged(rnd, text)
        elif roll < 0.45:
            text = f"pre @{{{text[1:]}}} mid @{{{_call(rnd, 2)}}} @@{{kept}}"
        elif roll < 0.55:
            out.append({"type": "Expression", "value": text})
            continue
        elif roll < 0.6:
            out.append({"a": [text, {"b": text}], "c": 1})
            continue
        out.append(text)
    return out


def _check(value: Any) -> None:
    try:
        got = ev.evaluate(value, _scope())
    except ev.ExpressionError as exc:
        assert str(exc), value
        return
    json.dumps(got, allow_nan=True)  # a result is a pipeline value: it can be shown and kept as JSON


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_any_expression_gives_a_value_or_an_expression_error(seed):
    for value in _expressions(seed, 1500):
        _check(value)


@pytest.mark.parametrize("name", NAMES)
def test_every_function_with_odd_arguments(name):
    rnd = random.Random(name)
    for _ in range(60):
        args = rnd.sample(ARGS, rnd.choice((0, 1, 2, 3, 4)))
        _check(f"@{name}({', '.join(args)})")


# ---- the cases the runs above found, each failing on main before its fix

@pytest.mark.parametrize("text", [
    "@min(createarray())", "@max()", "@intersection()", "@split('abc', '')",
    "@float(1" + "0" * 400 + ")", "@div(1" + "0" * 400 + ", 3)", "@mod(1" + "0" * 400 + ", 3)",
    "@int(float('inf'))", "@int(json('1e999'))", "@substring('abc', float('inf'))", "@skip(createarray(1), float('inf'))",
    "@adddays('2020-01-01', float('nan'))", "@addtotime('2020-01-01', float('nan'), 'day')",
    "@adddays('9999-12-31', 1)", "@formatdatetime('0001-01-01T00:00:00+05:00')", "@dayofmonth('0001-01-01T00:00:00+05:00')",
    "@startofday('9999-12-31T23:00:00-05:00')", "@ticks('9999-12-31T23:00:00-05:00')",
    "@converttimezone('9999-12-31T23:00:00', 'UTC', 'Tokyo Standard Time')",
    "@convertfromutc('0001-01-01T00:00:00', 'Pacific Standard Time')",
    "@base64('\ud800')", "@uricomponent('\ud800')",
])
def test_a_value_out_of_range_stops_with_an_expression_error(text):
    with pytest.raises(ev.ExpressionError, match=r"\(\) couldn't (make|use)"):
        ev.evaluate(text, _scope())


@pytest.mark.parametrize("text", ["@" + "concat(" * 5000 + "'a'" + ")" * 5000,
                                  "@" + "createarray(" * 2000 + ")" * 2000])
def test_deep_nesting_stops_with_an_expression_error(text):
    with pytest.raises(ev.ExpressionError, match=f"nested more than {ev.MAX_NESTING} levels deep"):
        ev.evaluate(text, _scope())
    assert ev.evaluate("@" + "concat(" * 90 + "'a'" + ")" * 90, _scope()) == "a"


def test_a_number_with_thousands_of_digits_stops_with_an_expression_error():
    with pytest.raises(ev.ExpressionError, match="thousands of digits"):
        ev.evaluate("@add(" + "9" * 5000 + ", 1)", _scope())


def test_json_nested_too_deeply_stops_with_an_expression_error():
    with pytest.raises(ev.ExpressionError, match="nested too deeply"):
        ev.evaluate("@json('" + "[" * 100_000 + "')", _scope())


def test_a_wrong_value_given_to_take_is_named_briefly():
    big = {"a": "x" * 5000, "b": json.loads("[" * 50 + "1" + "]" * 50)}
    with pytest.raises(ev.ExpressionError, match=r"take\(\) needs a string or an array") as caught:
        ev._sequence(big, "take")
    assert len(str(caught.value)) < 200
