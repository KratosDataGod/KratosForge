"""Spark's types for values of more than one type in one call, for Spark SQL on this PC.

Spark (ANSI off, as Fabric runs it) finds one type for the values of ``array(...)``, the keys and the
values of ``map(...)``, ``IN`` and ``concat`` of arrays, and of ``coalesce`` (and ``nvl``, ``ifnull``),
``CASE`` and ``if`` (TypeCoercion.findWiderCommonType). A string next to a number, a date or a timestamp
makes them all strings: ``array(1, 'a')`` is ``['1', 'a']``, an ``array<string>``. A boolean next to a
number, a binary next to a string, or a date next to a number has no such type, so Spark stops
([DATATYPE_MISMATCH]). DuckDB cast 'a' to a number and stopped, or answered ``array(true, 1)`` and
``true IN (1)`` where Spark stops. ``coalesce``, ``CASE``, ``if``, ``greatest`` and ``least`` are typed here
only when an array or a map is among their values: plain values there are spark_branch_types' (WR-259).

``greatest``, ``least`` and ``array_contains`` take values Spark can widen to one type without making
strings (findWiderTypeWithoutStringPromotion); ``array_position``, ``array_remove``, ``array_union``,
``array_intersect``, ``array_except`` and ``arrays_overlap`` only the tightest one
(findTightestCommonType): ``array_union(array(1), array(1.5))`` stops, since an int doesn't fit in a
decimal(2,1). ``array_union(array(1), array(1.5D))`` is an ``array<double>``, as is ``array_except`` of
the same, where DuckDB kept the first array's type.

sql.spark_fixes marks the calls the query writes (``mark``) before any rewrite, with the types of the values
that are known as written (literals, casts), since a rewrite may write a value anew (-1, a cast);
``spark_coercions`` types the columns once the statement's tables are bound to the connection's views, as
spark_text_compare does. Only values whose types are known here are used: literals, casts, columns,
comparisons and arrays of them; a call with a value of any other type is left as it was.
"""
from __future__ import annotations

import itertools
import logging
from typing import Any, cast

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.annotate_types import annotate_types
from sqlglot.optimizer.qualify import qualify
from sqlglot.schema import MappingSchema

from .spark_decimals import Refused, lateral_view_types

log = logging.getLogger(__name__)

_KEY = "kf_coerce"  # (group, index, kind, what, code, types as written, arrays only) on each value of a marked call
_CALL = "kf_coerce_call"  # [(slot, group)] on a marked call: its groups, by their place in _groups
_T = exp.DataType.Type
_INT_RANKS = {_T.TINYINT: 1, _T.SMALLINT: 2, _T.INT: 3, _T.BIGINT: 4}
_INT_DIGITS = {1: 3, 2: 5, 3: 10, 4: 20}
_INT_NAMES = {1: ("tinyint", "TINYINT"), 2: ("smallint", "SMALLINT"), 3: ("int", "INTEGER"), 4: ("bigint", "BIGINT")}
_SIMPLE = {_T.BOOLEAN: ("bool",), _T.FLOAT: ("float",), _T.DOUBLE: ("double",), _T.VARCHAR: ("string",),
           _T.TEXT: ("string",), _T.CHAR: ("string",), _T.NCHAR: ("string",), _T.NVARCHAR: ("string",),
           _T.DATE: ("date",), _T.TIMESTAMPTZ: ("ts",), _T.TIMESTAMPLTZ: ("ts",), _T.TIMESTAMP: ("ntz",),
           _T.TIMESTAMPNTZ: ("ntz",), _T.BINARY: ("binary",), _T.VARBINARY: ("binary",), _T.BLOB: ("binary",),
           _T.NULL: ("null",)}
_NAMES = {"bool": ("boolean", "BOOLEAN"), "float": ("float", "FLOAT"), "double": ("double", "DOUBLE"),
          "string": ("string", "VARCHAR"), "date": ("date", "DATE"), "ts": ("timestamp", "TIMESTAMPTZ"),
          "ntz": ("timestamp_ntz", "TIMESTAMP"), "binary": ("binary", "BLOB"), "null": ("void", "INTEGER")}
_ATOMIC = {"int", "dec", "float", "double", "string", "date", "ts", "ntz", "interval"}  # what a string widens with
# The rule each kind of call's values follow.
_WIDER, _NO_STRING, _TIGHTEST, _TIGHTEST_ARRAYS, _IN, _CONCAT = ("wider", "no_string", "tightest",
                                                               "tightest_arrays", "in", "concat")
_ONE_TYPE = "one_type"  # greatest and least: refused where Spark stops, as DuckDB widens the rest the same way
_SET = "set"  # a UNION column: wider with ANSI off, and with ANSI on its text takes the other values' type (WR-987)
_COMPARE = "compare"  # =, <, ... of an interval and text: Spark stops (WR-986); the rest compare as DuckDB does
_COMPARES = (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.NullSafeEQ)
_ARRAY_PAIRS = {"ARRAY_UNION": "array_union", "ARRAYS_OVERLAP": "arrays_overlap"}

Type = tuple[Any, ...]


def _group(node: exp.Expr) -> tuple[list[exp.Expr], str, str, str, bool] | None:
    """The values of a call whose values Spark gives one type, with the rule they follow, the call's name and
    Spark's error code, and whether only arrays and maps among them are typed here (spark_branch_types types
    CASE, if, coalesce, greatest and least of plain values); None for any other node."""
    if isinstance(node, exp.Array):
        if not isinstance(node.parent, (exp.VarMap, exp.Map)) and node.expressions:
            return list(node.expressions), _WIDER, "array()", "DATA_DIFF_TYPES", False
    elif isinstance(node, exp.Coalesce):
        return [node.this, *node.expressions], _WIDER, "coalesce()", "DATA_DIFF_TYPES", True
    elif isinstance(node, exp.Case):
        values = [i.args.get("true") for i in node.args.get("ifs") or []] + [node.args.get("default")]
        return [v for v in values if v is not None], _WIDER, "CASE", "DATA_DIFF_TYPES", True
    elif isinstance(node, exp.If):
        if not isinstance(node.parent, exp.Case):  # a WHEN of a CASE is typed with the CASE
            values = [node.args.get("true"), node.args.get("false")]
            return [v for v in values if v is not None], _WIDER, "if()", "DATA_DIFF_TYPES", True
    elif isinstance(node, (exp.Greatest, exp.Least)):
        name = "greatest()" if isinstance(node, exp.Greatest) else "least()"
        return [node.this, *node.expressions], _ONE_TYPE, name, "DATA_DIFF_TYPES", True
    elif isinstance(node, exp.In):
        if node.args.get("query") is None and node.args.get("unnest") is None and node.expressions:
            return [node.this, *node.expressions], _IN, "IN", "DATA_DIFF_TYPES", False
    elif isinstance(node, exp.Concat):
        if not isinstance(node, exp.ConcatWs) and len(node.expressions) >= 2:
            return list(node.expressions), _CONCAT, "concat()", "DATA_DIFF_TYPES", False
    elif isinstance(node, exp.ArrayContains):
        return [node.this, node.expression], _NO_STRING, "array_contains()", "ARRAY_FUNCTION_DIFF_TYPES", False
    elif isinstance(node, (exp.ArrayPosition, exp.ArrayRemove)):
        name = "array_position()" if isinstance(node, exp.ArrayPosition) else "array_remove()"
        return [node.this, node.expression], _TIGHTEST, name, "ARRAY_FUNCTION_DIFF_TYPES", False
    elif isinstance(node, (exp.ArrayIntersect, exp.ArrayExcept)):
        pair = list(node.expressions) if isinstance(node, exp.ArrayIntersect) else [node.this, node.expression]
        if len(pair) == 2:
            name = "array_intersect()" if isinstance(node, exp.ArrayIntersect) else "array_except()"
            return pair, _TIGHTEST_ARRAYS, name, "BINARY_ARRAY_DIFF_TYPES", False
    elif isinstance(node, exp.Anonymous) and str(node.this).upper() in _ARRAY_PAIRS and len(node.expressions) == 2:
        return (list(node.expressions), _TIGHTEST_ARRAYS, _ARRAY_PAIRS[str(node.this).upper()] + "()",
                "BINARY_ARRAY_DIFF_TYPES", False)
    return None


