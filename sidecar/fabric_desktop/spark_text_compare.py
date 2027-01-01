"""Spark's comparisons of text with a number, for Spark SQL on this PC (WR-254).

Spark (ANSI off, as Fabric runs) compares a string with a number by casting the string to the number's type:
``'1.5' = 1`` is ``CAST('1.5' AS INT) = 1``, true, and ``0 = ''`` is NULL, as is ``'1e2' = 100``. A string and a
decimal are both compared as doubles, so ``'1.55' = 1.6`` is false. ``IN`` with a string and numbers compares
them all as strings, so ``'1.0' IN (1, 2)`` is false. DuckDB casts the string its own way: '1.5' rounds to 2,
'1e2' is 100, and '' or 'abc' stops the query, so the same query gave a different answer or none.

The statement's tables must be bound to the connection's views already, as for spark_decimals. Only
comparisons whose two sides sqlglot can type are rewritten; any other statement is returned as it was.
"""

from __future__ import annotations

import functools
import logging
from typing import Any, Iterator, cast

from sqlglot import exp
from sqlglot.optimizer.annotate_types import annotate_types
from sqlglot.optimizer.qualify import qualify
from sqlglot.schema import MappingSchema

from .spark_decimals import Refused

log = logging.getLogger(__name__)

_T = exp.DataType.Type
_COMPARISONS = (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.NullSafeEQ, exp.NullSafeNEQ)
_TEXT = {_T.VARCHAR, _T.TEXT, _T.CHAR, _T.NCHAR, _T.NVARCHAR}
_WHOLE = {_T.TINYINT: "TINYINT", _T.SMALLINT: "SMALLINT", _T.INT: "INTEGER", _T.BIGINT: "BIGINT"}
_FLOATS = {_T.DOUBLE: "DOUBLE", _T.FLOAT: "FLOAT"}
_KEY = "kf_text_compare"
# Spark's text to a whole number (UTF8String.toInt, ANSI off): spaces trimmed, a sign, digits and a fraction
# that is dropped; '.5' and '-.' are 0, '+' and '1e2' are NULL, and a number past the type is NULL.
_WHOLE_TEXT = r"^\s*[+-]?([0-9]+\.?[0-9]*|\.[0-9]*)\s*$"
# Java's Double.parseDouble, which Spark's cast uses (after Java's trim of characters up to a space): a sign,
# digits with a point and an exponent, and a d or f after the number.
_DOUBLE_TEXT = r"([+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?)[dDfF]?"
# Its hexadecimal form, 0x1.8p1: hex digits with a point, and a binary exponent
_HEX_DOUBLE = r"([+-]?)0[xX]([0-9a-fA-F]*)\.?([0-9a-fA-F]*)[pP]([+-]?[0-9]+)[dDfF]?"
_HEX_REFUSED = ("A cast of hexadecimal text such as ''0x1p-1100'' to a double can''t run on this PC the way it runs in "
                "Fabric, because this PC reads a hexadecimal double only when its digits fit in 53 bits and its "
                "exponent leaves it from 2^-1022 up, so nothing ran. Write the number in decimal, or run the cell in Fabric.")


def whole_text(value: str, duck_type: str) -> str:
    """DuckDB SQL for the text ``value`` cast to a whole-number type as Spark casts it with ANSI off. ``value``
    is written twice: give a column, a literal or a lambda's name (_text_as binds anything else once)."""
    text = f"CAST({value} AS VARCHAR)"
    digits = f"regexp_replace(regexp_extract({text}, '^\\s*([+-]?[0-9]*)', 1), '^[+-]?$', '0')"
    return f"CASE WHEN regexp_matches({text}, '{_WHOLE_TEXT}') THEN TRY_CAST({digits} AS {duck_type}) END"


