"""Spark's result types for CASE, if, coalesce, nvl, nvl2, greatest, least and set operations, for Spark SQL on
this PC (WR-259).

Spark (ANSI off, as Fabric runs) finds the values' wider type (TypeCoercion.findWiderCommonType): text with a
number, a date or a timestamp is STRING, so ``CASE WHEN c THEN 1 ELSE 'a' END`` is the string '1' and
``coalesce(1.0D, 'x')`` is '1.0'; an integer with a decimal is the decimal that holds both, with a BIGINT taken
as decimal(20,0), so ``coalesce(1L, 2.5)`` is a decimal(21,1); and a boolean with a number or text, or binary
with text, is an error. greatest and least widen the same way but never turn a number into text, so
``greatest(1, '2')`` is an error too. DuckDB casts the text to the number instead (1, or a stop on 'a'), types a
BIGINT as decimal(19,0), and turns a boolean into a number. A UNION, INTERSECT or EXCEPT widens each column the
same way, pair by pair from the left (WidenSetOperationTypes).

Only the query's own calls and set operations are typed (``mark`` marks them before other rewrites write their
own), and only when sqlglot can type every value; anything else runs as before. A value turned to text is
written as Spark's CAST to STRING writes it (sql.spark_text_cast), read once through a lambda. A mix Spark stops
on is refused by name (spark_decimals.Refused).
"""

from __future__ import annotations

import logging
from typing import Any, cast

from sqlglot import exp
from sqlglot.optimizer.annotate_types import annotate_types
from sqlglot.optimizer.qualify import qualify
from sqlglot.schema import MappingSchema

from .spark_decimals import MAX, Refused, _literal_type, lateral_view_types

log = logging.getLogger(__name__)

_T = exp.DataType.Type
_MINE = "kf_branches_mine"
_KEY = "kf_branches"
_LAMBDA = "kf_branch_text"
_ELEMENT = "kf_branch_element"
_CALLS = (exp.Case, exp.If, exp.Coalesce, exp.Nvl2, exp.Greatest, exp.Least)
_SETS = (exp.Union, exp.Intersect, exp.Except)
_WHOLE = {_T.TINYINT: 3, _T.SMALLINT: 5, _T.INT: 10, _T.BIGINT: 20}
_TEXT = {_T.VARCHAR, _T.TEXT, _T.CHAR, _T.NCHAR, _T.NVARCHAR}
_SPARK_NAMES = {"days": "INTERVAL DAY", "text": "STRING", "bool": "BOOLEAN", "binary": "BINARY", "date": "DATE", "timestamp": "TIMESTAMP",
                "double": "DOUBLE", "float": "FLOAT"}

# A value's kind: ("null",), ("int", digits), ("decimal", p, s), ("double",), ("float",), ("text",), ("bool",),
# ("binary",), ("date",), ("timestamp",), ("days",) for a date minus a date, ("complex", name) for an array, map or
# struct; ("decimal", None, None) for a decimal whose digits aren't known here (sqlglot typed it DOUBLE): beside
# text, a boolean or an interval it is typed as a decimal, beside another number left as written. None: one this module
# can't tell, which leaves the call as it was.
Kind = tuple[Any, ...]
_UNSIZED: Kind = ("decimal", None, None)


def mark(statement: exp.Expression) -> exp.Expression:
    """Mark the query's own CASE, if, coalesce and nvl2 calls and set operations, before other rewrites write
    theirs (a pmod's CASE, a template's coalesce), so only these are typed."""
    for node in statement.find_all(*_CALLS, *_SETS):
        node.meta[_MINE] = True
    return statement


def _spark_name(kind: Kind) -> str:
    if kind[0] == "int":
        return {3: "TINYINT", 5: "SMALLINT", 10: "INT", 20: "BIGINT"}[kind[1]]
    if kind[0] == "decimal":
        return "DECIMAL" if kind[1] is None else f"DECIMAL({kind[1]},{kind[2]})"
    if kind[0] == "complex":
        return cast(str, kind[1])
    return _SPARK_NAMES[kind[0]]


def _as_decimal(kind: Kind) -> tuple[int, int]:
    return (kind[1], 0) if kind[0] == "int" else (kind[1], kind[2])


