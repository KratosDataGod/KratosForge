"""Spark's decimal result types for Spark SQL and the DataFrame API on this PC (EA-004, parts 2 and 3).

DuckDB types decimal arithmetic by its own rules: ``decimal(10,2) / decimal(10,2)`` and ``avg`` of a
decimal give DOUBLE, ``decimal(10,2) * decimal(10,2)`` is DECIMAL(18,4) and can overflow where Spark
answers, and ``sum`` is DECIMAL(38,s). A table written from such a query has a different schema from
the one Fabric writes. Spark's DecimalPrecision rules (spark.sql.decimalOperations.allowPrecisionLoss,
on by default) are applied here instead, once the statement's tables are bound to DuckDB views, so the
operands' types are known:

- ``+`` and ``-``: scale max(s1, s2), precision max(p1 - s1, p2 - s2) + scale + 1;
- ``*``: precision p1 + p2 + 1, scale s1 + s2;
- ``/``: scale max(6, s1 + p2 + 1), precision p1 - s1 + s2 + scale;
- a precision over 38 keeps the whole digits and drops scale down to 6 (DecimalType.adjustPrecisionScale);
- ``sum``: decimal(min(38, p + 10), s), NULL when it overflows (ANSI off);
- ``avg``: decimal(min(38, p + 4), min(38, s + 4));
- ``%`` (and ``pmod``): scale max(s1, s2), precision min(p1 - s1, p2 - s2) + scale;
- ``div``: BIGINT, the quotient truncated toward zero, NULL for a zero divisor;
- ``round`` and ``bround`` of a DOUBLE or FLOAT: the shortest decimal text of the value, rounded half up
  (half even) and turned back into a double, as Spark's RoundBase reads BigDecimal(Double.toString(x));
- ``round``, ``ceil`` and ``floor`` to ``d`` places (0 when not given): scale min(s, d) (0 for
  a negative ``d``), precision p - s + 1 + scale (at least 1 - d for a negative ``d``); ``ceil`` and
  ``floor`` of a decimal(p, 0) keep its type.

An integer operand counts as decimal(3,0), (5,0), (10,0) or (20,0) for TINYINT to BIGINT, and an integer
literal as decimal(digits, 0); a number literal with a point is a decimal, as in Spark. Division and avg
are exact, rounded half up as Spark rounds, whenever the scaled dividend fits in 38 digits; a larger
one is computed through DOUBLE and cast to Spark's type. ``+``, ``-`` and ``*`` are exact when Spark's
precision fits in 38 digits; past it, Spark's exact result is worked out by __kf_decimal_op (a Python function
each Spark SQL connection has, WR-174) and rounded half up to Spark's narrower scale, NULL when it doesn't fit
(ANSI off) or Spark's NUMERIC_VALUE_OUT_OF_RANGE (ANSI on). An operand of any other type, or one
whose type can't be worked out, leaves the expression as it was. What still differs is listed in
docs/sql-compatibility.md (LOC-005).
"""

from __future__ import annotations

import logging
import re
from typing import Any, cast

from sqlglot import exp
from sqlglot.optimizer.annotate_types import annotate_types
from sqlglot.optimizer.qualify import qualify
from sqlglot.schema import MappingSchema

from .duckdb_rows import duckdb_major

log = logging.getLogger(__name__)

MAX = 38
_INTEGERS = {exp.DataType.Type.TINYINT: 3, exp.DataType.Type.SMALLINT: 5, exp.DataType.Type.INT: 10,
             exp.DataType.Type.BIGINT: 20}
_ARITHMETIC = (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod, exp.IntDiv)
_AGGREGATES = (exp.Sum, exp.Avg)
_ROUNDING = (exp.Round, exp.Ceil, exp.Floor)
# sql.parse writes pmod and bround out as a CASE (its template names the function in the node's meta);
# the CASE as a whole takes Spark's type for the function: Remainder's for pmod, RoundBase's for bround.
_WRITTEN = ("PMOD", "BROUND")
# round, bround, ceil and floor calls (a double's round and ceil are Spark's), not a column named "around"
# median, percentile and quantile calls, as the DataFrame API writes them (spark_compat.median)
_QUANTILE_CALL = re.compile(r"\b(?:MEDIAN|QUANTILE(?:_CONT)?|PERCENTILE(?:_CONT)?)\s*\(", re.I)
_ROUND_CALL = re.compile(r"\b(?:B?ROUND|ROUND_EVEN|CEIL(?:ING)?|FLOOR)\s*\(", re.I)


# Each rewritten operation nests its operands a few brackets deeper (a whole-number + is written out as
# Java's wrap-around), and sqlglot writes SQL by recursion, so about 35 rewrites inside one another can't be
# written at all (sql_dialects.TOO_DEEP), after work that grows with the square of the chain. Past this many,
# the rewrite isn't tried: the statement keeps DuckDB's types, and that is logged.
MAX_NESTED_TARGETS = 30


def _too_nested(targets: list[Any]) -> bool:
    """Whether more than MAX_NESTED_TARGETS of ``targets`` sit inside one another anywhere."""
    ids = {id(t) for t in targets}
    for node in targets:
        depth, parent = 1, node.parent
        while parent is not None:
            depth += id(parent) in ids
            if depth > MAX_NESTED_TARGETS:
                log.info("Spark decimal types not applied: more than %d operations inside one another",
                         MAX_NESTED_TARGETS)
                return True
            parent = parent.parent
    return False


def _targets(statement: exp.Expr) -> list[Any]:
    """The nodes whose result type Spark's rules set, outermost first (as find_all walks)."""
    return [n for n in statement.walk() if isinstance(n, (*_ARITHMETIC, *_AGGREGATES, *_ROUNDING)) or _written(n)
            or (isinstance(n, exp.Anonymous) and _BROUND in n.meta)]


def _written(node: exp.Expr) -> str | None:
    """"PMOD" or "BROUND" for the CASE sql.parse wrote that function out as, else None."""
    from .sql import SPARK_FUNCTION
    name = node.meta.get(SPARK_FUNCTION) if isinstance(node, exp.Case) else None
    return name if name in _WRITTEN else None


def _zero_guard(node: Any) -> bool:
    """Whether ``node`` is Databricks SQL's check that a division's divisor isn't 0 (sql._ansi_divisions),
    a CASE typed as the division it holds."""
    return isinstance(node, exp.Case) and bool(node.meta.get(ZERO_GUARD))


ZERO_GUARD = "kf_zero_guard"
# sql._read_once_forms' marks on a division's operands and on pmod's: an operand rewritten here keeps them,
# so the form can still find it.
READ_ONCE_MARKS = ("kf_dividend", "kf_divisor", "kf_pmod_n", "kf_pmod_a")


def _operands(node: exp.Expr) -> list[Any]:
    if isinstance(node, exp.Anonymous):  # a marked round_even (_read_bround_calls)
        return list(node.expressions)
    if _written(node):
        last = node.args.get("default")  # ELSE (a) % (b), or ELSE ROUND(x, places)
        while last is not None and _zero_guard(last):  # Databricks SQL's check of pmod's % (sql._ansi_divisions)
            last = last.args.get("default")
        if isinstance(last, exp.Mod):
            return [last.this, last.expression]
        if isinstance(last, exp.Round):
            return [last.this, last.args.get("decimals")]
        return []
    if isinstance(node, _ROUNDING):
        return [node.this]
    return [node.this, node.args.get("expression")]


_KEY = "kf_decimal"
# The rewrite's lambda parameters. DuckDB takes a column of the same name before a lambda parameter, so a
# statement that can see a column of either name is left as it was.
_LAMBDAS = ("kf_decv", "kf_decn", "kf_decsum", "kf_decd", "kf_decq")


def _adjust(precision: int, scale: int) -> tuple[int, int]:
    if precision <= MAX:
        return precision, scale
    whole = precision - scale
    return MAX, max(MAX - whole, min(scale, 6))


def lateral_view_types(copy: exp.Expr, schema: MappingSchema | dict[str, Any] | None) -> None:
    """The columns a LATERAL VIEW makes, typed in the typed ``copy`` as Spark types them: explode's column of an
    array is one element, posexplode's are an INT and an element, explode's of a map a key and a value; any other
    generator's are left unknown. sqlglot gave the column the whole array's type, so a UNION of 1 and an exploded
    column stopped with (INT, ARRAY<INT>) where Spark answers (WR-1087). The rest of ``copy`` is typed again."""
    fixed: list[exp.Expr] = []
    for lateral in list(copy.find_all(exp.Lateral)):
        alias = lateral.args.get("alias")
        if not lateral.args.get("view") or not isinstance(alias, exp.TableAlias):
            continue
        names = [c.name for c in alias.columns]
        function = lateral.this
        given = function.this.type if isinstance(function, exp.Func) and isinstance(function.this, exp.Expr) else None
        parts = list(given.expressions) if isinstance(given, exp.DataType) else []
        types: list[exp.DataType | None] = [None] * len(names)
        if isinstance(function, (exp.Posexplode, exp.PosexplodeOuter)):  # a kind of Explode to sqlglot: first
            if given is not None and given.this == exp.DataType.Type.ARRAY and len(parts) == 1 and len(names) == 2:
                types = [exp.DataType.build("INT"), parts[0]]
        elif isinstance(function, (exp.Explode, exp.ExplodeOuter)):
            if given is not None and given.this == exp.DataType.Type.ARRAY and len(parts) == 1 == len(names):
                types = [parts[0]]
            elif given is not None and given.this == exp.DataType.Type.MAP and len(parts) == 2 == len(names):
                types = [parts[0], parts[1]]
        # sqlglot types an array of decimals ARRAY<DOUBLE>, where Spark keeps the decimal: left unknown
        types = [None if t is not None and t.this == exp.DataType.Type.DOUBLE else t for t in types]
        for column in copy.find_all(exp.Column):
            if column.table == alias.name and column.name in names:
                found = types[names.index(column.name)]
                # an unknown column keeps a placeholder through the typing below, which retypes UNKNOWN ones
                column.type = found.copy() if found is not None else exp.DataType.build(_LATERAL_UNKNOWN, udt=True)
                fixed.append(column)
    if not fixed:
        return
    keep = {id(c) for c in fixed}
    for node in copy.walk():
        if id(node) not in keep and not isinstance(node, exp.DataType):
            node.type = None
    annotate_types(copy, schema=schema, dialect="spark", overwrite_types=False)
    for node in copy.walk():
        if isinstance(node.type, exp.DataType) and node.type.args.get("kind") == _LATERAL_UNKNOWN:
            node.type = exp.DataType.build("UNKNOWN")