def double_text(value: str, duck_type: str = "DOUBLE", invalid: str = "NULL") -> str:
    """DuckDB SQL for the text ``value`` cast to a double (or float) as Spark casts it: Java's Double.parseDouble
    (spaces and control characters around it trimmed, a d or f after the number, NaN and Infinity as Java writes
    them, and its hexadecimal form 0x1.8p1), then Spark's inf, infinity and nan in any case. Anything else is
    ``invalid`` (DuckDB SQL over the text kf_dbl): NULL with ANSI off. DuckDB's own cast also took '1_000' and
    gave NULL for '1.5d'. ``value`` is read once; the lambdas are written as DuckDB 2 reads them."""
    t = "kf_dbl"
    hexed = "kf_dblh"
    digits = f"COALESCE(NULLIF(LTRIM({hexed}.i || {hexed}.f, '0'), ''), '0')"
    power = f"TRY_CAST({hexed}.e AS BIGINT) - 4 * LENGTH({hexed}.f)"
    sign = f"CAST(CASE WHEN {hexed}.s = '-' THEN -1 ELSE 1 END AS DOUBLE)"
    hex_value = (f"(LIST_TRANSFORM([REGEXP_EXTRACT({t}, '^{_HEX_DOUBLE}$', ['s', 'i', 'f', 'e'])], lambda {hexed}: "
                 f"CASE WHEN {digits} = '0' THEN CAST({sign} * 0.0 AS {duck_type}) "
                 f"WHEN LENGTH({digits}) > 14 OR TRY_CAST('0x' || {digits} AS UBIGINT) >= 9007199254740992 "
                 f"OR {power} IS NULL OR {power} NOT BETWEEN -1022 AND 1023 "
                 f"THEN CAST(ERROR('{_HEX_REFUSED}') AS {duck_type}) "
                 f"ELSE CAST({sign} * CAST(TRY_CAST('0x' || {digits} AS BIGINT) AS DOUBLE) * POW(2.0, {power}) "
                 f"AS {duck_type}) END))[1]")
    return (f"(LIST_TRANSFORM([REGEXP_REPLACE(CAST({value} AS VARCHAR), '^[\\x00-\\x20]+|[\\x00-\\x20]+$', '', 'g')], "
            f"lambda {t}: CASE WHEN {t} IS NULL THEN NULL "
            f"WHEN REGEXP_FULL_MATCH({t}, '{_DOUBLE_TEXT}') THEN TRY_CAST(REGEXP_EXTRACT({t}, '^{_DOUBLE_TEXT}$', 1) "
            f"AS {duck_type}) "
            f"WHEN LOWER({t}) IN ('inf', '+inf', 'infinity', '+infinity') THEN CAST('Infinity' AS {duck_type}) "
            f"WHEN LOWER({t}) IN ('-inf', '-infinity') THEN CAST('-Infinity' AS {duck_type}) "
            f"WHEN LOWER({t}) = 'nan' OR {t} IN ('+NaN', '-NaN') THEN CAST('NaN' AS {duck_type}) "
            f"WHEN REGEXP_FULL_MATCH({t}, '{_HEX_DOUBLE}') AND REGEXP_MATCHES({t}, '[0-9a-fA-F][.pP]|[.][0-9a-fA-F]') "
            f"THEN {hex_value} ELSE {invalid} END))[1]")


# The lambda parameter the text side is bound to, so it is written once however deep comparisons nest. A
# statement that can see a column of this name is left as it was (DuckDB takes the column first).
_LAMBDA = "kf_text_cmp"
_LAMBDA_X = "kf_text_cmpx"  # BETWEEN's value, when its two ends are of two types


def _bound(template: str, side: exp.Expr) -> exp.Expr:
    """``template`` (DuckDB SQL over ``_LAMBDA``) applied to ``side``, which is read once: a column or a
    literal goes in as it is, anything else through a lambda over a one-element list."""
    from .sql import _with_args
    if isinstance(side, (exp.Column, exp.Literal)):
        return exp.paren(_with_args(template.replace(_LAMBDA, "fj_arg0"), [cast(Any, side)]))
    return exp.paren(_with_args(f"(LIST_TRANSFORM([fj_arg0], {_LAMBDA} -> {template}))[1]", [cast(Any, side)]))


def _kind(node: exp.Expr, copies: dict[int, exp.Expr]) -> exp.DataType | None:
    copy = copies.get(id(node))
    kind = copy.type if copy is not None else None
    return kind if isinstance(kind, exp.DataType) and kind.this != _T.UNKNOWN else None