def wider(a: Kind, b: Kind, ansi: bool = False) -> Kind | None:
    """Spark's findWiderTypeForTwo for two kinds; None when Spark has no common type (an error). With ``ansi``
    (Databricks SQL), AnsiTypeCoercion's: text takes the other value's type instead, so a whole number with text
    is a BIGINT and a decimal or a floating-point number with text is a DOUBLE (WR-933)."""
    if a[0] == "null":
        return b
    if b[0] == "null" or a == b:
        return a
    numbers = ("int", "decimal", "double", "float")
    if a[0] in numbers and b[0] in numbers:
        if a[0] == b[0] == "int":
            return a if a[1] >= b[1] else b
        if "double" in (a[0], b[0]) or ("float" in (a[0], b[0]) and "decimal" in (a[0], b[0])):
            return ("double",)
        if "float" in (a[0], b[0]):
            # a whole number beside a FLOAT is a DOUBLE with ANSI on (AnsiTypeCoercion), a FLOAT with it off
            return ("double",) if ansi and "int" in (a[0], b[0]) else ("float",)
        if _UNSIZED in (a, b):  # a decimal of unknown digits beside a whole number or a decimal: left as written
            return _UNSIZED
        (p1, s1), (p2, s2) = _as_decimal(a), _as_decimal(b)
        scale = max(s1, s2)
        return ("decimal", min(max(p1 - s1, p2 - s2) + scale, MAX), min(scale, MAX))  # DecimalType.bounded
    if {a[0], b[0]} == {"date", "timestamp"}:
        return ("timestamp",)
    if "text" in (a[0], b[0]):
        other = b if a[0] == "text" else a
        if other[0] == "days":  # an interval and text: Databricks SQL stops, Spark SQL writes it as text
            return None if ansi else ("text",)
        if ansi:
            return _ANSI_FROM_TEXT.get(other[0], other)
        return None if other[0] in ("bool", "binary") else ("text",)
    return None


# AnsiTypeCoercion: the type text takes with another value's (the other's own where it isn't named here)
_ANSI_FROM_TEXT: dict[str, Kind] = {"int": ("int", 20), "decimal": ("double",), "float": ("double",)}


def _wider_all(kinds: list[Kind], ansi: bool = False) -> Kind | None:
    """Spark's findWiderCommonType: the text kinds first, then the rest, folded from the left."""
    ordered = [k for k in kinds if k[0] == "text"][:1] + [k for k in kinds if k[0] != "text"]
    out: Kind | None = ("null",)
    for kind in ordered:
        out = wider(out, kind, ansi) if out is not None else None
    return out


_MEMO = "kf_branch_kind"  # a typed copy's node's kind, worked out once (nested arithmetic reads each level again)
_SOURCE = "kf_branch_double"


def _kind(node: exp.Expr, copies: dict[int, exp.Expr]) -> Kind | None:
    """``node``'s kind, from its typed copy in ``copies``. A node of the typed copy itself keeps it in its meta, so
    nested arithmetic and calls are worked out once each and the typing grows linearly with nesting."""
    if copies.get(id(node)) is not node:
        return _kind_of(node, copies)
    if _MEMO not in node.meta:
        node.meta[_MEMO] = _kind_of(node, copies)
    return cast("Kind | None", node.meta[_MEMO])


