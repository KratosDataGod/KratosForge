"""WR-1330: functions every DuckDB connection that runs translated T-SQL has, registered by ``keep_try_cast``.

``__kf_decimal_exact(op, a, b, scale)`` works out ``a op b`` of two decimals given as text exactly, at the result's
``scale``, for the arithmetic whose exact digits don't fit DuckDB's 38-digit decimals (decimal(25,20) times
decimal(25,20), say). T-SQL works these out exactly and reduces the result to 38 digits ("Precision, scale, and
length"): ``+``, ``-`` and ``*`` round half away from zero at the result's scale, and ``/`` cuts toward zero, as
localdata/tsql.py's native division does. The translator calls it only where the native SQL can't hold the digits,
so the common path stays native. It reads nothing but its arguments and gives the same answer for the same ones.
"""

from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_UP, Context, Decimal, InvalidOperation

import duckdb

DECIMAL_EXACT = "__kf_decimal_exact"
_CONTEXT = Context(prec=200)  # two 38-digit numbers multiply to at most 77 digits; 200 keeps every quotient digit
_OPS = {"+": _CONTEXT.add, "-": _CONTEXT.subtract, "*": _CONTEXT.multiply, "/": _CONTEXT.divide}


def decimal_exact(op: str, a: str | None, b: str | None, scale: int) -> str | None:
    """``a op b`` exactly, as text at ``scale`` places; None when a side is NULL. ``/`` by zero is None: the
    translator stops on a zero divisor before it calls this."""
    if a is None or b is None or op not in _OPS:
        return None
    try:
        x, y = Decimal(a), Decimal(b)
        if op == "/" and y == 0:
            return None
        exact = _OPS[op](x, y)
        rounded = exact.quantize(Decimal(1).scaleb(-scale), rounding=ROUND_DOWN if op == "/" else ROUND_HALF_UP,
                                 context=_CONTEXT)
    except InvalidOperation:
        return None
    return format(rounded, "f")


def register(con: duckdb.DuckDBPyConnection) -> None:
    """``con`` with the functions above, once."""
    from duckdb.sqltypes import INTEGER, VARCHAR
    try:
        con.create_function(DECIMAL_EXACT, decimal_exact, [VARCHAR, VARCHAR, VARCHAR, INTEGER], VARCHAR,
                            side_effects=False)
    except duckdb.Error as exc:  # already registered on this connection
        if "already" not in str(exc).lower():
            raise