def _text_as(side: exp.Expr, kind: exp.DataType) -> exp.Expr | None:
    """``side`` (text) cast to the number type ``kind`` as Spark's comparison casts it, or None when
    ``kind`` isn't a number type. ``side`` appears once in the result."""
    if kind.this in _WHOLE:
        return _bound(whole_text(_LAMBDA, _WHOLE[kind.this]), side)
    if kind.this in _FLOATS:
        return _bound(double_text(_LAMBDA, _FLOATS[kind.this]), side)
    if kind.this == _T.DECIMAL:
        return _bound(double_text(_LAMBDA), side)
    return None


def _number_of(side: exp.Expr, kind: exp.DataType) -> exp.Expr:
    """The number side of a comparison with text: a decimal is compared as a double, as Spark does."""
    if kind.this == _T.DECIMAL:
        return exp.cast(side, exp.DataType.build("DOUBLE"))
    return side


def _as_text(side: exp.Expr, kind: exp.DataType) -> exp.Expr:
    """A number as Spark's CAST to STRING writes it (IN with text compares as text)."""
    from .sql import spark_text_cast
    if kind.this in _FLOATS or kind.this == _T.DECIMAL:
        return _bound(spark_text_cast(_LAMBDA), side)
    return exp.cast(side, exp.DataType.build("VARCHAR"))


def _numeric(kind: exp.DataType | None) -> bool:
    return kind is not None and (kind.this in _WHOLE or kind.this in _FLOATS or kind.this == _T.DECIMAL)


def _text(kind: exp.DataType | None) -> bool:
    return kind is not None and kind.this in _TEXT


def _literal_kind(node: exp.Expr) -> exp.DataType | None:
    """Spark's type for a number literal: a whole one is an INT (a BIGINT past it), one with a point a decimal;
    sqlglot types 1.5 as a DOUBLE."""
    literal = node.this if isinstance(node, exp.Neg) else node
    if not isinstance(literal, exp.Literal) or literal.is_string:
        return None
    text = literal.this.lower()
    if "e" in text:
        return exp.DataType.build("DOUBLE")
    if "." in text:
        return exp.DataType.build("DECIMAL(38, 18)")
    return exp.DataType.build("INT" if abs(int(text)) < 2 ** 31 else "BIGINT")