def _kind_of(node: exp.Expr, copies: dict[int, exp.Expr]) -> Kind | None:
    outer = node  # a rewrite typed by itself is a parenthesis whose copy holds its type (_keep_written_types)
    while isinstance(node, exp.Paren) or _variant_stop(node):  # a VARIANT stop gives its ELSE value's kind
        node = node.args["default"] if isinstance(node, exp.Case) else node.this
    if isinstance(node.meta.get(_KEY), tuple):  # a call typed here already: its Spark type, not sqlglot's (a
        return cast(Kind, node.meta[_KEY])  # typed copy's nodes carry the value marks, whole numbers, instead)
    if isinstance(node, exp.Null):
        return ("null",)
    literal = node.this if isinstance(node, exp.Neg) else node
    if isinstance(literal, exp.Literal) and not literal.is_string:
        text = literal.this.lower()
        if "e" in text:
            return ("double",)
        found = _literal_type(literal)
        if found is None:
            return None
        if "." in text:
            return ("decimal", *found)
        return ("int", 10 if abs(int(text)) < 2 ** 31 else 20)
    copy = copies.get(id(node), copies.get(id(outer)))
    arithmetic = copy
    while isinstance(arithmetic, exp.Paren):  # ((i + 0.5)): the sum inside the outer parenthesis's copy
        arithmetic = arithmetic.this
    if isinstance(arithmetic, (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod)):
        found = _decimal_arithmetic(arithmetic)
        if found is not None:
            return found
    if isinstance(arithmetic, (exp.Neg, exp.Abs, exp.Round, exp.Floor, exp.Ceil, *_CALLS)):
        found = _decimal_of(arithmetic)
        if found is not None:
            return found
    while copy is not None and _variant_stop(copy):  # Databricks' VARIANT stop: its value's type (WR-1146)
        copy = copy.args.get("default")
        while isinstance(copy, exp.Paren):
            copy = copy.this
    difference = copy
    while isinstance(difference, exp.Paren):  # (dt - dt): the parenthesis's copy holds the subtraction (WR-1364)
        difference = difference.this
    if isinstance(difference, exp.Sub) and all(isinstance(o.type, exp.DataType) and o.type.this == _T.DATE
                                               for o in (difference.this, difference.expression)):
        return ("days",)  # a date minus a date: Spark's INTERVAL DAY, where sqlglot typed it a DATE (WR-1146)
    kind = copy.type if copy is not None else None
    if not isinstance(kind, exp.DataType):
        return None
    if kind.this == _T.DOUBLE and not _double_source(cast(exp.Expr, copy)):
        return _UNSIZED  # sqlglot's DOUBLE for i / 2.0 or abs(i + 0.5), which Spark keeps a decimal
    if kind.this in _WHOLE:
        return ("int", _WHOLE[kind.this])
    if kind.this == _T.DECIMAL:
        written = copy
        while isinstance(written, exp.Paren):
            written = written.this
        if not isinstance(written, (exp.Column, exp.Cast, exp.TryCast, exp.Literal)):
            return _UNSIZED  # sqlglot's decimal for sum(m) is m's own, where Spark's has 10 more digits
        params = [str(p.this.this) for p in kind.expressions if isinstance(p.this, exp.Literal)]
        if len(params) == 2 == len(kind.expressions) and all(p.isdigit() for p in params):
            return ("decimal", int(params[0]), int(params[1]))
        return None
    simple = {_T.DOUBLE: "double", _T.FLOAT: "float", _T.BOOLEAN: "bool", _T.DATE: "date", _T.TIMESTAMP: "timestamp",
              _T.TIMESTAMPTZ: "timestamp", _T.TIMESTAMPLTZ: "timestamp", _T.DATETIME: "timestamp", _T.BINARY: "binary",
              _T.VARBINARY: "binary", _T.BLOB: "binary", _T.NULL: "null"}
    if kind.this in _TEXT:
        return ("text",)
    if kind.this in (_T.ARRAY, _T.MAP, _T.STRUCT):
        return ("complex", kind.sql(dialect="spark"))
    return (simple[kind.this],) if kind.this in simple else None


_ELEMENT_KINDS: dict[str, Kind] = {"STRING": ("text",), "TINYINT": ("int", 3), "SMALLINT": ("int", 5),
                                   "INT": ("int", 10), "BIGINT": ("int", 20), "DOUBLE": ("double",),
                                   "FLOAT": ("float",), "BOOLEAN": ("bool",), "DATE": ("date",),
                                   "TIMESTAMP": ("timestamp",)}


def _element(kind: Kind) -> Kind | None:
    """An array of plain values' element kind (ARRAY<STRING> is text); None for anything else."""
    name = str(kind[1]).upper().replace(" ", "") if kind[0] == "complex" else ""
    if not (name.startswith("ARRAY<") and name.endswith(">")):
        return None
    inner = name[6:-1]
    if inner.startswith("DECIMAL(") and inner.endswith(")"):
        digits = inner[8:-1].split(",")
        return ("decimal", int(digits[0]), int(digits[1])) if len(digits) == 2 and all(
            d.isdigit() for d in digits) else None
    return _ELEMENT_KINDS.get(inner)


def _array_from_text(a: Kind, b: Kind) -> Kind | None:
    """Databricks SQL (ANSI): an array of text beside an array of numbers, dates, timestamps or booleans takes
    the other's element type, whose casts stop on 'a' (CAST_INVALID_INPUT), where DuckDB answered with text
    (fuzz round 7). The array kind the text side is cast to; None for any other pair, left as it was."""
    ea, eb = _element(a), _element(b)
    if ea is None or eb is None or (ea[0] == "text") == (eb[0] == "text"):
        return None
    other = eb if ea[0] == "text" else ea
    if other[0] not in ("int", "double", "decimal", "float", "date", "timestamp", "bool"):
        return None
    want = wider(("text",), other, ansi=True)
    return None if want is None else ("complex", f"ARRAY<{_spark_name(want)}>")


_KEEPS_DECIMAL = (exp.Paren, exp.Neg, exp.Abs, exp.Add, exp.Sub, exp.Mul, exp.Mod, exp.Round, exp.Ceil,
                  exp.Floor, exp.Coalesce, exp.If, exp.Case, exp.Nullif, exp.Greatest, exp.Least, exp.Avg, exp.Sum,
                  exp.Min, exp.Max)


def _double_source(node: exp.Expr) -> bool:
    if _SOURCE not in node.meta:
        node.meta[_SOURCE] = _double_source_of(node)
    return cast(bool, node.meta[_SOURCE])