_LATERAL_UNKNOWN = "kf_lateral_unknown"


def _literal_type(node: exp.Literal) -> tuple[int, int] | None:
    if node.is_string:
        return None
    text = node.this.lstrip("+-")
    if "e" in text.lower():
        return None  # 1e3 is a DOUBLE in Spark
    whole, _, fraction = text.partition(".")
    digits = len((whole + fraction).lstrip("0")) or 1
    return max(digits, len(fraction)), len(fraction)


def _suffixed_literal(node: exp.Expr) -> tuple[str, int] | None:
    """A whole number written with Spark's L, S or Y suffix (7L): a literal still, which Spark sizes by its digits
    beside a decimal (DecimalType.fromLiteral), so 7L is decimal(1, 0), not a bigint's decimal(20, 0) (WR-1302).
    sqlglot reads 7L as TRY_CAST(7 AS BIGINT) with no other argument; a cast the query writes carries them all."""
    if (isinstance(node, exp.TryCast) and set(node.args) <= {"this", "to", "requires_string"}
            and node.to.this in _INTEGERS):
        number = node.this.this if isinstance(node.this, exp.Neg) else node.this  # -7L, folded to TRY_CAST(-7 ...)
        if not isinstance(number, exp.Literal) or number.is_string:
            return None
        found = _literal_type(number)
        if found is not None and not found[1]:
            return ("int", found[0])
    return None


def _suffix_type(node: exp.Expr) -> int | None:
    """The _INTEGERS precision of the type a suffixed literal names (20 for 7L), or None for any other node."""
    return _INTEGERS[node.to.this] if _suffixed_literal(node) is not None else None  # type: ignore[attr-defined]


def _decimal(node: exp.Expr, typed: dict[int, tuple[int, int] | tuple[str, int]], annotated: dict[int, exp.Expr]
             ) -> tuple[int, int] | tuple[str, int] | None:
    """Spark's (precision, scale) for ``node`` as a decimal operand, "int" for a whole-number column,
    or None when it is anything else."""
    from .spark_complex import TYPED

    given = (
        node.type if node.meta.get(TYPED) else None
    )  # a rewrite that keeps its type, as a Spark cast's
    if isinstance(given, exp.DataType) and given.this in _INTEGERS:
        return ("int", _INTEGERS[given.this])
    if isinstance(given, exp.DataType) and given.this == exp.DataType.Type.DECIMAL:
        # a Spark cast to a decimal (sql.spark_decimal_cast): its type, not sqlglot's reading of the CASE
        params = [str(p.this.this) for p in given.expressions if isinstance(p.this, exp.Literal)]
        if len(params) == 2 == len(given.expressions) and all(p.isdigit() for p in params):
            return int(params[0]), int(params[1])
    while isinstance(node, exp.Paren) or _zero_guard(node):
        node = node.this if isinstance(node, exp.Paren) else node.args["default"]
    if id(node) in typed:
        return typed[id(node)]
    if isinstance(node, exp.Literal):
        found = _literal_type(node)
        if found is None:
            return None
        return found if found[1] else ("int", found[0])
    if isinstance(node, exp.Neg):
        return _decimal(node.this, typed, annotated)
    if (suffixed := _suffixed_literal(node)) is not None:
        return suffixed
    copy = annotated.get(id(node))
    kind = copy.type if copy is not None else None
    if not isinstance(kind, exp.DataType):
        return None
    if kind.this in _INTEGERS:
        return ("int", _INTEGERS[kind.this])
    if kind.this == exp.DataType.Type.DECIMAL:
        params = [str(p.this.this) for p in kind.expressions if isinstance(p.this, exp.Literal)]
        if len(params) == 2 == len(kind.expressions) and all(p.isdigit() for p in params):
            return int(params[0]), int(params[1])
    return None


def _operand(found: tuple[int, int] | tuple[str, int]) -> tuple[int, int]:
    """An integer operand as Spark widens it to a decimal: a literal by its digits, a column by its type."""
    if found[0] == "int":
        return int(found[1]), 0
    return int(found[0]), int(found[1])


def _with_args(template: str, args: list[exp.Expr]) -> exp.Expr:
    from .sql import _with_args as put
    return put(template, args)  # type: ignore[arg-type]  # sql's helper is typed for Expression, the same nodes


def _unscaled(value: str, scale: int) -> str:
    """``value`` (a decimal) as the HUGEINT of its digits at ``scale``: exact for any 38 digits."""
    return f"CAST(REPLACE(CAST(CAST({value} AS DECIMAL(38, {scale})) AS VARCHAR), '.', '') AS HUGEINT)"


def _divide(dividend: str, divisor: str, s1: int, s2: int, precision: int, scale: int, exact_op: bool = False,
            ansi: bool = False) -> str | None:
    """DuckDB SQL for Spark's decimal division of ``dividend`` (scale s1) by ``divisor`` (scale s2),
    as decimal(precision, scale), rounded half up; NULL for a zero divisor (ANSI off). A dividend that, scaled,
    needs more than 38 digits is worked out by __kf_decimal_op with ``exact_op`` (WR-190), else through DOUBLE; on
    that path a quotient past the type is NULL, or with ``ansi`` Spark's NUMERIC_VALUE_OUT_OF_RANGE."""
    shift = scale + s2 - s1
    if shift < 0 or shift > MAX or scale >= MAX:
        return None
    power = "1" + "0" * shift
    unit = "0." + "0" * (scale - 1) + "1" if scale else "1"
    exact = (f"CAST(CAST(SIGN(kf_decn.n) * SIGN(kf_decn.d) * ((ABS(kf_decn.n) * {power}::HUGEINT) // ABS(kf_decn.d) + "
             f"CASE WHEN (ABS(kf_decn.n) * {power}::HUGEINT) % ABS(kf_decn.d) >= "
             f"ABS(kf_decn.d) - (ABS(kf_decn.n) * {power}::HUGEINT) % ABS(kf_decn.d) THEN 1 ELSE 0 END) AS DECIMAL(38, 0)) "
             f"* CAST('{unit}' AS DECIMAL({scale + 1}, {scale})) AS DECIMAL({precision}, {scale}))")
    limit = "1" + "0" * (MAX - shift)
    rough = f"CAST(CAST(kf_decn.a AS DOUBLE) / CAST(kf_decn.b AS DOUBLE) AS DECIMAL({precision}, {scale}))"
    if exact_op:
        message = exp.Literal.string(_PAST_TYPE_CODE).sql("duckdb")
        tail = exp.Literal.string(PAST_TYPE.format(precision=precision, scale=scale)).sql("duckdb")
        over = f"ERROR({message} || ltrim(kf_decq, '!') || {tail})" if ansi else "NULL"
        rough = (f"(LIST_TRANSFORM([__kf_decimal_op(CAST(kf_decn.a AS VARCHAR), CAST(kf_decn.b AS VARCHAR), '/', {scale})], "
                 f"kf_decq -> CASE WHEN kf_decq IS NULL THEN NULL WHEN TRY_CAST(ltrim(kf_decq, '!') AS DECIMAL({precision}, "
                 f"{scale})) IS NULL THEN {over} ELSE CAST(ltrim(kf_decq, '!') AS DECIMAL({precision}, {scale})) END))[1]")
    return (f"(LIST_TRANSFORM([{{'a': {dividend}, 'b': {divisor}}}], kf_decv -> "
            f"(LIST_TRANSFORM([{{'a': kf_decv.a, 'b': kf_decv.b, 'n': {_unscaled('kf_decv.a', s1)}, "
            f"'d': {_unscaled('kf_decv.b', s2)}}}], kf_decn -> CASE WHEN kf_decn.n IS NULL OR kf_decn.d IS NULL OR kf_decn.d = 0 "
            f"THEN NULL WHEN ABS(kf_decn.n) < {limit}::HUGEINT THEN {exact} ELSE {rough} END))[1]))[1]")


# Spark's error for a decimal +, - or * whose rounded result doesn't fit its type, with ANSI mode on (Decimal.toPrecision,
# as Databricks SQL runs); with ANSI off, as Fabric runs Spark, it is NULL. The value is put in front of it.
PAST_TYPE = (" cannot be represented as Decimal({precision}, {scale}). If necessary set ansi_mode to \"false\" to "
             "bypass this error, and return NULL instead.")
_PAST_TYPE_CODE = "[NUMERIC_VALUE_OUT_OF_RANGE] "


# The places each operand of a product past 38 digits is tried at natively, before __kf_decimal_op (_past_max)
_NATIVE_PLACES = 9