def spark_text_comparisons(statement: exp.Expr, conn: Any, schema: MappingSchema | None = None) -> exp.Expr:
    """``statement`` with each comparison of text with a number written as Spark compares them, typed
    against the connection's tables (or ``schema``)."""
    found = [n for n in statement.walk() if isinstance(n, (*_COMPARISONS, exp.In, exp.Between))
             or (isinstance(n, exp.Case) and n.this is not None)]
    if not found:
        return statement
    sides: list[exp.Expr] = []
    for node in found:
        if isinstance(node, exp.In):
            if node.args.get("query") is not None or node.args.get("unnest") is not None:
                continue
            sides += [node.this, *node.expressions]
        elif isinstance(node, exp.Between):
            sides += [node.this, node.args["low"], node.args["high"]]
        elif isinstance(node, exp.Case):
            sides += [node.this, *(i.this for i in node.args.get("ifs") or [])]
        else:
            sides += [node.this, node.expression]
    if not any(isinstance(s, exp.Literal) and s.is_string for s in sides) and not _has_text_column(sides, conn, schema):
        return statement
    try:
        if schema is None:
            from .spark_decimals import _schema
            schema = _schema(conn)
        for mark, side in enumerate(sides):
            side.meta[_KEY] = mark
        copy = qualify(statement.copy(), schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        annotate_types(copy, schema=schema, dialect="spark")
        by_mark = {n.meta[_KEY]: n for n in copy.walk() if _KEY in n.meta}
        copies = {id(s): by_mark[i] for i, s in enumerate(sides) if i in by_mark}
    except Exception as exc:  # noqa: BLE001 - a fix of comparisons only: an untyped statement runs as it was; logged
        log.info("Spark text comparisons not applied: %s: %s", type(exc).__name__, exc)
        return statement
    finally:
        for side in sides:
            side.meta.pop(_KEY, None)

    def kind(side: exp.Expr) -> exp.DataType | None:
        return _literal_kind(side) or _kind(side, copies)

    from .sql import duckdb_sql
    if any(i.name.lower() == _LAMBDA for i in statement.find_all(exp.Identifier)) or any(
            _LAMBDA in cast(dict[str, str], columns) for columns in schema.mapping.values()):
        log.info("Spark text comparisons not applied: a column is named like the rewrite's lambda %s", _LAMBDA)
        return statement
    before = statement.copy()
    try:
        size = len(duckdb_sql(before))
        root, rewrites = statement, 0
        for node in reversed(found):
            new = _rewritten(node, kind)
            if new is None:
                continue
            rewrites += 1
            if node is root:
                root = new
            else:
                node.replace(new)
        grown = len(duckdb_sql(root)) if rewrites else size
    except Exception as exc:  # noqa: BLE001 - a fix of comparisons only: the statement runs as it was; logged
        log.info("Spark text comparisons not applied: %s: %s", type(exc).__name__, exc)
        return before
    # Each rewrite reads its sides once, so the SQL grows by a bounded amount per comparison; past that, a
    # statement is refused by name rather than run as DuckDB compares (a different answer) or sent huge.
    if grown > 2 * size + _GROWTH * rewrites:
        raise Refused(f"The query's {rewrites} comparisons of text with numbers can't run on this PC the way they run "
                      "in Spark, "
                      "because written out as Spark compares them the query gets too large, so nothing ran. Cast the "
                      "text to the number's type in the query, for example CAST(col AS INT) = 1.")
    return root


_GROWTH = 20_000  # characters a comparison's rewrite may add: the casts' fixed text (a double written as Java writes it is the longest), with its sides read once


def _has_text_column(sides: list[exp.Expr], conn: Any, schema: MappingSchema | None) -> bool:
    """Whether a column on either side of a comparison could be text: a cheap check before typing."""
    if not any(isinstance(s, exp.Column) for side in sides for s in side.walk()):
        return False
    if schema is not None:
        return any(str(t).upper().startswith(("VARCHAR", "CHAR", "TEXT", "STRING"))
                   for columns in schema.mapping.values() for t in cast(dict[str, str], columns).values())
    rows = conn.execute("SELECT 1 FROM duckdb_columns() WHERE NOT internal AND (data_type LIKE 'VARCHAR%' "
                        "OR data_type LIKE 'CHAR%') LIMIT 1").fetchall()
    return bool(rows)


def _date(kind: exp.DataType | None) -> bool:
    return kind is not None and kind.this == _T.DATE


def _text_date(side: exp.Expr) -> exp.Expr:
    """``side`` (text) read as a date by Spark's rules ('2024', '2024-1-2', '2024-01-02 10:00'; NULL for 'x'), as a
    comparison with a date casts it (WR-1219). ``side`` is read once."""
    from .spark_builtins_sql import spark_text_date
    return _bound(spark_text_date(_LAMBDA), side)


def _pair(left: exp.Expr, right: exp.Expr, kind: Any) -> tuple[exp.Expr, exp.Expr] | None:
    a, b = kind(left), kind(right)
    if _text(a) and _date(b):
        return _text_date(left), right.copy()
    if _date(a) and _text(b):
        return left.copy(), _text_date(right)
    if _text(a) and _numeric(b):
        cast_ = _text_as(left, b)
        return (cast_, _number_of(right.copy(), b)) if cast_ is not None else None
    if _numeric(a) and _text(b):
        cast_ = _text_as(right, a)
        return (_number_of(left.copy(), a), cast_) if cast_ is not None else None
    return None


def _rewritten(node: exp.Expr, kind: Any) -> exp.Expr | None:
    if isinstance(node, _COMPARISONS):
        pair = _pair(node.this, node.expression, kind)
        if pair is None:
            return None
        return type(node)(this=pair[0], expression=pair[1])
    if isinstance(node, exp.Between):
        this, low, high = node.this, node.args["low"], node.args["high"]
        a, b, c = kind(this), kind(low), kind(high)
        if _date(a) and (_text(b) or _text(c)) and all(_text(k) or _date(k) for k in (b, c)):
            # each text end read as a date, as x >= low AND x <= high compares it (WR-1219)
            return exp.Between(this=this.copy(), low=_text_date(low) if _text(b) else low.copy(),
                               high=_text_date(high) if _text(c) else high.copy())
        if _text(a) and _numeric(b) and _numeric(c):
            if b.this == c.this:
                cast_ = _text_as(this, b)
                if cast_ is None:
                    return None
                return exp.Between(this=cast_, low=_number_of(low.copy(), b), high=_number_of(high.copy(), c))
            # Spark compares each end on its own (x >= low AND x <= high), each cast to its end's type: x is read
            # once, through a lambda.
            first, second = _text_as(exp.column(_LAMBDA_X), b), _text_as(exp.column(_LAMBDA_X), c)
            if first is None or second is None:
                return None
            test = exp.and_(exp.GTE(this=first, expression=_number_of(low.copy(), b)),
                            exp.LTE(this=second, expression=_number_of(high.copy(), c)))
            from .sql import _with_args
            return exp.paren(_with_args(f"(LIST_TRANSFORM([fj_arg0], {_LAMBDA_X} -> fj_arg1))[1]",
                                        [cast(Any, this.copy()), cast(Any, test)]))
        if _numeric(a) and (_text(b) or _text(c)) and all(_numeric(k) or _text(k) for k in (b, c)):
            ends = []
            for end, k in ((low, b), (high, c)):
                ends.append(_text_as(end, a) if _text(k) else end.copy())
            if any(e is None for e in ends):
                return None
            return exp.Between(this=_number_of(this.copy(), a), low=ends[0], high=ends[1])
        return None
    if isinstance(node, exp.Case):
        # CASE x WHEN v THEN ... is Spark's CASE WHEN x = v THEN ...: each pair is cast as a comparison casts it.
        ifs = node.args.get("ifs") or []
        operand, values = kind(node.this), [kind(i.this) for i in ifs]
        default = node.args.get("default")
        if _text(operand) and any(_numeric(v) for v in values):
            numbers = {v.this for v in values if _numeric(v)}
            if len(numbers) != 1 or any(not (_numeric(v) or _text(v)) for v in values):
                return None  # numbers of two types: Spark casts x to each; left to DuckDB, as before
            to = next(v for v in values if _numeric(v))
            cast_ = _text_as(node.this, to)  # x once, as the CASE's operand
            if cast_ is None or any(_text(v) for v in values):
                return None
            whens = [exp.If(this=_number_of(i.this.copy(), v), true=i.args["true"].copy()) for i, v in zip(ifs, values, strict=True)]
        elif _numeric(operand) and any(_text(v) for v in values):
            whens = []
            for i, v in zip(ifs, values, strict=True):
                value = _text_as(i.this, operand) if _text(v) else i.this.copy()
                if value is None:
                    return None
                whens.append(exp.If(this=value, true=i.args["true"].copy()))
            cast_ = _number_of(node.this.copy(), operand)
        else:
            return None
        return exp.Case(this=cast_, ifs=whens, default=default.copy() if default is not None else None)
    if isinstance(node, exp.In) and node.args.get("query") is None and node.args.get("unnest") is None:
        values = [node.this, *node.expressions]
        kinds = [kind(v) for v in values]
        if any(_text(k) for k in kinds) and any(_date(k) for k in kinds) and all(_text(k) or _date(k) for k in kinds):
            # Spark's IN finds the values' wider type, which for text and dates is STRING: a date is compared as
            # its text, 2024-01-02, so dt IN ('2024-01-02', 'x') is true and dt IN ('2024-1-2') false (WR-1219)
            texts = [exp.cast(v.copy(), exp.DataType.build("VARCHAR")) if _date(k) else v.copy()
                     for v, k in zip(values, kinds, strict=True)]
            return exp.In(this=texts[0], expressions=texts[1:])
        if not any(_text(k) for k in kinds) or not any(_numeric(k) for k in kinds) or any(
                k is None or not (_text(k) or _numeric(k)) for k in kinds):
            return None
        # Spark's IN finds the values' wider type, which for text and numbers is STRING.
        texts = [_as_text(v.copy(), k) if _numeric(k) else v.copy() for v, k in zip(values, kinds, strict=True)]
        return exp.In(this=texts[0], expressions=texts[1:])
    return None


_FRAME = "kf_frame"


def spark_text_comparison_columns(expressions: list[str], columns: list[tuple[str, str]]
                                  ) -> list[tuple[str, str | None] | None]:
    """The DataFrame API's side: each DuckDB SQL expression over a frame whose columns are ``columns``
    (name, DuckDB type), with its comparisons of text with a number as Spark makes them and its decimals joined
    by concat written as Spark writes them (spark_concat_decimals), or None when that
    changes nothing (or its types can't be worked out), as (DuckDB SQL, its ``AS`` name or None)."""
    unchanged: list[tuple[str, str | None] | None] = [None] * len(expressions)
    if not expressions or not any(k in e.upper() for e in expressions
                                  for k in ("=", "<", ">", " IN ", "BETWEEN", "CASE", " DISTINCT FROM ", "CONCAT", "||",
                                            "KF_TEXT")):
        return unchanged
    try:
        return _comparison_columns(expressions, columns)
    except Refused:
        raise
    except Exception as exc:  # noqa: BLE001 - a fix of comparisons only: the column runs as it was; logged
        if len(expressions) == 1:
            log.info("Spark text comparisons not applied: %s: %s", type(exc).__name__, exc)
            return unchanged
    # One column sqlglot can't read back (a DuckDB lambda another fix wrote) leaves the others still fixed.
    return [spark_text_comparison_columns([e], columns)[0] for e in expressions]


# spark_compat's Column.cast("string") as DuckDB 1.5 writes the expression back: its value read through a lambda
# sqlglot can't read ("(lambda kf_text: ...)"), and whose text DuckDB 1.5 can't read again either (x := ...).
# Here it is a call of _FRAME_TEXT on the value while the columns are worked on, and after, the cast as
# spark_compat writes it, around its value as now written (WR-165).
_TEXT_HEAD, _TEXT_LAMBDA, _FRAME_TEXT = "list_transform(main.list_value(", "), (lambda kf_text: ", "kf_frame_text"
_TEXT_BODY = "CASE  WHEN ((typeof(kf_text) = 'TIMESTAMP WITH TIME ZONE'))"  # sql.spark_text_cast's first branch


def _scan(text: str, at: int = 0) -> Iterator[tuple[int, str]]:
    """Each index of DuckDB SQL ``text`` from ``at`` outside quoted text (a string literal or quoted name), with its
    character. An E'...' string, whose backslashes this doesn't follow, is found by _has_e_string first."""
    quote = ""
    for i in range(at, len(text)):
        c = text[i]
        if quote:
            quote = "" if c == quote else quote  # a doubled quote closes and opens again
        elif c in "'\"":
            quote = c
        else:
            yield i, c


def _has_e_string(text: str) -> bool:
    return any(c in "eE" and text.startswith("'", i + 1) and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] in "_$"))
               for i, c in _scan(text))