def _double_source_of(node: exp.Expr) -> bool:
    """Whether a value sqlglot typed DOUBLE (in the typed copy) is a double to Spark too: an exponent literal, a
    double or float column or cast, a whole number divided by a whole number, or a function Spark gives a double
    (sqrt, pow). sqlglot types most decimal arithmetic DOUBLE, where Spark keeps a decimal (Fifth on #4119)."""
    if isinstance(node, exp.Null):
        return False
    if isinstance(node, exp.Literal):
        return not node.is_string and "e" in node.this.lower()
    if isinstance(node, (exp.Column, exp.Cast, exp.TryCast)):
        return isinstance(node.type, exp.DataType) and node.type.this in (_T.DOUBLE, _T.FLOAT)
    if isinstance(node, exp.Div):
        operands = [node.this, node.expression]
        for index, operand in enumerate(operands):
            while isinstance(operand, exp.Paren):
                operand = operand.this
            operands[index] = operand
        sides = [_kind(o, {id(o): o}) for o in operands]
        return all(k is not None and k[0] == "int" for k in sides) or any(
            k is not None and k[0] in ("double", "float") for k in sides)
    if isinstance(node, (exp.Case, exp.If)):  # its values, not its conditions (Databricks' divisor check)
        return any(_double_source(value) for value in _values(node))
    if isinstance(node, _KEEPS_DECIMAL):
        return any(_double_source(child) for child in node.iter_expressions())
    return True


def _decimal_of(copy: exp.Expr) -> Kind | None:
    """Spark's decimal type for -x, abs(x), round(x, n), floor(x) and ceil(x) of a decimal, and for a CASE, if or
    coalesce no call here typed (a rewrite's own, such as Databricks' divisor check), the wider of its numbers
    (in the typed copy, where sqlglot typed them DOUBLE or by one value). None for anything else."""
    if isinstance(copy, _CALLS) and not isinstance(copy, exp.Nvl2) and not _variant_stop(copy):
        kinds = [_kind(v, {id(v): v}) for v in _values(copy)]
        if not all(k is not None and k[0] in ("null", "int", "decimal") for k in kinds) or not any(
                k is not None and k[0] == "decimal" for k in kinds):
            return None
        return _wider_all(cast(list[Kind], kinds))
    if not isinstance(copy, (exp.Neg, exp.Abs, exp.Round, exp.Floor, exp.Ceil)):
        return None
    inner = copy.this
    while isinstance(inner, exp.Paren):
        inner = inner.this
    kind = _kind(inner, {id(inner): inner})
    if kind is None or kind[0] != "decimal":
        return None
    if isinstance(copy, (exp.Neg, exp.Abs)) or kind == _UNSIZED:
        return kind
    precision, scale = kind[1], kind[2]
    if isinstance(copy, (exp.Floor, exp.Ceil)):
        return None if copy.args.get("decimals") is not None else ("decimal", min(precision - scale + 1, MAX), 0)
    digits = copy.args.get("decimals")
    if digits is None:
        wanted = 0
    elif isinstance(digits, exp.Literal) and not digits.is_string and digits.this.isdigit():
        wanted = int(digits.this)
    else:
        return _UNSIZED
    if wanted >= scale:
        return kind
    return ("decimal", min(precision - scale + wanted + 1, MAX), wanted)  # Spark's RoundBase


def _decimal_arithmetic(copy: exp.Add | exp.Sub | exp.Mul | exp.Div | exp.Mod) -> Kind | None:
    """A whole number or decimal plus, minus, times, divided by or modulo a decimal (in the typed copy): Spark's
    decimal type for it
    (DecimalPrecision), where sqlglot typed i + 0.5 a DOUBLE (fuzz round 7). None for anything else, which is
    typed as before."""
    operands = [copy.this, copy.expression]
    for index, operand in enumerate(operands):
        while isinstance(operand, exp.Paren):  # (i + 0.5) + 0.5: the inner sum's own decimal type, not sqlglot's
            operand = operand.this
        operands[index] = operand
    sides = [_kind(o, {id(o): o}) for o in operands]
    if any(k is not None and k[0] in ("double", "float") for k in sides) and all(
            k is not None and k[0] in ("int", "decimal", "double", "float") for k in sides):
        return ("double",)  # m * 1e0: a decimal beside a double is a double to Spark
    if _UNSIZED in sides:
        return _UNSIZED if all(k is not None and k[0] in ("int", "decimal") for k in sides) else None
    if not all(k is not None and k[0] in ("int", "decimal") for k in sides) or not any(
            k is not None and k[0] == "decimal" for k in sides):
        return None
    digits = []
    for operand, kind in zip(operands, cast(list[Kind], sides), strict=True):
        written = operand.this if isinstance(operand, exp.Neg) else operand  # -2 is 2's digits too
        literal = _literal_type(written) if isinstance(written, exp.Literal) and not written.is_string else None
        # a whole-number literal is a decimal of its own digits to Spark (2 is decimal(1,0)), a column its type's
        digits.append(literal if kind[0] == "int" and literal is not None else (kind[1], 0) if kind[0] == "int"
                      else (kind[1], kind[2]))
    (p1, s1), (p2, s2) = digits
    if isinstance(copy, exp.Mul):
        precision, scale = p1 + p2 + 1, s1 + s2
    elif isinstance(copy, exp.Div):  # DecimalPrecision's division
        scale = max(6, s1 + p2 + 1)
        precision = p1 - s1 + s2 + scale
    elif isinstance(copy, exp.Mod):
        scale = max(s1, s2)
        precision = min(p1 - s1, p2 - s2) + scale
    else:
        scale = max(s1, s2)
        precision = max(p1 - s1, p2 - s2) + scale + 1
    if precision > 38:  # Spark keeps the whole digits and gives up scale, down to 6 (adjustPrecisionScale)
        scale = max(38 - (precision - scale), min(scale, 6))
        precision = 38
    return ("decimal", precision, scale)


