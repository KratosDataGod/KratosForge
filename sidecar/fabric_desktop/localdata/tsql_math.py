"""WR-747: math functions on the local engine give T-SQL's answers, or stop where T-SQL stops.

Microsoft Learn's pages for ASIN and ACOS say only a value from -1.00 to 1.00 is valid, and that outside it "no value
is returned" and the function reports a domain error. A T-SQL float can't hold NaN or infinity, so SQRT of a negative
number, LOG of zero or less and COT of zero stop with error 3623, "An invalid floating point operation occurred."
(Learn's Database Engine events and errors, 3000 to 3999). DuckDB 1.5 stopped on some of these in its own words, and
DuckDB 2.0 gives NaN or infinity and carries on. Each argument is checked before the call, so both versions stop
with T-SQL's words.

``RAND()`` is a runtime constant in T-SQL: every row of a query gets the same value from one call, and an UPDATE or
INSERT gives every row the same value (Learn's RAND page). DuckDB's ``RANDOM()`` is per row, so each call is a
scalar subquery, which DuckDB works out once per query. Two calls in one query are still two values.

Every argument is read once: it is bound as LIST_TRANSFORM([x], __kf_math -> ...)[1], so nested calls grow the SQL
by their own size.
"""

from __future__ import annotations

from collections.abc import Callable

from sqlglot import exp

_BOUND = "__kf_math"  # the lambda's name for the argument, read once
DOMAIN = "A domain error occurred."
INVALID = "An invalid floating point operation occurred."


def _outside_one(x: exp.Expression) -> exp.Condition:
    return exp.or_(exp.LT(this=x.copy(), expression=exp.Literal.number(-1)),
                   exp.GT(this=x.copy(), expression=exp.Literal.number(1)))


def _negative(x: exp.Expression) -> exp.Condition:
    return exp.LT(this=x.copy(), expression=exp.Literal.number(0))


def _not_positive(x: exp.Expression) -> exp.Condition:
    return exp.LTE(this=x.copy(), expression=exp.Literal.number(0))


def _zero(x: exp.Expression) -> exp.Condition:
    return exp.EQ(this=x.copy(), expression=exp.Literal.number(0))


# The node, the argument it checks, when that argument has no answer, and T-SQL's message for it
_CHECKS: dict[type, tuple[str, Callable[[exp.Expression], exp.Condition], str]] = {
    exp.Asin: ("this", _outside_one, DOMAIN),
    exp.Acos: ("this", _outside_one, DOMAIN),
    exp.Sqrt: ("this", _negative, INVALID),
    exp.Ln: ("this", _not_positive, INVALID),  # LOG(x)
    exp.Log: ("expression", _not_positive, INVALID),  # LOG(x, base) and LOG10(x): the value is the second
    exp.Cot: ("this", _zero, INVALID),
}
CHECKED = tuple(_CHECKS)  # tsql_parts refuses a column named like the lambda's parameter next to any of these


def rewrite(tree: exp.Expression) -> None:
    """The checks above around each call in ``tree``, and each ``RAND()`` without a seed as one value per query."""
    node: exp.Expression
    for node in reversed(list(tree.find_all(*_CHECKS))):  # inner first, so an outer call binds the checked inner one
        key, bad, message = _CHECKS[type(node)]
        value: object = node.args.get(key)
        if isinstance(value, exp.Expression) and not isinstance(value, exp.Null):
            node.replace(_checked(node, key, bad, message))
    for rand in list(tree.find_all(exp.Rand)):
        if rand.this is None:  # RAND(seed) is refused by name when the SQL is written
            rand.replace(exp.Subquery(this=exp.select(exp.Rand())))


def _checked(node: exp.Expression, key: str, bad: Callable[[exp.Expression], exp.Condition],
             message: str) -> exp.Expression:
    """``node`` with its ``key`` argument read once: T-SQL's error when ``bad`` holds for it, else the call."""
    x = exp.column("a", table=_BOUND)
    call = node.copy()
    call.set(key, x.copy())
    error = exp.Cast(this=exp.Anonymous(this="error", expressions=[exp.Literal.string(message)]),
                     to=exp.DataType.build("DOUBLE"))
    body = exp.Case(ifs=[exp.If(this=bad(x), true=error)], default=call)
    pack = exp.Anonymous(this="STRUCT_PACK", expressions=[
        exp.PropertyEQ(this=exp.to_identifier("a"),  # a float_expression, as each page has it: '0.5' is 0.5
                       expression=exp.Cast(this=node.args[key].copy(), to=exp.DataType.build("DOUBLE")))])
    bound = exp.func("LIST_TRANSFORM", exp.Array(expressions=[pack]),
                     exp.Lambda(this=body, expressions=[exp.to_identifier(_BOUND)]))
    return exp.Bracket(this=bound, expressions=[exp.Literal.number(1)], offset=1)
