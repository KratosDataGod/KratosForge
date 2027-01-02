"""WR-1330: functions every DuckDB connection that runs translated T-SQL has, registered by ``keep_try_cast``.

``__kf_decimal_exact(op, a, b, scale)`` works out ``a op b`` of two decimals given as text exactly, at the result's
``scale``, for the arithmetic whose exact digits don't fit DuckDB's 38-digit decimals (decimal(25,20) times
decimal(25,20), say). T-SQL works these out exactly and reduces the result to 38 digits ("Precision, scale, and
length"): ``+``, ``-`` and ``*`` round half away from zero at the result's scale, and ``/`` cuts toward zero, as
localdata/tsql.py's native division does. The translator calls it only where the native SQL can't hold the digits,
so the common path stays native. It reads nothing but its arguments and gives the same answer for the same ones.
"""

from __future__ import annotations

import re
from decimal import ROUND_DOWN, ROUND_HALF_UP, Context, Decimal

import duckdb

DECIMAL_EXACT = "__kf_decimal_exact"
_CONTEXT = Context(prec=200)  # two 38-digit numbers multiply to at most 77 digits; 200 keeps every quotient digit
_MAX_SCALE = 38
_PLAIN = re.compile(r"-?[0-9]{1,40}(?:\.[0-9]{0,40})?")  # a decimal of up to 38 digits as DuckDB writes it
_OPS = {"+": _CONTEXT.add, "-": _CONTEXT.subtract, "*": _CONTEXT.multiply, "/": _CONTEXT.divide}


def decimal_exact(op: str, a: str | None, b: str | None, scale: int) -> str | None:
    """``a op b`` exactly, as text at ``scale`` places; None when a side is NULL. ``/`` by zero is None: the
    translator stops on a zero divisor before it calls this. Only what the translator passes is worked out: a scale
    of 0 to 38 and sides written as a decimal's text (no exponent, at most 40 digits each side of the point);
    anything else is None."""
    if a is None or b is None or op not in _OPS or not 0 <= scale <= _MAX_SCALE:
        return None
    if not (_PLAIN.fullmatch(a) and _PLAIN.fullmatch(b)):
        return None
    try:
        x, y = Decimal(a), Decimal(b)
        if op == "/" and y == 0:
            return None
        exact = _OPS[op](x, y)
        rounded = exact.quantize(Decimal(1).scaleb(-scale), rounding=ROUND_DOWN if op == "/" else ROUND_HALF_UP,
                                 context=_CONTEXT)
    except ArithmeticError:  # InvalidOperation, Overflow and the rest: not a value the translator passes
        return None
    return format(rounded, "f")


def register(con: duckdb.DuckDBPyConnection) -> None:
    """``con`` with the functions above, once. An object that only stands in for a connection, with no
    create_function, is left as it is."""
    from duckdb.sqltypes import INTEGER, VARCHAR
    create = getattr(con, "create_function", None)
    if create is None:
        return
    try:
        create(DECIMAL_EXACT, decimal_exact, [VARCHAR, VARCHAR, VARCHAR, INTEGER], VARCHAR,
                            side_effects=False)
    except duckdb.Error as exc:  # already registered on this connection
        if "already" not in str(exc).lower():
            raise
    try:  # WR-1033: JSON_MODIFY's function; a learner's package has no T-SQL translator, so nothing calls it there
        from .localdata import tsql_json_modify
    except ImportError:
        return
    try:
        tsql_json_modify.register(con)
    except duckdb.Error as exc:  # already registered on this connection
        if "already" not in str(exc).lower():
            raise