def _map_groups(node: exp.Expr) -> list[tuple[list[exp.Expr], str, str, str, bool]]:
    keys, values = node.args.get("keys"), node.args.get("values")
    if not (isinstance(keys, exp.Array) and isinstance(values, exp.Array)):
        return []
    return [(list(keys.expressions), _WIDER, "map()'s keys", "CREATE_MAP_KEY_DIFF_TYPES", False),
            (list(values.expressions), _WIDER, "map()'s values", "CREATE_MAP_VALUE_DIFF_TYPES", False)]


def _written_interval(values: list[exp.Expr]) -> bool:
    """A value is an interval as written: only then are a comparison's or a UNION's values typed (WR-986), so
    the many comparisons and set operations of other values cost nothing more."""
    return any((t := _spark_type(v)) is not None and _has_interval(t) for v in values)


def _written_text_mix(values: list[exp.Expr]) -> bool:
    """A value is text as written and another isn't known as text: only such a UNION column is typed (WR-987)."""
    types = [_spark_type(v) for v in values]
    return any(t == ("string",) for t in types) and any(t != ("string",) for t in types)


def _set_groups(node: exp.SetOperation) -> list[tuple[list[exp.Expr], str, str, str, bool]]:
    """A UNION, INTERSECT or EXCEPT's columns, one group per column of its SELECTs: Spark gives each column one
    type, so an interval with text is text in Spark SQL and stops in Databricks SQL (WR-986)."""
    def leaves(query: exp.Expr) -> list[exp.Select] | None:
        query = query.unnest()
        if isinstance(query, exp.SetOperation):
            left, right = leaves(query.this), leaves(query.expression)
            return left + right if left is not None and right is not None else None
        return [query] if isinstance(query, exp.Select) else None
    outer = node.parent
    while isinstance(outer, (exp.Subquery, exp.Paren)):
        outer = outer.parent
    if isinstance(outer, exp.SetOperation):
        return []  # the outermost set operation types every SELECT under it, through parentheses too: a value
        # typed twice was text read back as an interval, so NULL

    selects = leaves(node)
    if not selects:
        return []
    width = len(selects[0].expressions)
    if any(_star_at(s) < len(s.expressions) for s in selects):
        _mark_star_sides(selects)  # the columns a star gives (WR-1081); those before every star are written
        width = min(_star_at(s) for s in selects)
    elif len({len(s.expressions) for s in selects}) != 1:
        return []
    found = []
    for i in range(width):
        values = [s.expressions[i].unalias() for s in selects]
        if _written_interval(values) or _written_text_mix(values):
            word = "INTERSECT" if isinstance(node, exp.Intersect) else "EXCEPT" if isinstance(node, exp.Except) else "UNION"
            found.append((values, _SET, word, "INCOMPATIBLE_COLUMN_TYPE", False))  # Spark names the operation
    return found


_STAR_VALUE = "kf_coerce_star_value"  # (set, column, type) on an interval written in a set operation with a star
_STAR_SIDE = "kf_coerce_star_side"  # [set] on a SELECT whose star gives that set operation's columns
_STAR_SETS = itertools.count()


def _star_at(select: exp.Select) -> int:
    """Where ``select``'s first projected star is (*, or a table's t.*), or its width if it has none. A star inside
    a value (count(*)) is no projected star (bug-858)."""
    for i, e in enumerate(select.expressions):
        if isinstance(e, exp.Star) or (isinstance(e, exp.Column) and isinstance(e.this, exp.Star)):
            return i
    return len(select.expressions)


def _mark_star_sides(selects: list[exp.Select]) -> None:
    """A set operation whose SELECTs project a star: its columns' widths aren't known as written, so an interval
    written in a column is marked, and so is each SELECT whose star gives that column, for _star_set_types to type
    when the query runs (WR-1081)."""
    widest = max(len(s.expressions) for s in selects)
    for i in range(widest):
        written: list[exp.Expr] = []
        starred: list[exp.Select] = []
        for select in selects:
            at = _star_at(select)
            if i < at:
                written.append(select.expressions[i].unalias())
            elif at < len(select.expressions):
                starred.append(select)
            else:
                return  # a SELECT without a star has fewer columns: DuckDB stops on it as written
        intervals = [(v, t) for v in written if (t := _spark_type(v)) is not None and t[0] == "interval"]
        if not intervals or not starred:
            continue
        number = next(_STAR_SETS)
        for value, t in intervals:
            value.meta[_STAR_VALUE] = (number, i, t)
        for select in starred:
            select.meta.setdefault(_STAR_SIDE, []).append(number)


def _star_set_types(statement: exp.Expr, conn: Any, schema: MappingSchema | None, ansi: bool) -> None:
    """The intervals _mark_star_sides marked, beside the types a star gives their column (from a typed copy with
    the stars expanded): with text there, Databricks SQL stops as Spark does ([INCOMPATIBLE_COLUMN_TYPE]) and
    Spark SQL writes the interval as Spark's text, INTERVAL '1' DAY; with a type Spark has no common type for (a
    number), both stop. An interval a star gives beside written text is left as it was (known limitation)."""
    values = [n for n in statement.walk() if _STAR_VALUE in n.meta]
    sides = [n for n in statement.walk() if _STAR_SIDE in n.meta]
    try:
        if not values or not sides:
            return
        if schema is None:
            from .spark_decimals import _schema
            schema = _schema(conn)
        copy = qualify(statement.copy(), schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False, expand_stars=True)
        annotate_types(copy, schema=schema, dialect="spark")
        lateral_view_types(copy, schema)  # WR-1087
        given: dict[tuple[int, int], list[Type | None]] = {}
        for side in (n for n in copy.walk() if _STAR_SIDE in n.meta):
            for number in side.meta[_STAR_SIDE]:
                for value in values:
                    if value.meta[_STAR_VALUE][0] == number:
                        i = value.meta[_STAR_VALUE][1]
                        given.setdefault((number, i), []).append(
                            _from_datatype(side.expressions[i].type) if i < len(side.expressions) else None)
    except Exception as exc:  # noqa: BLE001 - a type fix only: the query runs as it was; logged
        log.info("Spark coercions: a set operation's star not typed: %s: %s", type(exc).__name__, exc)
        given = {}
    finally:
        for node in [*values, *sides]:
            node.meta.pop(_STAR_SIDE, None)
    for (number, i), types in given.items():
        if any(t is None or t[0] in ("interval", "other") for t in types):
            continue  # the star's type isn't known here, or is an interval (its unit isn't known): left as it was
        mine = [v for v in values if v.meta[_STAR_VALUE][:2] == (number, i)]
        every = [*(v.meta[_STAR_VALUE][2] for v in mine), *cast(list[Type], types)]
        common = _common(every, _ansi_wider if ansi else _wider)
        if common is None:
            raise _refuse("UNION", "INCOMPATIBLE_COLUMN_TYPE", every)
        if common == ("string",):
            for value in mine:
                _retype(value, value.meta[_STAR_VALUE][2], ("string",))
    for value in values:
        value.meta.pop(_STAR_VALUE, None)