def _values(node: exp.Expr) -> list[exp.Expr]:
    """The values a call can give, in order."""
    if isinstance(node, exp.Case):
        values = [i.args["true"] for i in node.args.get("ifs") or []]
        return values + ([node.args["default"]] if node.args.get("default") is not None else [])
    if isinstance(node, exp.If):
        return [node.args["true"]] + ([node.args["false"]] if node.args.get("false") is not None else [])
    if isinstance(node, exp.Nvl2):
        return [node.args["true"]] + ([node.args["false"]] if node.args.get("false") is not None else [])
    return [node.this, *node.expressions]


def _converted(value: exp.Expr, have: Kind, want: Kind) -> exp.Expr:
    """``value`` (of kind ``have``) as Spark casts it to ``want``."""
    from .sql import (_with_args, spark_ansi_date_cast, spark_boolean_cast, spark_decimal_cast, spark_double_cast,
                      spark_integer_cast, spark_text_cast, spark_timestamp_cast)
    if have[0] == "complex" and want[0] == "complex":  # an array of text cast element by element (_array_from_text)
        have_element, want_element = _element(have), _element(want)
        if have_element is None or want_element is None or have_element[0] != "text":
            return value
        inner = _converted(exp.column(_ELEMENT), have_element, want_element)
        return exp.Anonymous(this="LIST_TRANSFORM", expressions=[
            value, exp.Lambda(this=inner, expressions=[exp.to_identifier(_ELEMENT)])])
    if have[0] == "text" and want[0] in ("date", "timestamp", "bool"):
        # Databricks SQL (ANSI): a STRING column beside a date, timestamp or boolean takes its type, cast as Spark
        # casts text, so text that isn't one stops (CAST_INVALID_INPUT) where DuckDB answered with text (WR-1147)
        to = (spark_ansi_date_cast(_LAMBDA) if want[0] == "date"
              else spark_timestamp_cast(_LAMBDA, "TIMESTAMP", "ansi") if want[0] == "timestamp"
              else spark_boolean_cast(_LAMBDA, "ansi"))
        return exp.paren(_with_args(f"(LIST_TRANSFORM([fj_arg0], {_LAMBDA} -> {to}))[1]", [cast(Any, value)]))
    if have[0] == "text" and want[0] in ("int", "double", "decimal"):
        # Databricks SQL (ANSI): Spark's CAST of the text, which stops on '2.5' as a BIGINT and on 'x', where
        # DuckDB's rounded 2.5 to 3; read once, through a lambda (WR-933)
        to = (spark_integer_cast(_LAMBDA, "BIGINT", "BIGINT", "ansi") if want[0] == "int"
              else spark_double_cast(_LAMBDA, "DOUBLE", "ansi") if want[0] == "double"
              else spark_decimal_cast(_LAMBDA, want[1], want[2], "ansi"))
        return exp.paren(_with_args(f"(LIST_TRANSFORM([fj_arg0], {_LAMBDA} -> {to}))[1]", [cast(Any, value)]))
    if want[0] == "text":
        if have[0] == "days":  # a date minus a date as Spark writes an INTERVAL DAY (WR-1161)
            from .sql import DAYS_AS_TEXT
            difference = value.unnest()
            if isinstance(difference, exp.Sub):  # written out here, so spark_decimals keeps it DuckDB's count of days
                difference.meta[DAYS_AS_TEXT] = True
            return exp.paren(_with_args("PRINTF('INTERVAL ''%d'' DAY', fj_arg0)", [cast(Any, value)]))
        if have[0] in ("double", "float", "timestamp"):
            # spark_text_cast names its value several times: it is read once, through a lambda.
            return exp.paren(_with_args(f"(LIST_TRANSFORM([fj_arg0], {_LAMBDA} -> {spark_text_cast(_LAMBDA)}))[1]",
                                        [cast(Any, value)]))
        if have[0] == "decimal":
            # Java's BigDecimal.toString, as Spark writes a decimal beside text with ANSI off: '0.10' for a
            # decimal(2,2), where DuckDB wrote '.10', and '6E-8' for 0.00000006 (WR-1212)
            from .spark_builtins_sql import decimal_text_once
            return exp.paren(_with_args(decimal_text_once("fj_arg0", "kf_branch_t"), [cast(Any, value)]))
        return exp.cast(value, exp.DataType.build("VARCHAR"))
    if want[0] == "decimal":
        # A value past the decimal (bounded at 38 digits) is NULL with ANSI off, as Spark's cast gives it.
        return exp.TryCast(this=value, to=exp.DataType.build(f"DECIMAL({want[1]}, {want[2]})"))
    if want[0] in ("int", "float", "timestamp"):  # an inner set operation's column, cast as DuckDB widens it
        return exp.cast(value, exp.DataType.build(_spark_name(want)))
    return exp.cast(value, exp.DataType.build("DOUBLE"))