def _closing(text: str, at: int) -> int:
    """The index of the ")" closing the "(" just before ``at`` in DuckDB SQL ``text``, past quoted text; -1 if none."""
    depth = 1
    for i, c in _scan(text, at):
        depth += (c == "(") - (c == ")")
        if depth == 0:
            return i
    return -1


def _frame_text_calls(text: str) -> str:
    """``text`` with each Column.cast("string") spark_compat wrote as kf_frame_text(value); a cast inside the value
    is one too."""
    out, at = [], 0
    for start, _ in _scan(text):
        if start < at or not text.startswith(_TEXT_HEAD, start):
            continue
        value_end = _closing(text, start + len(_TEXT_HEAD))
        call_end = _closing(text, start + len("list_transform("))
        if value_end < 0 or call_end < 0 or not text.startswith(_TEXT_LAMBDA + _TEXT_BODY, value_end) \
                or not text.startswith("[1]", call_end + 1):
            continue
        out.append(f"{text[at:start]}{_FRAME_TEXT}({_frame_text_calls(text[start + len(_TEXT_HEAD):value_end])})")
        at = call_end + 4
    return "".join(out) + text[at:]


@functools.cache
def _text_cast_template() -> exp.Expr:
    from sqlglot import parse_one

    from .sql import spark_text_cast
    return parse_one(f"(LIST_TRANSFORM([kf_frame_value], lambda kf_text: {spark_text_cast('kf_text')}))[1]",
                     read="duckdb")