def _groups(node: exp.Expr) -> list[tuple[list[exp.Expr], str, str, str, bool]]:
    if isinstance(node, (exp.VarMap, exp.Map)):
        return _map_groups(node)
    if isinstance(node, exp.SetOperation):
        return _set_groups(node)
    if isinstance(node, _COMPARES) and _written_interval([node.this, node.expression]):
        return [([node.this, node.expression], _COMPARE, "A comparison", "BINARY_OP_DIFF_TYPES", False)]
    found = _group(node)
    return [found] if found is not None else []


def mark(statement: exp.Expression) -> exp.Expression:
    """Mark the values of the calls the query writes, before other rewrites copy or rewrite them. Each mark
    holds the types of the call's values that are known as written (literals, casts), since a rewrite can
    replace a value (a negative number, a cast) with SQL of its own; a column is typed when the query runs."""
    ids = itertools.count()
    for node in list(statement.walk()):
        for slot, (values, kind, what, code, arrays_only) in enumerate(_groups(node)):
            gid = next(ids)
            node.meta.setdefault(_CALL, []).append((slot, gid))
            known = tuple(_spark_type(v) for v in values)
            for i, value in enumerate(values):
                value.meta[_KEY] = (gid, i, kind, what, code, known, arrays_only)
    return statement


def carry(old: exp.Expr, new: exp.Expr, name: str) -> None:
    """The marks on ``old``'s two values, put on the two arguments of the first call named ``name`` in
    ``new``, which a rewrite wrote from their text (spark_complex)."""
    found = next((n for n in new.walk() if (isinstance(n, exp.Anonymous) and str(n.this).upper() == name)
                  or (isinstance(n, exp.Func) and n.sql_name().upper() == name)), None)
    if found is None:
        return
    args = [found.this, found.expression] if not isinstance(found, exp.Anonymous) else found.expressions[:2]
    for before, after in zip((old.this, old.expression), args, strict=False):
        if isinstance(before, exp.Expression) and isinstance(after, exp.Expression) and _KEY in before.meta:
            after.meta[_KEY] = before.meta[_KEY]


# ---- Spark's types, as tuples: ("int", rank), ("dec", p, s), ("array", elem), ("map", k, v), ("string",) ...

def _from_datatype(dtype: Any) -> Type | None:
    if not isinstance(dtype, exp.DataType):
        return None
    if dtype.this in _INT_RANKS:
        return ("int", _INT_RANKS[dtype.this])
    if dtype.this == _T.DECIMAL:
        params = [p.this for p in dtype.expressions]
        try:
            precision = int(params[0].name) if params else 10
            scale = int(params[1].name) if len(params) > 1 else 0
        except (ValueError, AttributeError):
            return None
        return ("dec", precision, scale)
    if dtype.this == _T.ARRAY:
        inner = _from_datatype(dtype.expressions[0]) if dtype.expressions else None
        return ("array", inner) if inner is not None else None
    if dtype.this == _T.MAP:
        if len(dtype.expressions) != 2:
            return None
        k, v = _from_datatype(dtype.expressions[0]), _from_datatype(dtype.expressions[1])
        return ("map", k, v) if k is not None and v is not None else None
    if dtype.this in _SIMPLE:
        return _SIMPLE[dtype.this]
    if dtype.this == _T.UNKNOWN:
        return None
    return ("other", dtype.sql("spark"))  # a name for messages, in Spark's words


def _literal(node: exp.Literal) -> Type:
    if node.is_string:
        return ("string",)
    text = node.this.lstrip("+-").lower()
    if "e" in text:
        return ("double",)
    if "." in text:
        whole, _, fraction = text.partition(".")
        digits = len((whole + fraction).lstrip("0")) or 1
        return ("dec", min(max(digits, len(fraction)), 38), len(fraction))
    if int(text) >= 2 ** 63:
        return ("dec", min(len(text.lstrip("0")), 38), 0)  # past a bigint: a decimal, as Spark reads it
    return ("int", 3 if int(text) < 2 ** 31 else 4)


def _interval_form(node: exp.Expr) -> bool:
    """``node`` may be an interval kind_of reads (an interval literal or make_dt_interval in it): only then is
    it asked, so the many sums and negations of other values cost nothing more."""
    if isinstance(node, exp.Anonymous):
        return node.name.upper() == "MAKE_DT_INTERVAL"
    return node.find(exp.Interval) is not None or any(
        isinstance(n, exp.Anonymous) and n.name.upper() == "MAKE_DT_INTERVAL" for n in node.find_all(exp.Anonymous))


def _scaled_interval(node: exp.Mul | exp.Div, kind_of: Any) -> Any:
    """Spark's type for an interval times or divided by a number, where kind_of leaves its value alone: DAY TO
    SECOND for a day-time interval, and YEAR TO MONTH for a year-month one times a whole number (WR-996). A
    year-month interval divided or times a fraction is left untyped: Spark rounds its months half up, and DuckDB
    keeps the rest as days, so typing it would write 0-1 for INTERVAL '3' MONTH / 2, where Spark writes 0-2.
    Followed through a chain of them (INTERVAL '1' YEAR * 2 * 3)."""
    from .spark_intervals import _whole_literal
    sides = [(node.this, node.expression)] + ([(node.expression, node.this)] if isinstance(node, exp.Mul) else [])
    for interval, times in sides:
        inner = interval.unnest()
        found = kind_of(inner) or (_scaled_interval(inner, kind_of) if isinstance(inner, (exp.Mul, exp.Div)) else None)
        if found is None or found[0] not in ("dt", "ym") or _interval_form(times):
            continue
        if found[0] == "dt":
            return ("dt", "DAY", "SECOND")
        if isinstance(node, exp.Mul) and _whole_literal(times):
            return ("ym", "YEAR", "MONTH")
    return None