def _needs(have: Kind, want: Kind) -> bool:
    """Whether DuckDB's own type for a value of kind ``have`` among ``want`` differs from Spark's."""
    if have[0] == "null" or have == want:
        return False
    if want[0] == "text" or (have[0] == "text" and want[0] in ("int", "double", "decimal", "date", "timestamp",
                                                                "bool")):
        return True  # text takes a date's, a timestamp's or a boolean's type only with ANSI on (wider)
    if want[0] == "decimal":
        return have[0] in ("int", "decimal")
    return want[0] == "double" and have[0] in ("decimal", "float", "int")


def _variant_stop(node: exp.Expr) -> bool:
    """Databricks SQL's stop on a VARIANT value (CASE WHEN regexp_matches(regexp_replace(typeof(x), ...)) THEN
    error(...) ELSE x END): the value is the ELSE's, whose type sqlglot knows where the CASE's it doesn't."""
    ifs = node.args.get("ifs") or [] if isinstance(node, exp.Case) else []
    stop = ifs[0].args.get("true") if len(ifs) == 1 else None
    return isinstance(stop, exp.Anonymous) and stop.name.lower() == "error" and node.args.get("default") is not None


def _complex_mix(kinds: list[Kind]) -> bool | None:
    """True for an array, map or struct beside a value of another kind, which Spark has no common type for (an
    error), and for an array beside a map or a struct, and so on; None for arrays only, maps only or structs only
    (their element types aren't widened here, so the call is left as it was); False for no array, map or
    struct."""
    if not any(k[0] == "complex" for k in kinds):
        return False
    if any(k[0] not in ("complex", "null") for k in kinds):
        return True
    containers = {str(k[1]).split("<", 1)[0].strip().upper() for k in kinds if k[0] == "complex"}
    return True if len(containers) > 1 else None


def _refuse(what: str, kinds: list[Kind], code: str = "DATATYPE_MISMATCH") -> Refused:
    names = ", ".join(dict.fromkeys(_spark_name(k) for k in kinds if k[0] != "null"))
    return Refused(f"{what} mixes values of types Spark has no common type for ({names}), so nothing ran. Spark stops "
                   f"on it too ([{code}]). Cast the values to one type, for example CAST(x AS STRING) "
                   "or CAST(flag AS INT).")


def _no_one_type(what: str, kinds: list[Kind]) -> Refused:
    """An array, map or struct beside a value of another kind, refused as spark_coercion words it (Spark's
    DATATYPE_MISMATCH.DATA_DIFF_TYPES), whichever of the two reaches the call first."""
    names = list(dict.fromkeys(_spark_name(k).lower().replace(": ", ":").replace(", ", ",") for k in kinds if k[0] != "null"))
    listed = ", ".join(names[:-1]) + " and " + names[-1]
    return Refused(f"{what} can't take {listed} values together, because Spark finds no one type for them, so "
                   "nothing ran. Spark stops on it too ([DATATYPE_MISMATCH.DATA_DIFF_TYPES]). Cast the values to "
                   "one type first, such as CAST(value AS STRING).")


def _keep_written_types(copy: exp.Expr) -> None:
    """A value an earlier rewrite typed itself (CAST(i AS SMALLINT) written out as Spark casts, a TYPEOF CASE
    sqlglot can't type) keeps that type, as a CAST around it in the typed copy; innermost first. Its mark moves
    to the CAST, so its kind is the cast's (WR-1148: SMALLINT beside true answered)."""
    from .spark_complex import TYPED
    for node in reversed(list(copy.walk())):
        if node.meta.get(TYPED) and isinstance(node.type, exp.DataType) and node.parent is not None:
            inner = node.copy()
            key = inner.meta.pop(_KEY, None)
            typed = exp.Cast(this=inner, to=node.type.copy())
            if key is not None:
                typed.meta[_KEY] = key
            node.replace(typed)