def _text_cast_of(value: exp.Expr) -> exp.Expr:
    """spark_compat's Column.cast("string") of ``value``, as it writes it."""
    new = _text_cast_template().copy()
    next(c for c in new.find_all(exp.Column) if c.name == "kf_frame_value").replace(value)
    return new


def _frame_text_lambdas(statement: exp.Expr) -> list[tuple[exp.Expr, exp.Expr]]:
    """Each Column.cast("string") in ``statement`` as DuckDB 2 writes it back, as spark_compat wrote it:
    (LIST_TRANSFORM([value], lambda kf_text: ...))[1], with its value."""
    found: list[tuple[exp.Expr, exp.Expr]] = []
    for node in statement.find_all(exp.Lambda):
        call, names = node.parent, node.expressions
        if (len(names) == 1 and names[0].name in ("kf_text", "=text") and isinstance(call, exp.Transform)
                and isinstance(call.this, exp.Array) and len(call.this.expressions) == 1
                and isinstance(call.parent, exp.Paren) and isinstance(call.parent.parent, exp.Bracket)):
            found.append((call.parent.parent, call.this.expressions[0]))
    return found


def _comparison_columns(expressions: list[str], columns: list[tuple[str, str]]
                        ) -> list[tuple[str, str | None] | None]:
    from sqlglot import parse_one

    from .sql import duckdb_sql
    unchanged: list[tuple[str, str | None] | None] = [None] * len(expressions)
    # A name of the user's would read as a stand-in; an E'...' string's backslashes and a dollar-quoted string (any
    # $ outside quotes) aren't followed by the scan
    if any(_FRAME_TEXT in e.lower() or _has_e_string(e) or any(c == "$" for _, c in _scan(e)) for e in expressions):
        return unchanged
    if any(_TEXT_HEAD in e for e in expressions):
        expressions = [_frame_text_calls(e) for e in expressions]
    statement = parse_one(f"SELECT {', '.join(expressions)} FROM {_FRAME}", read="duckdb")
    if not isinstance(statement, exp.Select) or len(statement.expressions) != len(expressions):
        return unchanged
    if any(_FRAME_TEXT in str(n.this).lower() for n in statement.find_all(exp.Literal, exp.RawString, exp.Identifier)):
        return unchanged  # as read (an escape spelling it out), text names the stand-in
    # A column taken from the frame (df.t, df["t"]) is named with the frame's relation: the frame takes that
    # name so the column is typed, as F.col("t") is. Columns of two relations (after a join) are left untyped,
    # and so is a struct's field (s.a), whose qualifier is one of the frame's columns.
    tables = {c.table for c in statement.find_all(exp.Column) if c.table}
    if len(tables) == 1 and not {t.lower() for t in tables} & {name.lower() for name, _ in columns}:
        statement.set("from_", exp.From(this=exp.alias_(exp.to_table(_FRAME), tables.pop(), table=True, quoted=True)))
    for array in list(statement.find_all(exp.Array)):  # DuckDB 1.5 names a list's items (list_value("a" := 1));
        for item in list(array.expressions):          # sqlglot would write ["a" := 1], which DuckDB can't read
            if isinstance(item, exp.PropertyEQ):
                item.replace(item.expression)
    # As it ran: a cast stood in for written again as spark_compat writes it, so only a fix shows as a change
    as_ran = statement.copy()
    for call in list(as_ran.find_all(exp.Anonymous)):
        if call.name.lower() == _FRAME_TEXT and len(call.expressions) == 1:
            call.replace(_text_cast_of(call.expressions[0]))
    before = [duckdb_sql(p) for p in as_ran.expressions]
    frame: dict[str, str] = {}
    for name, kind in columns:
        frame.setdefault(name.lower(), kind)
    schema = MappingSchema({_FRAME: frame}, dialect="duckdb", normalize=False)
    root = spark_concat_decimals(spark_text_comparisons(statement, None, schema), None, schema)
    if not isinstance(root, exp.Select):
        return unchanged
    calls = [n for n in root.find_all(exp.Anonymous) if n.name.lower() == _FRAME_TEXT and len(n.expressions) == 1]
    lambdas = _frame_text_lambdas(root)
    casts = [(c, c.expressions[0]) for c in calls] + lambdas
    if casts:
        from .spark_complex import frame_text_casts
        ids = {id(c) for c in calls} | {id(node) for node, _ in lambdas}
        written = frame_text_casts(root, schema, casts, text=lambda n: id(n) in ids)
        kept = [c for c, w in zip(calls, written, strict=False) if not w]
        for call in kept:  # a cast inside one is in its value, so it goes along
            call.replace(_text_cast_of(call.expressions[0]))
    out = unchanged.copy()
    for i, (projection, was) in enumerate(zip(root.expressions, before, strict=True)):
        if duckdb_sql(projection) != was:
            named = isinstance(projection, exp.Alias)
            out[i] = (duckdb_sql(projection.this if named else projection), projection.alias if named else None)
    return out