def _spark_type(node: exp.Expr) -> Type | None:
    """Spark's type for ``node`` (in the typed copy), or None when it isn't known here."""
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, exp.Neg) and isinstance(node.this, exp.Literal):
        node = node.this
    if isinstance(node, (exp.Neg, exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Anonymous)) and _interval_form(node):
        # -INTERVAL '1' DAY, make_dt_interval(1), INTERVAL 1 DAY 2 HOURS: intervals too, not only a literal (WR-996)
        from .spark_intervals import kind_of
        kind = kind_of(node)
        if kind is None and isinstance(node, (exp.Mul, exp.Div)):
            kind = _scaled_interval(node, kind_of)
        if kind is not None and kind[0] in ("dt", "ym"):
            return ("interval", *kind)  # else typed as before: a date plus an interval is a date
    if isinstance(node, exp.Literal):
        return _literal(node)
    if isinstance(node, exp.Boolean):
        return ("bool",)
    if isinstance(node, exp.Null):
        return ("null",)
    if isinstance(node, (exp.HexString, exp.ByteString)):
        return ("binary",)
    if isinstance(node, exp.Interval):  # INTERVAL '1' DAY: ("interval", "dt", "DAY", "DAY") (WR-979, WR-981)
        from .spark_intervals import kind_of
        kind = kind_of(node)
        return ("interval", *kind) if kind is not None and kind[0] in ("dt", "ym") else None
    if isinstance(node, (exp.Cast, exp.TryCast)):
        return _from_datatype(node.to)
    if isinstance(node, exp.Array):
        if not node.expressions:
            return ("array", ("null",))
        found = [_spark_type(e) for e in node.expressions]
        if any(t is None for t in found):
            return None
        common = _common(cast(list[Type], found), _wider)
        return ("array", common) if common is not None else None
    if isinstance(node, (exp.Column, exp.Dot)):
        if isinstance(node, exp.Column) and isinstance(node.type, exp.DataType) and node.type.this == _T.INTERVAL:
            sourced = _source_interval(node)
            if sourced is not None:
                return sourced
        return _from_datatype(node.type)
    if isinstance(node, (exp.Predicate, exp.Connector, exp.Not)):
        return ("bool",)
    return _branch_interval(node)


# The last typed copy walked, its columns' scopes by id, and each source projection's type once worked out, as one
# tuple so a thread reads a matching set; holding the copy keeps its nodes, so their ids aren't reused while
# they're looked up. The memo keeps it linear: coalesce(d, d) AS d stacked n deep reads each projection once.
_SCOPES: tuple[Any, dict[int, Any], dict[int, Type | None]] = (None, {}, {})


def _source_interval(column: exp.Column) -> Type | None:
    """An interval column of a subquery or CTE in the query: the family of what its SELECT wrote there, which
    sqlglot types only as INTERVAL (WR-1225: coalesce(d, y) FROM (SELECT INTERVAL '1' DAY AS d, INTERVAL '1' YEAR
    AS y) answered 1 day). None for a table's or view's column: DuckDB keeps one interval type, so its family
    isn't known here."""
    from sqlglot.optimizer.scope import Scope, traverse_scope
    global _SCOPES
    root = column.root()
    held, scopes, memo = _SCOPES
    if held is not root:
        try:
            scopes = {id(c): scope for scope in traverse_scope(root) for c in scope.columns}
        except Exception:  # noqa: BLE001 - a shape scope can't walk: the column stays INTERVAL, as before
            scopes = {}
        memo = {}
        _SCOPES = (root, scopes, memo)
    scope = scopes.get(id(column))
    source = scope.sources.get(column.table) if scope is not None else None
    if not isinstance(source, Scope) or not isinstance(source.expression, exp.Select):
        return None
    for projection in source.expression.selects:
        if projection.alias_or_name == column.name:
            if id(projection) not in memo:
                memo[id(projection)] = None  # while it's worked out: a column reading itself stays unknown
                typed = _spark_type(projection.unalias())
                memo[id(projection)] = typed if typed is not None and typed[0] == "interval" else None
            return memo[id(projection)]
    return None


def _branch_interval(node: exp.Expr) -> Type | None:
    """coalesce, nvl, greatest, least, if or CASE whose values are all intervals of one family (or NULL): that
    family's wider interval, so the call is typed where it sits inside another one and a day-time beside a
    year-month one there stops as Spark does (WR-1225: coalesce(coalesce(INTERVAL '1' DAY, INTERVAL '1' HOUR),
    INTERVAL '1' YEAR) answered 1 day). Anything else stays unknown, as before."""
    if isinstance(node, (exp.Coalesce, exp.Greatest, exp.Least)):
        values = [node.this, *node.expressions]
    elif isinstance(node, exp.If):
        values = [node.args.get("true"), node.args.get("false")]
    elif isinstance(node, exp.Case) and node.this is None:
        values = [w.args.get("true") for w in node.args.get("ifs") or []] + [node.args.get("default")]
    else:
        return None
    found = [_spark_type(v) if v is not None else ("null",) for v in values]
    if any(t is None or t[0] not in ("interval", "null") for t in found):
        return None
    known = cast(list[Type], found)
    if all(t[0] == "null" for t in known):
        return None
    return _common(known, _wider_interval_or_null)


def _wider_interval_or_null(a: Type, b: Type) -> Type | None:
    if a[0] == "null":
        return b
    if b[0] == "null":
        return a
    return _wider_interval(a, b)


def _has_string(t: Type) -> bool:
    return t[0] == "string" or (t[0] == "array" and _has_string(t[1])) or (
        t[0] == "map" and (_has_string(t[1]) or _has_string(t[2])))


def _has_interval(t: Type) -> bool:
    return t[0] == "interval" or (t[0] == "array" and _has_interval(t[1])) or (
        t[0] == "map" and (_has_interval(t[1]) or _has_interval(t[2])))


def _has_decimal(t: Type) -> bool:
    return t[0] == "dec" or (t[0] == "array" and _has_decimal(t[1])) or (
        t[0] == "map" and (_has_decimal(t[1]) or _has_decimal(t[2])))


def _as_decimal(t: Type) -> Type | None:
    return ("dec", _INT_DIGITS[t[1]], 0) if t[0] == "int" else t if t[0] == "dec" else None


def _tightest(a: Type, b: Type) -> Type | None:
    """TypeCoercion.findTightestCommonType."""
    if a == b:
        return a
    if a[0] == "null":
        return b
    if b[0] == "null":
        return a
    order = {"float": 5, "double": 6}
    if a[0] in ("int", "float", "double") and b[0] in ("int", "float", "double"):
        ra, rb = (a[1] if a[0] == "int" else order[a[0]]), (b[1] if b[0] == "int" else order[b[0]])
        return a if ra >= rb else b
    if {a[0], b[0]} == {"int", "dec"}:
        whole, dec = (a, b) if a[0] == "int" else (b, a)
        return dec if dec[1] - dec[2] >= _INT_DIGITS[whole[1]] else None
    pair = {a[0], b[0]}
    if pair in ({"date", "ts"}, {"ts", "ntz"}):
        return ("ts",)
    if pair == {"date", "ntz"}:
        return ("ntz",)
    return _complex(a, b, _tightest)


def _complex(a: Type, b: Type, rule: Any) -> Type | None:
    if a[0] == "array" and b[0] == "array":
        inner = rule(a[1], b[1])
        return ("array", inner) if inner is not None else None
    if a[0] == "map" and b[0] == "map":
        k, v = rule(a[1], b[1]), rule(a[2], b[2])
        return ("map", k, v) if k is not None and v is not None else None
    return None