def spark_branch_types(statement: exp.Expr, conn: Any, schema: MappingSchema | None = None,
                       ansi: bool = False) -> exp.Expr:
    """``statement`` with Spark's result types for the query's own CASE, if, coalesce, nvl2, UNION, INTERSECT
    and EXCEPT (see the module docstring), typed against the connection's tables (or ``schema``). A mix
    Spark stops on is refused (spark_decimals.Refused). ``ansi``: Databricks SQL's types (wider)."""
    calls = [n for n in statement.walk() if isinstance(n, _CALLS) and n.meta.pop(_MINE, False)]
    sets = [n for n in statement.walk() if isinstance(n, _SETS) and n.meta.pop(_MINE, False)]
    if not calls and not sets:
        return statement
    values = [v for node in calls for v in _values(node)]
    for node in sets:
        for select in (node.left, node.right):
            if isinstance(select, exp.Select):
                values += [p.this if isinstance(p, exp.Alias) else p for p in select.expressions]
    try:
        if schema is None:
            from .spark_decimals import _schema
            schema = _schema(conn)
        for i, value in enumerate(values):
            value.meta[_KEY] = i
        copy = qualify(statement.copy(), schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False, expand_stars=False)
        _keep_written_types(copy)
        annotate_types(copy, schema=schema, dialect="spark")
        lateral_view_types(copy, schema)  # WR-1087
        by_mark = {n.meta[_KEY]: n for n in copy.walk() if _KEY in n.meta}
        copies = {id(v): by_mark[i] for i, v in enumerate(values) if i in by_mark}
    except Exception as exc:  # noqa: BLE001 - a type fix only: an untyped statement runs as it was; logged
        log.info("Spark result types of CASE and UNION not applied: %s: %s", type(exc).__name__, exc)
        return statement
    finally:
        for value in values:
            value.meta.pop(_KEY, None)
    if any(i.name.lower() == _LAMBDA for i in statement.find_all(exp.Identifier)) or any(
            _LAMBDA in cast(dict[str, str], columns) for columns in schema.mapping.values()):
        log.info("Spark result types of CASE and UNION not applied: a column is named like the lambda %s", _LAMBDA)
        return statement
    try:
        for call in reversed(calls):  # inner calls first: an outer one reads their values
            _call_types(call, copies, ansi)
        for operation in sets:
            if operation.meta.get(_KEY) is None:
                _set_types(operation, copies, ansi=ansi)
    finally:
        for done in [*calls, *sets]:
            done.meta.pop(_KEY, None)
    return statement


_CALL_NAMES: dict[type, str] = {exp.Case: "A CASE", exp.If: "An if()", exp.Coalesce: "A coalesce()",
                                exp.Nvl2: "An nvl2()", exp.Greatest: "A greatest()", exp.Least: "A least()"}
_CALL_WORDS: dict[type, str] = {exp.Case: "CASE", exp.If: "if()", exp.Coalesce: "coalesce()", exp.Nvl2: "nvl2()",
                                exp.Greatest: "greatest()", exp.Least: "least()"}  # spark_coercion's names
_SET_NAMES: dict[type, str] = {exp.Union: "A UNION", exp.Intersect: "An INTERSECT", exp.Except: "An EXCEPT"}


def _call_types(node: exp.Expr, copies: dict[int, exp.Expr], ansi: bool = False) -> None:
    """One call's values cast to Spark's wider type of them all; a mix Spark stops on is refused."""
    kinds = [_kind(v, copies) for v in _values(node)]
    if any(k is None for k in kinds):
        return
    known = cast(list[Kind], kinds)
    mix = _complex_mix(known)
    if mix is None:
        return
    if mix:  # in spark_coercion's words, which some calls reach first (nvl, CASE with a map: not all of them)
        raise _no_one_type(_CALL_WORDS[type(node)], known)
    want = None if mix else _wider_all(known, ansi)
    if want == _UNSIZED:  # numbers whose decimal type isn't known here: left as written, and so read by outer calls
        node.meta[_KEY] = want
        return
    if isinstance(node, (exp.Greatest, exp.Least)) and any(k[0] == "text" for k in known) and any(
            k[0] not in ("text", "null") for k in known):
        want = None  # greatest and least widen without turning text into another type or the other way round
    if want is None:
        if ansi and not any(k[0] == "days" for k in known):  # spark_coercion refuses it with Databricks' own
            # error code (WR-979); it doesn't type a date minus a date, refused here
            return
        raise _refuse(_CALL_NAMES[type(node)], known)
    for value, have in zip(_values(node), known, strict=True):
        if _needs(have, want):
            value.replace(_converted(value.copy(), have, want))
    node.meta[_KEY] = want