_CONCAT_KEY = "kf_concat_part"


def unguarded(tree: exp.Expr) -> exp.Expr:
    """``tree`` with each of sql.concat_part's guards replaced by the value it guards, in place: a guard gives back
    its value unchanged (or stops), so a test of the type alone (typeof) needn't copy the guards' SQL."""
    for node in list(tree.find_all(exp.Bracket)):
        inner = _guarded(node)
        if inner is not node:
            if node is tree:
                return inner
            node.replace(inner)
    return tree


def _guarded(part: exp.Expr) -> exp.Expr:
    """The value inside sql.concat_part's guard ((LIST_TRANSFORM([value], kf_cpart -> ...))[1]), so a decimal
    there is written as Spark writes it and the guard then reads text; any other part as it is."""
    inner = part.this.this if isinstance(part, exp.Bracket) and isinstance(part.this, exp.Paren) else None
    if (isinstance(inner, exp.Transform) and isinstance(inner.this, exp.Array) and len(inner.this.expressions) == 1
            and isinstance(inner.expression, exp.Lambda)
            and [p.name for p in inner.expression.expressions] == ["kf_cpart"]):
        return inner.this.expressions[0]
    return part


def spark_concat_decimals(statement: exp.Expr, conn: Any, schema: MappingSchema | None = None) -> exp.Expr:
    """``statement`` with each decimal joined by concat(...) or || written as Spark writes a decimal as text
    (WR-161): concat(d, d) of a DECIMAL(1,1) 0.5 is '0.50.5', where DuckDB wrote '.5.5', and a value whose first
    digit is past 6 places is Java's '6E-7'. A join with a string literal in it is already written so
    (sql._spark_concat_text); one of columns alone may join arrays, so its parts' types are read here, against
    the connection's tables (or ``schema``). A part sqlglot can't type is left as it is."""
    joins = [n for n in statement.walk() if isinstance(n, (exp.Concat, exp.DPipe))]
    if not joins:
        return statement
    parts = [_guarded(p) for n in joins for p in ([n.this, n.expression] if isinstance(n, exp.DPipe) else n.expressions)
             if isinstance(p, exp.Expr)]
    if not parts:
        return statement
    try:
        if schema is None:
            from .spark_decimals import _schema
            schema = _schema(conn)
        for mark, part in enumerate(parts):
            part.meta[_CONCAT_KEY] = mark
        copy = qualify(statement.copy(), schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        annotate_types(copy, schema=schema, dialect="spark")
        by_mark = {n.meta[_CONCAT_KEY]: n for n in copy.walk() if _CONCAT_KEY in n.meta}
        copies = {id(p): by_mark[i] for i, p in enumerate(parts) if i in by_mark}
    except Exception as exc:  # noqa: BLE001 - a fix of decimal text only: an untyped statement runs as it was; logged
        log.info("Spark decimal text in concat not applied: %s: %s", type(exc).__name__, exc)
        return statement
    finally:
        for part in parts:
            part.meta.pop(_CONCAT_KEY, None)
    if any(i.name.lower() == _LAMBDA for i in statement.find_all(exp.Identifier)):
        return statement
    from .spark_builtins_sql import java_decimal_text
    root = statement
    for part in parts:
        kind = _kind(part, copies)
        if kind is None or kind.this != _T.DECIMAL:
            continue
        # typed again when it runs: the decimal rules after this pass may type an operation differently
        new = _bound(f"CASE WHEN TYPEOF({_LAMBDA}) LIKE 'DECIMAL(%)' THEN {java_decimal_text(_LAMBDA, plain=False)} "
                     f"ELSE CAST({_LAMBDA} AS VARCHAR) END", part)
        if part is root:
            root = new
        else:
            part.replace(new)
    return root