def _wider_interval(a: Type, b: Type) -> Type | None:
    """Spark's wider type of two intervals of one family: DAY with HOUR is DAY TO HOUR (the tightest type has
    none, so array_except of the two stops); a day-time with a year-month interval has none (WR-981)."""
    if a[0] == b[0] == "interval" and a[1] == b[1]:
        from .spark_intervals import _span
        found = _span([(a[1], a[2]), (a[1], a[3]), (b[1], b[2]), (b[1], b[3])])
        return ("interval", *found) if found is not None else None
    return None


def _wider_decimal(a: Type, b: Type) -> Type | None:
    if a[0] == b[0] == "interval":
        return _wider_interval(a, b)
    if a[0] in ("dec", "int") and b[0] in ("dec", "int") and "dec" in (a[0], b[0]):
        da, db = cast(Type, _as_decimal(a)), cast(Type, _as_decimal(b))
        scale = max(da[2], db[2])
        whole = max(da[1] - da[2], db[1] - db[2])
        return ("dec", min(whole + scale, 38), min(scale, 38))
    if {a[0], b[0]} in ({"dec", "double"}, {"dec", "float"}):
        return ("double",)
    return None


def _no_string(a: Type, b: Type) -> Type | None:
    """TypeCoercion.findWiderTypeWithoutStringPromotionForTwo."""
    return _tightest(a, b) or _wider_decimal(a, b) or _complex(a, b, _no_string)


def _wider(a: Type, b: Type) -> Type | None:
    """TypeCoercion.findWiderTypeForTwo: a string widens with a number, a date or a timestamp."""
    found = _tightest(a, b) or _wider_decimal(a, b)
    if found is not None:
        return found
    if (a[0] == "string" and b[0] in _ATOMIC) or (b[0] == "string" and a[0] in _ATOMIC):
        return ("string",)
    return _complex(a, b, _wider)


def _ansi_wider(a: Type, b: Type) -> Type | None:
    """AnsiTypeCoercion's wider type, for Databricks SQL: a string takes the other value's type (array(1, '2') is
    an array<bigint>, array(true, 'true') an array<boolean>), and a boolean, a date or a binary next to a number has
    no type, as with ANSI off (WR-979)."""
    found = _tightest(a, b) or _wider_decimal(a, b)
    if found is not None:
        return found
    if a[0] == "string" and b[0] not in ("array", "map", "interval"):
        return b
    if b[0] == "string" and a[0] not in ("array", "map", "interval"):
        return a  # text and an interval have no type with ANSI on: array('1 day', INTERVAL '1' DAY) stops
    return _complex(a, b, _ansi_wider)


def _common(types: list[Type], rule: Any) -> Type | None:
    """TypeCoercion.findWiderCommonType: types holding a string first, so (int, date, string) is a string."""
    ordered = list(dict.fromkeys(t for t in types if _has_string(t))) + [t for t in types if not _has_string(t)]
    found: Type | None = ("null",)
    for t in ordered:
        found = rule(found, t) if found is not None else None
    return found


def spark_name(t: Type) -> str:
    if t[0] == "int":
        return _INT_NAMES[t[1]][0]
    if t[0] == "dec":
        return f"decimal({t[1]},{t[2]})"
    if t[0] == "array":
        return f"array<{spark_name(t[1])}>"
    if t[0] == "map":
        return f"map<{spark_name(t[1])},{spark_name(t[2])}>"
    if t[0] == "other":
        return str(t[1]).lower()
    if t[0] == "interval":
        return f"interval {t[2].lower()}" + (f" to {t[3].lower()}" if t[3] != t[2] else "")
    return _NAMES[t[0]][0]


def _duck_name(t: Type) -> str:
    if t[0] == "int":
        return _INT_NAMES[t[1]][1]
    if t[0] == "dec":
        return f"DECIMAL({t[1]}, {t[2]})"
    if t[0] == "array":
        return f"{_duck_name(t[1])}[]"
    if t[0] == "map":
        return f"MAP({_duck_name(t[1])}, {_duck_name(t[2])})"
    if t[0] == "interval":
        return "INTERVAL"
    return _NAMES[t[0]][1]


# ---- the rewrite

def _text_sql(value: str, t: Type, depth: int) -> str:
    """DuckDB SQL for ``value`` (of Spark type ``t``) cast to a string as Spark's CAST to STRING writes it.
    ``value`` is written once."""
    from .spark_builtins_sql import java_double_text
    if t[0] in ("string", "null"):
        return f"CAST({value} AS VARCHAR)"
    if t[0] in ("double", "float"):
        # A float keeps its own shortest digits (0.1, where as a double it is 0.10000000149011612)
        name = f"kf_coerce_d{depth}"
        return (f"(LIST_TRANSFORM([TRY_CAST({value} AS {_duck_name(t)})], lambda {name}: "
                f"{java_double_text(name, kind=t[0].upper())}))[1]")
    if t[0] == "ts":
        return f"regexp_replace(CAST({value} AS VARCHAR), '[+-][0-9][0-9](:[0-9][0-9])?$', '')"
    if t[0] == "interval":  # INTERVAL '1' DAY, as Spark writes it (WR-981)
        from .spark_intervals import text_sql
        return f"CAST({text_sql(value, (t[1], t[2], t[3]))} AS VARCHAR)"  # a cast, so what reads it sees text
    if t[0] == "dec":
        # Java's BigDecimal.toString, as Spark's CAST to STRING with ANSI off writes it: '0.10' for a decimal(2,2),
        # where DuckDB wrote '.10', and '6E-8' for 0.00000006 (WR-1212); read once, through a lambda
        from .spark_builtins_sql import decimal_text_once
        return decimal_text_once(value, f"kf_coerce_t{depth}")
    return f"CAST({value} AS VARCHAR)"


def _to_sql(value: str, t: Type, to: Type, depth: int = 0) -> str:
    """DuckDB SQL for ``value`` (of Spark type ``t``) as Spark's type ``to``: a string as Spark writes it,
    an array or a map element by element, anything else a plain cast. ``value`` is written once."""
    if t == to and t[0] != "dec":
        return value
    if to[0] == "string":
        return _text_sql(value, t, depth)
    if to[0] == "array" and t[0] == "array" and _has_string(to):
        name = f"kf_coerce_e{depth}"
        return f"LIST_TRANSFORM({value}, lambda {name}: {_to_sql(name, t[1], to[1], depth + 1)})"
    if to[0] == "map" and t[0] == "map" and _has_string(to):
        name = f"kf_coerce_m{depth}"
        key = _to_sql(f"{name}.key", t[1], to[1], depth + 1)
        val = _to_sql(f"{name}.value", t[2], to[2], depth + 1)
        # cast to the map's own type so what reads it can type it (sqlglot can't type MAP_FROM_ENTRIES): a CAST of an
        # array of such maps to STRING is then written as Spark writes maps, {1 -> 1.5}, not {1=1.5} (WR-1220)
        return (f"CAST(MAP_FROM_ENTRIES(LIST_TRANSFORM(MAP_ENTRIES({value}), lambda {name}: "
                f"{{'key': {key}, 'value': {val}}})) AS {_duck_name(to)})")
    if t[0] == "null":
        return value
    if t[0] == "string" and to[0] == "int":
        return _ansi_whole_sql(value, to)
    return f"CAST({value} AS {_duck_name(to)})"