def _past_max(op: str, scale: int, ansi: bool, s1: int, s2: int) -> str:
    """DuckDB SQL for Spark's ``fj_arg0 op fj_arg1`` (decimals of scale ``s1`` and ``s2``, or whole numbers) when its
    exact result needs more than 38 digits: rounded half up to ``scale`` places as Spark 3.5 rounds, as
    DECIMAL(38, scale). NULL when that doesn't fit, or with ``ansi`` Spark's error.

    A row whose exact result DuckDB can hold is worked out natively: for ``+`` and ``-`` at the larger scale, for
    ``*`` with each operand at no more than _NATIVE_PLACES places when it has no digits past them, while the
    result is below half of what that type holds (checked in DOUBLE, so with room to spare). DuckDB's cast to
    ``scale`` rounds half away from zero, as Spark's HALF_UP. Any other row is worked out by __kf_decimal_op."""
    message = exp.Literal.string(_PAST_TYPE_CODE).sql("duckdb")
    tail = exp.Literal.string(PAST_TYPE.format(precision=MAX, scale=scale)).sql("duckdb")
    over = f"ERROR({message} || substr(kf_decv, 2) || {tail})" if ansi else "NULL"
    a, b = "kf_decn.a", "kf_decn.b"
    if op == "*":
        u, v = min(s1, _NATIVE_PLACES), min(s2, _NATIVE_PLACES)
        left, right = f"TRY_CAST({a} AS DECIMAL({MAX}, {u}))", f"TRY_CAST({b} AS DECIMAL({MAX}, {v}))"
        room = MAX - max(u + v, scale)
        fits = (f"abs(CAST({a} AS DOUBLE)) * abs(CAST({b} AS DOUBLE)) < 5e{room - 1} AND "
                f"{left} = {a} AND {right} = {b}")  # the cheapest test first
        native = f"CAST({left} * {right} AS DECIMAL({MAX}, {scale}))"
    else:
        room = MAX - max(s1, s2, scale)
        fits = f"abs(CAST({a} AS DOUBLE)) + abs(CAST({b} AS DOUBLE)) < 5e{room - 1}"
        native = f"CAST(CAST({a} AS DECIMAL({MAX}, {s1})) {op} CAST({b} AS DECIMAL({MAX}, {s2})) AS DECIMAL({MAX}, {scale}))"
    exact = (f"(LIST_TRANSFORM([__kf_decimal_op(CAST({a} AS VARCHAR), CAST({b} AS VARCHAR), '{op}', {scale})], "
             f"kf_decv -> CASE WHEN kf_decv IS NULL THEN NULL WHEN starts_with(kf_decv, '!') THEN {over} "
             f"ELSE CAST(kf_decv AS DECIMAL({MAX}, {scale})) END))[1]")
    return (f"(LIST_TRANSFORM([{{'a': fj_arg0, 'b': fj_arg1}}], kf_decn -> CASE WHEN {a} IS NULL OR {b} IS NULL "
            f"THEN NULL WHEN {fits} THEN {native} ELSE {exact} END))[1]")


def _decimal_op(left: Any, right: Any, op: Any, scale: Any) -> Any:
    """__kf_decimal_op: each row's ``left op right`` (decimal text; op is +, -, * or /) exactly, rounded half up to
    ``scale`` places, as plain text; the same with "!" in front when it has more than 38 digits; NULL when either side
    is NULL, or for a zero divisor."""
    import decimal

    import pyarrow as pa
    context = decimal.Context(prec=200, rounding=decimal.ROUND_HALF_UP)
    out: list[str | None] = []
    for a, b, o, s in zip(left.to_pylist(), right.to_pylist(), op.to_pylist(), scale.to_pylist(), strict=True):
        if a is None or b is None or o is None or s is None:
            out.append(None)
            continue
        x, y = decimal.Decimal(a), decimal.Decimal(b)
        if o == "/":
            if not y:
                out.append(None)
                continue
            # cut, not rounded, at 200 digits (more than any quotient's whole digits and scale), so the one
            # rounding below is the only one: a quotient just under a half stays under it
            exact = decimal.Context(prec=200, rounding=decimal.ROUND_DOWN).divide(x, y)
        else:
            exact = context.multiply(x, y) if o == "*" else context.add(x, y) if o == "+" else context.subtract(x, y)
        rounded = exact.quantize(decimal.Decimal(1).scaleb(-s), context=context)
        text = format(rounded, "f")
        out.append(text if abs(rounded) < decimal.Decimal(10) ** (MAX - s) else "!" + text)
    return pa.array(out, pa.string())


def register(con: Any) -> None:
    """Add __kf_decimal_op (_decimal_op) to DuckDB connection ``con``, as each Spark SQL connection does."""
    from duckdb.sqltypes import INTEGER, VARCHAR
    con.create_function("__kf_decimal_op", _decimal_op, [VARCHAR, VARCHAR, VARCHAR, INTEGER], VARCHAR, type="arrow",
                        null_handling="special", side_effects=False)


# Spark's error for a decimal sum (or an average's) past its type with ANSI mode on, which Databricks SQL runs
# with (Sum's CheckOverflowInSum); with ANSI off, as Fabric runs Spark, it is NULL.
SUM_OVERFLOW = ("[ARITHMETIC_OVERFLOW] Overflow in sum of decimals. If necessary set ansi_mode to false to bypass "
                "this error.")


def _summed(value: str, total: tuple[int, int], ansi: bool) -> str:
    """``value`` (a sum, at the decimal's scale) as decimal ``total``: NULL when its whole part has more
    digits than the type holds, or with ``ansi`` an error. DuckDB's own sum can hold such a value in a
    DECIMAL(38) without complaint, so the digits are counted."""
    whole = total[0] - total[1]
    over = "NULL" if not ansi else f"ERROR({exp.Literal.string(SUM_OVERFLOW).sql('duckdb')})"
    return (f"(LIST_TRANSFORM([{value}], kf_decsum -> CASE WHEN kf_decsum IS NULL THEN NULL "
            f"WHEN length(regexp_extract(CAST(kf_decsum AS VARCHAR), '^-?([0-9]*)', 1)) <= {whole} "
            f"THEN TRY_CAST(kf_decsum AS DECIMAL({total[0]}, {total[1]})) ELSE {over} END))[1]")


def _digit_sum(argument: exp.Expr, scale: int) -> tuple[exp.Expr, str]:
    """A sum of ``argument``'s digits at ``scale`` as a BIGNUM, and the template turning ``fj_arg0`` (that
    sum) back into the decimal's text. A DECIMAL(38) sum stops with DuckDB's own overflow error past 38
    digits (DuckDB 2), before Spark's NULL can be given; a BIGNUM has no such limit."""
    digits = _with_args(f"CAST({_unscaled('fj_arg0', scale)} AS BIGNUM)", [argument])
    if not scale:
        return digits, "CAST(fj_arg0 AS VARCHAR)"
    text = (f"(LIST_TRANSFORM([CAST(fj_arg0 AS VARCHAR)], kf_decd -> CASE WHEN kf_decd IS NULL THEN NULL ELSE "
            f"(CASE WHEN starts_with(kf_decd, '-') THEN '-' ELSE '' END) || "
            f"left(lpad(ltrim(kf_decd, '-'), CAST(greatest(length(kf_decd), {scale + 1}) AS INTEGER), '0'), -{scale}) || '.' || "
            f"right(lpad(ltrim(kf_decd, '-'), CAST(greatest(length(kf_decd), {scale + 1}) AS INTEGER), '0'), {scale}) END))[1]")
    return digits, text


def _wrapper(node: exp.Expr) -> exp.Expr:
    """The aggregate with the FILTER and OVER clauses around it, which a rewrite keeps."""
    top = node
    while isinstance(top.parent, (exp.Filter, exp.Window)) and top.parent.this is top:
        top = top.parent
    return top


def _rewrap(top: exp.Expr, inner: exp.Expr, replacement: exp.Expr) -> exp.Expr:
    copy = top.copy()
    if top is inner:
        return replacement
    target = copy
    while target.this is not None and not isinstance(target.this, type(inner)):
        target = target.this
    target.set("this", replacement)
    return copy


def _schema(conn: Any) -> MappingSchema:
    """The connection's tables and views by name; a temp view wins over a table of the same name. Names
    are kept in lower case, as qualify reads Spark's names (case-insensitive) in lower case (#2663)."""
    tables: dict[str, dict[str, str]] = {}
    rows = conn.execute("SELECT table_name, column_name, data_type FROM duckdb_columns() "
                        "WHERE NOT internal ORDER BY database_name = 'temp' DESC, column_index").fetchall()
    for table, column, kind in rows:
        # DuckDB names the type of an untyped NULL "NULL", quoted (a view's array() column is "NULL"[]), which
        # sqlglot can't read, so the column was of no known type: an array, map or struct of it is one (WR-398)
        tables.setdefault(table.lower(), {}).setdefault(column.lower(), kind.replace('"NULL"', "NULL"))
    return MappingSchema(cast(dict[str, object], tables), dialect="duckdb", normalize=False)


