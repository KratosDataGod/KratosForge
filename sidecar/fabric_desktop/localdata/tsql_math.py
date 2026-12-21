"""WR-747: math functions on the local engine give T-SQL's answers, or stop where T-SQL stops.

Microsoft Learn's pages for ASIN and ACOS say only a value from -1.00 to 1.00 is valid, and that outside it "no value
is returned" and the function reports a domain error. A T-SQL float can't hold NaN or infinity, so SQRT of a negative
number, LOG of zero or less (or to a base of zero or less, or 1) and COT of zero stop with error 3623, "An invalid floating point operation occurred."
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


def _not_a_base(x: exp.Expression) -> exp.Condition:
    """A logarithm's base of 0 or less has no answer, and a base of 1 divides by LOG(1), which is 0."""
    return exp.or_(_not_positive(x), exp.EQ(this=x.copy(), expression=exp.Literal.number(1)))


_Check = tuple[str, Callable[[exp.Expression], exp.Condition]]
# The node, each argument it checks with when that argument has no answer, and T-SQL's message for it
_CHECKS: dict[type, tuple[tuple[_Check, ...], str]] = {
    exp.Asin: ((("this", _outside_one),), DOMAIN),
    exp.Acos: ((("this", _outside_one),), DOMAIN),
    exp.Sqrt: ((("this", _negative),), INVALID),
    exp.Ln: ((("this", _not_positive),), INVALID),  # LOG(x)
    # LOG(x, base) and LOG10(x): the value is the second argument, the base the first
    exp.Log: ((("expression", _not_positive), ("this", _not_a_base)), INVALID),
    exp.Cot: ((("this", _zero),), INVALID),
}
CHECKED = tuple(_CHECKS)  # tsql_parts refuses a column named like the lambda's parameter next to any of these


def rewrite(tree: exp.Expression) -> None:
    """The checks above around each call in ``tree``, and each ``RAND()`` without a seed as one value per query."""
    node: exp.Expression
    for node in reversed(list(tree.find_all(*_CHECKS))):  # inner first, so an outer call binds the checked inner one
        checks, message = _CHECKS[type(node)]
        present = tuple((key, bad) for key, bad in checks
                        if isinstance(node.args.get(key), exp.Expression) and not isinstance(node.args[key], exp.Null))
        if present:
            node.replace(_checked(node, present, message))
    for rand in list(tree.find_all(exp.Rand)):
        if rand.this is None:  # RAND(seed) is refused by name when the SQL is written
            rand.replace(exp.Subquery(this=exp.select(exp.Rand())))


def _checked(node: exp.Expression, checks: tuple[_Check, ...], message: str) -> exp.Expression:
    """``node`` with each checked argument read once: T-SQL's error when any check holds, else the call."""
    call = node.copy()
    fields: list[exp.Expression] = []
    bad: list[exp.Condition] = []
    for name, (key, check) in zip("ab", checks, strict=False):
        part = exp.column(name, table=_BOUND)
        call.set(key, part.copy())
        bad.append(check(part))
        fields.append(exp.PropertyEQ(this=exp.to_identifier(name),  # a float_expression, as each page has it
                                     expression=exp.Cast(this=node.args[key].copy(), to=exp.DataType.build("DOUBLE"))))
    error = exp.Cast(this=exp.Anonymous(this="error", expressions=[exp.Literal.string(message)]),
                     to=exp.DataType.build("DOUBLE"))
    body = exp.Case(ifs=[exp.If(this=exp.or_(*bad), true=error)], default=call)
    pack = exp.Anonymous(this="STRUCT_PACK", expressions=fields)
    bound = exp.func("LIST_TRANSFORM", exp.Array(expressions=[pack]),
                     exp.Lambda(this=body, expressions=[exp.to_identifier(_BOUND)]))
    return exp.Bracket(this=bound, expressions=[exp.Literal.number(1)], offset=1)