_WHOLE_TEXT = r"^\s*([+-]?[0-9]+)\s*$"


def _ansi_whole_sql(value: str, to: Type) -> str:
    """Text as a whole number the way Databricks SQL (ANSI on) casts it: only text that is one is read, and
    the rest stops (CAST_INVALID_INPUT), where DuckDB's cast reads '1.5' as 2. Text is cast to a whole number
    only with ANSI on (a UNION column, WR-987); with ANSI off a number with text is text."""
    duck, spark = _INT_NAMES[to[1]][1], _INT_NAMES[to[1]][0].upper()
    text = "kf_coerce_w"  # the value is written once and read through the lambda's variable
    message = (f"'[CAST_INVALID_INPUT] The value ''' || left({text}, 200) || ''' of the type \"STRING\" cannot be "
               f"cast to \"{spark}\" because it is malformed. Use try_cast to tolerate malformed input and return "
               "NULL instead.'")
    return (f"LIST_EXTRACT(LIST_TRANSFORM([{value}], lambda {text}: CASE WHEN regexp_matches({text}, "
            f"'{_WHOLE_TEXT}') THEN CAST(regexp_extract({text}, '{_WHOLE_TEXT}', 1) AS {duck}) "
            f"WHEN {text} IS NULL THEN NULL ELSE ERROR({message}) END), 1)")


# Each level of an array or map retyped element by element is one lambda inside the last, and DuckDB's time to bind
# them doubles with each level (array<array<...>> eight deep took a second, thirteen deep 37 s), while views
# stacked one on another build deep types from short queries. Past this many levels the retype is refused.
_MOST_LEVELS = 4


def _levels(t: Type) -> int:
    """How deep arrays and maps nest in ``t``: 0 for a plain value."""
    if t[0] == "array":
        return 1 + _levels(t[1])
    if t[0] == "map":
        return 1 + max(_levels(t[1]), _levels(t[2]))
    return 0


def _retype(node: exp.Expr, t: Type, to: Type) -> exp.Expr:
    """``node`` (in the statement itself) as Spark's type ``to``, in place; the node itself is kept inside, and
    what now stands in its place is returned. A value whose arrays and maps nest past _MOST_LEVELS is refused by
    name (Refused)."""
    if (t == to and t[0] != "dec") or t[0] == "null":
        return node
    if max(_levels(t), _levels(to)) > _MOST_LEVELS:
        name = spark_name(t)
        raise Refused(f"{'An' if name[0] in 'aeiou' else 'A'} {name} value can't be given the type {spark_name(to)} on this PC as Spark gives it, "
                      f"because its arrays and maps nest more than {_MOST_LEVELS} deep and this PC would take minutes "
                      "to work through them, so nothing ran. Cast the values to one type first, such as "
                      "CAST(value AS STRING), or run the cell in Fabric.")
    new = sqlglot.parse_one(_to_sql("fj_arg0", t, to), read="duckdb")
    node.replace(new)
    next(c for c in new.find_all(exp.Column) if c.name == "fj_arg0").replace(node)
    return new


_ERROR_CLASS = {"INCOMPATIBLE_COLUMN_TYPE": "INCOMPATIBLE_COLUMN_TYPE"}  # Spark's own class, not a DATATYPE_MISMATCH


def _refuse(what: str, code: str, types: list[Type]) -> Refused:
    names = list(dict.fromkeys(spark_name(t) for t in types if t[0] != "null")) or ["void"]
    listed = ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]
    return Refused(f"{what} can't take {listed} values together, because Spark finds no one type for them, so "
                   f"nothing ran. Spark stops on it too ([{_ERROR_CLASS.get(code, 'DATATYPE_MISMATCH.' + code)}]). Cast "
                   "the values to one "
                   "type first, such as CAST(value AS STRING).")


# The calls whose values Databricks SQL (ANSI on) types as Spark does with ANSI off: array_contains,
# array_position and array_remove take the tightest common type of the array's elements and the value, and
# array_except, array_intersect, array_union and arrays_overlap that of their two arrays' elements, or stop
# (Spark 3.5.5 with spark.sql.ansi.enabled either way). Databricks' other calls follow ANSI's rules (WR-396).
ANSI_ALIKE = ("ARRAY_FUNCTION_DIFF_TYPES", "BINARY_ARRAY_DIFF_TYPES")


def spark_coercions(statement: exp.Expr, conn: Any, schema: MappingSchema | None = None,
                    codes: tuple[str, ...] | None = None, ansi: bool = False) -> exp.Expr:
    """``statement`` with the marked calls' values given Spark's one type, or refused (Refused) where
    Spark stops. Its tables must be bound to the connection's views (or typed by ``schema``). ``codes``: only
    the calls whose Spark error code is one of these (ANSI_ALIKE for Databricks SQL) are retyped; with ``ansi``
    the others are refused where ANSI finds no one type for their values (array(1, true), WR-979) and otherwise
    left, as DuckDB widens them as ANSI does or stops on the value."""
    _star_set_types(statement, conn, schema, ansi)
    marked = [n for n in statement.walk() if _KEY in n.meta
              and (codes is None or ansi or n.meta[_KEY][4] in codes)]
    if not marked:
        return statement
    try:
        groups: dict[int, dict[int, Type | None]] = {}
        about: dict[int, tuple[str, str, str, bool]] = {}
        for node in marked:
            gid, _index, kind, what, code, known, arrays_only = node.meta[_KEY]
            about[gid] = (kind, what, code, arrays_only)
            groups[gid] = dict(enumerate(known))
        if any(t is None for values in groups.values() for t in values.values()):
            _type_columns(statement, conn, schema, groups)
        plans: dict[tuple[int, int], list[tuple[Type, Type]]] = {}
        shapes = {node.meta[_KEY][0]: _set_shape(node) for node in marked if node.meta[_KEY][2] == _SET}
        for gid, values in groups.items():
            kind, what, code, arrays_only = about[gid]
            if any(t is None for t in values.values()):
                continue
            ordered = [cast(Type, values[i]) for i in sorted(values)]
            if codes is not None and code not in codes:  # ansi: refused where ANSI finds no one type, else left
                # but a UNION column's text takes the others' type, as ANSI gives it (WR-987), and so does array()'s
                # (WR-995: a STRING column there stopped in DuckDB), cast once to the type of them all, as
                # findWiderCommonType folds it: text first. CASE, if, coalesce and nvl: spark_branch_types (ansi)
                if kind == _SET or (what == "array()" and any(t[0] == "string" for t in ordered)):
                    shape = shapes.get(gid) if kind == _SET else _strings_first(ordered)
                    for index, steps in _ansi_set_plan(what, code, ordered, shape).items():
                        plans[(gid, index)] = steps if kind == _SET else [(steps[0][0], steps[-1][1])]
                    continue
                _ansi_check(kind, what, code, ordered)
                continue
            if arrays_only and not any(t[0] in ("array", "map") for t in ordered):
                if len({t[1] for t in ordered if t[0] == "interval"}) > 1:
                    _plan(kind, what, code, ordered)  # a day-time with a year-month interval: no one type (WR-1221)
                continue  # plain values: spark_branch_types' to type (it runs first, so retyping them here too
                # would give the same type; skipped so each value is written once)
            if kind == _SET and len(ordered) > 2 and not any(t[0] == "other" for t in ordered):
                _plan(kind, what, code, ordered)  # refused where Spark finds no one type for the column
                final, casts = _set_steps(what, code, ordered, shapes.get(gid), ansi=False)
                if _has_string(final) or _has_decimal(final):  # else DuckDB widens them as Spark does
                    plans.update({(gid, index): path for index, path in casts.items()})
                continue
            for index, (t, to) in _plan(kind, what, code, ordered).items():
                plans[(gid, index)] = [(t, to)]
        if plans:
            for key, nodes in _value_nodes(statement).items():
                for node in nodes:
                    for t, to in plans.get(key, []):
                        node = _retype(node, t, to)
    finally:
        for node in statement.walk():
            node.meta.pop(_KEY, None)
            node.meta.pop(_CALL, None)
    return statement