def _columns(query: exp.Expr, copies: dict[int, exp.Expr]) -> list[Kind | None] | None:
    """The kinds of a set operation's side, column by column; None when they can't be told."""
    if isinstance(query, exp.Subquery):
        query = query.this
    if isinstance(query, _SETS):
        found = query.meta.get(_KEY)
        return cast(list[Kind | None], found) if found is not None else None
    if not isinstance(query, exp.Select) or any(p.is_star for p in query.expressions):
        return None
    return [_kind(p.this if isinstance(p, exp.Alias) else p, copies) for p in query.expressions]


def _leaves(query: exp.Expr) -> list[exp.Select]:
    if isinstance(query, exp.Subquery):
        query = query.this
    if isinstance(query, _SETS):
        return _leaves(query.left) + _leaves(query.right)
    return [query] if isinstance(query, exp.Select) else []


def _set_types(node: exp.SetOperation, copies: dict[int, exp.Expr], nested: bool = False, ansi: bool = False) -> None:
    """Spark's widened type for each column of a UNION, INTERSECT or EXCEPT (WidenSetOperationTypes): each
    side's column is cast to it, as Spark casts it, before the two sides meet. Innermost first (``sets`` is
    in walk order, outer first, so the inner ones are typed by the time ``_columns`` reads them).
    ``nested``: ``node`` is a side of another set operation, whose casts go into each SELECT of it as if
    every one had ``node``'s widened type. So a value DuckDB would widen by itself (an int among doubles, a
    date among timestamps) is cast here too: 1 among doubles is 1.0 before a later cast writes it as text."""
    sides = [n.this if isinstance(n, exp.Subquery) else n for n in (node.left, node.right)]
    for inner in [n for n in sides if isinstance(n, _SETS)]:
        if inner.meta.get(_KEY) is None:
            _set_types(inner, copies, nested=True, ansi=ansi)
    left, right = _columns(node.left, copies), _columns(node.right, copies)
    if left is None or right is None or len(left) != len(right):
        return
    widened: list[Kind | None] = []
    word = _SET_NAMES[type(node)]
    for i, (a, b) in enumerate(zip(left, right, strict=True)):
        if a is None or b is None:
            widened.append(None)
            continue
        mix = _complex_mix([a, b])
        if mix is None:
            want = _array_from_text(a, b) if ansi else None
            ea, eb = _element(a), _element(b)
            if want is None and ea is not None and eb is not None and wider(ea, eb, ansi) is None:
                # array(1) beside array(true): no one element type, so Spark stops (WR-1085)
                raise _refuse(f"{word}'s column {i + 1}", [a, b], "INCOMPATIBLE_COLUMN_TYPE")
            widened.append(want)
            for side, have in ((node.left, a), (node.right, b)):
                if want is not None and have != want:
                    for select in _leaves(side):
                        _cast_column(select, i, have, want)
            continue
        want = None if mix else wider(a, b, ansi)
        if want is None and ansi and not mix and "text" in (a[0], b[0]) and "days" not in (a[0], b[0]):
            # text beside another type: spark_coercion gives it ANSI's type (WR-987); other mixes Spark has no
            # type for stop here as in Spark SQL, as Databricks stops on them (true UNION 1, WR-1083)
            widened.append(None)
            continue
        if want == _UNSIZED:  # numbers whose decimal type isn't known here: left as written
            widened.append(None)
            continue
        if want is None:
            raise _refuse(f"{word}'s column {i + 1}", [a, b], "INCOMPATIBLE_COLUMN_TYPE")  # Spark's class (WR-995)
        widened.append(want)
        for side, have in ((node.left, a), (node.right, b)):
            if _needs(have, want) or (nested and have != want and have[0] != "null"
                                      and want[0] in ("int", "double", "float", "timestamp")):
                for select in _leaves(side):
                    _cast_column(select, i, have, want)
    node.meta[_KEY] = widened


def _cast_column(select: exp.Select, i: int, have: Kind, want: Kind) -> None:
    projection = select.expressions[i]
    if isinstance(projection, exp.Alias):
        projection.set("this", _converted(projection.this, have, want))
    elif isinstance(projection, exp.Column):
        projection.replace(exp.alias_(_converted(projection.copy(), have, want), projection.name, quoted=True))
    else:
        # The first SELECT names the columns: an unnamed one keeps the name DuckDB gives it as written.
        from .sql import duckdb_sql
        projection.replace(exp.alias_(_converted(projection.copy(), have, want), duckdb_sql(projection.copy()),
                                      quoted=True))