def spark_decimal_types(statement: exp.Expr, conn: Any, ansi: bool = False) -> exp.Expr:
    """``statement`` with Spark's decimal result types (see the module docstring). Its tables must be
    bound to the connection's views already. A statement whose types can't be worked out is returned
    as it was. median, percentile and percentile_cont of an interval are Spark's here too (WR-178), as this is
    where each Spark SQL statement is typed against its connection."""
    from .spark_aggregates import interval_quantiles
    from .spark_builtins_sql import INTERVAL_TYPEOF, WINDOW_STRUCT, interval_typeof_names, window_time_types
    statement = interval_quantiles(statement, conn)
    if any(n.meta.get(INTERVAL_TYPEOF) for n in statement.walk()):  # typeof(dt - dt): interval day (WR-1365)
        statement = interval_typeof_names(statement, _schema(conn))  # type: ignore[arg-type]  # as window_time_types
    if any(n.meta.get(WINDOW_STRUCT) for n in statement.find_all(exp.Struct)):
        statement = window_time_types(statement, _schema(conn))  # type: ignore[arg-type]  # Expr is Expression here
    targets = _targets(statement)
    if not targets or _too_nested(targets):
        return statement
    try:
        schema = _schema(conn)
        if _sees_lambda_name(statement, schema):
            log.info("Spark decimal types not applied: a column is named like the rewrite's lambdas %s", _LAMBDAS)
            return statement
        names = _output_names(statement, conn, targets)
        if names is None:
            return statement
        root = _retype(statement, targets, schema, ansi, past_max=_has_decimal_op(conn))
    except Refused:
        _unmark(statement)
        raise
    except Exception as exc:  # noqa: BLE001 - a type fix only: any failure runs the statement unchanged; logged
        # Only a type fix: a statement sqlglot can't type runs with DuckDB's types, as before, and says so.
        log.info("Spark decimal types not applied: %s: %s", type(exc).__name__, exc)
        return _unmark(statement)
    # An unnamed column keeps the name it had before the rewrite, not the rewritten SQL.
    for select, index, name in names:
        projection = select.expressions[index]
        select.expressions[index].replace(exp.alias_(projection, name, quoted=True))
    return root