def _ansi_check(kind: str, what: str, code: str, types: list[Type]) -> None:
    """Refused where Databricks SQL (ANSI on) finds no one type for a call's values: array(1, true),
    map(1, true, 2, 3)'s values, coalesce(array(1), array(true)), true IN (1), greatest(1, true) (WR-979)."""
    if kind == _COMPARE:
        _plan(kind, what, code, types)
        return
    if any(t[0] == "other" for t in types) or kind not in (_WIDER, _IN, _CONCAT, _ONE_TYPE):
        return
    if kind == _CONCAT and not all(t[0] == "array" for t in types):
        return  # concat of plain values is text; of an array and a value, DuckDB stops too
    # greatest and least promote no string, with ANSI on or off: least(1, '2') stops
    if _common(types, _no_string if kind == _ONE_TYPE else _ansi_wider) is None:
        raise _refuse(what, code, types)


def _ansi_set_plan(what: str, code: str, types: list[Type], shape: Any = None) -> dict[int, list[tuple[Type, Type]]]:
    """A UNION column's values in Databricks SQL (ANSI on), or an array()'s, as the casts each
    value goes through: text with a whole number is a bigint, with any other number a double, with a date,
    timestamp or boolean that type
    (AnsiTypeCoercion's string promotion), so SELECT 1 UNION ALL SELECT 'a' stops on 'a' as Spark does
    (CAST_INVALID_INPUT) and SELECT 1.5 UNION ALL SELECT '2' is 2.0. Refused where ANSI finds no one type (an
    interval with text, WR-986). See _set_steps for the order."""
    if any(t[0] in ("other", "array", "map") for t in types):
        _ansi_check(_WIDER, what, code, types)  # arrays and maps: refused where ANSI has no type, else left (WR-979)
        return {}
    if not any(t[0] == "string" for t in types):
        if _common(types, _ansi_wider) is None:  # a day interval beside a year interval, a number or a date
            raise _refuse(what, code, types)  # stops in Databricks as in Spark (WR-1083)
        return {}  # no text: DuckDB gives the column the same type
    if all(t[0] in ("string", "null") for t in types):
        return {}  # all text: DuckDB gives the column the same type
    return _set_steps(what, code, types, shape, ansi=True)[1]


def _set_steps(what: str, code: str, types: list[Type], shape: Any, ansi: bool
               ) -> tuple[Type, dict[int, list[tuple[Type, Type]]]]:
    """A UNION column's one type, and the casts each value goes through to it. Spark types a set operation two
    sides at a time, as ``shape`` nests them (_set_shape; left to right if unknown), and casts each side to the
    pair's type before the next: in Databricks SQL, 1 UNION ALL '0.5' UNION ALL 2.5 casts '0.5' to a bigint, and
    stops, before the column is a decimal; in Spark SQL, 1 UNION ALL 2.5 UNION ALL 'a' writes 1 as 1.0."""
    paths: dict[int, list[Type]] = {i: [t] for i, t in enumerate(types)}

    def fold(part: Any) -> tuple[Type, list[int]]:
        if isinstance(part, int):
            return types[part], [part]
        (left, on_left), (right, on_right) = fold(part[0]), fold(part[1])
        common = _common([left, right], _ansi_wider if ansi else _wider)
        if common is None:
            raise _refuse(what, code, types)
        if ansi and common[0] != "string" and "string" in (left[0], right[0]):
            common = ("int", 4) if common[0] == "int" else ("double",) if common[0] in ("dec", "float") else common
        elif ansi and common[0] == "float" and {left[0], right[0]} - {"float", "null"}:
            common = ("double",)  # a FLOAT beside a whole number or decimal is a DOUBLE with ANSI on (WR-982)
        for i in on_left + on_right:
            if paths[i][-1] != common:
                paths[i].append(common)
        return common, on_left + on_right

    valid = isinstance(shape, (int, tuple)) and sorted(_leaves(shape)) == list(range(len(types)))
    final = fold(shape if valid else _left_to_right(len(types)))[0]
    return final, {i: list(zip(path, path[1:], strict=False)) for i, path in paths.items()
                   if len(path) > 1 and path[0][0] != "null"}


def _leaves(shape: Any) -> list[int]:
    return [shape] if isinstance(shape, int) else _leaves(shape[0]) + _leaves(shape[1])


def _strings_first(types: list[Type]) -> Any:
    """The order findWiderCommonType folds an array()'s values in with ANSI on: text first."""
    order = [i for i, t in enumerate(types) if t[0] == "string"] + [i for i, t in enumerate(types) if t[0] != "string"]
    shape: Any = order[0]
    for i in order[1:]:
        shape = (shape, i)
    return shape


def _left_to_right(count: int) -> Any:
    shape: Any = 0
    for i in range(1, count):
        shape = (shape, i)
    return shape


def _set_shape(value: exp.Expr) -> Any:
    """How the outermost set operation over ``value``'s SELECT nests its SELECTs, numbered in order as _set_groups
    numbers them: ((0, 1), 2) for a UNION b UNION c, (0, (1, 2)) for a UNION (b UNION c). None if not found."""
    node: exp.Expr | None = value.find_ancestor(exp.Select)
    top = None
    while node is not None and isinstance(node.parent, (exp.SetOperation, exp.Subquery, exp.Paren)):
        node = node.parent
        if isinstance(node, exp.SetOperation):
            top = node
    if top is None:
        return None
    numbers = iter(range(1 << 30))

    def shape(query: exp.Expr) -> Any:
        query = query.unnest()
        if isinstance(query, exp.SetOperation):
            return (shape(query.this), shape(query.expression))
        return next(numbers)
    return shape(top)