_FRAME = "kf_frame"
# DuckDB writes a column's lambda back as (lambda x: ...); quoted text is matched first and kept
# a variable is a name, or one in quotes as sql.duckdb_sql writes this PC's own, "=cast" (WR-385)
_PAREN_LAMBDA = re.compile(r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|\(lambda (?:[A-Za-z_]\w*|"[^"]+")(?:, (?:[A-Za-z_]\w*|"[^"]+"))*: """)
_TWO_VARIABLE_LAMBDA = re.compile(r"""\(lambda (?:[A-Za-z_]\w*|"[^"]+"), """)
_QUOTED_OR_PAREN = re.compile(r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|[()]""")


def _bare_lambdas(text: str) -> str:
    """``text`` with each (lambda x: ...) DuckDB wrote as a function's argument written without its parentheses,
    lambda x: ..., which sqlglot reads as a lambda (in parentheses it doesn't, and x -> ... in parentheses is
    JSON's arrow there). ``text`` as it was when a parenthesis isn't closed. One pass over ``text``."""
    opened: list[tuple[int, bool]] = []  # each open parenthesis's place, and whether it opens a lambda
    drop: list[int] = []
    for q in _QUOTED_OR_PAREN.finditer(text):
        if q[0] == "(":
            opened.append((q.start(), _PAREN_LAMBDA.match(text, q.start()) is not None))
        elif q[0] == ")" and opened:
            start, is_lambda = opened.pop()
            if is_lambda:
                drop += [start, q.start()]
    if any(is_lambda for _, is_lambda in opened):
        return text
    if not drop:
        return text
    drop.sort()
    return "".join(text[a + 1:b] for a, b in zip([-1, *drop], [*drop, len(text)], strict=True))


def decimal_rules_apply(expressions: list[str], columns: list[tuple[str, str]]) -> bool:
    """Whether spark_decimal_columns can change any of ``expressions``: Spark's rules only change an
    expression with a decimal operand, a double's round and bround (_double_round), which may be a
    literal or a cast in a frame with no double, or F.median of an interval column (WR-192)."""
    return bool(expressions) and (any(_ROUND_CALL.search(e) for e in expressions)
                                  or any(t.upper().startswith("DECIMAL") for _, t in columns)
                                  or _interval_quantiles_apply(expressions, columns))


def _interval_quantiles_apply(expressions: list[str], columns: list[tuple[str, str]]) -> bool:
    """Whether any of ``expressions`` may be F.median of an interval column: Spark gives an interval, where its
    cast to DOUBLE gave NULL here (WR-192)."""
    return any(t.upper().startswith("INTERVAL") for _, t in columns) and any(
        _QUANTILE_CALL.search(e) for e in expressions)


def spark_decimal_columns(expressions: list[str], columns: list[tuple[str, str]], conn: Any = None,
                          past_max: bool | None = None) -> list[tuple[str, str | None] | None]:
    """The DataFrame API's side of EA-004 (#1682): for each DuckDB SQL expression over a frame whose
    columns are ``columns`` (name, DuckDB type), the same expression with Spark's decimal result types
    as (DuckDB SQL, its ``AS`` name or None), or None when that changes nothing. Expressions whose
    types can't be worked out are None too, and keep DuckDB's types (logged). ``conn`` is the frame's
    connection: a result past 38 digits is worked out by __kf_decimal_op only when it has it (None: it has).
    ``past_max``, when given, says that in place of reading ``conn``."""
    unchanged: list[tuple[str, str | None] | None] = [None] * len(expressions)
    if not decimal_rules_apply(expressions, columns):
        return unchanged
    intervals = _interval_quantiles_apply(expressions, columns)
    from sqlglot import parse_one

    from .sql import duckdb_sql
    if intervals:  # F.median's cast to DOUBLE (WR-172) is written back as (lambda x: ...), which sqlglot can't read
        expressions = [_bare_lambdas(e) for e in expressions]
    # A two-variable lambda (F.transform's index, WR-1053) doesn't survive sqlglot's read and write, in parentheses
    # or bare: such a column keeps DuckDB's types, and NULL holds its place in the statement read here.
    aside = {i for i, e in enumerate(expressions) if _TWO_VARIABLE_LAMBDA.search(e)}
    expressions = ["NULL" if i in aside else e for i, e in enumerate(expressions)]
    try:
        statement = parse_one(f"SELECT {', '.join(expressions)} FROM {_FRAME}", read="duckdb")
        if not isinstance(statement, exp.Select) or len(statement.expressions) != len(expressions):
            return unchanged
        _read_places_calls(statement)
        before = [duckdb_sql(p) for p in statement.expressions]
        _read_bround_calls(statement)  # after before: a bround of any kind is written as Spark's
        frame: dict[str, str] = {}
        for name, kind in columns:
            frame.setdefault(name.lower(), kind)  # qualify reads Spark's names in lower case (#2663)
        schema = MappingSchema(cast(dict[str, object], {_FRAME: frame}), dialect="duckdb", normalize=False)
        if intervals:
            from .spark_aggregates import interval_quantiles
            statement = interval_quantiles(statement, None, schema=schema)
        targets = _targets(statement)
        if (not targets and not intervals) or _too_nested(targets):
            return unchanged
        if _sees_lambda_name(statement, schema):
            log.info("Spark decimal types not applied: a column is named like the rewrite's lambdas %s", _LAMBDAS)
            return unchanged
        # past 38 digits only through the frame's connection's __kf_decimal_op: an Academy lab's session has none
        if past_max is None:
            past_max = conn is None or _has_decimal_op(conn)
        root = _retype(statement, targets, schema, past_max=past_max) if targets else statement
        if not isinstance(root, exp.Select):
            return unchanged
        out = unchanged.copy()
        for i, (projection, was) in enumerate(zip(root.expressions, before, strict=True)):
            if i not in aside and duckdb_sql(projection) != was:
                named = isinstance(projection, exp.Alias)
                out[i] = (duckdb_sql(projection.this if named else projection), projection.alias if named else None)
    except Refused:
        raise
    except Exception as exc:  # noqa: BLE001 - a type fix only: any failure runs the statement unchanged; logged
        log.info("Spark decimal types not applied: %s: %s", type(exc).__name__, exc)
        return unchanged
    return out


def _read_places_calls(statement: exp.Expr) -> None:
    """Spark's ceil(x, n) and floor(x, n) where F.expr wrote them for DuckDB (sqlglot's ROUND(CEIL(x *
    POWER(10, n)) / POWER(10, n), n): DuckDB has no ceil to places) put back as the call they are, so
    _rounding types them as Spark does."""
    for node in list(statement.find_all(exp.Round)):
        places = node.args.get("decimals")
        divide = node.this.unnest()
        if not isinstance(divide, exp.Div) or not _power_of_ten(divide.expression, places):
            continue
        call = divide.this
        if not isinstance(call, (exp.Ceil, exp.Floor)) or call.args.get("decimals") is not None:
            continue
        times = call.this.unnest()
        if isinstance(times, exp.Mul) and _power_of_ten(times.expression, places):
            node.replace(type(call)(this=times.this, decimals=places))


_BROUND = "kf_bround_places"  # on a DataFrame round_even call: the places of the F.bround it was written for


def _read_bround_calls(statement: exp.Expr) -> None:
    """F.bround(x, n), which the DataFrame API writes as DuckDB's round_even(x, n), marked so _retype writes it as
    Spark's bround once its argument's Spark type is known (_bround_of): a double is rounded from its decimal text
    there (spark_decimals._double_round). round_even rounds a double's binary value, which DuckDB 2.0.1 does
    exactly, so bround(2.675D, 2) was 2.67 where Spark gives 2.68 (WR-1061)."""
    for node in statement.find_all(exp.Anonymous):
        if node.name.upper() != "ROUND_EVEN" or len(node.expressions) != 2:
            continue
        places = node.expressions[1]
        digits = places.this if isinstance(places, exp.Neg) else places
        if isinstance(digits, exp.Literal) and not digits.is_string and digits.this.isdigit():
            node.meta[_BROUND] = int(places.sql())


def _bround_of(node: exp.Anonymous, typed: dict[int, tuple[int, int] | tuple[str, int]],
               annotated: dict[int, exp.Expr]) -> tuple[exp.Expr, exp.Expr, Any]:
    """A marked round_even (_read_bround_calls) as Spark's bround of its argument, which is already written as
    Spark's (_retype goes innermost first): the half-even CASE sql.parse writes for bround, typed by _rounding,
    with the argument read once. The CASE names it six times, so bround(bround(x, 2), 2) wrote x 36 times."""
    from .spark_builtins_sql import _read_once
    from .sql import SPARK_FUNCTION, _bround
    operand, places = node.expressions
    marker = exp.Case()  # what _rounding reads bround from; the CASE itself is put in below
    marker.meta[SPARK_FUNCTION] = "BROUND"
    case = _read_once(_bround(node.meta[_BROUND]).format("fj_arg0"), [operand])
    found = _rounding(marker, typed, annotated, [operand, places])
    if found is None:
        kind = _decimal(operand, typed, annotated)
        return case, node, kind if kind is not None and kind[0] == "int" else None  # an int's bround is that int
    written, _top, kind = found
    for copy in list(written.find_all(exp.Case)):
        if _written(copy) == "BROUND" and not copy.args.get("default"):
            copy.replace(case)
    return written, node, kind


def _power_of_ten(node: exp.Expr, places: exp.Expr | None) -> bool:
    """``node`` is POWER(10, places) (never so for no places)."""
    return (isinstance(node, exp.Pow) and isinstance(node.this, exp.Literal) and not node.this.is_string
            and node.this.this == "10" and node.expression == places)


def _has_decimal_op(conn: Any) -> bool:
    """Whether ``conn`` has __kf_decimal_op (register), as every Spark SQL connection here does."""
    try:
        # fetchall, not fetchone: DuckDB 2 keeps an unfinished result on the connection until it is read to the end
        return bool(conn.execute("SELECT count(*) FROM duckdb_functions() WHERE function_name = '__kf_decimal_op'"
                                 ).fetchall()[0][0])
    except Exception:  # noqa: BLE001 - without it, a result past 38 digits keeps DuckDB's type, as before; logged
        log.info("Spark decimal types past 38 digits not applied: the connection's functions can't be read")
        return False


def _retype(statement: exp.Expr, targets: list[Any], schema: MappingSchema, ansi: bool = False,
            past_max: bool = True) -> exp.Expr:
    """``statement`` with each of ``targets`` (its arithmetic and sums) given Spark's decimal type, typed
    against ``schema``. Raises when sqlglot can't qualify or type it. ``past_max``: a +, - or * past 38 digits
    is worked out by __kf_decimal_op, which the connection has (else it keeps DuckDB's type)."""
    marked = 0
    for node in targets:
        for operand in _operands(node):
            while isinstance(operand, (exp.Paren, exp.Neg, exp.Distinct)) or _zero_guard(operand):
                if _zero_guard(operand):
                    operand = operand.args["default"]
                    continue
                operand = operand.this if not isinstance(operand, exp.Distinct) else (
                    operand.expressions[0] if len(operand.expressions) == 1 else None)
            if isinstance(operand, exp.Expr):
                operand.meta[_KEY] = marked
                marked += 1
    try:
        copy = qualify(statement.copy(), schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        annotate_types(copy, schema=schema, dialect="spark")
    except Exception:
        _unmark(statement)
        raise
    by_mark = {n.meta[_KEY]: n for n in copy.walk() if _KEY in n.meta}
    annotated: dict[int, exp.Expr] = {}
    for original in statement.walk():
        mark = original.meta.pop(_KEY, None)
        if mark is not None and mark in by_mark:
            annotated[id(original)] = by_mark[mark]
    typed: dict[int, tuple[int, int] | tuple[str, int]] = {}
    # A pmod's or bround's operands as they are now: they sit inside nodes rewritten before it.
    written = {id(node): _operands(node) for node in targets if _written(node)}
    root = statement
    # Innermost first, so an operand that is itself rewritten has its Spark type.
    for node in reversed(targets):
        if isinstance(node, exp.Sub) and _date_difference(node, annotated):
            days = _with_args("TO_DAYS(CAST(fj_arg0 AS INTEGER))", [exp.paren(node.copy())])
            days.meta[DAY_INTERVAL] = True
            if node is root:
                root = days
            else:
                node.replace(days)
            continue
        if isinstance(node, (exp.Add, exp.Sub)) and _date_sum(node, annotated):
            day = exp.cast(exp.paren(node.copy()), exp.DataType.Type.DATE)
            if node is root:
                root = day
            else:
                node.replace(day)
            continue
        replacement = (_bround_of(node, typed, annotated) if isinstance(node, exp.Anonymous) else
                       _rewrite(node, typed, annotated, written.get(id(node)) or _operands(node), ansi, past_max))
        if replacement is None:
            continue
        top = replacement[1]
        new = exp.paren(replacement[0])
        new.meta.update({key: top.meta[key] for key in READ_ONCE_MARKS if key in top.meta})
        typed[id(new)] = replacement[2]
        typed[id(new.this)] = replacement[2]
        written_as = new.this.to if isinstance(new.this, exp.Cast) else None
        if replacement[2] is None and written_as is not None and written_as.this in (
                exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT):
            # a double's round or bround is still one to the call around it (WR-938: round(round(x, 0), -1) of
            # NaN was DuckDB's ROUND of the rewrite, 0.0)
            new.this.type = written_as
            annotated[id(new.this)] = new.this
        if top is root:
            root = new
        else:
            top.replace(new)
        for operands in written.values():  # a bround of a bround: the outer one reads the inner's rewrite
            operands[:] = [new if operand is top else operand for operand in operands]
    return root


DAY_INTERVAL = "kf_day_interval"


def _is_date(node: exp.Expr, annotated: dict[int, exp.Expr]) -> bool:
    from .sql import _known_date
    if _known_date(node):  # type: ignore[arg-type]  # sql's helper is typed for Expression, the same nodes
        return True
    while isinstance(node, exp.Paren):
        node = node.this
    copy = annotated.get(id(node))
    return copy is not None and copy.is_type(exp.DataType.Type.DATE)


def _spark_cast_operand(node: exp.Expr) -> bool:
    """Whether ``node`` is what one of sql.py's Spark casts reads: LIST_TRANSFORM([node], LAMBDA "=cast": ...),
    with the engine's own lambda name: kf_cast as it is built, "=cast" once written out (one a query can't write)."""
    array = node.parent
    call = array.parent if isinstance(array, exp.Array) else None
    lam = call.args.get("expression") if isinstance(call, exp.Transform) and call.this is array else None
    return (isinstance(lam, exp.Lambda) and isinstance(array, exp.Array) and len(array.expressions) == 1
            and any(i.name.startswith(("=", "kf_")) for i in lam.expressions))


def _date_difference(node: exp.Sub, annotated: dict[int, exp.Expr]) -> bool:
    """A date minus a date, which is an interval of days in Spark (INTERVAL '30' DAY) and a BIGINT count of days
    in DuckDB (WR-1303). A cast of the difference to a number or to text keeps DuckDB's count: Spark's cast of an
    interval of days to a whole number is that count, and sql._time_difference_text writes the text."""
    from .sql import DAYS_AS_TEXT
    if node.meta.get(DAYS_AS_TEXT):
        return False
    parent = node.parent
    while isinstance(parent, exp.Paren):
        parent = parent.parent
    if isinstance(parent, (exp.Cast, exp.TryCast)) and not parent.to.is_type(exp.DataType.Type.INTERVAL):
        return False
    if _spark_cast_operand(node):
        return False
    return _is_date(node.this, annotated) and _is_date(node.expression, annotated)


def _date_sum(node: exp.Add | exp.Sub, annotated: dict[int, exp.Expr]) -> bool:
    """A DATE column plus or minus an interval of years, months, weeks or days, which is a date in Spark
    and a timestamp in DuckDB (sql._date_plus_days gives a date written as one, DATE'...', its type)."""
    from .sql import _known_date, _whole_days
    if isinstance(node.parent, exp.Cast) and node.parent.to.is_type(exp.DataType.Type.DATE):
        return False
    pairs = [(node.this, node.expression)] + ([(node.expression, node.this)] if isinstance(node, exp.Add) else [])
    for value, interval in pairs:
        if not _whole_days(interval) and not interval.unnest().meta.get(DAY_INTERVAL):
            continue
        if _known_date(value):  # DATE'...', or a sum given its date type just before this one
            return True
        while isinstance(value, exp.Paren):
            value = value.this
        copy = annotated.get(id(value))
        if copy is not None and copy.is_type(exp.DataType.Type.DATE):
            return True
    return False


def _unmark(statement: exp.Expr) -> exp.Expr:
    for node in statement.walk():
        node.meta.pop(_KEY, None)
    return statement


def _sees_lambda_name(statement: exp.Expr, schema: MappingSchema) -> bool:
    names = {i.name.lower() for i in statement.find_all(exp.Identifier)}
    for columns in schema.mapping.values():
        names.update(str(c).lower() for c in cast(dict[str, str], columns))
    return any(n in names for n in _LAMBDAS)


def _output_names(statement: exp.Expr, conn: Any, targets: list[Any]
                  ) -> list[tuple[exp.Select, int, str]] | None:
    """For each unnamed output column that the rewrite would change, the name DuckDB gives it as it
    stands; None when those names can't be read (the statement is then left as it was)."""
    query = statement.expression if isinstance(statement, (exp.Create, exp.Insert)) else statement
    select = query
    while isinstance(select, exp.SetOperation):
        select = select.this  # a UNION's columns are named by its first SELECT
    if not isinstance(select, exp.Select) or not isinstance(query, exp.Query):
        return []
    ids = {id(t) for t in targets}
    changed = [i for i, p in enumerate(select.expressions)
               if not isinstance(p, exp.Alias) and any(id(n) in ids for n in p.walk())]
    if not changed:
        return []
    from .sql import duckdb_sql
    try:
        columns = conn.sql(duckdb_sql(query.copy())).columns  # binds the query; runs nothing
    except Exception as exc:  # noqa: BLE001 - a type fix only: unknown column names leave types as they are; logged
        log.info("Spark decimal types not applied: column names unknown: %s: %s", type(exc).__name__, exc)
        return None
    # A star stands for any number of columns: count from the start before the first one and from
    # the end after the last one.
    stars = [i for i, p in enumerate(select.expressions) if p.is_star]
    named = []
    for i in changed:
        if not stars or i < stars[0]:
            named.append((select, i, columns[i]))
        elif i > stars[-1]:
            named.append((select, i, columns[len(columns) - (len(select.expressions) - i)]))
        else:
            return None
    return named


def _rewrite(node: exp.Expr, typed: dict[int, tuple[int, int] | tuple[str, int]], annotated: dict[int, exp.Expr],
             operands: list[Any], ansi: bool = False, past_max: bool = True
             ) -> tuple[exp.Expr, exp.Expr, tuple[int, int] | tuple[str, int]] | None:
    if isinstance(node, _AGGREGATES):
        argument = node.this
        bare = argument.expressions[0] if isinstance(argument, exp.Distinct) and len(argument.expressions) == 1 \
            else argument
        found = _decimal(bare, typed, annotated)
        if found is None or found[0] == "int":
            return None
        p, s = _operand(found)
        top = _wrapper(node)
        total = (min(MAX, p + 10), s)
        value, summand = "fj_arg0", argument.copy()
        # A decimal(38) sum can pass 38 digits, where DuckDB 2's own decimal sum stops with an error. DuckDB 1.5's
        # holds up to about 1.7 x 10^38 and is kept, as the digits' sum is many times slower.
        if total[0] == MAX and duckdb_major() >= 2:
            digits, value = _digit_sum(bare, s)
            summand = exp.Distinct(expressions=[digits]) if bare is not argument else digits
        summed = _rewrap(top, node, exp.Sum(this=summand))
        if isinstance(node, exp.Sum):
            return _with_args(_summed(value, total, ansi), [summed]), top, total
        result = (min(MAX, p + 4), min(MAX, s + 4))
        counted = _rewrap(top, node, exp.Count(this=argument.copy()))
        mean = _divide(_summed(value, total, ansi), "fj_arg1", s, 0, *result, exact_op=past_max, ansi=ansi)
        if mean is None:
            return None
        return _with_args(mean, [summed, counted]), top, result
    if isinstance(node, _ROUNDING) or _written(node) == "BROUND":
        return _rounding(node, typed, annotated, operands)
    if len(operands) != 2 or operands[0] is None or operands[1] is None:
        return None
    left, right = operands
    a, b = _decimal(left, typed, annotated), _decimal(right, typed, annotated)
    if a is None or b is None:
        return None
    if isinstance(node, exp.IntDiv):
        return _integral_divide(node, left, right, a, b, ansi)
    if a[0] == "int" and b[0] == "int":
        # with ANSI off, where a sum doesn't wrap around (inside try_add, or a filter) it is still widened
        if ansi:
            return _whole_widened(node, left, right, a, b)
        if isinstance(node, exp.Mod) and isinstance(right, exp.Nullif):
            # Spark SQL's guard for a zero divisor (NULLIF(x, 0)) is typed an int by sqlglot: the divisor's own type
            inner = _decimal(right.this, typed, annotated)
            if inner is None or inner[0] != "int":
                return None
            b = inner
        return _whole_wrapped(node, left, right, a, b) or _whole_widened(node, left, right, a, b, remainder=True)
    (p1, s1), (p2, s2) = _operand(a), _operand(b)
    if isinstance(node, (exp.Mod, exp.Case)):  # % and pmod: Spark's Remainder rule
        scale = max(s1, s2)
        precision, scale = _adjust(min(p1 - s1, p2 - s2) + scale, scale)
        if max(p1 - s1, p2 - s2) + scale > MAX:
            return None  # an operand doesn't fit DECIMAL(38, scale): DuckDB's own type and value are kept
        if isinstance(node, exp.Mod):
            # NULL for a zero divisor, as Spark with ANSI off (DuckDB 2.0 raises an error).
            text = (f"CAST(CAST(fj_arg0 AS DECIMAL(38, {scale})) % NULLIF(CAST(fj_arg1 AS DECIMAL(38, {scale})), 0) "
                    f"AS DECIMAL({precision}, {scale}))")
            return _with_args(text, [left, right]), node, (precision, scale)
        return _with_args(f"CAST(fj_arg0 AS DECIMAL({precision}, {scale}))", [node]), node, (precision, scale)
    if isinstance(node, exp.Div):
        scale = max(6, s1 + p2 + 1)
        precision, scale = _adjust(p1 - s1 + s2 + scale, scale)
        quotient = _divide("fj_arg0", "fj_arg1", s1, s2, precision, scale, exact_op=past_max, ansi=ansi)
        if quotient is None:
            return None
        return _with_args(quotient, [left, right]), node, (precision, scale)
    if isinstance(node, exp.Mul):
        precision, scale = p1 + p2 + 1, s1 + s2
    else:
        scale = max(s1, s2)
        precision = max(p1 - s1, p2 - s2) + scale + 1
    if precision > MAX:
        # Spark rounds to a narrower scale here (DecimalType.adjustPrecisionScale), and the exact result
        # needs more than DuckDB's 38 digits: it is worked out exactly by __kf_decimal_op (WR-174). A connection
        # without that function keeps DuckDB's own type and value.
        if not past_max:
            return None
        op = "*" if isinstance(node, exp.Mul) else "+" if isinstance(node, exp.Add) else "-"
        precision, scale = _adjust(precision, scale)
        return _with_args(_past_max(op, scale, ansi, s1, s2), [left, right]), node, (precision, scale)
    op = "*" if isinstance(node, exp.Mul) else "+" if isinstance(node, exp.Add) else "-"
    text = (f"CAST(CAST(fj_arg0 AS DECIMAL(38, {s1})) {op} CAST(fj_arg1 AS DECIMAL(38, {s2})) "
            f"AS DECIMAL({precision}, {scale}))")
    return _with_args(text, [left, right]), node, (precision, scale)


# Spark's whole-number types by the precision _decimal gives them, with their width in bits.
_WHOLE = {
    3: ("TINYINT", 8),
    5: ("SMALLINT", 16),
    10: ("INTEGER", 32),
    20: ("BIGINT", 64),
}


def _whole_rank(node: exp.Expr, found: tuple[int, int] | tuple[str, int]) -> int | None:
    """The precision of ``node``'s Spark type (a key of _WHOLE): a column's by its type, a whole-number
    literal INT when it fits in 32 bits and BIGINT when it fits in 64 (a larger one is a decimal)."""
    while isinstance(node, exp.Paren):
        node = node.this
    if (typed_as := _suffix_type(node)) is not None:
        return typed_as  # 7L is a BIGINT beside a whole number, however few its digits (WR-1302)
    sign = 1
    if isinstance(node, exp.Neg) and isinstance(node.this, exp.Literal):
        node, sign = node.this, -1
    if isinstance(node, exp.Literal):
        try:
            value = sign * int(node.this)
        except ValueError:
            return None
        return (
            10
            if -(2**31) <= value < 2**31
            else 20
            if -(2**63) <= value < 2**63
            else None
        )
    return int(found[1]) if int(found[1]) in _WHOLE else None


def _wraps_here(node: exp.Expr) -> bool:
    """Whether ``node`` wraps around: not inside a TRY (try_add and try_multiply give NULL on an overflow), nor
    an array index (get and element_at write their own index as a sum), nor a filter (WHERE, HAVING, QUALIFY or a
    join's ON), where DuckDB can only skip row groups by a column's min and max when ``id + 1 = 5`` stays plain."""
    child, parent = node, node.parent
    while parent is not None:
        if isinstance(parent, exp.Try) or (
            isinstance(parent, exp.Bracket) and child is not parent.this
        ):
            return False
        if isinstance(parent, (exp.Where, exp.Having, exp.Qualify)) or (
            isinstance(parent, exp.Join) and child is parent.args.get("on")
        ):
            return False
        if isinstance(parent, exp.Select):  # a select list, or a subquery's own, wraps
            return True
        child, parent = parent, parent.parent
    return True


def _whole_wrapped(
    node: exp.Expr,
    left: exp.Expr,
    right: exp.Expr,
    a: tuple[int, int] | tuple[str, int],
    b: tuple[int, int] | tuple[str, int],
) -> tuple[exp.Expr, exp.Expr, tuple[str, int]] | None:
    """``+``, ``-`` and ``*`` of two whole numbers as Java computes them, with ANSI mode off: in the wider of
    the two types, wrapping around past its range (2147483647 + 1 is -2147483648), where DuckDB stops."""
    if not isinstance(node, (exp.Add, exp.Sub, exp.Mul)) or not _wraps_here(node):
        return None
    ranks = (_whole_rank(left, a), _whole_rank(right, b))
    if None in ranks:
        return None
    rank = max(r for r in ranks if r is not None)
    duck_type, bits = _WHOLE[rank]
    op = "*" if isinstance(node, exp.Mul) else "+" if isinstance(node, exp.Add) else "-"
    # In a type twice as wide (a product of two ints fits a BIGINT), the low bits kept with & as Java keeps them.
    wide = "BIGINT" if bits <= 32 else "HUGEINT"
    half, mask = 2 ** (bits - 1), 2**bits - 1
    text = (
        f"CAST((((CAST(fj_arg0 AS {wide}) {op} CAST(fj_arg1 AS {wide})) + {half}) & {mask}) - {half} "
        f"AS {duck_type})"
    )
    return _with_args(text, [left, right]), node, ("int", rank)


def _whole_widened(
    node: exp.Expr,
    left: exp.Expr,
    right: exp.Expr,
    a: tuple[int, int] | tuple[str, int],
    b: tuple[int, int] | tuple[str, int],
    remainder: bool = False,
) -> tuple[exp.Expr, exp.Expr, tuple[str, int]] | None:
    """``+``, ``-`` and ``*`` of two whole numbers of different Spark types, with ANSI mode on (or off where they
    don't wrap around: try_add, try_multiply, a filter), and with ``remainder`` (Spark SQL) ``%``: in the wider type,
    as Spark computes them. DuckDB sizes a whole-number literal to the other side, so a TINYINT plus 1 stayed a
    TINYINT and CAST(127 AS TINYINT) * 3 stopped with DuckDB's overflow, where Spark's int literal makes it an INT
    (381) (WR-1088). Two values of one type keep DuckDB's own, which stops on an overflow as Spark does."""
    # Databricks SQL's % is typed so already: its divisor check writes the operands into a struct, which widens them
    if not isinstance(node, (exp.Add, exp.Sub, exp.Mul)) and not (remainder and isinstance(node, exp.Mod)):
        return None
    ranks = (_whole_rank(left, a), _whole_rank(right, b))
    if None in ranks or ranks[0] == ranks[1]:
        return None
    duck_type = _WHOLE[max(r for r in ranks if r is not None)][0]
    op = {exp.Mul: "*", exp.Add: "+", exp.Sub: "-", exp.Mod: "%"}[type(node)]
    return (_with_args(f"CAST(fj_arg0 AS {duck_type}) {op} CAST(fj_arg1 AS {duck_type})", [left, right]), node,
            ("int", max(r for r in ranks if r is not None)))


def _integral_divide(node: exp.Expr, left: exp.Expr, right: exp.Expr, a: tuple[int, int] | tuple[str, int],
                     b: tuple[int, int] | tuple[str, int],
                     ansi: bool = False) -> tuple[exp.Expr, exp.Expr, tuple[str, int]]:
    """Spark's ``div``: a BIGINT, the quotient truncated toward zero, NULL for a zero divisor (ANSI off).
    DuckDB's ``//`` of a decimal is a DOUBLE division (10.00 // 3 is 3.33...), and of integers an INTEGER.
    The smallest BIGINT div -1 wraps to itself with ANSI off, as Java's long division; with ANSI on it is
    DuckDB's overflow error."""
    if a[0] == "int" and b[0] == "int":
        if ansi:
            return _with_args("CAST(fj_arg0 // NULLIF(fj_arg1, 0) AS BIGINT)", [left, right]), node, ("int", 20)
        wrapped = ("CAST((CAST(fj_arg0 AS HUGEINT) // NULLIF(fj_arg1, 0) + 9223372036854775808) "
                   "% 18446744073709551616 - 9223372036854775808 AS BIGINT)")
        return _with_args(wrapped, [left, right]), node, ("int", 20)
    (p1, s1), (p2, s2) = _operand(a), _operand(b)
    scale = max(s1, s2)
    if max(p1 - s1, p2 - s2) + scale <= MAX:
        # Both as whole numbers at one scale: their quotient is exact in HUGEINT, which truncates toward zero.
        text = (f"TRY_CAST({_unscaled('fj_arg0', scale)} // NULLIF({_unscaled('fj_arg1', scale)}, 0) "
                "AS BIGINT)")
    else:
        text = "TRY_CAST(TRUNC(CAST(fj_arg0 AS DOUBLE) / NULLIF(CAST(fj_arg1 AS DOUBLE), 0)) AS BIGINT)"
    return _with_args(text, [left, right]), node, ("int", 20)


def _places(arg: exp.Expr | None) -> int | None:
    """The literal number of places a round, bround, ceil or floor rounds to: 0 when not given."""
    if arg is None:
        return 0
    negative = isinstance(arg, exp.Neg)
    literal = arg.this if negative else arg
    if not isinstance(literal, exp.Literal) or literal.is_string or not literal.this.isdigit():
        return None
    return -int(literal.this) if negative else int(literal.this)


def _rounding(node: exp.Expr, typed: dict[int, tuple[int, int] | tuple[str, int]], annotated: dict[int, exp.Expr],
              operands: list[Any]) -> tuple[exp.Expr, exp.Expr, tuple[int, int]] | None:
    """round, bround, ceil and floor of a decimal, typed by Spark's RoundBase (and Ceil, Floor) rules."""
    if not operands or operands[0] is None:
        return None
    operand = operands[0]
    to_places = isinstance(node, (exp.Ceil, exp.Floor)) and node.args.get("decimals") is not None
    widened = _implicit_decimal(operand, typed, annotated) if to_places else None
    if widened is not None:
        # ceil and floor to some places are RoundCeil and RoundFloor, which take a decimal: Spark casts a number
        # to its decimal (DecimalType.forType) and text to decimal(38, 18) (ImplicitTypeCasts), NULL when it
        # doesn't fit (ANSI off). DuckDB has no ceil(x, places), so ceil(d, 1) of a double stopped.
        to = exp.DataType.build(f"DECIMAL({widened[0]}, {widened[1]})")
        if _is_text(operand, annotated) or _float_kind(operand, annotated):
            # text and a double are read as Spark's Cast reads them (sql.spark_decimal_cast, WR-158 and WR-162):
            # ceil(1.005D, 2) reads 1.005, not the binary 1.00499...; the operand is read once, through a lambda
            from .sql import spark_decimal_cast
            operand = _with_args(f"(LIST_TRANSFORM([fj_arg0], lambda kf_rc: "
                                 f"{spark_decimal_cast('kf_rc', widened[0], widened[1], 'legacy')}))[1]", [operand])
            operand.type = to
            annotated[id(operand)] = operand
        else:
            operand = exp.TryCast(this=operand.copy(), to=to)
    elif _is_text(operand, annotated):
        # Spark casts text to a double for round, bround, ceil and floor (ImplicitTypeCasts); with ANSI off text
        # that isn't a number is NULL. DuckDB has no ROUND of a VARCHAR, so round('0.285', 2) stopped.
        operand = exp.TryCast(this=operand.copy(), to=exp.DataType.build("DOUBLE"))
        operand.type = exp.DataType.build("DOUBLE")
        annotated[id(operand)] = operand
    found = widened or _decimal(operand, typed, annotated)
    if (isinstance(node, (exp.Ceil, exp.Floor)) and node.args.get("decimals") is None and found is None
            and _is_double(operand, annotated)):  # sqlglot types 0.1 as a DOUBLE: _decimal reads it as Spark's decimal
        # Spark's ceil and floor of a double are a BIGINT (math.ceil(d).toLong: NaN is 0, past the range the
        # nearest end); DuckDB's are a DOUBLE, so CAST(ceil(1.0E3D) AS STRING) was '1000.0' and div divided.
        fn = "CEIL" if isinstance(node, exp.Ceil) else "FLOOR"
        from .sql import _java_narrowed
        return _with_args(_java_narrowed(f"{fn}(fj_arg0)", "BIGINT", from_double=True), [operand]), node, ("int", 20)  # type: ignore[return-value]
    places = _places(operands[1] if len(operands) > 1 else node.args.get("decimals"))
    if (found is None and places is not None and (isinstance(node, exp.Round) or _written(node) == "BROUND")
            and _is_double(operand, annotated)):
        return _double_round(node, operand, places, even=_written(node) == "BROUND", annotated=annotated)
    if found is not None and found[0] == "int" and isinstance(node, (exp.Ceil, exp.Floor)) and node.args.get("decimals") is None:
        return _with_args("CAST(fj_arg0 AS BIGINT)", [operand]), node, ("int", 20)  # type: ignore[return-value]  # a whole number's ceil is itself, a BIGINT in Spark
    if found is None or found[0] == "int" or places is None:
        return None
    p, s = _operand(found)
    plain = isinstance(node, (exp.Ceil, exp.Floor)) and node.args.get("decimals") is None
    if plain and s == 0:
        return None  # ceil and floor of decimal(p, 0) keep its type, as DuckDB's do
    scale = max(0, min(s, places))
    precision = min(MAX, max(p - s + 1, 1 - places) + scale)
    if isinstance(node, (exp.Ceil, exp.Floor)) and not plain:
        fn = "CEIL" if isinstance(node, exp.Ceil) else "FLOOR"
        text = "0" if places <= -MAX else _ceil_floor(fn, p, s, places)
        if text is None:
            return None
        if p - s + 1 > MAX or places <= -MAX:
            text = _past_38_digits(fn, places, text)
        return _with_args(f"CAST({text} AS DECIMAL({precision}, {scale}))", [operand]), node, (precision, scale)
    return _with_args(f"CAST(fj_arg0 AS DECIMAL({precision}, {scale}))", [node]), node, (precision, scale)


# Spark's DecimalType.forType for each whole-number size (_INTEGERS' digits) and for FLOAT and DOUBLE.
_FOR_TYPE = {3: (3, 0), 5: (5, 0), 10: (10, 0), 20: (20, 0),
             exp.DataType.Type.FLOAT: (14, 7), exp.DataType.Type.DOUBLE: (30, 15)}


def _implicit_decimal(node: exp.Expr, typed: dict[int, tuple[int, int] | tuple[str, int]],
                      annotated: dict[int, exp.Expr]) -> tuple[int, int] | None:
    """The decimal Spark casts ``node`` to where a function takes a decimal (ImplicitTypeCasts): text to
    decimal(38, 18), a number to DecimalType.forType of its type; None for a decimal (it stays as it is)."""
    if _is_text(node, annotated):
        return (38, 18)
    bare = node
    while isinstance(bare, (exp.Paren, exp.Neg)):
        bare = bare.this
    found = _decimal(node, typed, annotated)
    if (typed_as := _suffix_type(bare)) is not None:
        return _FOR_TYPE.get(typed_as)
    if isinstance(bare, exp.Literal) and found is not None and found[0] == "int":
        value = int(bare.this)  # a whole-number literal is an INT, or a BIGINT past an INT; longer, a decimal
        return (10, 0) if value < 2 ** 31 else (20, 0) if value < 2 ** 63 else (found[1], 0)
    if found is not None:
        return _FOR_TYPE.get(found[1]) if found[0] == "int" else None
    return _FOR_TYPE.get(_float_kind(node, annotated))


def _is_text(node: exp.Expr, annotated: dict[int, exp.Expr]) -> bool:
    """``node`` is text: a string literal, or a value sqlglot typed as text."""
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, exp.Literal):
        return node.is_string
    copy = annotated.get(id(node))
    kind = copy.type if copy is not None else None
    return isinstance(kind, exp.DataType) and kind.this in (exp.DataType.Type.VARCHAR, exp.DataType.Type.TEXT,
                                                           exp.DataType.Type.CHAR, exp.DataType.Type.NCHAR,
                                                           exp.DataType.Type.NVARCHAR)


def _is_double(node: exp.Expr, annotated: dict[int, exp.Expr]) -> bool:
    return _float_kind(node, annotated) is not None


def _float_kind(node: exp.Expr, annotated: dict[int, exp.Expr]) -> Any:
    """DOUBLE or FLOAT when sqlglot typed ``node`` as one, else None."""
    while isinstance(node, (exp.Paren, exp.Neg)):
        node = node.this
    copy = annotated.get(id(node))
    kind = copy.type if copy is not None else None
    if isinstance(kind, exp.DataType) and kind.this in (exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT):
        return kind.this
    from .spark_complex import TYPED
    given = node.type if node.meta.get(TYPED) else None  # a rewrite typed as Spark's (WR-938: ceil(rint(x)))
    if isinstance(given, exp.DataType) and given.this in (exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT):
        return given.this
    if isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Div)) and (kind is None or kind.is_type(exp.DataType.Type.UNKNOWN)):
        # sqlglot couldn't type it because an operand is a rewrite (bround(bround(x, 3) * 1, 2)): Spark's
        # arithmetic with a double is a double
        if exp.DataType.Type.DOUBLE in (_float_kind(node.this, annotated), _float_kind(node.expression, annotated)):
            return exp.DataType.Type.DOUBLE
    return None


class Refused(ValueError):
    """A Spark statement this module can't run as Spark does: raised to the caller, never run unchanged."""


_DOUBLE_PLACES = 20
# The decimal scale a double's text is read at, by its size: every digit of the shortest text of a double
# under 1 at 10^-21 or more fits 37 places (a smaller one rounds to 0 at 20 places or fewer), one from 1
# up to 10^17 fits 20, and one up to 10^37 is a whole number. A double past that has no digit under 10^21.
_DOUBLE_SCALES = ((1, 37), (10 ** 17, 20), (10 ** 37, 0))


def _double_round(node: exp.Expr, operand: exp.Expr, places: int, even: bool, annotated: dict[int, exp.Expr]
                  ) -> tuple[exp.Expr, exp.Expr, Any]:
    """Spark's round (half up) and bround (half even) of a DOUBLE or FLOAT: RoundBase reads the value as
    BigDecimal(Double.toString(x)), rounds that, and turns it back into a double (a float is widened to a
    double first and narrowed after). DuckDB's ROUND of a double scales it in binary, so round(0.285D, 2) was
    0.28 where Spark gives 0.29. NaN and infinity are kept."""
    if not -_DOUBLE_PLACES <= places <= _DOUBLE_PLACES:
        inside = node.parent if isinstance(node.parent, exp.Case) else None  # bround's CASE holds a ROUND
        name = "bround" if even or (inside is not None and _written(inside) == "BROUND") else "round"
        raise Refused(f"{name}() of a double to {places} places can't run on this PC the way it runs in Spark, because "
                      f"this PC rounds a double's decimal text only from -{_DOUBLE_PLACES} to {_DOUBLE_PLACES} places, so "
                      f"nothing ran. Cast the value to a decimal first, for example "
                      f"{name}(CAST(x AS DECIMAL(38, {30 if places > 0 else 0})), {places}).")
    branches = []
    for bound, scale in _DOUBLE_SCALES:
        value = f"CAST(CAST(kf_decv AS VARCHAR) AS DECIMAL(38, {scale}))"
        rounded = f"ROUND({value}, {places})"
        if even:
            cut = f"TRUNC({value}, {places})"
            half = "0." + "0" * places + "5" if places >= 0 else "5" + "0" * (-places - 1)
            digits = f"LPAD(REPLACE(CAST(CAST({cut} AS DECIMAL(38, {max(places, 0)})) AS VARCHAR), '-', ''), 40, '0')"
            last = f"RIGHT({digits}, 1)" if places >= 0 else f"SUBSTR({digits}, {40 + places}, 1)"
            rounded = (f"CASE WHEN ABS({value} - {cut}) = CAST('{half}' AS DECIMAL(38, {max(places + 1, 0)})) "
                       f"AND {last} IN ('0', '2', '4', '6', '8') THEN {cut} ELSE {rounded} END")
        branches.append(f"WHEN ABS(kf_decv) < {bound}{'' if bound < 10 else '::DOUBLE'} "
                        f"THEN CAST(CAST({rounded} AS VARCHAR) AS DOUBLE)")
    float_kind = _float_kind(operand, annotated)
    kind = "FLOAT" if float_kind == exp.DataType.Type.FLOAT else "DOUBLE"
    text = (f"CAST((LIST_TRANSFORM([CAST(fj_arg0 AS DOUBLE)], kf_decv -> CASE WHEN kf_decv IS NULL "
            f"OR NOT ISFINITE(kf_decv) THEN kf_decv {' '.join(branches)} ELSE kf_decv END))[1] AS {kind})")
    return _with_args(text, [operand]), node, None


def _ceil_floor(fn: str, p: int, s: int, places: int) -> str | None:
    """Spark's ceil(x, places) and floor(x, places) of a decimal(p, s), in decimals throughout:
    sqlglot's translation goes through POWER, a DOUBLE."""
    if places >= s:
        return "fj_arg0"
    if places >= 0:
        if p + places > MAX:
            return _ceil_floor_by_remainder(fn, places)  # the value moved left wouldn't fit DECIMAL(38)
        up = f"CAST('1{'0' * places}' AS DECIMAL({places + 1}, 0))"
        down = f"CAST('{_unit(places)}' AS DECIMAL({places + 1}, {places}))"
    else:
        if s - places > MAX:
            return _ceil_floor_by_remainder(fn, places)
        up = f"CAST('{_unit(-places)}' AS DECIMAL({1 - places}, {-places}))"
        down = f"CAST('1{'0' * -places}' AS DECIMAL({1 - places}, 0))"
    return f"{fn}(CAST(fj_arg0 AS DECIMAL(38, {s})) * {up}) * {down}"


def _past_38_digits(fn: str, places: int, text: str) -> str:
    """``text``, ceil or floor to ``places`` below 0 where Spark's type is capped at 38 digits, stopping
    with Spark's error where the result needs more: RoundBase builds it with Decimal(value, 38, 0), which
    throws, with ANSI on or off. Only a value past the last multiple of 10 ** -places below 10 ** 38 rounds
    up (ceil) or down (floor) that far; the result is then 10 ** 38, or 10 ** -places when that is larger."""
    last = f"CAST('{'9' * (MAX + places)}{'0' * -places}' AS DECIMAL({MAX}, 0))" if places > -MAX else "0"
    past = f"fj_arg0 > {last}" if fn == "CEIL" else f"fj_arg0 < -{last}"
    message = (f"[DECIMAL_PRECISION_EXCEEDS_MAX_PRECISION] Decimal precision {max(MAX + 1, 1 - places)} exceeds "
               f"max precision {MAX}.")
    return f"(CASE WHEN {past} THEN ERROR('{message}') ELSE {text} END)"


def _ceil_floor_by_remainder(fn: str, places: int) -> str | None:
    """ceil or floor to ``places`` of a decimal too wide to move by them: the value less its remainder
    (DuckDB's decimal % is exact and takes the value's sign), one unit up for ceil when that was positive
    or down for floor when negative; with ``places`` fraction digits, so the whole part has the room."""
    if places < 1 - MAX:
        return None  # a unit of 10 ** 38 or more isn't a DECIMAL(38)
    unit = (f"CAST('{_unit(places)}' AS DECIMAL({places + 1}, {places}))" if places >= 0
            else f"CAST('1{'0' * -places}' AS DECIMAL({1 - places}, 0))")
    step = "> 0 THEN " if fn == "CEIL" else "< 0 THEN -"
    return (f"(CAST(fj_arg0 - fj_arg0 % {unit} AS DECIMAL(38, {max(places, 0)})) + "
            f"CASE WHEN fj_arg0 % {unit} {step}{unit} ELSE 0 END)")


def _unit(places: int) -> str:
    return "0." + "0" * (places - 1) + "1" if places else "1"