def _type_columns(statement: exp.Expr, conn: Any, schema: MappingSchema | None,
                  groups: dict[int, dict[int, Type | None]]) -> None:
    """The types ``groups`` doesn't know from the query as written, from a typed copy of ``statement``."""
    copy = statement.copy()
    try:
        if schema is None:
            from .spark_decimals import _schema
            schema = _schema(conn)
        copy = qualify(copy, schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        annotate_types(copy, schema=schema, dialect="spark")
        lateral_view_types(copy, schema)  # WR-1087
    except Exception as exc:  # noqa: BLE001 - columns go untyped; literals and casts are still typed; logged
        log.info("Spark coercions: columns not typed: %s: %s", type(exc).__name__, exc)
        return
    seen: dict[int, Any] = {}
    for node in copy.walk():
        if _KEY not in node.meta:
            continue
        gid, index = node.meta[_KEY][:2]
        if gid in groups and groups[gid].get(index) is None:  # a call ``codes`` left out isn't typed (WR-396)
            groups[gid][index] = _spark_type(node)
            if groups[gid][index] is None and _typed_text(node):
                groups[gid][index] = ("string",)  # concat(s, 'x'), upper(s): text however it's written (WR-1149)
            if groups[gid][index] is None:
                groups[gid][index] = _shifted_timestamp(node)
            if groups[gid][index] is None and node.find_ancestor(exp.Lambda) is not None:
                groups[gid][index] = _lambda_value_type(node, seen)


def _shifted_timestamp(node: exp.Expr) -> Type | None:
    """A timestamp plus or minus an interval written out (ts - INTERVAL '1' HOUR), which sqlglot leaves untyped:
    a timestamp, as in Spark, so beside an interval it stops (fuzz round 7). None for anything else."""
    node = node.unnest()
    if not isinstance(node, (exp.Add, exp.Sub)):
        return None
    sides = [node.this.unnest(), node.expression.unnest()]
    if isinstance(node, exp.Sub):
        sides = sides[:1] if isinstance(sides[1], exp.Interval) else []
    else:
        sides = [o for o in sides if not isinstance(o, exp.Interval)] if any(
            isinstance(o, exp.Interval) for o in sides) else []
    if len(sides) != 1:
        return None
    typed = sides[0].type  # a cast written out as Spark casts (CAST(dt AS TIMESTAMP)) keeps sqlglot's type
    return ("ts",) if _spark_type(sides[0]) == ("ts",) or (isinstance(typed, exp.DataType) and typed.this in (
        exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIMESTAMPTZ, exp.DataType.Type.TIMESTAMPLTZ)) else None


def _typed_text(node: exp.Expr) -> bool:
    """sqlglot typed ``node`` (in the typed copy) as text: a call such as concat or upper, which _spark_type leaves
    untyped, or a rewrite that marked its SQL as text (upper's, initcap's). Only text is read this way: sqlglot's
    other types for calls aren't always Spark's."""
    from .spark_builtins_sql import _TEXT_KEY
    if node.unnest().meta.get(_TEXT_KEY):
        return True
    if node.find_ancestor(exp.Lambda) is not None:
        return False  # a lambda's variable is untyped, so sqlglot's text for reverse(x) there may be an array's
    return isinstance(node.type, exp.DataType) and node.type.this in (
        exp.DataType.Type.VARCHAR, exp.DataType.Type.TEXT, exp.DataType.Type.CHAR, exp.DataType.Type.NVARCHAR,
        exp.DataType.Type.NCHAR)


def _lambda_value_type(node: exp.Expr, seen: dict[int, Any]) -> Type | None:
    """Spark's type for a value in a lambda that sqlglot leaves untyped: the lambda's variable (v in
    transform_values(m, (k, v) -> array_except(v, array(2.0D))), x in array(x)), as spark_complex works it
    out from the array or map the lambda reads (WR-978)."""
    from .spark_complex import _value_type
    try:
        return _from_datatype(_value_type(node, seen))
    except Exception as exc:  # noqa: BLE001 - silent-ok: the value goes untyped and its call is left as written; logged
        log.info("Spark coercions: lambda value not typed: %s: %s", type(exc).__name__, exc)
        return None


def _value_nodes(statement: exp.Expr) -> dict[tuple[int, int], list[exp.Expr]]:
    """Each marked value in ``statement`` by (group, index): the nodes that carry its mark (a rewrite that
    copies a value, as typeof does, copies its mark), or the value in its call's place when a rewrite wrote
    a new node for it (-1 as a cast of 1)."""
    marked: dict[tuple[int, int], list[exp.Expr]] = {}
    placed: dict[tuple[int, int], list[exp.Expr]] = {}
    for node in list(statement.walk()):
        if _KEY in node.meta:
            marked.setdefault(node.meta[_KEY][:2], []).append(node)
        for slot, gid in node.meta.get(_CALL, []):
            groups = _groups(node)
            if slot < len(groups):
                for i, value in enumerate(groups[slot][0]):
                    placed.setdefault((gid, i), []).append(value)
    return {key: marked.get(key) or nodes for key, nodes in {**placed, **marked}.items()}


def _plan(kind: str, what: str, code: str, types: list[Type]) -> dict[int, tuple[Type, Type]]:
    """For one call's values of Spark ``types``: those to cast, by index, as (type, Spark's type for it).
    Raises Refused where Spark stops."""
    if any(t[0] == "other" for t in types):
        return {}
    if kind == _IN and any(t[0] == "interval" for t in types) and any(t[0] == "string" for t in types):
        # Spark compares an interval with text as text: INTERVAL '1' DAY IN ('1 day') is false (WR-981)
        return {i: (t, ("string",)) for i, t in enumerate(types) if t[0] == "interval"}
    if kind == _COMPARE:
        if {t[0] for t in types} == {"interval", "string"}:
            raise _refuse(what, code, types)
        return {}
    if kind == _ONE_TYPE:
        if _common(types, _no_string) is None:
            raise _refuse(what, code, types)
        return {}
    if kind in (_WIDER, _IN, _CONCAT, _SET):
        if kind == _CONCAT:
            arrays = [t[0] == "array" for t in types if t[0] != "null"]
            if not any(arrays):
                return {}
            if not all(arrays) or len(arrays) < len(types):  # a bare NULL is a string to concat
                raise _refuse(what, code, [("string",) if t[0] == "null" else t for t in types])
        common = _common(types, _wider)
        if common is None:
            raise _refuse(what, code, types)
        # IN's values are compared, not returned: spark_text_compare writes a number against text as Spark
        # compares them, so a mix here is only refused where Spark stops, never retyped
        if kind in (_IN, _ONE_TYPE) or not (_has_string(common) or _has_decimal(common)):
            return {}  # whole numbers, doubles, dates and timestamps widen in DuckDB as in Spark
        # A decimal is cast to its own type too: DuckDB reads a whole number past a bigint as a HUGEINT
        return {i: (t, common) for i, t in enumerate(types) if t != common or t[0] == "dec"}
    array, other = types
    if array[0] == "null":
        return {}
    if array[0] != "array":
        return {}
    if kind == _TIGHTEST_ARRAYS:
        if other[0] == "null":
            return {}
        if other[0] != "array":
            return {}
        element = _tightest(array[1], other[1])
        if element is None:
            raise _refuse(what, code, [array[1], other[1]])
        return {i: (t, ("array", element)) for i, t in enumerate(types) if t[1] != element and t[1][0] != "null"}
    if other[0] == "null":
        return {}
    rule = _no_string if kind == _NO_STRING else _tightest
    element = rule(array[1], other)
    if element is None:
        raise _refuse(what, code, [array[1], other])
    if kind == _TIGHTEST and what == "array_remove()" and array[1] != element:
        return {0: (array, ("array", element))}  # array_remove gives an array of the wider type
    return {}
