"""Databricks SQL's own built-in functions (not in Spark 3.5) on this PC.

engines.local_sql calls ``rewrite`` for a Databricks SQL cell, after sql.spark_fixes. Each function
Databricks has that DuckDB names or answers differently is written as DuckDB SQL that gives Databricks'
documented value, and each one this PC can't answer the same way stops the cell by name, with what to do
instead, so nothing runs with another answer. databricks_coverage lists each one's status, with a value
check from Databricks' reference where the function has one.
"""

from __future__ import annotations

import functools
import json
import math
import re
import uuid
from pathlib import Path
from typing import Any, cast

from sqlglot import exp, parse_one
from sqlglot.errors import ParseError, SqlglotError

from .spark_aggregates import AS_DOUBLE, VARIANT_STOP, _past_stop

_WAREHOUSE = "Run the cell on a Databricks SQL warehouse"

# DataSketches sketches (KLL quantiles, Theta and Tuple distinct counts) and approx_top_k's state are bytes
# in Databricks' own format, which this PC can't build or read the same way.
_SKETCHES = re.compile(r"^(kll_sketch_|kll_merge_agg_|theta_|tuple_|approx_top_k_(accumulate|combine|estimate)$)",
                       re.IGNORECASE)


@functools.cache
def _sketch_names() -> frozenset[str]:
    """The sketch functions databricks_builtins.json lists, so a function of a person's own that only
    starts the same way (tuple_merge) isn't refused."""
    listed = json.loads(Path(__file__).with_name("databricks_builtins.json").read_text(encoding="utf-8"))
    return frozenset(f["name"] for f in listed if _SKETCHES.match(f["name"]))


# sqlglot reads these by name into their own nodes
_TYPED_SKETCHES: dict[type[exp.Expression], str] = {
    exp.ApproxTopKAccumulate: "approx_top_k_accumulate", exp.ApproxTopKCombine: "approx_top_k_combine",
    exp.ApproxTopKEstimate: "approx_top_k_estimate"}


def _refusal(name: str, why: str, instead: str = "") -> ValueError:
    return ValueError(f"{name}() can't run on this PC the way it runs in Databricks, so nothing ran: {why} "
                      f"{_WAREHOUSE}{', or ' + instead if instead else ''}.")


def _template(sql: str, **args: exp.Expression) -> exp.Expression:
    """DuckDB SQL with each ``_name`` column replaced by that argument, in brackets."""
    def put(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.Column) and not node.table and node.name.startswith("_") and node.name[1:] in args:
            return exp.paren(args[node.name[1:]].copy(), copy=False)
        return node
    return parse_one(sql, read="duckdb").transform(put)


# A vector is ARRAY<FLOAT> in Databricks; it is worked out here in DOUBLE, which gives the values its
# reference shows (vector_cosine_similarity's 0.9746318461970762). A NULL vector, or one with a NULL
# element, gives NULL as Databricks documents. DuckDB's list functions stop on a NULL element even in a
# CASE branch not taken, so they get the vector with NULLs as 0 and the CASE gives the NULL.
def _clean(value: exp.Expression) -> exp.Expression:
    return _template("list_transform(_v, __kf_z -> coalesce(__kf_z, 0))", v=exp.cast(value, "DOUBLE[]"))


def _whole(sql: str, *vectors: exp.Expression) -> exp.Expression:
    """``sql`` over the cleaned vectors ``_a`` (and ``_b``), NULL when any vector is NULL or has a NULL."""
    names = "ab"[:len(vectors)]
    whole = " AND ".join(f"list_count(_{n}_) = len(_{n}_)" for n in names)
    args = {n: _clean(v) for n, v in zip(names, vectors, strict=True)}
    args |= {f"{n}_": exp.cast(v, "DOUBLE[]") for n, v in zip(names, vectors, strict=True)}
    return _template(f"CASE WHEN {whole} THEN {sql} END", **args)


def _norm_sql(degree: float) -> str:
    if degree == 1:
        return "list_sum(list_transform(_a, __kf_x -> abs(__kf_x)))"
    if degree == 2:
        return "sqrt(list_dot_product(_a, _a))"
    return "list_max(list_transform(_a, __kf_x -> abs(__kf_x)))"


def _degree(name: str, args: list[exp.Expression]) -> float:
    """vector_norm's or vector_normalize's degree: 2 when left out, else a constant 1, 2 or infinity."""
    if len(args) < 2:
        return 2.0
    value, sign = args[1], 1.0
    while isinstance(value, (exp.Cast, exp.Neg, exp.Paren)):  # -1.0, 2.0f, -float('inf')
        sign, value = (-sign if isinstance(value, exp.Neg) else sign), value.this
    if isinstance(value, exp.Literal):
        try:  # a string degree is cast to FLOAT, as Databricks casts it ('2.0', 'inf')
            degree = sign * float(value.name.strip())
        except ValueError:
            degree = math.nan
        if degree in (1.0, 2.0, math.inf):
            return degree
        raise ValueError(f"{name}() takes degree 1.0, 2.0 or float('inf'), as in Databricks "
                         f"(INVALID_VECTOR_NORM_DEGREE), not {args[1].sql(dialect='databricks')}.")
    raise _refusal(name, "its degree isn't a constant here, and this PC works out the norm from it.",
                   "write the degree as 1.0, 2.0 or float('inf')")


def _vector_norm(name: str, args: list[exp.Expression]) -> exp.Expression:
    degree = _degree(name, args)
    norm = _norm_sql(degree)
    sql = (f"CASE WHEN len(_a) = 0 THEN 0.0 ELSE {norm} END" if name == "vector_norm" else
           f"CASE WHEN len(_a) = 0 THEN CAST([] AS DOUBLE[]) WHEN {norm} = 0 THEN NULL "
           # the lambda's body names the vector, so its argument has a name no table is likely to have
           f"ELSE list_transform(_a, __kf_y -> __kf_y / ({norm})) END")
    return _whole(sql, args[0])


_PAIRS = {
    "vector_inner_product": "list_dot_product(_a, _b)",
    "vector_l2_distance": "list_distance(_a, _b)",
    "vector_cosine_similarity": "CASE WHEN list_dot_product(_a, _a) = 0 OR list_dot_product(_b, _b) = 0 THEN NULL "
                                "ELSE list_cosine_similarity(_a, _b) END",
}

# Databricks' own scalar functions that are DuckDB SQL here, each as Databricks documents it:
# zeroifnull is coalesce(expr, 0), nullifzero is if(expr = 0, null, expr), and try_mod is mod with
# NULL for a zero divisor (DuckDB's % keeps the dividend's sign and a DECIMAL type, as Databricks does).
_SCALARS = {
    "zeroifnull": ("COALESCE(_a, 0)", 1),
    "nullifzero": ("NULLIF(_a, 0)", 1),
    "try_mod": ("_a % NULLIF(_b, 0)", 2),
}

# Databricks' TIME (microseconds since midnight), as DuckDB's TIME. A time from a count outside the day
# stops, as Databricks documents its ranges; DuckDB would wrap it round midnight.
_TIME_UNITS = {"MICROSECOND": 1, "MILLISECOND": 1_000, "SECOND": 1_000_000, "MINUTE": 60_000_000,
               "HOUR": 3_600_000_000}
_DAY_MICROS = 86_400_000_000
_TIME_FROM = {"time_from_seconds": 1_000_000, "time_from_millis": 1_000, "time_from_micros": 1}
_TIME_TO = {
    "time_to_seconds": "CAST(epoch_us(CAST(_a AS TIME)) / 1000000 AS DECIMAL(14, 6))",
    "time_to_millis": "epoch_us(CAST(_a AS TIME)) // 1000",
    "time_to_micros": "epoch_us(CAST(_a AS TIME))",
}


def _time_from(name: str, value: exp.Expression) -> exp.Expression:
    scale = _TIME_FROM[name]
    # The scale is a BIGINT, so a whole-number INTEGER count is multiplied as BIGINT, not INT32 (which
    # overflows from 2,148 seconds); a DECIMAL count stays exact and is truncated, as before.
    micros = ("CAST(trunc(_a * CAST(1000000 AS BIGINT)) AS BIGINT)" if scale == 1_000_000
              else f"CAST(_a AS BIGINT) * {scale}")
    limit = _DAY_MICROS // scale
    return _template(f"CASE WHEN _a IS NULL THEN NULL WHEN _a >= 0 AND _a < {limit} "
                     f"THEN TIME '00:00:00' + to_microseconds({micros}) "
                     f"ELSE error('{name}() takes a count from 0 to under {limit} since midnight, as in Databricks') END",
                     a=value)


def _time_unit(name: str, unit: exp.Expression) -> int:
    word = unit.name.upper()
    if word not in _TIME_UNITS:
        raise ValueError(f"{name}() takes the unit HOUR, MINUTE, SECOND, MILLISECOND or MICROSECOND, as in "
                         f"Databricks, not {unit.sql(dialect='databricks')}.")
    return _TIME_UNITS[word]


def _time_diff(node: exp.TimeDiff) -> exp.Expression:
    """time_diff(unit, start, end): whole units from start to end, rounded toward zero (sqlglot reads the
    three arguments in order into this, expression and unit)."""
    n = _time_unit("time_diff", node.this)
    return _template(f"(epoch_us(CAST(_e AS TIME)) - epoch_us(CAST(_s AS TIME))) // {n}",
                     s=node.expression, e=node.args["unit"])


def _time_trunc(node: exp.TimeTrunc) -> exp.Expression:
    """time_trunc(unit, time), read by sqlglot into this and unit in that order."""
    if not (isinstance(node.this, exp.Literal) and node.this.is_string):
        raise _refusal("time_trunc", "its unit isn't a constant string here.", "write the unit as 'HOUR' or 'MINUTE'")
    n = _time_unit("time_trunc", node.this)
    return _template(f"TIME '00:00:00' + to_microseconds(epoch_us(CAST(_a AS TIME)) // {n} * {n})",
                     a=node.args["unit"])


def _current_time(node: exp.CurrentTime | exp.Localtime) -> exp.Expression:
    """current_time([precision]) and its synonym localtime: a TIME, the session zone's time of day when the
    query started, cut to ``precision`` (0 to 6, a constant; 6 when left out) digits after the second, as
    Databricks documents (current_time(0) is 16:57:04 where current_time() is 16:57:04.304361)."""
    name = "localtime" if isinstance(node, exp.Localtime) else "current_time"
    given = node.this
    digits = _int_literal(given) if given is not None else 6
    if digits is None or not 0 <= digits <= 6:
        raise ValueError(f"{name}() takes a precision from 0 to 6, an INTEGER literal, as in Databricks"
                         f"{'' if given is None else ', not ' + given.sql(dialect='databricks')}.")
    step = 10 ** (6 - digits)
    return _template(f"TIME '00:00:00' + to_microseconds(epoch_us(CAST(CAST(current_timestamp AS TIMESTAMP) AS TIME)) "
                     f"// {step} * {step})")


_MAX_DIGITS = 40  # longer than any Spark number; int() of thousands of digits would stop with Python's own error


def _int_literal(node: exp.Expression) -> int | None:
    """A whole number written in the query (10, -3), or None for anything else."""
    inner = node.this if isinstance(node, exp.Neg) else node
    if isinstance(inner, exp.Literal) and inner.is_int and len(inner.name) <= _MAX_DIGITS:
        return -int(inner.name) if isinstance(node, exp.Neg) else int(inner.name)
    return None


# uniform(min, max [, seed]) and randstr(length [, seed]), as Spark's (randomExpressions.scala): uniform is
# min + (max - min) * rand(), cast to the bounds' type (a whole number is cut toward zero, so uniform(10, 20)
# gives 10 to 19), and randstr draws each character from 0-9, a-z and A-Z. Without a seed each row gets its own
# draw. With a seed Databricks gives its own series, which depends on its random generator and on how it splits
# the rows, so a seed is refused.
_RANDOM_SEED = ("with a seed Databricks gives its own series of values, from its own random generator and the "
                "way it splits the rows, which this PC can't make.")
_INTEGRAL = (exp.DataType.Type.TINYINT, exp.DataType.Type.SMALLINT, exp.DataType.Type.INT, exp.DataType.Type.BIGINT)


def _bound_type(value: exp.Expression) -> exp.DataType | None:
    """The Databricks type of a bound of uniform written as a number or a cast of one: INT or BIGINT for a
    whole number, DECIMAL(p, s) for one with a point, DOUBLE with an exponent; None for anything else."""
    inner = value.this if isinstance(value, (exp.Neg, exp.Paren)) else value
    if isinstance(inner, exp.Cast) and _bound_type(inner.this) is not None:
        kind = inner.to
        return kind if kind.this in (*_INTEGRAL, exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT,
                                     exp.DataType.Type.DECIMAL) else None
    if not (isinstance(inner, exp.Literal) and not inner.is_string) or len(inner.name) > _MAX_DIGITS:
        return None
    text = inner.name.lower()
    if "e" in text:
        return exp.DataType.build("DOUBLE")
    if "." not in text:
        return exp.DataType.build("INT" if int(text) < 2 ** 31 else "BIGINT")
    whole, _, fraction = text.partition(".")
    digits = len(whole.lstrip("0")) + len(fraction)
    return exp.DataType.build(f"DECIMAL({max(digits, len(fraction), 1)}, {len(fraction)})")


def _decimal_sizes(kind: exp.DataType) -> tuple[int, int]:
    sizes = [int(e.name) for e in kind.expressions if isinstance(e, exp.DataTypeParam)] or [10, 0]
    return sizes[0], sizes[1] if len(sizes) > 1 else 0


def _uniform_type(low: exp.DataType, high: exp.DataType) -> exp.DataType:
    """Spark's Uniform.dataType for its bounds' types."""
    order = list(_INTEGRAL)
    if low.this in order and high.this in order:
        return high if order.index(high.this) >= order.index(low.this) else low
    for wide in (exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT):
        if wide in (low.this, high.this):
            return exp.DataType.build(wide.value)
    if low.this == exp.DataType.Type.DECIMAL and high.this == exp.DataType.Type.DECIMAL:
        (lp, ls), (hp, hs) = _decimal_sizes(low), _decimal_sizes(high)
        return low if lp - ls >= hp - hs and ls >= hs else high
    return low if low.this == exp.DataType.Type.DECIMAL else high


def _uniform(node: exp.Uniform) -> exp.Expression:
    if node.args.get("seed") is not None or node.args.get("gen") is not None:
        raise _refusal("uniform", _RANDOM_SEED, "leave out the seed")
    low, high = node.this, node.expression
    kinds = [_bound_type(low), _bound_type(high)]
    if kinds[0] is None or kinds[1] is None:
        raise _refusal("uniform", "its bounds aren't numbers written in the query here, and this PC works out the "
                                  "result's type from them.", "write the bounds as numbers")
    kind = _uniform_type(kinds[0], kinds[1])
    drawn = "CAST(_a AS DOUBLE) + (CAST(_b AS DOUBLE) - CAST(_a AS DOUBLE)) * random()"
    if kind.this in _INTEGRAL:
        drawn = f"trunc({drawn})"
    return exp.cast(_template(f"({drawn})", a=low, b=high), kind)


_RANDSTR_MAX = 1_000_000


def _randstr(node: exp.Randstr) -> exp.Expression:
    if node.args.get("generator") is not None:
        raise _refusal("randstr", _RANDOM_SEED, "leave out the seed")
    length = _int_literal(node.this)
    if length is None or length < 0:
        raise _refusal("randstr", "its length isn't a whole number from 0 up written in the query here.",
                       "write the length as a number")
    if length > _RANDSTR_MAX:
        raise _refusal("randstr", f"this PC builds strings of up to {_RANDSTR_MAX:,} characters on each row.",
                       "ask for a shorter string")
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return _template(f"array_to_string(list_transform(range({length}), __kf_i -> "
                     f"substr('{alphabet}', 1 + CAST(floor(random() * 62) AS INTEGER), 1)), '')")


def _parsed(name: str, args: list[exp.Expression], kind: str, safe: bool) -> exp.Expression:
    """to_time, try_to_time and try_to_date: a cast without a format, else strptime with the Spark
    pattern written for DuckDB, as sqlglot writes to_timestamp's; the try_ ones give NULL for text
    that doesn't parse."""
    _arity(name, args, 1, 2)
    if len(args) == 1:
        return (exp.TryCast if safe else exp.Cast)(this=args[0].copy(), to=exp.DataType.build(kind))
    if not (isinstance(args[1], exp.Literal) and args[1].is_string):
        raise _refusal(name, "its format isn't a constant string here.", "write the format as a string")
    parsed = parse_one(f"to_timestamp(x, {args[1].sql(dialect='databricks')})", read="databricks")
    parsed.set("this", args[0].copy())
    if safe:
        parsed.set("safe", True)
    return exp.cast(parsed, kind)


def _try_make_timestamp(name: str, args: list[exp.Expression]) -> exp.Expression:
    """try_make_timestamp_ntz and _ltz: NULL for a field out of range or a day the month hasn't, from
    six fields (a second of 60 is the next minute, as in Databricks and DuckDB) or a date and a time;
    _ltz reads them in its timezone argument when given, else in the session's (UTC here)."""
    ltz = not name.endswith("_ntz")  # try_make_timestamp is a session-zone TIMESTAMP, as _ltz
    if len(args) == 1 and name == "try_make_timestamp":
        made = _template("TRY(CAST(_d AS DATE) + TIME '00:00:00')", d=args[0])
    elif len(args) in (2, 3) and (ltz or len(args) == 2):
        made = _template("TRY(CAST(_d AS DATE) + CAST(_t AS TIME))", d=args[0], t=args[1])
    elif len(args) in (6, 7) and (ltz or len(args) == 6):
        made = _template("CASE WHEN _y BETWEEN 1 AND 9999 THEN TRY(make_timestamp(_y, _mo, _d, _h, _mi, _s)) END",
                         **dict(zip(("y", "mo", "d", "h", "mi", "s"), args, strict=False)))
    else:
        raise ValueError(f"{name}() takes year, month, day, hour, minute and second, or a date and a time"
                         f"{', and a timezone' if ltz else ''}, as in Databricks; not {len(args)} arguments.")
    if not ltz:
        return made
    zone = args[-1] if len(args) in (3, 7) else None
    return _template("timezone(_z, _m)", z=zone, m=made) if zone is not None else exp.cast(made, "TIMESTAMPTZ")


_TRY_MAKE = ("try_make_timestamp", "try_make_timestamp_ntz", "try_make_timestamp_ltz")

# try_make_interval: each part as DuckDB's interval of that unit, so one past its range (months in an
# INT, as Databricks' are) fails and TRY gives NULL
_INTERVAL_PARTS = ("to_years(CAST(_a AS INTEGER))", "to_months(CAST(_b AS INTEGER))", "to_days(CAST(_c * 7 AS INTEGER))",
                   "to_days(CAST(_d AS INTEGER))", "to_hours(CAST(_e AS BIGINT))", "to_minutes(CAST(_f AS BIGINT))",
                   "to_microseconds(CAST(round(_g * CAST(1000000 AS BIGINT)) AS BIGINT))")


def _try_make_interval(args: list[exp.Expression]) -> exp.Expression:
    _arity("try_make_interval", args, 1, 7)
    names = "abcdefg"[:len(args)]
    parts = " + ".join(_INTERVAL_PARTS[:len(args)])
    return _template(f"TRY({parts})", **dict(zip(names, args, strict=True)))


# Nanosecond timestamps are DuckDB's TIMESTAMP_NS, which holds the nanoseconds since 1970 in a BIGINT
_NANOS_PAST = "past the nanoseconds a TIMESTAMP_NS holds here (about 1677 to 2262)"


def _timestamp_nanos(args: list[exp.Expression]) -> exp.Expression:
    _arity("timestamp_nanos", args, 1, 1)
    return exp.paren(_template(
        "CASE WHEN floor(TRY_CAST(_a AS DECIMAL(38, 9))) BETWEEN -9223372036854775808 AND 9223372036854775807 "
        "THEN make_timestamp_ns(CAST(floor(TRY_CAST(_a AS DECIMAL(38, 9))) AS BIGINT)) WHEN _a IS NOT NULL THEN error('timestamp_nanos() can''t "
        f"run on this PC the way it runs in Databricks, so nothing ran: the count is {_NANOS_PAST}.') END",
        a=args[0]))


def _unix_nanos(args: list[exp.Expression]) -> exp.Expression:
    """unix_nanos; a TIMESTAMP literal is read to the nanosecond, as Databricks reads it for TIMESTAMP(9)."""
    _arity("unix_nanos", args, 1, 1)
    value = args[0]
    if isinstance(value, exp.Null):
        return exp.cast(exp.null(), "DECIMAL(21, 0)")
    if isinstance(value, exp.Cast) and isinstance(value.this, exp.Literal) and value.this.is_string and \
            value.to.this in (exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIMESTAMPTZ, exp.DataType.Type.TIMESTAMPNTZ):
        value = _template("TRY_CAST(_a AS TIMESTAMP_NS)", a=value.this)
    return exp.paren(_template(
        "CASE WHEN _a IS NULL AND _r IS NULL THEN NULL ELSE coalesce(CAST(TRY(epoch_ns(_a)) AS DECIMAL(21, 0)), "
        f"error('unix_nanos() can''t run on this PC the way it runs in Databricks, so nothing ran: the timestamp "
        f"is {_NANOS_PAST}.')) END", a=value, r=args[0]))


# bitmap_and_agg ANDs the first 4096 bytes of each bitmap, as bitmap_or_agg ORs them (spark_builtins_sql)
_BITMAP_AND_AGG = ("COALESCE(CAST(BIT_AND(CAST(LEFT(RPAD(CAST(CAST(_a || UNHEX('00') AS BIT) AS VARCHAR), "
                   "32768, '0'), 32768) AS BIT)) AS BLOB), error('bitmap_and_agg() can''t run on this PC the way "
                   "it runs in Databricks, so nothing ran: its value for a group with no bitmap isn''t documented.'))")


def _bitmap_and_agg(node: exp.Anonymous) -> exp.Expression:
    args = list(node.expressions)
    _arity("bitmap_and_agg", args, 1, 1)
    if isinstance(node.parent, (exp.Filter, exp.Window)):
        raise _refusal("bitmap_and_agg", "this PC runs it as a plain aggregate only.",
                       "filter the rows in WHERE or a subquery")
    return _template(_BITMAP_AND_AGG, a=args[0])


def _counter_diff(node: exp.Anonymous) -> exp.Expression:
    """counter_diff(value [, start_time]) OVER (... ORDER BY ...): the rise from the last row with a value,
    NULL on the first row or a reset (a smaller value, or a later start_time)."""
    args = list(node.expressions)
    _arity("counter_diff", args, 1, 2)
    window = node.parent
    if not isinstance(window, exp.Window) or window.this is not node:
        raise ValueError("[WINDOW_FUNCTION_WITHOUT_OVER_CLAUSE] counter_diff() needs OVER (... ORDER BY ...).")
    named = window.args.get("alias")
    if named is not None and not window.args.get("order"):  # OVER w, with WINDOW w AS (...) on its SELECT
        select = window.find_ancestor(exp.Select)
        specs = (select.args.get("windows") or []) if select is not None else []
        spec = next((w for w in specs if w.name == named.name), None)
        if spec is None:
            raise ValueError(f"counter_diff() is over the window {named.name}, which no WINDOW clause of its SELECT "
                             "names; write the window inline.")
        window = spec
    if not window.args.get("order"):
        raise ValueError("[WINDOW_FUNCTION_FRAME_NOT_ORDERED] counter_diff() needs an ORDER BY in its OVER clause.")
    start = args[1] if len(args) == 2 else exp.null()
    last = _template("lag(CASE WHEN _v IS NOT NULL THEN {'v': _v, 's': _s} END IGNORE NULLS)", v=args[0], s=start)
    last = exp.Window(this=last, partition_by=[p.copy() for p in window.args.get("partition_by") or []],
                      order=window.args["order"].copy())
    return exp.paren(_template(
        "CASE WHEN _v IS NULL THEN NULL "
        "WHEN _v < 0 THEN error('[COUNTER_DIFF_NEGATIVE_COUNTER_VALUE] counter_diff() got a negative counter value.') "
        "WHEN _p IS NULL THEN NULL "
        "WHEN _s < struct_extract(_p, 's') THEN error('[COUNTER_DIFF_START_TIME_DECREASED] counter_diff() got a "
        "start_time earlier than the previous row''s.') "
        "WHEN struct_extract(_p, 'v') > _v OR _s > struct_extract(_p, 's') THEN NULL "
        "ELSE _v - struct_extract(_p, 'v') END", v=args[0], s=start, p=last))

# A pattern list (#extended, #iso8601, #rfc3339, #unix) and several patterns tried in turn
_PATTERN_LISTS = ("parse_timestamp", "try_parse_timestamp")

_PARSED = {"to_time": ("TIME", False), "try_to_time": ("TIME", True), "try_to_date": ("DATE", True)}

# IP addresses: databricks_ip's functions, which local_sql registers on every DuckDB connection
_IP_SAME_TYPE = ("ip_cidr", "ip_host", "ip_network", "ip_network_first", "ip_network_last")
_IP_INTEGER = ("ip_version", "ip_prefix_length")


def _binary(value: exp.Expression) -> bool:
    """Whether ``value`` is BINARY as written: an X'..' literal or a cast to BINARY, as written or as
    sql.spark_binary_cast rewrote it (which keeps the cast's type)."""
    kinds = (exp.DataType.Type.BINARY, exp.DataType.Type.VARBINARY)
    rewritten = isinstance(value, exp.Paren) and isinstance(value.type, exp.DataType) and value.type.this in kinds
    return isinstance(value, exp.HexString) or rewritten or (isinstance(value, exp.Cast) and value.to.this in kinds)


def _ip(name: str, args: list[exp.Expression]) -> exp.Expression | None:
    from . import databricks_ip
    base = name.removeprefix("try_")
    if base == "ip_cidr_contains" and name == base:
        _arity(name, args, 2, 2)
        return _template("__kf_ip_contains(typeof(_a), hex(_a), typeof(_b), hex(_b))", a=args[0], b=args[1])
    if base not in databricks_ip.OPS:
        return None
    _arity(name, args, 1, 1)
    binary = base == "ip_as_binary" or (base in _IP_SAME_TYPE and _binary(args[0]))
    out = "binary" if binary else "text" if base in _IP_SAME_TYPE else "fixed"  # text: STRING as written
    call = f"__kf_ip('{name}:{out}', typeof(_a), hex(_a))"
    sql = f"unhex({call})" if binary else f"CAST({call} AS INTEGER)" if base in _IP_INTEGER else call
    return _template(sql, a=args[0])


# Byte-level strings: a DuckDB VARCHAR is always UTF-8, so the bytes come from hex(), which gives a STRING's
# UTF-8 bytes and a BINARY's own; databricks_bytes has the ones DuckDB has no function for
_UTF8 = "TRY(decode(unhex(hex(_a))))"
_STRINGS = {
    "is_valid_utf8": f"CASE WHEN _a IS NULL THEN NULL ELSE {_UTF8} IS NOT NULL END",
    "try_validate_utf8": _UTF8,
    "validate_utf8": f"CASE WHEN _a IS NULL THEN NULL WHEN {_UTF8} IS NULL THEN error('[INVALID_UTF8_STRING] "
                     "validate_utf8() got bytes that aren''t valid UTF-8; try_validate_utf8 gives NULL for them, "
                     "and make_valid_utf8 replaces them.') ELSE decode(unhex(hex(_a))) END",
    "make_valid_utf8": "__kf_make_valid_utf8(hex(_a))",
    "url_decode": "__kf_url_decode(_a, false)",
    "try_url_decode": "__kf_url_decode(_a, true)",
}
_ZSTD = ("zstd_compress", "zstd_decompress", "try_zstd_decompress")


def _zstd(name: str, args: list[exp.Expression]) -> exp.Expression:
    """zstd_compress(value [, level [, streaming_mode]]), zstd_decompress and try_zstd_decompress (WR-330), through
    databricks_bytes.zstd: the value's bytes in and out as hex, text as its UTF-8 bytes."""
    compress = name == "zstd_compress"
    _arity(name, args, 1, 3 if compress else 1)
    level = args[1] if len(args) > 1 else exp.Literal.number(3)
    streaming = args[2] if len(args) > 2 else exp.false()
    if isinstance(streaming, exp.Boolean) and streaming.this:  # as written; a column's is refused as it's read
        raise _refusal(name, "with streaming_mode true Databricks writes its own stream frame, whose bytes this PC "
                             "doesn't make.", "leave streaming_mode false: zstd_decompress reads either frame")
    operation = {"zstd_compress": "compress", "zstd_decompress": "decompress"}.get(name, "try_decompress")
    return _template(f"unhex(__kf_zstd('{operation}', hex(_a), CAST(_b AS INTEGER), CAST(_c AS BOOLEAN)))",
                     a=args[0], b=level, c=streaming)
_INTEGERS = (exp.DataType.Type.TINYINT, exp.DataType.Type.SMALLINT, exp.DataType.Type.INT, exp.DataType.Type.BIGINT)


def _hmac(args: list[exp.Expression]) -> exp.Expression:
    _arity("hmac", args, 2, 3)
    algorithm = args[2] if len(args) == 3 else exp.Literal.string("SHA-256")
    return _template("unhex(__kf_hmac(hex(_a), hex(_b), _c))", a=args[0], b=args[1], c=algorithm)


def _bit_reverse(args: list[exp.Expression]) -> exp.Expression:
    """bit_reverse, in the argument's own type where it shows as written (64Y, CAST(x AS SMALLINT), -2),
    and BIGINT otherwise, since a DuckDB function has one result type."""
    _arity("bit_reverse", args, 1, 1)
    value = args[0]
    call = _template("__kf_bit_reverse(typeof(_a), _a)", a=value)
    bare = value.this if isinstance(value, exp.Neg) else value
    if isinstance(value, exp.Cast) and value.to.this in _INTEGERS:
        return exp.cast(call, value.to.copy())
    if isinstance(bare, exp.Literal) and not bare.is_string and bare.this.isdigit() and int(bare.this) < 2**31:
        return exp.cast(call, "INT")
    return call


def _collate(node: exp.Collate) -> exp.Expression:
    """UTF8_BINARY is how DuckDB compares already, and UTF8_LCASE (lower case, then byte by byte) is its
    NOCASE; the ICU ones (UNICODE, a language, _CI, _AI, _RTRIM) order and match another way."""
    name = node.expression.name.upper()
    if name == "UTF8_BINARY":
        return node.this
    if name == "UTF8_LCASE":
        return exp.Collate(this=node.this, expression=exp.var("NOCASE"))
    raise _refusal("collate", f"it compares by the {name} collation, and this PC has UTF8_BINARY and "
                              "UTF8_LCASE only.", "use UTF8_LCASE, or lower() on both sides")


# VARIANT: databricks_variant's functions keep it as DuckDB JSON text in the form Databricks prints it
_EXPLODE = ("variant_explode", "variant_explode_outer")
_ROWS = "unnest(__kf_variant_items(_v, typeof(_v)))"
_ROW = ("struct_extract(__kf_r, 'pos') AS pos, struct_extract(__kf_r, 'key') AS key, "
        "CAST(struct_extract(__kf_r, 'value') AS JSON) AS value")
_VARIANT_SCHEMAS = ("schema_of_variant", "schema_of_variant_agg")


def _parse_json(value: exp.Expression, safe: bool) -> exp.Expression:
    return _template(f"CAST(__kf_parse_json(_a, {'true' if safe else 'false'}) AS JSON)", a=value)


def _literal(name: str, value: exp.Expression, what: str) -> str:
    if not (isinstance(value, exp.Literal) and value.is_string):
        raise ValueError(f"{name}() takes its {what} as a string literal in Databricks.")
    return str(value.this)


def _variant_get(name: str, args: list[exp.Expression]) -> exp.Expression:
    from . import databricks_variant
    _arity(name, args, 3, 3)
    steps = json.dumps(databricks_variant.path(_literal(name, args[1], "path")))
    written = _literal(name, args[2], "type")
    try:
        kind = exp.DataType.build(written, dialect="databricks")
    except SqlglotError:  # a ParseError, or a TokenError for an unclosed comment in it
        raise ValueError(f"{name}() can't read {written!r} as a type, because it isn't a type name Databricks "
                         "knows. Write one such as INT, STRING, DECIMAL(10,2) or VARIANT.") from None
    if kind.this == exp.DataType.Type.DECIMAL and not kind.expressions:
        kind = exp.DataType.build("DECIMAL(10,0)")  # Databricks' DECIMAL
    target = "variant" if kind.this == exp.DataType.Type.VARIANT else kind.sql(dialect="databricks").lower()
    safe = "true" if name.startswith("try_") else "false"
    call = f"__kf_variant_get(_v, typeof(_v), {exp.Literal.string(steps).sql()}, " \
           f"{exp.Literal.string(target).sql()}, {safe})"
    return exp.cast(_template(call, v=args[0]), exp.DataType.build("JSON") if target == "variant" else kind)


def _explode(node: exp.Anonymous) -> exp.Expression:
    """variant_explode(_outer) in FROM or LATERAL, as a subquery of pos, key and value rows."""
    name, args = node.name.lower(), list(node.expressions)
    _arity(name, args, 1, 1)
    if name == "variant_explode":
        sql = f"SELECT {_ROW} FROM (SELECT {_ROWS} AS __kf_r)"
    else:  # one row of NULLs for NULL, a scalar, or an empty array or object
        sql = f"SELECT {_ROW} FROM (SELECT 1) AS __kf_one LEFT JOIN LATERAL (SELECT {_ROWS} AS __kf_r) ON TRUE"
    return _template(sql, v=args[0])


_XML = ("from_xml", "to_xml", "schema_of_xml")


# vector_sum and vector_avg (WR-330), element by element over the group's vectors, in DOUBLE as the other vector
# functions here, given back as ARRAY<FLOAT>. As Databricks documents: a NULL vector, or one with a NULL element,
# is left out; NULL when none is left; [] when every vector is empty; VECTOR_DIMENSION_MISMATCH when two differ
# in length. The group's vectors are listed once (kf_l) and the CASE reads that list.
_VECTOR_AGGREGATES = {"vector_sum", "vector_avg"}
_VECTOR_LIST = ("list_filter(list(CAST(_v AS DOUBLE[])){filter}, __kf_x -> __kf_x IS NOT NULL "
                "AND len(list_filter(__kf_x, __kf_e -> __kf_e IS NOT NULL)) = len(__kf_x))")
_VECTOR_AGGREGATE = (
    "list_transform([{vectors}], __kf_l -> CASE WHEN len(__kf_l) = 0 THEN NULL "
    "WHEN len(list_distinct(list_transform(__kf_l, __kf_x -> len(__kf_x)))) > 1 THEN CAST(error("
    "'[VECTOR_DIMENSION_MISMATCH] {name}() got vectors of different lengths in one group; every vector it adds "
    "must have the same number of elements.') AS FLOAT[]) "
    "ELSE CAST(list_transform(range(len(__kf_l[1])), __kf_i -> list_sum(list_transform(__kf_l, "
    "__kf_x -> __kf_x[__kf_i + 1])){mean}) AS FLOAT[]) END)[1]")


def _vector_aggregate(node: exp.Anonymous, condition: exp.Expression | None = None) -> exp.Expression:
    name, args = node.name.lower(), list(node.expressions)
    _arity(name, args, 1, 1)
    if isinstance(node.parent, exp.Window) or isinstance(node.parent, exp.Filter) and condition is None:
        raise _refusal(name, "this PC runs it as a plain aggregate, or with FILTER, but not over a window.",
                       "aggregate in a subquery and join it back")
    vectors = _VECTOR_LIST.format(filter=" FILTER (WHERE _c)" if condition is not None else "")
    sql = _VECTOR_AGGREGATE.format(vectors=vectors, name=name, mean=" / len(__kf_l)" if name == "vector_avg" else "")
    return _template(sql, v=args[0], **({"c": condition} if condition is not None else {}))


def _arity(name: str, args: list[exp.Expression], low: int, high: int) -> None:
    if not low <= len(args) <= high:
        want = str(low) if low == high else f"{low} or {high}"
        raise ValueError(f"{name}() takes {want} argument{'s' if high > 1 else ''} in Databricks, not {len(args)}.")


def _function(node: exp.Anonymous) -> exp.Expression:
    name, args = node.name.lower(), list(node.expressions)
    if name in _SCALARS:
        sql, count = _SCALARS[name]
        _arity(name, args, count, count)
        return exp.paren(_template(sql, **dict(zip("ab", args, strict=False))))
    if name in _PAIRS:
        _arity(name, args, 2, 2)
        return _whole(_PAIRS[name], args[0], args[1])
    if name in ("vector_norm", "vector_normalize"):
        _arity(name, args, 1, 2)
        return _vector_norm(name, args)
    if name in _TIME_FROM:
        _arity(name, args, 1, 1)
        return _time_from(name, args[0])
    if name in _TIME_TO:
        _arity(name, args, 1, 1)
        return exp.paren(_template(_TIME_TO[name], a=args[0]))
    if name in _PARSED:
        return _parsed(name, args, *_PARSED[name])
    if name in _TRY_MAKE:
        return _try_make_timestamp(name, args)
    if name in _PATTERN_LISTS:
        raise _refusal(name, "it tries Databricks' own lists of timestamp patterns (#extended, #iso8601, "
                             "#unix), which this PC doesn't have.",
                       f"use {'try_' if name.startswith('try_') else ''}to_timestamp with a format")
    if name == "timediff":  # a synonym of timestampdiff (sql.diff_spellings), so here only with no unit
        raise ValueError("timediff() takes a unit first, as in timediff(HOUR, start, end).")
    if name.startswith(("ip_", "try_ip_")):
        return _ip(name, args) or node
    if name in _STRINGS:
        _arity(name, args, 1, 1)
        return exp.paren(_template(_STRINGS[name], a=args[0]))
    if name == "hmac":
        return _hmac(args)
    if name == "bit_reverse":
        return _bit_reverse(args)
    if name in _ZSTD:
        return _zstd(name, args)
    if name == "try_parse_json":
        _arity(name, args, 1, 1)
        return _parse_json(args[0], safe=True)
    if name == "is_variant_null":
        _arity(name, args, 1, 1)
        return exp.paren(_template(
            "CASE WHEN typeof(_a) NOT IN ('JSON', '\"NULL\"') THEN error('[DATATYPE_MISMATCH] is_variant_null() "
            "takes a VARIANT; write parse_json(...).') ELSE coalesce(json_type(_a) = 'NULL', false) END", a=args[0]))
    if name in ("variant_get", "try_variant_get"):
        return _variant_get(name, args)
    if name == "to_variant_object":
        _arity(name, args, 1, 1)
        return _template("CAST(__kf_to_variant(CAST(to_json(_a) AS VARCHAR), typeof(_a)) AS JSON)", a=args[0])
    if name in _VARIANT_SCHEMAS:
        raise _refusal(name, "this PC keeps a VARIANT as JSON text, which doesn't keep every type Databricks "
                             "reports (a DECIMAL's scale, or a DOUBLE that prints like a DECIMAL).",
                       "use typeof on variant_get's values")
    if name in _EXPLODE:
        raise ValueError(f"{name}() is a table function in Databricks: write it in FROM or after LATERAL.")
    if name == "try_make_interval":
        return _try_make_interval(args)
    if name == "timestamp_nanos":
        return _timestamp_nanos(args)
    if name == "unix_nanos":
        return _unix_nanos(args)
    if name == "bitmap_and_agg":
        return _bitmap_and_agg(node)
    if name == "counter_diff":
        raise ValueError("[WINDOW_FUNCTION_WITHOUT_OVER_CLAUSE] counter_diff() needs OVER (... ORDER BY ...).")
    if name == "schema_of_json_agg":
        raise _refusal(name, "this PC works out schema_of_json for a literal as it reads the cell, and has no "
                             "merge of the schemas of many rows' JSON.", "use schema_of_json on one sample row")
    if name == "sql_keywords":
        raise _refusal(name, "this PC doesn't have Databricks' list of SQL keywords and which of them are reserved.")
    if name == "try_reflect":
        raise _refusal(name, "it calls a Java method, and this PC runs no Java.")
    if name in _XML:
        raise _refusal(name, "this PC has no XML reader that infers and converts values the way Databricks' "
                             "XML source does.", "use from_json and to_json for data you can keep as JSON")
    if name in _VECTOR_AGGREGATES:
        return _vector_aggregate(node)
    return node


# Databricks' session functions this PC refuses by name, as a Spark SQL cell (sql._SESSION_REFUSED) and a
# Snowflake one do: DuckDB would answer for itself ('duckdb', its own version), not the workspace
_USER_REFUSED = "in Databricks it names the signed-in user, and here it would name DuckDB"
_SESSION_REFUSED = {
    "current_user": _USER_REFUSED, "user": _USER_REFUSED, "session_user": _USER_REFUSED,
    "version": "in Databricks it gives the Spark version and git revision, and here it would give DuckDB's version",
}


def _refuse_session_functions(statement: exp.Expression) -> None:
    for node in statement.find_all(exp.CurrentUser, exp.SessionUser, exp.Anonymous):
        name = ("current_user" if isinstance(node, exp.CurrentUser) else "session_user"
                if isinstance(node, exp.SessionUser) else node.name.lower())
        if name in _SESSION_REFUSED:
            raise _refusal(name, _SESSION_REFUSED[name] + ".")


# WR-335: Databricks: "The VARIANT data type cannot be used for comparisons, grouping, ordering, and set
# operations" (docs.databricks.com/aws/en/semi-structured/variant). A VARIANT is DuckDB JSON here, which DuckDB
# orders by its text (10 < 9), so an ordering of one stops by name instead of answering
_VARIANT_ORDER = ("{what} can't order a VARIANT value on this PC, as it can't in Databricks, which doesn't compare, "
                  "group or order VARIANT values. Cast the value to a type first, as v:a::int or "
                  "variant_get(v, '$.a', 'int').")


_VARIANT_GROUP = ("{what} can't group a VARIANT value on this PC, as it can't in Databricks, which doesn't compare, "
                  "group or order VARIANT values. Cast the value to a type first, as v:a::int or "
                  "variant_get(v, '$.a', 'int').")


_VARIANT_COMPARE = ("{what} can't compare a VARIANT value on this PC, as it can't in Databricks, which doesn't "
                    "compare, group or order VARIANT values. Cast the value to a type first, as v:a::int or "
                    "variant_get(v, '$.a', 'int').")


# typeof of a VARIANT here: JSON, or DuckDB's own VARIANT in a table made before WR-345
_VARIANT_KINDS = ("JSON", "VARIANT")

# WR-346: a VARIANT anywhere in a value's type (JSON[], STRUCT(a JSON, b INTEGER), MAP(VARCHAR, JSON)), read off
# typeof with each quoted name taken out first, so a field named "JSON" or "a (JSON)" isn't taken for one
_QUOTED_NAME = '"([^"]|"")*"'
_HOLDS_VARIANT = "(^|[ (])(JSON|VARIANT)($|[),[])"


def _variant_type_test(checked: exp.Expression) -> exp.Expression:
    """Whether the type of ``checked`` is a VARIANT or holds one, known when the query is planned."""
    names_out = exp.Anonymous(this="regexp_replace", expressions=[
        exp.Anonymous(this="typeof", expressions=[checked]), exp.Literal.string(_QUOTED_NAME),
        exp.Literal.string(""), exp.Literal.string("g")])
    return exp.Anonymous(this="regexp_matches", expressions=[names_out, exp.Literal.string(_HOLDS_VARIANT)])


def _call_args(node: exp.Expression, name: str, kind: type[exp.Expression], *args: str) -> list[Any] | None:
    """The arguments of a call to ``name``, as written here (an Anonymous) or read back from SQL (``kind``, with
    ``args``), else None."""
    if isinstance(node, exp.Anonymous) and node.name.lower() == name:
        return list(node.expressions)
    if isinstance(node, kind):
        return [node.args.get(arg) for arg in args]
    return None


def _tested(test: exp.Expression) -> exp.Expression | None:
    """The value ``_variant_type_test`` tests in ``test``, else None."""
    matches = _call_args(test, "regexp_matches", exp.RegexpLike, "this", "expression")
    if not matches or len(matches) != 2 or not (isinstance(matches[1], exp.Literal) and matches[1].is_string
                                                and matches[1].name == _HOLDS_VARIANT):
        return None
    replaced = _call_args(matches[0], "regexp_replace", exp.RegexpReplace, "this")
    typeof = _call_args(replaced[0], "typeof", exp.Typeof, "this") if replaced else None
    return typeof[0] if typeof and len(typeof) == 1 else None


def _is_variant_test(value: exp.Expression, aggregate: bool = False) -> exp.Expression:
    """Whether ``value`` is a VARIANT or holds one (an array, struct or map of them). A : path is read off the value
    it starts from: v:a is a VARIANT only when v is (on a STRING column, Databricks' v:a is a STRING, which orders
    and groups as text, where DuckDB's typeof says JSON). ``aggregate``: the value under any_value, for a HAVING."""
    checked, node = value, value
    while isinstance(node, (exp.JSONExtract, exp.JSONExtractScalar, exp.Bracket, exp.Dot, exp.Paren)):
        if isinstance(node, (exp.JSONExtract, exp.JSONExtractScalar)):
            checked = node.this
        node = node.this
    while isinstance(checked, exp.Paren):
        checked = checked.this
    from .spark_text_compare import unguarded  # concat's guard gives back its value: its type is the value's
    checked = cast(exp.Expression, unguarded(checked.copy()))
    return _variant_type_test(exp.AnyValue(this=checked) if aggregate else exp.Paren(this=checked))


def _cast_operand(value: exp.Expression | None) -> exp.Expression | None:
    """What the cast to DOUBLE that Spark's median and percentile add (spark_aggregates._as_double) reads, as
    sql._timestamp_seconds writes it, read once: (LIST_TRANSFORM([x], kf_cast -> ...))[1]'s x; else ``value``
    itself. A cast the query wrote stays: its value is a number."""
    while isinstance(value, exp.Paren):
        value = value.this
    if isinstance(value, exp.Bracket) and isinstance(value.this, exp.Paren):
        call = value.this.this
        if isinstance(call, exp.Anonymous) and str(call.this).upper() == "LIST_TRANSFORM" \
                and len(call.expressions) == 2 and isinstance(call.expressions[0], exp.Array) \
                and len(call.expressions[0].expressions) == 1 and isinstance(call.expressions[1], exp.Lambda) \
                and [v.name for v in call.expressions[1].expressions] == ["kf_cast"] \
                and any(c.meta.get(AS_DOUBLE) for c in call.expressions[1].find_all(exp.Cast)):
            return call.expressions[0].expressions[0]
    return value


def _no_variant(value: exp.Expression, what: str, template: str = _VARIANT_ORDER) -> exp.Expression:
    """``value`` as it is, but a stop by name on the first row when it is a VARIANT (DuckDB JSON): typeof is known
    when the query is planned, so any other value is passed through unchanged."""
    message = exp.Literal.string(template.format(what=what))
    return exp.Case(ifs=[exp.If(this=_is_variant_test(value),
                                true=exp.Anonymous(this="error", expressions=[message]))],
                    default=value.copy())


_VARIANT_MAKERS = ("parse_json", "try_parse_json", "variant_get", "try_variant_get", "to_variant_object")


# the names this PC's own rewrites give their lambdas' variables (from_json's fj_j, kf_x, __kf_i, __sf_e)
_WRITTEN_LAMBDA = re.compile(r"(?:_*kf_|fj_|__sf_)\w*", re.IGNORECASE)


def _lambda_variable(node: exp.Expression) -> bool:
    """Whether ``node`` names a variable of a lambda one of this PC's rewrites wrote (fj_j in from_json's), which
    holds what that rewrite put there, never a VARIANT of the person's. WR-341: a variable of the person's own
    lambda (x in filter(arr, x -> x:a = 1)) can hold one, and is checked as a column is."""
    if not isinstance(node, (exp.Column, exp.Identifier)) or (isinstance(node, exp.Column) and node.table):
        return False
    if not _WRITTEN_LAMBDA.fullmatch(node.name):
        return False
    lambda_ = node.find_ancestor(exp.Lambda)
    while lambda_ is not None:
        if node.name in {v.name for v in lambda_.expressions}:
            return True
        lambda_ = lambda_.find_ancestor(exp.Lambda)
    return False


def _maybe_variant(node: exp.Expression) -> bool:
    """Whether ``node`` can be a VARIANT: a column (not a lambda's own variable), a : path or [...] on one,
    parse_json and the other functions that give one, or a cast to VARIANT. Anything else (a literal, a
    function with a fixed type) is left as written."""
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, exp.Column):
        if node.name.upper() == "ALL" and not node.this.args.get("quoted"):
            return False  # ORDER BY ALL
        return not _lambda_variable(node)
    if isinstance(node, exp.Identifier):  # WR-347: a lambda's variable as its body or a side (x -> x, x = x)
        return not _lambda_variable(node)
    if isinstance(node, (exp.JSONExtract, exp.JSONExtractScalar, exp.Bracket, exp.Dot)):
        root = node.this
        while isinstance(root, (exp.JSONExtract, exp.JSONExtractScalar, exp.Bracket, exp.Dot, exp.Paren)):
            root = root.this
        # a path on a lambda's own variable is left as written, as the variable is: from_json's own rewrite
        # reads its JSON through one (fj_j -> '$.a')
        return not _lambda_variable(root)
    if isinstance(node, exp.ParseJSON):
        return True
    if isinstance(node, exp.Cast):  # to VARIANT, or to an array, struct or map of one
        return any(part.this in (exp.DataType.Type.VARIANT, exp.DataType.Type.JSON)
                   for part in node.to.find_all(exp.DataType))
    if isinstance(node, exp.Anonymous) and node.name.lower() in _VARIANT_MAKERS:
        return True
    # WR-346: a value that holds or passes on one of its arguments (array(v), named_struct('a', v), map('k', v),
    # coalesce, CASE, if, slice, concat of arrays) can hold a VARIANT when that argument can. A stop already
    # written is a CASE too, and is never checked twice
    return _stop_root(node) is None and not _is_stop(node) and any(_maybe_variant(held) for held in _held(node))


def _is_stop(node: exp.Expression) -> bool:
    """Whether ``node`` is a stop ``_no_variant`` wrote (CASE WHEN <test> THEN error(...) ELSE value END)."""
    return (isinstance(node, exp.Case) and len(node.args.get("ifs") or []) == 1
            and _tested(node.args["ifs"][0].this) is not None)


# the values that pass on the one they are given (each argument named): an array, struct or map made of it, a
# pick among several, a part of an array
_HELD: dict[type[exp.Expression], tuple[str, ...]] = {
    exp.Array: ("expressions",), exp.Struct: ("expressions",), exp.VarMap: ("keys", "values"),
    exp.Map: ("keys", "values"), exp.Coalesce: ("this", "expressions"), exp.Nullif: ("this",),
    exp.If: ("true", "false"), exp.Nvl2: ("true", "false"), exp.Case: ("ifs", "default"),
    exp.ArraySlice: ("this",), exp.Reverse: ("this",), exp.Concat: ("expressions",), exp.ArrayFilter: ("this",),
    exp.ArrayDistinct: ("this",), exp.ArrayCompact: ("this",), exp.Flatten: ("this",),
    exp.ArrayAppend: ("this", "expression"), exp.ArrayExcept: ("this",), exp.ArraysZip: ("expressions",),
    exp.ArraySort: ("this",), exp.MapFromEntries: ("this",), exp.PropertyEQ: ("expression",),
    exp.Alias: ("this",),
    # WR-347: a lambda's result (transform(l, x -> x), aggregate(l, v0, (a, x) -> x)): x -> x::int gives no
    # VARIANT; an aggregate or window that gives back one of its rows' values
    exp.Transform: ("expression",), exp.Reduce: ("merge", "finish"), exp.ArrayAgg: ("this",), exp.First: ("this",),
    exp.Last: ("this",), exp.AnyValue: ("this",), exp.ArgMax: ("this",), exp.ArgMin: ("this",),
    exp.Window: ("this",), exp.Lag: ("this",), exp.Lead: ("this",), exp.FirstValue: ("this",),
    exp.LastValue: ("this",), exp.NthValue: ("this",),
}
_HELD_CALLS = ("get", "map_values", "array_repeat", "array_prepend", "array_insert", "array_remove", "map_concat",
               "try_element_at", "element_at", "map_from_arrays", "named_struct", "struct", "array", "map",
               "zip_with", "map_filter", "transform_values", "transform_keys", "map_zip_with", "collect_list",
               "array_agg", "first", "last", "any_value", "first_value", "last_value", "nth_value", "lag", "lead",
               "max_by", "min_by", "map_entries", "arg_max_null", "arg_min_null")  # max_by and min_by as written here


def _held(node: exp.Expression) -> list[exp.Expression]:
    """The arguments ``node`` passes on (see _HELD), else none."""
    if isinstance(node, exp.Anonymous):
        return list(node.expressions) if node.name.lower() in _HELD_CALLS else []
    held: list[exp.Expression | None] = []
    for name in _HELD.get(type(node), ()):
        value = node.args.get(name)
        for part in value if isinstance(value, list) else [value] if value is not None else []:
            if isinstance(part, exp.If) and isinstance(node, exp.Case):
                part = part.args.get("true")
            held.append(part.this if isinstance(part, exp.Lambda) else part)
    return [part for part in held if part is not None]


def _refuse_variant_ordering(statement: exp.Expression) -> None:
    """WR-335: <, <=, >, >=, BETWEEN, MIN, MAX, GREATEST, LEAST and ORDER BY of a VARIANT stop by name, where
    DuckDB ordered its JSON text and gave a wrong answer (MAX of 10, 9 and 100 was 9)."""
    names = {exp.LT: "<", exp.LTE: "<=", exp.GT: ">", exp.GTE: ">="}
    for kind, what in names.items():
        for compare in list(statement.find_all(kind)):
            for side in ("this", "expression"):
                part = compare.args.get(side)
                if part is not None and _maybe_variant(part):
                    part.replace(_no_variant(part, what))
    for between in list(statement.find_all(exp.Between)):
        for side in ("this", "low", "high"):
            part = between.args.get(side)
            if part is not None and _maybe_variant(part):
                part.replace(_no_variant(part, "BETWEEN"))
    for aggregate, what in ((exp.Max, "max()"), (exp.Min, "min()")):
        for agg in list(statement.find_all(aggregate)):
            if not agg.expressions and _maybe_variant(agg.this):
                agg.this.replace(_no_variant(agg.this, what))
    # WR-352: mode() groups its values and approx_percentile orders them; DuckDB did both by the JSON text, so
    # mode of 10, 10.0, 9, 9 was 10 and the median a text one
    for agg in list(statement.find_all(exp.Mode)):
        if agg.this is not None and _maybe_variant(agg.this):
            agg.this.replace(_no_variant(agg.this, "mode()", _VARIANT_GROUP))
    for quantile in list(statement.find_all(exp.Anonymous)):  # approx_percentile, as Spark's rewrite writes it
        if str(quantile.this).upper() != "QUANTILE_DISC" or not quantile.expressions:
            continue
        first = quantile.expressions[0]  # approx_percentile(DISTINCT v, ...): each value inside the DISTINCT
        for value in list(first.expressions) if isinstance(first, exp.Distinct) else [first]:
            if _maybe_variant(value):
                value.replace(_no_variant(value, "approx_percentile()"))
    # WR-358: median, percentile and percentile_cont order their values too. Spark's rewrite casts the value to
    # DOUBLE first (a timestamp as its seconds), and DuckDB's cast of JSON to DOUBLE answered, where Databricks
    # refuses: the value inside the cast is tested
    averaged: list[tuple[exp.Expression | None, str]] = [(m.this, "median()") for m in statement.find_all(exp.Median)]
    averaged += [(q.expressions[0] if q.expressions else None, "percentile()")
                 for q in statement.find_all(exp.Anonymous) if str(q.this).upper() == "QUANTILE_CONT"]
    for within in statement.find_all(exp.WithinGroup):
        if isinstance(within.this, exp.PercentileCont) and isinstance(within.expression, exp.Order):
            averaged += [(o.this, "percentile_cont() WITHIN GROUP") for o in within.expression.expressions]
    for value, what in averaged:  # median(DISTINCT v): each value inside the DISTINCT (and its stop), WR-366
        for each in list(value.expressions) if isinstance(value, exp.Distinct) else [value]:
            inner = _cast_operand(cast(exp.Expression | None, _past_stop(each)))
            if inner is not None and _maybe_variant(inner):
                stop = _no_variant(inner, what)
                stop.meta[VARIANT_STOP] = True  # the interval rewrite reads through it (WR-358)
                inner.replace(stop)
    for within in list(statement.find_all(exp.WithinGroup)):  # percentile_disc and mode() WITHIN GROUP
        if not isinstance(within.this, (exp.Mode, exp.PercentileDisc)):
            continue  # percentile_cont reads numbers and intervals, written by Spark's own rewrite
        order = within.expression
        name = within.this.sql_name().lower() if isinstance(within.this, exp.Func) else "WITHIN GROUP"
        template = _VARIANT_GROUP if isinstance(within.this, exp.Mode) else _VARIANT_ORDER
        for ordered in order.expressions if isinstance(order, exp.Order) else []:
            if _maybe_variant(ordered.this):
                ordered.this.replace(_no_variant(ordered.this, f"{name}() WITHIN GROUP", template))
    for pick, what in ((exp.Greatest, "greatest()"), (exp.Least, "least()")):
        for call in list(statement.find_all(pick)):
            for part in [call.this, *call.expressions]:
                if _maybe_variant(part):
                    part.replace(_no_variant(part, what))
    for ordered in list(statement.find_all(exp.Ordered)):
        holder = ordered.parent.parent if isinstance(ordered.parent, exp.Order) else None
        # a query's own ORDER BY of a column or path; not DISTINCT's or a set operation's, which DuckDB takes only
        # from the select list, nor a window's or an aggregate's
        if isinstance(holder, exp.Select) and not holder.args.get("distinct") and _maybe_variant(ordered.this):
            output = _output_named(holder, ordered.this)
            if output is None:
                ordered.this.replace(_no_variant(ordered.this, "ORDER BY"))
            elif isinstance(output, exp.Alias):
                output.this.replace(_no_variant(output.this, "ORDER BY"))
            else:
                output.replace(exp.alias_(_no_variant(output, "ORDER BY"), output.alias_or_name, quoted=True))


def _refuse_variant_grouping(statement: exp.Expression) -> None:
    """WR-336: GROUP BY, SELECT DISTINCT, UNION (not UNION ALL), INTERSECT and EXCEPT of a VARIANT stop by name, as
    in Databricks, where DuckDB grouped JSON by its text (10 and 10.0 were two groups)."""
    for group in list(statement.find_all(exp.Group)):
        select = group.parent
        if not isinstance(select, exp.Select):
            continue
        checks = []
        for key in _group_keys(group):
            if key.is_int and 0 < int(key.name) <= len(select.expressions):  # GROUP BY 1: the first output
                picked = select.expressions[int(key.name) - 1]
                key = picked.this if isinstance(picked, exp.Alias) else picked
            if not _maybe_variant(key):
                continue
            output = _output_named(select, key)
            value = output.this if isinstance(output, exp.Alias) else key
            # a stop in HAVING, on any_value of the grouped value: a stop in the key itself would no longer match the
            # select list, and DuckDB doesn't match typeof(v -> '$.a') in HAVING to the key v -> '$.a'
            checks.append(exp.Case(ifs=[exp.If(this=_is_variant_test(value, aggregate=True),
                                               true=exp.Anonymous(this="error", expressions=[
                                                   exp.Literal.string(_VARIANT_GROUP.format(what="GROUP BY"))]))],
                                   default=exp.true()))
        if checks:
            having = select.args.get("having")
            condition = exp.and_(*checks, *([having.this] if having else []))
            select.set("having", exp.Having(this=condition))
    for distinct in list(statement.find_all(exp.Distinct)):  # count(DISTINCT v) and other DISTINCT aggregates
        if isinstance(distinct.parent, exp.AggFunc):
            what = f"{distinct.parent.sql_name().lower()}(DISTINCT)"
            for part in list(distinct.expressions):
                if _maybe_variant(part):
                    stop = _no_variant(part, what, _VARIANT_GROUP)
                    stop.meta[VARIANT_STOP] = True  # median(DISTINCT i): the interval rewrite reads through it
                    part.replace(stop)
    for select in list(statement.find_all(exp.Select)):
        if select.args.get("distinct") and not select.args["distinct"].args.get("on"):
            _guard_outputs(select, "SELECT DISTINCT")
    for operation in list(statement.find_all(exp.Union, exp.Intersect, exp.Except)):
        if isinstance(operation, exp.Union) and not operation.args.get("distinct"):
            continue  # UNION ALL keeps every row: nothing is compared
        what = {exp.Union: "UNION", exp.Intersect: "INTERSECT", exp.Except: "EXCEPT"}[type(operation)]
        for side in (operation.this, operation.expression):
            while isinstance(side, exp.Subquery):
                side = side.this
            if isinstance(side, exp.Select):
                _guard_outputs(side, what)


def _group_keys(group: exp.Group) -> list[exp.Expression]:
    """Every key ``group`` groups by: its own, and those in ROLLUP, CUBE and GROUPING SETS, out of their brackets."""
    keys: list[exp.Expression] = []
    pending = list(group.expressions) + [part for name in ("rollup", "cube", "grouping_sets")
                                         for part in (group.args.get(name) or [])]
    while pending:
        key = pending.pop(0)
        if isinstance(key, (exp.Rollup, exp.Cube, exp.GroupingSets, exp.Tuple)):
            pending[:0] = key.expressions
        elif isinstance(key, exp.Paren):
            pending.insert(0, key.this)
        else:
            keys.append(key)
    return keys


def _refuse_variant_equality(statement: exp.Expression) -> None:
    """WR-338: =, <>, <=> and IN of a VARIANT stop by name, as in Databricks, where DuckDB compared JSON as its text
    (parse_json('10') = parse_json('10.0') was false). UPDATE's and SET's = assigns, and is left as it is."""
    names = {exp.EQ: "=", exp.NEQ: "<>", exp.NullSafeEQ: "<=>"}
    for kind, what in names.items():
        for compare in list(statement.find_all(kind)):
            if isinstance(compare.parent, (exp.Update, exp.SetItem)):
                continue
            for side in ("this", "expression"):
                part = compare.args.get(side)
                if part is not None and _maybe_variant(part):
                    part.replace(_no_variant(part, what, _VARIANT_COMPARE))
    for in_ in list(statement.find_all(exp.In)):
        for part in [in_.this, *in_.expressions]:
            if part is not None and _maybe_variant(part):
                part.replace(_no_variant(part, "IN", _VARIANT_COMPARE))


_VARIANT_SET = "__kf_vset_"
_VARIANT_CHECK = "__kf_vset_check"
# WR-342: Databricks' functions that compare an array's elements, or group them as a set: each refuses a VARIANT
# there, as = and GROUP BY do. (name, the arguments holding arrays, the argument holding one element)
_SET_FUNCTIONS: dict[type[exp.Expression], tuple[str, tuple[str, ...], str | None]] = {
    exp.ArrayContains: ("array_contains", ("this",), "expression"),
    exp.ArrayPosition: ("array_position", ("this",), "expression"),
    exp.ArrayRemove: ("array_remove", ("this",), "expression"),
    exp.ArrayDistinct: ("array_distinct", ("this",), None),
    exp.ArrayExcept: ("array_except", ("this", "expression"), None),
    exp.ArrayIntersect: ("array_intersect", ("expressions",), None),
    exp.ArrayUniqueAgg: ("collect_set", (), "this"),
    # WR-343: and those that order them
    exp.ArgMax: ("max_by", (), "expression"),
    exp.ArgMin: ("min_by", (), "expression"),
    exp.ArraySort: ("array_sort", ("this",), None),
    exp.ArrayMax: ("array_max", ("this",), None),
    exp.ArrayMin: ("array_min", ("this",), None),
}
# sort_array: its own expression in sqlglot 30.23, an ArraySort with nulls_first (or asc) in 30.27 (_set_parts)
_SORT_ARRAY: tuple[type[exp.Expression], ...] = tuple(k for k in [getattr(exp, "SortArray", None)] if k is not None)
_SET_FUNCTIONS.update({kind: ("sort_array", ("this",), None) for kind in _SORT_ARRAY})
_SET_ORDERS = {"max_by", "min_by", "sort_array", "array_sort", "array_max", "array_min", "OVER (ORDER BY)"}
_SET_AGGREGATES = (exp.ArrayUniqueAgg, exp.ArgMax, exp.ArgMin)
_SET_ANONYMOUS = {"array_union", "arrays_overlap"}
_SET_GROUPS = {"collect_set", "array_distinct", "array_union", "array_except", "array_intersect", "arrays_overlap"}


def _checked_set(part: exp.Expression) -> bool:
    """Whether ``part`` is the array a set function gives (array_distinct, array_union, ...): its elements come from
    arrays that are checked themselves, so it is left as written, and a set function nested in another isn't
    checked again at each level."""
    while isinstance(part, exp.Paren):
        part = part.this
    if isinstance(part, exp.Anonymous):
        return part.name.lower() == "array_union"
    return (isinstance(part, (exp.ArrayDistinct, exp.ArrayExcept, exp.ArrayIntersect, exp.ArrayRemove, *_SORT_ARRAY))
            or isinstance(part, exp.ArraySort) and part.args.get("expression") is None)


def _set_parts(node: exp.Expression) -> tuple[str, list[exp.Expression], exp.Expression | None] | None:
    """(name, the arguments holding arrays, the argument holding one element) of set function ``node``, else None."""
    if isinstance(node, exp.Anonymous):
        if node.name.lower() not in _SET_ANONYMOUS:
            return None
        return node.name.lower(), list(node.expressions), None
    if type(node) not in _SET_FUNCTIONS:
        return None
    if isinstance(node, exp.ArraySort) and node.args.get("expression") is not None:
        return None  # the person's own comparator orders it, and a VARIANT compared there stops (WR-341)
    name, keys, key = _SET_FUNCTIONS[type(node)]
    nulls_first = node.args.get("nulls_first")
    if isinstance(node, exp.ArraySort) and (node.args.get("asc") is not None or (
            isinstance(nulls_first, exp.Boolean) and nulls_first.this is True)):
        name = "sort_array"  # sqlglot 30.27 reads sort_array(x) as an ArraySort that puts NULLs first
    arrays: list[exp.Expression] = []
    for k in keys:
        held = node.args.get(k)
        arrays.extend(held if isinstance(held, list) else [held] if held is not None else [])
    return name, arrays, node.args.get(key) if key else None


def _type_only(part: exp.Expression) -> exp.Expression:
    """A copy of ``part`` for its type only (typeof), with each set function inside it that gives an array put as
    the first array it reads, which holds the same elements: array_union(slice(array_union(a, b), 1, 2), c) is
    checked as slice(a, 1, 2). That set function has its own check of all its arrays, and Spark's rewrites
    write it several times over, so a whole copy in the check grew the query again at each level."""
    copy = part.copy()
    for node in reversed(list(copy.find_all(exp.Expression))):
        if isinstance(node, exp.Anonymous) and node.name.lower() == _VARIANT_CHECK and node.expressions:
            node = node.replace(node.expressions[0])
        if _checked_set(node):
            arrays = cast(tuple, _set_parts(node))[1]
            if arrays:
                replaced = node.replace(arrays[0])
                if node is copy:
                    copy = replaced
    return copy


def _refuse_written_lambda_names(statement: exp.Expression) -> None:
    """WR-351: a lambda variable of the person's own named as this PC's rewrites name theirs (kf_x, fj_j, __sf_e)
    is refused by name, as it would be taken for one of them and skip the VARIANT stops (transform(l, kf_x ->
    kf_x) ordered by JSON text). Checked on the statement as written, before any rewrite adds its own."""
    for lambda_ in statement.find_all(exp.Lambda):
        for variable in lambda_.expressions:
            if _WRITTEN_LAMBDA.fullmatch(variable.name):
                raise ValueError(f"The lambda variable {variable.name} can't be used on this PC. Names that start "
                                 "with kf_, fj_ or __sf_ are kept for this PC's own rewrites. Rename it, for "
                                 "example to x, and run it again.")


def mark_variant_sets(statement: exp.Expression) -> exp.Expression:
    """Before Spark's own rewrites, which write these functions over again (some through their SQL text, so a
    mark in the tree wouldn't last): each set function, with those nested in it (array_distinct(
    array_union(a, b))), is put in __kf_vset_check(call, __kf_vset_<kind>_<name>(argument), ...), one for each
    argument there that can hold VARIANTs, and ``_refuse_variant_sets`` turns that into its stops once the
    rewrites are done. The stops sit outside the call, so Spark's rewrites, which write a call's arguments
    several times over (and a nested call's at each level), don't write them over too."""
    _refuse_written_lambda_names(statement)
    nodes = [n for n in statement.find_all(*_SET_FUNCTIONS, exp.Anonymous) if _set_parts(n) is not None]
    ids = {id(n) for n in nodes}
    owned: dict[int, list[exp.Expression]] = {}  # a set function's, by id: those inside it checked with it
    inner: set[int] = set()
    for node in nodes:
        if isinstance(node, _SET_AGGREGATES):
            continue
        # a set function anywhere inside another (array_union(slice(array_union(a, b), 1, 2), c)) is checked with
        # the outer one, unless a lambda, an aggregate, a window or a query comes between: their values can't be
        # read outside them
        up = node.parent
        while up is not None and not isinstance(up, (exp.Lambda, exp.AggFunc, exp.Window, exp.Query,
                                                     exp.Subquery)):
            if id(up) in ids and not isinstance(up, _SET_AGGREGATES):
                owned.setdefault(id(up), []).append(node)
                inner.add(id(node))
                break
            up = up.parent
    for window in list(statement.find_all(exp.Window)):
        # a window's PARTITION BY groups by its keys, and its ORDER BY orders by them (WR-343)
        order = window.args.get("order")
        window_keys = [("over_partition_by", key) for key in window.args.get("partition_by") or []]
        window_keys += [("over_order_by", ordered.this) for ordered in (order.expressions if order else [])
                        if isinstance(ordered, exp.Ordered)]
        for what, key in window_keys:
            if _maybe_variant(key):
                wrapper = exp.Anonymous(this=f"{_VARIANT_SET}element_{what}", expressions=[])
                key.replace(wrapper)
                wrapper.set("expressions", [key])
    for node in nodes:
        if id(node) in inner:
            continue
        if isinstance(node, _SET_AGGREGATES):
            # collect_set(v), max_by(x, v): an aggregate stays where it is (its list is sorted, ...); its value gets
            # the stop
            name, _, value = cast(tuple, _set_parts(node))
            wrapper = exp.Anonymous(this=f"{_VARIANT_SET}element_{name}", expressions=[])
            value.replace(wrapper)
            wrapper.set("expressions", [value])
            continue
        checks: list[exp.Expression] = []
        pending = [node]
        while pending:
            call = pending.pop(0)
            pending.extend(owned.get(id(call), []))
            name, arrays, element = cast(tuple, _set_parts(call))
            for part in arrays:
                bare = part
                while isinstance(bare, exp.Paren):
                    bare = bare.this
                if id(bare) not in inner:
                    checks.append(exp.Anonymous(this=f"{_VARIANT_SET}array_{name}", expressions=[_type_only(part)]))
            if element is not None and _maybe_variant(element):
                checks.append(exp.Anonymous(this=f"{_VARIANT_SET}element_{name}", expressions=[element.copy()]))
        if not checks:
            continue
        wrapper = exp.Anonymous(this=_VARIANT_CHECK, expressions=[])
        node.replace(wrapper)
        wrapper.set("expressions", [node, *checks])
    return statement


def _refuse_variant_sets(statement: exp.Expression) -> None:
    """Each __kf_vset_check call ``mark_variant_sets`` wrote, as its set function with a stop by name for each
    argument that holds VARIANTs: an array of them (typeof JSON[]) or one (JSON), where DuckDB compared their
    JSON text. typeof is known when the query is planned, so a typed argument costs nothing when it runs."""
    for check in reversed(list(statement.find_all(exp.Anonymous))):
        label = check.name.lower()
        if label.startswith(f"{_VARIANT_SET}element_") and len(check.expressions) == 1:
            # an aggregate's value, or a window's key
            name = label[len(f"{_VARIANT_SET}element_"):]
            name = {"over_partition_by": "OVER (PARTITION BY)", "over_order_by": "OVER (ORDER BY)"}.get(name, name)
            value = check.expressions[0]
            template = (_VARIANT_ORDER if name in _SET_ORDERS else
                        _VARIANT_GROUP if name in _SET_GROUPS or name.startswith("OVER") else _VARIANT_COMPARE)
            if not name.startswith("OVER"):
                check.replace(_no_variant(value, name, template) if _maybe_variant(value) else value)
                continue
            # DuckDB 2 refuses a window key with a side effect (the stop) even on a typed value, so the key stays
            # as it is and its query's QUALIFY checks it: QUALIFY reads a name as the window does (a FROM column
            # before an output of the same name), sees aggregates and windows, and each row the window orders
            check.replace(value)
            select = value.find_ancestor(exp.Select)
            if select is None:
                continue
            row_check = exp.Case(ifs=[exp.If(this=_is_variant_test(value), true=exp.Anonymous(
                this="error", expressions=[exp.Literal.string(template.format(what=name))]))], default=exp.true())
            select.qualify(row_check, copy=False)
            continue
        if check.name.lower() != _VARIANT_CHECK or len(check.expressions) < 2:
            continue
        call, *parts = check.expressions
        ifs = []
        for part in parts:
            label = part.name.lower() if isinstance(part, exp.Anonymous) else ""
            if not label.startswith(_VARIANT_SET) or len(part.expressions) != 1:
                continue
            kind, _, name = label[len(_VARIANT_SET):].partition("_")
            value = part.expressions[0]
            template = (_VARIANT_ORDER if name in _SET_ORDERS else
                        _VARIANT_GROUP if name in _SET_GROUPS else _VARIANT_COMPARE)
            if kind == "element":
                test = _is_variant_test(value)
            else:
                from .spark_text_compare import unguarded  # its type is the guarded value's
                test = _variant_type_test(exp.Paren(this=unguarded(value)))
            stop = exp.Anonymous(this="error", expressions=[exp.Literal.string(template.format(what=name))])
            ifs.append(exp.If(this=test, true=stop))
        once = {i.sql(): i for i in ifs}  # array_union(array_union(a, a), a): a is checked once
        check.replace(exp.Case(ifs=list(once.values()), default=call) if ifs else call)


def _guard_outputs(select: exp.Select, what: str) -> None:
    """Each output of ``select`` that can be a VARIANT, with the stop of ``_no_variant`` and its own name kept."""
    # each value a path starts from is tested once (300 paths on v are one test), in the clause that can read it:
    # WHERE a row's value, HAVING an aggregate's (max(v):a), QUALIFY a window's (max(v) OVER ():a)
    tested: dict[str, dict[str, exp.Expression]] = {"where": {}, "having": {}, "qualify": {}}
    for item in list(select.expressions):
        value = item.this if isinstance(item, exp.Alias) else item
        if isinstance(value, exp.Star) or not _maybe_variant(value):
            continue
        if isinstance(item, exp.Alias):
            value.replace(_no_variant(value, what, _VARIANT_GROUP))
        elif isinstance(item, exp.Column):
            item.replace(exp.alias_(_no_variant(item, what, _VARIANT_GROUP), item.alias_or_name, quoted=True))
        else:
            # an unnamed v:a keeps the name it would have: the stop goes in a clause, on the same value
            test = _is_variant_test(item)
            clause = "qualify" if test.find(exp.Window) else "having" if test.find(exp.AggFunc) else "where"
            tested[clause].setdefault(test.sql(), test)
    stop = exp.Anonymous(this="error", expressions=[exp.Literal.string(_VARIANT_GROUP.format(what=what))])
    for clause, tests in tested.items():
        if not tests:
            continue
        # one flat CASE for every test: a chain of ANDs nests as deep as there are roots
        check = exp.Case(ifs=[exp.If(this=test, true=stop.copy()) for test in tests.values()], default=exp.true())
        getattr(select, clause)(check, copy=False)


def _output_named(select: exp.Select, key: exp.Expression) -> exp.Expression | None:
    """The select item an ORDER BY key names, as ORDER BY id names "... AS id": DuckDB 2 doesn't take a key with
    a side effect (the stop) that names an output, so the stop goes on the output itself."""
    if not isinstance(key, exp.Column) or key.table:
        return None
    return next((item for item in select.expressions
                 if not isinstance(item, exp.Star) and item.alias_or_name.lower() == key.name.lower()), None)


def _variants_as_json(statement: exp.Expression) -> None:
    """WR-345: a VARIANT type in ``statement`` (a column's in CREATE TABLE or ALTER TABLE ... ADD COLUMN, or a
    cast's) is DuckDB JSON, as every VARIANT on this PC is: DuckDB's own VARIANT type, which the type name gave,
    has typeof VARIANT, so none of this PC's VARIANT stops saw it (a table's v = v compared, its ORDER BY v
    ordered), and v:a or variant_get couldn't read it. CAST(x AS VARIANT) is to_json(x) as JSON: the string 'a'
    is the VARIANT string "a", as in Databricks, not a JSON text to read. A cast to an array or map of VARIANTs
    is to_json(x) cast to that type, so each element is a VARIANT of its own value (array('1') is ["1"], not [1]);
    a cast to a struct that holds one stops by name, as DuckDB would match its fields by name, not by place."""
    for cast_ in list(statement.find_all(exp.Cast, exp.TryCast)):
        to = cast_.args.get("to")
        if not isinstance(to, exp.DataType) or not any(part.this == exp.DataType.Type.VARIANT
                                                       for part in to.find_all(exp.DataType)):
            continue
        for struct in to.find_all(exp.DataType):
            if struct.this == exp.DataType.Type.STRUCT and any(
                    part.this == exp.DataType.Type.VARIANT for part in struct.find_all(exp.DataType)):
                raise _statement_refusal(
                    f"CAST to {to.sql('databricks')}", "this PC can't cast a struct's fields to VARIANT one by one "
                    "in order", "make the struct with each field cast on its own, as "
                    "named_struct('a', CAST(x AS VARIANT))")
        cast_.set("this", exp.Anonymous(this="to_json", expressions=[cast_.this]))
    for kind in list(statement.find_all(exp.DataType)):
        if kind.this == exp.DataType.Type.VARIANT:
            kind.replace(exp.DataType.build("JSON"))


def rewrite(statement: exp.Expression) -> exp.Expression:
    """``statement`` with Databricks' own functions written for DuckDB, or ValueError for one this PC refuses."""
    _variants_as_json(statement)
    _refuse_session_functions(statement)
    _refuse_variant_ordering(statement)
    _refuse_variant_grouping(statement)
    _refuse_variant_equality(statement)
    _refuse_variant_sets(statement)
    # current_timezone() is the session's zone (DuckDB's TimeZone setting, UTC unless the cell sets another);
    # DuckDB has no function of that name
    for zone in list(statement.find_all(exp.CurrentTimezone)):
        setting = exp.Anonymous(this="CURRENT_SETTING", expressions=[exp.Literal.string("TimeZone")])
        if zone is statement:
            return setting
        zone.replace(setting)
    # current_database() is a synonym of current_schema() in Databricks: the schema, not DuckDB's catalog
    for database in list(statement.find_all(exp.CurrentDatabase)):
        schema = exp.CurrentSchema()
        if database is statement:
            return schema
        database.replace(schema)
    for node in statement.find_all(exp.Anonymous, *_TYPED_SKETCHES):
        name = node.name.lower() if isinstance(node, exp.Anonymous) else _TYPED_SKETCHES[type(node)]
        if name in _sketch_names():
            instead = ("use approx_count_distinct" if name.startswith(("theta_", "tuple_"))
                       else "use percentile_approx" if name.startswith("kll_") else "")
            raise _refusal(name, "it builds or reads a DataSketches sketch, whose bytes this PC can't make the "
                                 "same way.", instead)

    for node in list(statement.find_all(exp.Anonymous)):  # table and window functions first: they replace their parent
        if node.name.lower() == "counter_diff" and isinstance(node.parent, exp.Window):
            node.parent.replace(_counter_diff(node))
        elif (node.name.lower() in _VECTOR_AGGREGATES and isinstance(node.parent, exp.Filter)
              and node.parent.this is node and isinstance(node.parent.expression, exp.Where)):
            filtered = node.parent
            aggregate = _vector_aggregate(node, filtered.expression.this)
            if filtered is statement:
                return aggregate
            filtered.replace(aggregate)
        elif node.name.lower() in _EXPLODE and isinstance(node.parent, (exp.Table, exp.Lateral)):
            rows = exp.Subquery(this=_explode(node))
            if isinstance(node.parent, exp.Table):
                rows.set("alias", node.parent.args.get("alias"))
                node.parent.replace(rows)
            else:
                node.replace(rows)

    # innermost first, so a call inside another's arguments is written before the outer one copies them
    for call in reversed(list(statement.find_all(exp.Anonymous, exp.TimeDiff, exp.TimeTrunc, exp.Collate, exp.ParseJSON,
                                                   exp.Dayname, exp.Monthname, exp.GroupConcat, exp.Time,
                                                   exp.CurrentTime, exp.Localtime, exp.Uniform, exp.Randstr,
                                                   bfs=False))):
        written = _written(call)
        if written is not None:
            if call.meta.get("kf_complex_arg"):  # spark_complex._ARG: still a sequence's start (try_to_date, WR-391)
                written.meta["kf_complex_arg"] = True
            if call.parent is None:  # the statement itself
                return written
            call.replace(written)
    return statement


def _written(call: exp.Expr) -> exp.Expression | None:
    """``call`` written for DuckDB, or None when it stays as it is."""
    if isinstance(call, exp.TimeDiff):
        return _time_diff(call)
    if isinstance(call, exp.TimeTrunc):
        return _time_trunc(call)
    if isinstance(call, exp.Collate):
        return _collate(call)
    if isinstance(call, exp.ParseJSON):
        return _parse_json(call.this, safe=bool(call.args.get("safe")))
    if isinstance(call, (exp.Dayname, exp.Monthname)):  # Databricks' short English names: Fri, Apr
        return _template(f"strftime(CAST(_a AS DATE), '{'%a' if isinstance(call, exp.Dayname) else '%b'}')",
                         a=call.this)
    if isinstance(call, exp.GroupConcat):  # listagg and string_agg join with no delimiter unless given one
        if call.args.get("separator") is not None:
            return None
        joined = call.copy()
        joined.set("separator", exp.Literal.string(""))
        return joined
    if isinstance(call, exp.Time):  # a TIME from a string or a timestamp's time of day (in UTC here)
        return exp.cast(exp.cast(call.this.copy(), exp.DataType.build("TIMETZ")), exp.DataType.build("TIME"))
    if isinstance(call, (exp.CurrentTime, exp.Localtime)):
        return _current_time(call)
    if isinstance(call, exp.Uniform):
        return _uniform(call)
    if isinstance(call, exp.Randstr):
        return _randstr(call)
    if isinstance(call, exp.Anonymous):
        written = _function(call)
        return None if written is call else written
    return None


# WR-309: Databricks SQL's table statements. A table a SQL cell makes here is a DuckDB table in the session,
# which answers queries as a Delta table does; what only a Delta table has is refused by name.
_LOCAL_TABLE = "a table a SQL cell makes here is a DuckDB table in this session, not a Delta table"
_IDENTITY = "__kf_identity_"   # the sequence behind a GENERATED BY DEFAULT AS IDENTITY column
_ALWAYS = "__kf_always_"       # and behind a GENERATED ALWAYS AS IDENTITY one, whose values no write may give
WRITTEN_HERE = "kf_written_here"  # a statement this module adds, not one the cell wrote
IDENTITY_PREFIXES = (_IDENTITY, _ALWAYS)
_SEQUENCE_NAME = re.compile(r"__kf_(?:always|identity)_[0-9a-f]{32}")  # the names _identity gives, and only those
_BIGINT_RANGE = "MINVALUE -9223372036854775808 MAXVALUE 9223372036854775807"


def _statement_refusal(what: str, why: str, instead: str) -> ValueError:
    return ValueError(f"{what} can't run on this PC the way it runs in Databricks, because {why}, so nothing ran. "
                      f"{_WAREHOUSE}, or {instead}.")


def _whole_number(value: exp.Expression | None, default: int) -> int:
    """An identity column's START WITH or INCREMENT BY, which Databricks takes as a whole number only."""
    if value is None:
        return default
    negative = isinstance(value, exp.Neg)
    number = value.this if negative else value
    if not (isinstance(number, exp.Literal) and not number.is_string and number.name.isdigit()):
        raise _statement_refusal("This identity column", "its START WITH and INCREMENT BY must be whole numbers",
                                 "write them as whole numbers")
    return -int(number.name) if negative else int(number.name)


def _identity(column: exp.ColumnDef, constraint: exp.ColumnConstraint,
              identity: exp.GeneratedAsIdentityColumnConstraint) -> exp.Expression:
    """The CREATE SEQUENCE behind an identity column, with the column's constraint made its DEFAULT. Databricks
    numbers from START WITH (1 unless given) by INCREMENT BY (1 unless given); its values are unique but may
    skip, so DuckDB's one after another are among those it could give."""
    kind = column.args.get("kind")
    if not (isinstance(kind, exp.DataType) and kind.is_type(exp.DataType.Type.BIGINT)):
        raise _statement_refusal(f"Identity column {column.name}", "Databricks makes an identity column BIGINT only",
                                 "declare the column BIGINT")
    start = _whole_number(identity.args.get("start"), 1)
    step = _whole_number(identity.args.get("increment"), 1)
    if step == 0:
        raise _statement_refusal(f"Identity column {column.name}", "its INCREMENT BY can't be 0",
                                 "give it a step other than 0")
    name = f"{_ALWAYS if identity.this else _IDENTITY}{uuid.uuid4().hex}"
    constraint.set("kind", exp.DefaultColumnConstraint(
        this=exp.Anonymous(this="nextval", expressions=[exp.Literal.string(name)])))
    sequence = cast(exp.Expression, parse_one(
        f"CREATE SEQUENCE {name} START WITH {start} INCREMENT BY {step} {_BIGINT_RANGE}", read="duckdb"))
    sequence.meta[WRITTEN_HERE] = True  # local_sql's policy check skips it
    return sequence


def _table_properties(statement: exp.Create) -> str | None:
    """USING DELTA is how Databricks makes a table anyway (it is the default), so it is dropped, and so are
    PARTITIONED BY and CLUSTER BY, which lay out a Delta table's files but don't change what a query reads. The
    table's COMMENT is given back, to keep with COMMENT ON. Another format and TBLPROPERTIES are refused by name."""
    properties = statement.args.get("properties")
    if not isinstance(properties, exp.Properties):
        return None
    comment = None
    for prop in list(properties.expressions):
        if isinstance(prop, exp.SchemaCommentProperty):
            comment = prop.this.name
            prop.pop()
        elif isinstance(prop, exp.ClusterProperty):
            prop.pop()
        elif isinstance(prop, exp.PartitionedByProperty):
            names = prop.this.expressions if isinstance(prop.this, exp.Schema) else []
            if not names or not all(isinstance(n, (exp.Identifier, exp.Column)) for n in names):
                raise _statement_refusal("PARTITIONED BY with column types", "DuckDB makes a table's columns only "
                                         "from its column list", "declare the columns there and partition by name")
            prop.pop()
        if isinstance(prop, exp.FileFormatProperty):
            if prop.name.upper() != "DELTA":
                raise _statement_refusal(f"USING {prop.name.upper()}", f"{_LOCAL_TABLE}, so it can't keep its "
                                         f"rows as {prop.name.upper()} files", "leave out USING, or write USING DELTA")
            prop.pop()
        elif type(prop) is exp.Property:  # TBLPROPERTIES; its subclasses are the other clauses
            raise _statement_refusal("TBLPROPERTIES", f"{_LOCAL_TABLE}, so a table property such as "
                                     f"{prop.name} would have no effect", "leave out TBLPROPERTIES")
    if not properties.expressions:
        statement.set("properties", None)
    return comment


def _comment(target: exp.Expression, text: str) -> exp.Expression:
    """COMMENT ON a table or column, to keep a comment a CREATE TABLE gives (DuckDB reads none in CREATE)."""
    comment = exp.Comment(this=target, kind="TABLE" if isinstance(target, exp.Table) else "COLUMN",
                          expression=exp.Literal.string(text))
    comment.meta[WRITTEN_HERE] = True
    return comment


_ALTER_CLAUSES = ((r"\bUNSET\s+TBLPROPERTIES\b", "UNSET TBLPROPERTIES"), (r"\bSET\s+TBLPROPERTIES\b", "SET TBLPROPERTIES"),
                  (r"\bADD\s+CONSTRAINT\b", "ADD CONSTRAINT"), (r"\bDROP\s+CONSTRAINT\b", "DROP CONSTRAINT"))


def _alter_refusal(clause: str) -> ValueError:
    """The refusal for an ALTER TABLE clause a DuckDB table can't take."""
    if clause.endswith("TBLPROPERTIES"):
        return _statement_refusal(f"ALTER TABLE ... {clause}", f"{_LOCAL_TABLE}, which has no table properties",
                                  "leave the statement out")
    if clause == "ADD CONSTRAINT":
        return _statement_refusal("ALTER TABLE ... ADD CONSTRAINT", "DuckDB can't add a constraint to a table that "
                                  "already exists", "put the CHECK in the table's CREATE TABLE, where every write is "
                                  "checked against it as on Databricks")
    return _statement_refusal("ALTER TABLE ... DROP CONSTRAINT", "DuckDB can't drop a constraint from a table",
                              "make the table again without it")


def table_statements(statement: exp.Expression) -> list[exp.Expression]:
    """``statement`` with Databricks' table definitions written for DuckDB: a generated column as DuckDB's
    GENERATED ALWAYS AS (expression), an identity column as a sequence (which comes first), USING DELTA
    dropped. What a DuckDB table can't do is a ValueError that names it: TBLPROPERTIES, another format,
    and adding or dropping a constraint on a table that exists (a CHECK in CREATE TABLE is checked on every
    write, as Databricks checks it)."""
    if isinstance(statement, exp.Command) and statement.name.upper() == "ALTER":
        # sqlglot can fall back to a Command for some of these, so the text is read as well as the tree
        for pattern, clause in _ALTER_CLAUSES:
            if re.search(pattern, str(statement.expression or ""), re.IGNORECASE):
                raise _alter_refusal(clause)
    if isinstance(statement, exp.Alter):
        for action in statement.args.get("actions") or []:
            if isinstance(action, exp.AlterSet) and action.find(exp.Properties):
                raise _alter_refusal("SET TBLPROPERTIES")
            if isinstance(action, exp.AddConstraint):
                raise _alter_refusal("ADD CONSTRAINT")
            if isinstance(action, exp.Drop) and str(action.args.get("kind") or "").upper() == "CONSTRAINT":
                raise _alter_refusal("DROP CONSTRAINT")
        return [statement]
    if not (isinstance(statement, exp.Create) and str(statement.args.get("kind") or "").upper() == "TABLE"):
        return [statement]
    table_comment = _table_properties(statement)
    table = statement.this.this if isinstance(statement.this, exp.Schema) else statement.this
    sequences: list[exp.Expression] = []
    comments: list[exp.Expression] = []
    if table_comment is not None and isinstance(table, exp.Table):
        comments.append(_comment(table.copy(), table_comment))
    for column in statement.find_all(exp.ColumnDef):
        for constraint in list(column.args.get("constraints") or []):
            kind = constraint.args.get("kind")
            if isinstance(kind, exp.CommentColumnConstraint):
                constraint.pop()
                if isinstance(table, exp.Table):
                    comments.append(_comment(exp.Column(this=column.this.copy(), table=table.this.copy(),
                                                        db=table.args.get("db"), catalog=table.args.get("catalog")),
                                             kind.this.name))
            elif isinstance(kind, exp.ComputedColumnConstraint):  # sqlglot writes it AS expr, which DuckDB can't read
                constraint.set("kind", exp.GeneratedAsIdentityColumnConstraint(this=True, expression=kind.this))
            elif isinstance(kind, exp.GeneratedAsIdentityColumnConstraint) and kind.args.get("expression") is None:
                sequences.append(_identity(column, constraint, kind))
    return [*sequences, statement, *comments]


def _special_columns(create: exp.Create) -> dict[str, tuple[str, str]]:
    """The columns of a CREATE TABLE (as table_statements writes it, or as DuckDB keeps it) whose values a
    write may not give: a GENERATED ALWAYS AS IDENTITY column as ("identity", its sequence) and a generated
    column as ("generated", its expression). A GENERATED BY DEFAULT AS IDENTITY column is there as
    ("by default", its sequence), which a write may give, so that a dropped table's sequence can go too."""
    found: dict[str, tuple[str, str]] = {}
    schema = create.this
    if not isinstance(schema, exp.Schema):
        return found
    for column in schema.expressions:
        if not isinstance(column, exp.ColumnDef):
            continue
        for constraint in column.args.get("constraints") or []:
            kind = constraint.args.get("kind")
            if isinstance(kind, exp.GeneratedAsIdentityColumnConstraint) and kind.args.get("expression") is not None:
                expression = kind.args["expression"]
                expression = expression.this if isinstance(expression, exp.Paren) else expression
                found[column.name.lower()] = ("generated", expression.sql(dialect="databricks"))
            elif isinstance(kind, exp.DefaultColumnConstraint):
                call = kind.find(exp.Anonymous)
                name = call.expressions[0].name if call and call.name.lower() == "nextval" and call.expressions else ""
                if name.startswith(_ALWAYS):
                    found[column.name.lower()] = ("identity", name)
                elif name.startswith(_IDENTITY):
                    found[column.name.lower()] = ("by default", name)
    return found


def _table_key(table: exp.Table, here: tuple[str, str]) -> tuple[str, str, str]:
    """A table's catalog, schema and name, lower case, with the session's current ones where it gives none."""
    return ((table.catalog or here[0]).lower(), (table.db or here[1]).lower(), table.name.lower())


def _session_columns(key: tuple[str, str, str], con: Any) -> dict[str, tuple[str, str]] | None:
    """_special_columns of a table the session has, read from the CREATE TABLE DuckDB keeps for it (DuckDB 1
    has no column that says a column is generated); None when the session has no such table."""
    rows = con.execute("SELECT sql FROM duckdb_tables() WHERE lower(database_name) = ? AND lower(schema_name) = ? "
                       "AND lower(table_name) = ?", list(key)).fetchall()
    if not rows:
        return None
    try:
        create = parse_one(str(rows[0][0]), read="duckdb")
    except (ParseError, ValueError):  # silent-ok: a table sqlglot can't read has no columns this module made
        return {}
    return _special_columns(create) if isinstance(create, exp.Create) else {}


def _drop_sequences(names: set[str], con: Any) -> list[exp.Expression]:
    """DROP SEQUENCE for each of ``names`` that _identity made, qualified with where the session keeps it (it
    was made in the schema current then, which may not be the one current now). A name the session doesn't
    have yet was made by this cell, in the schema current now. Each name goes in as a quoted identifier."""
    drops: list[exp.Expression] = []
    for name in sorted(n for n in names if _SEQUENCE_NAME.fullmatch(n)):
        places = con.execute("SELECT database_name, schema_name FROM duckdb_sequences() WHERE sequence_name = ? "
                             "ORDER BY 1, 2", [name]).fetchall() or [(None, None)]
        for database, schema in places:
            parts = [str(p) for p in (database, schema) if p is not None] + [name]
            template = ".".join(f"kf_part{i}" for i in range(len(parts)))
            drop = cast(exp.Expression, parse_one(f"DROP SEQUENCE IF EXISTS {template}", read="duckdb"))
            # a tree, not text: the names are read from the session, so each goes in as one quoted identifier
            for identifier in list(drop.find_all(exp.Identifier)):
                identifier.replace(exp.to_identifier(parts[int(identifier.name.removeprefix("kf_part"))], quoted=True))
            drop.meta[WRITTEN_HERE] = True
            drops.append(drop)
    return drops


def _written_columns(statement: exp.Expression) -> tuple[exp.Table, list[set[str] | None]] | None:
    """The table ``statement`` writes, and for each of its writes the columns it gives values for (None when
    it gives every column: no column list, INSERT *, UPDATE SET *)."""
    target = statement.this
    if isinstance(statement, exp.Insert):
        table = target.this if isinstance(target, exp.Schema) else target
        if statement.args.get("by_name") and isinstance(statement.expression, exp.Query):
            return table, [{n.lower() for n in statement.expression.named_selects}]
        return table, [{c.name.lower() for c in target.expressions} if isinstance(target, exp.Schema) else None]
    if isinstance(statement, exp.Update):
        return target, [{e.this.name.lower() for e in statement.expressions if isinstance(e, exp.EQ)}]
    if isinstance(statement, exp.Merge):
        writes: list[set[str] | None] = []
        whens = statement.args.get("whens")
        for when in whens.expressions if whens else []:
            then = when.args.get("then")
            if isinstance(then, exp.Insert):
                writes.append(None if isinstance(then.this, exp.Star) or then.this is None
                              else {c.name.lower() for c in then.this.expressions})
            elif isinstance(then, exp.Update):
                writes.append(None if any(isinstance(e, exp.Star) for e in then.expressions)
                              else {e.this.name.lower() for e in then.expressions if isinstance(e, exp.EQ)})
        return target, writes
    return None


_TYPED_STOP = "kf_typed_stop"


def _stop_root(case: exp.Expression) -> exp.Column | None:
    """The column a VARIANT stop (CASE WHEN regexp_matches(regexp_replace(typeof((c)), ...), ...) THEN error(...)
    ELSE ... END) tests, else None."""
    if not isinstance(case, exp.Case) or len(case.args.get("ifs") or []) != 1:
        return None
    test = case.args["ifs"][0]
    stop = test.args.get("true")
    if not (isinstance(stop, exp.Anonymous) and stop.name.lower() == "error"):
        return None
    checked = _tested(test.this)
    while isinstance(checked, exp.Paren):
        checked = checked.this
    return checked if type(checked) is exp.Column else None


_EVERY_TABLE = "*"


def cell_tables(statements: list[exp.Expression]) -> set[str]:
    """The names (lower case) of the tables and views ``statements`` create, replace, alter or drop: the session's
    types for them hold only until that statement runs. Every table (*) when one is USE or SET, which can move
    the schema a bare name reads."""
    names: set[str] = set()
    for statement in statements:
        if isinstance(statement, (exp.Use, exp.Set)):
            return {_EVERY_TABLE}  # a bare name may read another schema's table once it has run
        for kind in (exp.Create, exp.Alter, exp.Drop):
            for node in statement.find_all(kind):
                target = node.this
                while isinstance(target, exp.Schema):
                    target = target.this
                if isinstance(target, exp.Table):
                    names.add(target.name.lower())
    return names


def _typing_columns(con: Any) -> tuple[dict[tuple[str, str, str], dict[str, str]], tuple[str, str]]:
    """The session's columns by (database, schema, table), lower case, with each one's DuckDB type; and the current
    (database, schema)."""
    columns: dict[tuple[str, str, str], dict[str, str]] = {}
    for database, schema, table, column, kind in con.execute(
            "SELECT database_name, schema_name, table_name, column_name, data_type FROM duckdb_columns() "
            "WHERE NOT internal").fetchall():
        columns.setdefault((database.lower(), schema.lower(), table.lower()), {})[column.lower()] = kind
    database, schema = con.execute("SELECT current_database(), current_schema()").fetchall()[0]
    return columns, (str(database).lower(), str(schema).lower())


def _column_type(columns: dict[tuple[str, str, str], dict[str, str]], here: tuple[str, str], table: exp.Table,
                 column: str) -> exp.DataType | None:
    """The type of ``column`` of ``table`` as the session has it, read by the table's whole name (a bare name is
    the current schema's, or a temp table's); None when that is more than one table, or none."""
    name, schema, database = table.name.lower(), table.db.lower(), table.catalog.lower()
    found = [key for key in columns if key[2] == name
             and (key[0] == database if database else key[0] in (here[0], "temp") if not schema else True)
             and (key[1] == schema if schema else (key[0], key[1]) in (here, ("temp", "main")))]
    if len(found) != 1 or column.lower() not in columns[found[0]]:
        return None
    try:
        return exp.DataType.build(columns[found[0]][column.lower()], dialect="duckdb")
    except Exception:  # noqa: BLE001  # silent-ok: a type sqlglot can't read keeps the stop
        return None


def typed_stops(statement: exp.Expression, con: Any, changed: set[str] | frozenset[str] = frozenset()) -> exp.Expression:
    """WR-344: a VARIANT stop on a column the session's tables give a type other than VARIANT (DuckDB JSON) is
    taken out, as it can never stop there: CASE WHEN typeof((a.id)) = 'JSON' THEN error(...) ELSE a.id END is
    a.id. error() is volatile, so with the stop in place DuckDB 2.0 couldn't decorrelate a NOT EXISTS (or EXISTS,
    IN) on b.id = a.id, and ran it row by row. Only a column read straight from a table is typed; one from a CTE,
    a subquery, a function or a lambda keeps its stop, as does any statement that can't be typed, and a column of
    a table in ``changed`` (one the cell itself creates, replaces, alters or drops: see cell_tables)."""
    # a lambda's own variable (x in filter(arr, x -> x = 1)) is never one of a scope's columns, so it keeps its stop
    stops = [case for case in statement.find_all(exp.Case) if _stop_root(case) is not None]
    if not stops or _EVERY_TABLE in changed:
        return statement
    for i, case in enumerate(stops):
        cast(exp.Column, _stop_root(case)).meta[_TYPED_STOP] = i
    typed: set[int] = set()
    try:
        from sqlglot.optimizer.qualify import qualify
        from sqlglot.optimizer.scope import traverse_scope

        from .spark_decimals import _schema
        schema = _schema(con)
        columns, here = _typing_columns(con)
        copy = qualify(statement.copy(), schema=schema, dialect="duckdb", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        for scope in traverse_scope(copy):
            for column in scope.columns:
                mark = column.meta.get(_TYPED_STOP)
                if mark is None or not column.table:
                    continue
                outer: Any = scope
                while outer is not None and column.table not in outer.sources:
                    outer = outer.parent
                source = outer.sources[column.table] if outer is not None else None
                if not isinstance(source, exp.Table) or source.name.lower() in changed:
                    continue
                kind = _column_type(columns, here, source, column.name)
                # WR-346: a VARIANT inside the type (VARIANT[], a struct of one) keeps the stop too
                if kind is not None and not any(
                        part.is_type(exp.DataType.Type.UNKNOWN, exp.DataType.Type.JSON, exp.DataType.Type.VARIANT,
                                     exp.DataType.Type.NULL, exp.DataType.Type.USERDEFINED)
                        for part in kind.find_all(exp.DataType)):
                    typed.add(mark)
    except Exception as exc:  # noqa: BLE001  # silent-ok: a stop that can't be typed stays, as before; logged
        import logging
        logging.getLogger(__name__).info("Databricks VARIANT stops not typed: %s: %s", type(exc).__name__, exc)
    finally:
        for case in stops:
            root = _stop_root(case)
            if root is not None:
                root.meta.pop(_TYPED_STOP, None)
    for i in sorted(typed):
        default = stops[i].args.get("default")
        stops[i].replace(default.copy() if default is not None else exp.null())
    return statement


_STRING_PATH = "kf_string_path"


def string_paths(statement: exp.Expression, con: Any) -> exp.Expression:
    """WR-339: a : path on a STRING column reads as Databricks reads it, as a STRING: s:a of {"a":"p"} is p, an
    object or array is its JSON text, and a JSON null is NULL. DuckDB's -> gave JSON ("p", in quotes). On a
    VARIANT the path stays JSON. Which root is a STRING is known only from the session's tables, so the statement
    is typed against them (as spark_decimals does); a path whose root can't be typed stays as it was."""
    paths = [path for path in statement.find_all(exp.JSONExtract) if path.args.get("variant_extract")]
    if not paths:
        return statement
    for i, path in enumerate(paths):
        path.meta[_STRING_PATH] = i
    text: set[int] = set()
    try:
        from sqlglot.optimizer.annotate_types import annotate_types
        from sqlglot.optimizer.qualify import qualify

        from .spark_decimals import _schema
        schema = _schema(con)
        typed = qualify(statement.copy(), schema=schema, dialect="spark", validate_qualify_columns=False,
                        quote_identifiers=False, identify=False)
        annotate_types(typed, schema=schema, dialect="spark")
        for path in typed.find_all(exp.JSONExtract):
            mark = path.meta.get(_STRING_PATH)
            kind = path.this.type
            if mark is not None and kind is not None and kind.is_type(*exp.DataType.TEXT_TYPES):
                text.add(mark)
    except Exception as exc:  # noqa: BLE001  # silent-ok: a path that can't be typed keeps its JSON reading; logged
        import logging
        logging.getLogger(__name__).info("Databricks STRING paths not typed: %s: %s", type(exc).__name__, exc)
    finally:
        for path in paths:
            path.meta.pop(_STRING_PATH, None)
    if not text:
        return statement
    names = _output_names_now(statement, con)
    for i in sorted(text):
        path = paths[i]
        path.replace(exp.JSONExtractScalar(this=path.this, expression=path.expression))
    if names:  # an unnamed s:a keeps the name it had: ->> in place of -> would change it
        for item, name in zip(list(statement.expressions), names, strict=True):
            if not isinstance(item, exp.Alias) and item.find(exp.JSONExtractScalar) and name != item.alias_or_name:
                item.replace(exp.alias_(item, name, quoted=True))
    return statement


_FLOAT_SIDE = "kf_ansi_float"
_FLOAT_OPS = (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod)
_FLOAT_COMPARES = (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.NullSafeEQ, exp.Between, exp.In)
_T = exp.DataType.Type
# what a FLOAT widens with to a DOUBLE (sqlglot types a 1.5 literal, a Spark decimal, as a DOUBLE; a DOUBLE pair
# DuckDB widens already). Databricks SQL (ANSI on): a whole number, a decimal or text, which ANSI reads as a DOUBLE
# in arithmetic. Spark SQL (ANSI off) keeps a FLOAT with a whole number.
_WIDENS_FLOAT = (*exp.DataType.INTEGER_TYPES, _T.DECIMAL, _T.DOUBLE, *exp.DataType.TEXT_TYPES)
_WIDENS_FLOAT_LEGACY = (_T.DECIMAL, _T.DOUBLE, *exp.DataType.TEXT_TYPES)
# in a comparison: a decimal or a double; text too with ANSI on (Spark SQL compares text by spark_text_compare)
_COMPARES_FLOAT = (_T.DECIMAL, _T.DOUBLE, *exp.DataType.TEXT_TYPES)
_COMPARES_FLOAT_LEGACY = (_T.DECIMAL, _T.DOUBLE)
# a value that is one of several (coalesce, nvl, if, CASE, array()): a decimal or a double, a whole number too with
# ANSI on; with text the value is text (spark_coercion)
_BRANCHES = (exp.Coalesce, exp.If, exp.Case, exp.Array)
_BRANCH_FLOAT = (*exp.DataType.INTEGER_TYPES, _T.DECIMAL, _T.DOUBLE, *exp.DataType.TEXT_TYPES)


def _element_type(part: exp.Expr, seen: dict[int, Any], value_type: Any) -> Any:
    """spark_complex's type for ``part``, or None where it can't work one out."""
    try:
        return value_type(part, seen)
    except Exception as exc:  # noqa: BLE001 - silent-ok: the value is left as written, as an untyped one is; logged
        import logging
        logging.getLogger(__name__).info("FLOAT widening: value not typed: %s: %s", type(exc).__name__, exc)
        return None


def ansi_float_widening(statement: exp.Expression, con: Any, ansi: bool = True) -> exp.Expression:
    """WR-982: Databricks SQL (ANSI on) widens a FLOAT next to a whole number, a decimal or text in +, -, *, /, %,
    pmod, greatest and least to a DOUBLE (AnsiTypeCoercion): CAST(0.1 AS FLOAT) times 3 is the double
    0.30000000447034836, where DuckDB kept a FLOAT, 0.3. The FLOAT side is cast to DOUBLE. Which side is a FLOAT is
    known from a copy typed against the session's tables (and a lambda's variable from what it reads, as
    spark_complex works it out); a value that can't be typed is left as it was.

    WR-983: Spark SQL (``ansi`` False) widens a FLOAT next to a decimal or text the same way, and keeps a FLOAT with
    a whole number. In both, / of a FLOAT is a DOUBLE (Spark's Divide is a double division), and a FLOAT compared
    with a decimal (=, <, IN, BETWEEN and the rest) is compared as a DOUBLE: CAST(0.1 AS FLOAT) = 0.1 is false."""
    calls: list[exp.Expr] = [n for n in statement.find_all(*_FLOAT_OPS, *_FLOAT_COMPARES, exp.Greatest, exp.Least,
                                                           *_BRANCHES)
                             if not isinstance(n, (exp.Greatest, exp.Least)) or n.expressions]
    # map()'s key and value arrays are widened each as one array() is (WR-994: map('a', FLOAT, 'b', 1) kept a FLOAT)
    calls = [n for n in calls if not (isinstance(n, exp.If) and isinstance(n.parent, exp.Case))
             and not (isinstance(n, exp.Array) and not n.expressions)]
    calls = [n for n in calls if not isinstance(n, exp.In) or (n.expressions and n.args.get("query") is None)]
    calls += [n for n in statement.find_all(exp.Anonymous) if n.name.upper() == "PMOD" and len(n.expressions) == 2]
    roles = ["value"] * len(calls)
    # WR-984: compares written another way, each with its own role: a simple CASE's operand and WHEN values,
    # IN (SELECT ...), nullif, array_contains and decode's search values
    for compare in statement.find_all(exp.Case, exp.In, exp.Nullif, exp.ArrayContains, exp.DecodeCase):
        role = ("operand" if isinstance(compare, exp.Case) and compare.this is not None and compare.args.get("ifs")
                else "decode" if isinstance(compare, exp.DecodeCase) and len(compare.expressions) >= 3
                else "query" if isinstance(compare, exp.In) and isinstance(compare.args.get("query"), exp.Subquery)
                else "nullif" if isinstance(compare, exp.Nullif)
                else "contains" if isinstance(compare, exp.ArrayContains) else None)
        if role is not None:
            calls.append(compare)
            roles.append(role)
    if not calls:
        return statement
    for i, call in enumerate(calls):
        call.meta.setdefault(_FLOAT_SIDE, []).append(i)
    widen: dict[int, list[int]] = {}
    try:
        from sqlglot.optimizer.annotate_types import annotate_types
        from sqlglot.optimizer.qualify import qualify

        from . import spark_complex
        from .spark_complex import _value_type
        from .spark_decimals import _schema
        schema = _schema(con)
        typed = qualify(statement.copy(), schema=schema, dialect="spark", validate_qualify_columns=False,
                        quote_identifiers=False, identify=False)
        # a value an earlier rewrite typed itself (CAST(-0.1 AS FLOAT) as a LIST_TRANSFORM, WR-194) keeps that type
        # where it is read, as a CAST around it; innermost first, so an outer one's copy holds the inner CAST
        for node in reversed(list(typed.walk())):
            if node.meta.get(spark_complex.TYPED) and node.type is not None and node.parent is not None:
                node.replace(exp.Cast(this=node.copy(), to=node.type.copy()))
        annotate_types(typed, schema=schema, dialect="spark")
        seen: dict[int, Any] = {}
        for node, mark in [(n, m) for n in typed.walk() for m in n.meta.get(_FLOAT_SIDE) or []]:
            role = roles[mark]
            parts = _float_parts(node, role)
            kinds = []
            for part in parts:
                kind = _guarded_type(part)
                if kind is None or kind.is_type(_T.UNKNOWN):
                    # a lambda's variable, or an element of an array a function returns (reverse(a)[0], WR-994),
                    # which sqlglot leaves untyped
                    kind = _element_type(part, seen, _value_type)
                if role == "contains" and part is parts[0]:  # the array's elements are compared
                    kind = kind.expressions[0] if kind is not None and kind.is_type(_T.ARRAY) and kind.expressions \
                        else None
                kinds.append(kind)
            floats = [i for i, k in enumerate(kinds) if k is not None and k.is_type(_T.FLOAT)]
            if not floats:
                continue
            if role != "value":
                partners = _COMPARES_FLOAT if ansi and role != "contains" else _COMPARES_FLOAT_LEGACY
            elif isinstance(node, _BRANCHES):
                partners = _BRANCH_FLOAT if ansi else _COMPARES_FLOAT_LEGACY
            elif isinstance(node, _FLOAT_COMPARES):
                partners = _COMPARES_FLOAT if ansi else _COMPARES_FLOAT_LEGACY
            elif isinstance(node, (exp.Greatest, exp.Least)) and not ansi:
                partners = _COMPARES_FLOAT_LEGACY  # Spark SQL's greatest('1', a FLOAT) stops; text is left
            else:
                partners = _WIDENS_FLOAT if ansi else _WIDENS_FLOAT_LEGACY
            if isinstance(node, exp.Div) or any(k is not None and k.is_type(*partners) for k in kinds):
                # the FLOAT and any text beside it (DuckDB has no DOUBLE * VARCHAR), as DOUBLEs
                text = [i for i, k in enumerate(kinds) if k is not None and k.is_type(*exp.DataType.TEXT_TYPES)
                        and k.is_type(*partners)]
                # in a branch, text keeps its own type: DuckDB casts a text literal to the DOUBLE when it's read,
                # as Databricks does (coalesce(f, 'x') is f as a DOUBLE)
                widen[mark] = floats + ([] if isinstance(node, _BRANCHES) and role == "value" else text)
    except Exception as exc:  # noqa: BLE001  # silent-ok: a value that can't be typed keeps DuckDB's FLOAT; logged
        import logging
        logging.getLogger(__name__).info("Spark FLOAT widening not typed: %s: %s", type(exc).__name__, exc)
    finally:
        for call in calls:
            call.meta.pop(_FLOAT_SIDE, None)
    if not widen:
        return statement
    names = _output_names_now(statement, con)
    for mark, places in widen.items():
        call, role = calls[mark], roles[mark]
        parts = _float_parts(call, role)
        for place in places:
            part = parts[place]  # moved into the CAST, not copied: an inner call's part may be widened too
            wide = exp.Cast(to=exp.DataType.build("DOUBLE[]" if role == "contains" and place == 0 else "DOUBLE"))
            part.replace(wide)
            wide.set("this", part)
        if role == "nullif" and 0 in places:  # nullif gives its first value back, as the FLOAT it was
            back = exp.Cast(to=exp.DataType.build("FLOAT"))
            call.replace(back)
            back.set("this", call)
    if names:  # an unnamed FLOAT times 3 keeps the name it had
        for item, name in zip(list(statement.expressions), names, strict=True):
            if not isinstance(item, exp.Alias) and name != item.alias_or_name:
                item.replace(exp.alias_(item, name, quoted=True))
    return statement


def _guarded_type(part: exp.Expr) -> exp.DataType | None:
    """``part``'s type; for a CASE whose other branches only stop the query (a VARIANT guard's ERROR(...)), the
    type of the value it passes on."""
    inner = part.unnest()
    kind = part.type
    if not isinstance(inner, exp.Case) or (kind is not None and not kind.is_type(exp.DataType.Type.UNKNOWN)):
        return kind
    values = [branch.args.get("true") for branch in inner.args.get("ifs") or []] + [inner.args.get("default")]
    kinds = {v.type.sql() for v in values if v is not None and not (isinstance(v, exp.Anonymous)
                                                                   and v.name.upper() == "ERROR")
             and v.type is not None}
    kept = [v.type for v in values if v is not None and v.type is not None and v.type.sql() in kinds]
    return kept[0] if len(kinds) == 1 and kept else kind


def _set_leaves(query: exp.Expr) -> list[exp.Select]:
    """The SELECTs whose rows ``query`` gives: itself, or each side of a UNION, INTERSECT or EXCEPT."""
    if isinstance(query, exp.SetOperation):
        return _set_leaves(query.this.unnest()) + _set_leaves(query.expression.unnest())
    return [query] if isinstance(query, exp.Select) else []


def _float_parts(call: exp.Expr, role: str = "value") -> list[exp.Expr]:
    if role == "operand":  # CASE x WHEN 0.1: x and each WHEN value
        return [call.this, *[branch.this for branch in call.args.get("ifs") or []]]
    if role == "query":  # x IN (SELECT y): x and the subquery's one value; of each SELECT in a UNION (WR-985)
        # the value itself, inside any alias (SELECT f AS g), which the CAST goes around
        return [call.this, *[select.expressions[0].unalias() for select in _set_leaves(call.args["query"].unnest())
                             if select.expressions]]
    if role == "decode":  # decode(x, s1, r1, s2, r2, ..., default): x and each search value
        values = list(call.expressions)
        return [values[0], *values[1:len(values) - 1 if len(values) % 2 == 0 else len(values):2]]
    if role in ("nullif", "contains"):
        return [call.this, call.expression]
    if isinstance(call, exp.Coalesce):
        return [call.this, *call.expressions]
    if isinstance(call, exp.If):
        return [v for v in (call.args.get("true"), call.args.get("false")) if v is not None]
    if isinstance(call, exp.Case):
        values = [branch.args.get("true") for branch in call.args.get("ifs") or []] + [call.args.get("default")]
        return [v for v in values if v is not None]
    if isinstance(call, exp.Array):
        return list(call.expressions)
    if isinstance(call, exp.Between):
        return [call.this, call.args["low"], call.args["high"]]
    if isinstance(call, exp.In):
        return [call.this, *call.expressions]
    if isinstance(call, (*_FLOAT_OPS, *_FLOAT_COMPARES)):
        return [call.this, call.expression]
    if isinstance(call, (exp.Greatest, exp.Least)):
        return [call.this, *call.expressions]
    return list(call.expressions)


def _output_names_now(statement: exp.Expression, con: Any) -> list[str] | None:
    """The names DuckDB gives ``statement``'s outputs as it is written now, for a SELECT with no *; else None."""
    if not isinstance(statement, exp.Select) or any(isinstance(item, exp.Star) or item.find(exp.Star)
                                                     for item in statement.expressions):
        return None
    from . import sql
    try:
        names = list(con.sql(sql.duckdb_sql(statement.copy())).columns)
    except Exception:  # noqa: BLE001  # silent-ok: the query's own error comes when it runs
        return None
    return names if len(names) == len(statement.expressions) else None


def table_writes(statements: list[exp.Expression], con: Any) -> list[exp.Expression]:
    """``statements`` checked against the identity and generated columns of the tables they write, from the
    session (``con``) and from the cell's own CREATE TABLEs, before anything runs. Databricks refuses a value
    written into a GENERATED ALWAYS AS IDENTITY column, where a DuckDB DEFAULT would take it; and it takes a
    value written into a generated column only when it equals the expression, where DuckDB refuses any. Both
    are refused by name. A DROP TABLE (or CREATE OR REPLACE) of a table with an identity column is followed by
    a DROP SEQUENCE of the sequence behind it, so none is left behind."""
    # fetchall, not fetchone: DuckDB 2.0 keeps a result read part way, and the next con.sql on the session
    # stopped with "Resource In Use" when this cell was refused before anything else ran
    here_row = con.execute("SELECT current_database(), current_schema()").fetchall()[0]
    here = (str(here_row[0]), str(here_row[1]))
    made: dict[tuple[str, str, str], dict[str, tuple[str, str]] | None] = {}  # None: no such table

    def columns_of(table: exp.Table) -> dict[str, tuple[str, str]] | None:
        key = _table_key(table, here)
        if key not in made:
            made[key] = _session_columns(key, con)
        return made[key]

    def sequences_of(columns: dict[str, tuple[str, str]] | None) -> set[str]:
        return {name for how, name in (columns or {}).values() if how != "generated"}

    written_out: list[exp.Expression] = []
    for statement in statements:
        sequences: set[str] = set()
        if str(statement.args.get("kind") or "").upper() == "TABLE" and isinstance(statement, (exp.Create, exp.Drop)):
            target = statement.this.this if isinstance(statement.this, exp.Schema) else statement.this
            # sqlglot keeps a DROP's tables in tables (this, in some builds)
            for table in (statement.args.get("tables") or [target]) if isinstance(statement, exp.Drop) else [target]:
                if not isinstance(table, exp.Table):
                    continue
                there = columns_of(table)
                if isinstance(statement, exp.Drop):
                    sequences |= sequences_of(there)
                    made[_table_key(table, here)] = None
                elif statement.args.get("exists") and there is not None:
                    # CREATE TABLE IF NOT EXISTS of a table that is there keeps it, and its columns; the sequences
                    # made for the new definition are left unused, so they go
                    sequences |= sequences_of(_special_columns(statement))
                else:
                    if statement.args.get("replace"):
                        sequences |= sequences_of(there)
                    made[_table_key(table, here)] = _special_columns(statement)
        written_out.append(statement)
        written_out.extend(_drop_sequences(sequences, con))
        written = _written_columns(statement)
        if written is None or not isinstance(written[0], exp.Table):
            continue
        special = columns_of(written[0]) or {}
        always = {c for c, (how, _) in special.items() if how == "identity"}
        generated = {c: text for c, (how, text) in special.items() if how == "generated"}
        for columns in written[1]:
            given: set[str] = always if columns is None else always & columns
            if given:
                name = sorted(given)[0]
                raise _statement_refusal(f"A write that gives {name} a value", f"{name} is GENERATED ALWAYS AS "
                                         "IDENTITY, so Databricks makes its values and refuses one a write gives",
                                         f"list the columns to write and leave {name} out")
            computed = sorted(generated.keys() & (columns or set()))  # no column list: DuckDB says so itself
            if computed:
                name = computed[0]
                raise _statement_refusal(f"A write that gives {name} a value", f"{name} is GENERATED ALWAYS AS "
                                         f"({generated[name]}), and this PC works it out on every write and "
                                         "takes no value for it, not even one Databricks would take",
                                         f"list the columns to write and leave {name} out")
    return written_out


# Statements Databricks answers one way and DuckDB another, or reads where Databricks doesn't: written so the
# answer is Databricks', or refused by name.
_VARIABLES = "a query reads a Databricks session variable by its name, which DuckDB doesn't"
_LEAVE_OUT = "leave the statement out"
_NOT_HERE: dict[type[exp.Expression], tuple[str, str, str]] = {  # what, why, instead
    exp.Declare: ("DECLARE VARIABLE", _VARIABLES, "write the value into the query"),
    exp.Cache: ("CACHE TABLE", "it keeps a table in Apache Spark's cache, which this PC doesn't have",
                "leave the statement out (for CACHE TABLE name AS query, write CREATE TEMPORARY VIEW name AS query)"),
    exp.Uncache: ("UNCACHE TABLE", "it takes a table out of Apache Spark's cache, which this PC doesn't have",
                  _LEAVE_OUT),
}
_MAINTENANCE = {"OPTIMIZE": "it lays out a Delta table's files", "VACUUM": "it removes a Delta table's unused files"}
# DuckDB's type names as Databricks' DESCRIBE TABLE writes them
_DESCRIBE_TYPES = {"INTEGER": "int", "BIGINT": "bigint", "SMALLINT": "smallint", "TINYINT": "tinyint",
                   "VARCHAR": "string", "DOUBLE": "double", "FLOAT": "float", "BOOLEAN": "boolean", "DATE": "date",
                   "TIMESTAMP WITH TIME ZONE": "timestamp", "TIMESTAMP": "timestamp_ntz", "BLOB": "binary"}
MULTIPLE_MATCHES = ("[DELTA_MULTIPLE_SOURCE_ROW_MATCHING_TARGET_ROW_IN_MERGE] MERGE stopped, as Databricks stops it, "
                    "because more than one source row matches the same target row and which one should change it is "
                    "ambiguous. "
                    "Nothing was changed. Keep one source row for each target row, for example the latest change "
                    "for each key.")


def _databricks_stops(what: str, why: str, instead: str) -> ValueError:
    """A refusal of a statement Databricks stops too, so it has no warehouse step: running it there won't help."""
    return ValueError(f"{what}, so nothing ran. Databricks stops it too, {why}. {instead}.")


def _quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _describe(statement: exp.Describe) -> exp.Expression:
    """DESCRIBE [TABLE] t as Databricks answers it: col_name, data_type and comment for each column, in order,
    with Databricks' type names. A column of a type this PC doesn't name as Databricks does stops the query by
    name, and so does a table that isn't there."""
    table = statement.this
    if any(statement.args.get(k) for k in ("style", "properties", "expressions", "partition", "format", "as_json")) \
            or not isinstance(table, exp.Table) or str(statement.args.get("kind") or "TABLE").upper() != "TABLE":
        raise _statement_refusal("This DESCRIBE", "only a plain DESCRIBE TABLE answers here with Databricks' columns",
                                 "write DESCRIBE TABLE with the table's name only")
    where = [f"lower(table_name) = lower({_quoted(table.name)})", "NOT internal"]
    if table.args.get("db"):
        where.append(f"lower(schema_name) = lower({_quoted(table.db)})")
    if table.args.get("catalog"):
        where.append(f"lower(database_name) = lower({_quoted(table.catalog)})")
    types = " ".join(f"WHEN {_quoted(duck)} THEN {_quoted(dbx)}" for duck, dbx in _DESCRIBE_TYPES.items())
    other = _statement_refusal("DESCRIBE TABLE of this column's type", "this PC doesn't write that type's name as "
                               "Databricks does", "read the column's type with typeof()")
    missing = (f"[TABLE_OR_VIEW_NOT_FOUND] The table or view {table.name} cannot be found, so DESCRIBE TABLE has "
               "nothing to describe.")
    query = (f"WITH c AS (SELECT column_name, data_type, comment, column_index FROM duckdb_columns() "
             f"WHERE {' AND '.join(where)}) "
             f"SELECT col_name, data_type, comment FROM (SELECT column_name AS col_name, CASE data_type {types} "
             f"ELSE CASE WHEN data_type LIKE 'DECIMAL(%' THEN lower(data_type) "
             f"ELSE error({_quoted(str(other))}) END END AS data_type, comment, column_index AS i FROM c "
             f"UNION ALL SELECT error({_quoted(missing)}), NULL, NULL, 0 WHERE NOT EXISTS (SELECT 1 FROM c)) "
             "ORDER BY i")
    return cast(exp.Expression, parse_one(query, read="duckdb"))


def _merge_matches_once(statement: exp.Merge) -> exp.Merge:
    """``statement`` with its source read through a check that stops the MERGE when more than one source row
    matches the same target row through its WHEN MATCHED clauses, as Databricks stops it (DuckDB 1.x would change
    the row from one of them). Left as it is when Databricks allows that: no WHEN MATCHED clause, or only an
    unconditional DELETE. The check is in the MERGE itself, so the cell still answers with the MERGE's count."""
    whens = statement.args.get("whens")
    matched = [w for w in (whens.expressions if whens else []) if w.args.get("matched") and not w.args.get("source")]
    target, source = statement.this, statement.args.get("using")
    if not matched or statement.args.get("on") is None or not isinstance(target, exp.Table) or source is None:
        return statement
    if len(matched) == 1 and matched[0].args.get("condition") is None and not isinstance(
            matched[0].args.get("then"), (exp.Update, exp.Insert)):  # WHEN MATCHED THEN DELETE
        return statement
    # Databricks (after 15.4 LTS) counts the matches the WHEN MATCHED conditions let through
    on = statement.args["on"].copy()
    conditions = [w.args["condition"].copy() for w in matched if w.args.get("condition") is not None]
    if len(conditions) == len(matched):
        on = exp.and_(on, exp.or_(*conditions))
    rowid = exp.column("rowid", table=target.alias_or_name)
    pairs = exp.select(rowid).from_(target.copy()).join(source.copy(), on=on) \
        .group_by(rowid.copy()).having("count(*) > 1")
    check = cast(exp.Select, parse_one(f"SELECT CASE WHEN EXISTS (SELECT 1) THEN error({_quoted(MULTIPLE_MATCHES)}) "
                                       "ELSE TRUE END", read="duckdb"))
    cast(exp.Exists, check.find(exp.Exists)).set("this", pairs)
    checked = exp.select("*").from_(source.copy()).where(exp.Subquery(this=check))
    statement.set("using", exp.Subquery(this=checked, alias=exp.TableAlias(
        this=exp.to_identifier(source.alias_or_name or "__kf_source"))))
    return statement


def _alter_columns(statement: exp.Alter) -> list[exp.Expression]:
    """ALTER TABLE ... ADD COLUMNS (a, b) and DROP COLUMNS (a, b) as one ALTER TABLE for each column, which is how
    DuckDB reads them, with an added column's COMMENT kept. An added column with a DEFAULT is refused: Databricks
    can't define one when it adds a column to a Delta table (its rows that are there stay NULL), where DuckDB would
    give those rows the default. So is FIRST or AFTER, since DuckDB adds a column at the end only."""
    actions = statement.args.get("actions") or []
    if len(actions) != 1:
        return [statement]
    action = actions[0]
    if isinstance(action, exp.Schema) and all(isinstance(c, exp.ColumnDef) for c in action.expressions):
        added: list[exp.Expression] = list(action.expressions)
    elif isinstance(action, exp.ColumnDef):
        added = [action]
    else:
        added = []
    table = statement.this
    written: list[exp.Expression] = []
    comments: list[exp.Expression] = []
    for column in added:
        if column.args.get("position") is not None:
            raise _statement_refusal("ALTER TABLE ... ADD COLUMN ... FIRST or AFTER", "DuckDB adds a column at the "
                                     "end of the table only", "add it at the end, and list the columns in the order "
                                     "you want in the query")
        for constraint in list(column.args.get("constraints") or []):
            kind = constraint.args.get("kind")
            if isinstance(kind, exp.DefaultColumnConstraint):
                raise _databricks_stops("ALTER TABLE ... ADD COLUMN ... DEFAULT can't run here",
                                        "because it takes no default when it adds a column to a Delta table",
                                        "Add the column, then ALTER TABLE ... ALTER COLUMN ... SET DEFAULT, which "
                                        "applies to new rows only")
            if isinstance(kind, exp.CommentColumnConstraint) and isinstance(table, exp.Table):
                constraint.pop()
                comments.append(_comment(exp.Column(this=column.this.copy(), table=table.this.copy(),
                                                    db=table.args.get("db"), catalog=table.args.get("catalog")),
                                         kind.this.name))
        one = statement.copy()
        one.set("actions", [column.copy()])
        written.append(one)
    if not added and isinstance(action, exp.Drop) and str(action.args.get("kind") or "").upper() == "COLUMNS":
        names = [n for t in action.args.get("tables") or [] for n in (t.expressions if isinstance(t, exp.Schema) else [t])]
        for name in names:
            one = statement.copy()
            one.set("actions", [exp.Drop(kind="COLUMN", exists=action.args.get("exists"),
                                         tables=[exp.Column(this=name.copy()) if isinstance(name, exp.Identifier)
                                                 else name.copy()])])
            written.append(one)
    return [*written, *comments] if written else [statement]


def other_statements(statement: exp.Expression) -> list[exp.Expression]:
    """``statement`` as Databricks answers it, for statements table_statements leaves as they are: DESCRIBE TABLE
    with Databricks' columns, and a MERGE that stops when more than one source row matches a target row. What
    Databricks reads another way is refused by name: UPDATE ... FROM (Databricks' UPDATE has no FROM), INSERT
    OVERWRITE and REPLACE WHERE, session variables, CACHE TABLE, OPTIMIZE and VACUUM."""
    for kind, (what, why, instead) in _NOT_HERE.items():
        if isinstance(statement, kind):
            raise _statement_refusal(what, why, instead)
    if any(call.name.lower() == "table_changes" for call in statement.find_all(exp.Anonymous)):
        raise _statement_refusal("table_changes", f"it reads a Delta table's change data feed, and {_LOCAL_TABLE}",
                                 "read the changes in a notebook cell on this PC with spark.read.option("
                                 "\"readChangeFeed\", \"true\").option(\"startingVersion\", 0).table(...)")
    if isinstance(statement, exp.Set) and any(i.args.get("kind") == "VARIABLE" for i in statement.expressions):
        raise _statement_refusal("SET VARIABLE", _VARIABLES, "write the value into the query")
    if isinstance(statement, exp.Command) and statement.name.upper() in _MAINTENANCE:
        word = statement.name.upper()
        raise _statement_refusal(word, f"{_MAINTENANCE[word]}, and {_LOCAL_TABLE}", _LEAVE_OUT)
    if isinstance(statement, exp.Update) and statement.args.get("from_") is not None:
        raise _databricks_stops("UPDATE ... FROM isn't Databricks SQL", "as a syntax error, because its UPDATE has "
                                "no FROM clause", "Write it as MERGE INTO ... USING ... WHEN MATCHED THEN UPDATE")
    if isinstance(statement, exp.Insert) and statement.args.get("overwrite"):
        raise _statement_refusal("INSERT OVERWRITE", "DuckDB has no INSERT OVERWRITE", "empty the table with "
                                 "TRUNCATE TABLE (or DELETE FROM ... WHERE for a partition), then INSERT INTO")
    if isinstance(statement, exp.Insert) and statement.args.get("where") is not None:
        raise _statement_refusal("INSERT INTO ... REPLACE WHERE", "DuckDB has no REPLACE WHERE", "DELETE FROM the "
                                 "table WHERE the same condition, then INSERT INTO")
    if isinstance(statement, exp.Alter) and str(statement.args.get("kind") or "").upper() == "TABLE":
        return _alter_columns(statement)
    if isinstance(statement, exp.Describe):
        return [_describe(statement)]
    if isinstance(statement, exp.Merge):
        return [_merge_matches_once(statement)]
    return [statement]


# Unity Catalog names (WR-316). A Databricks SQL cell here runs in one session database, which stands for the
# workspace's default catalog: main (and workspace, hive_metastore and spark_catalog, the other names a notebook
# uses for it) is this session, and its schema default is DuckDB's main schema. Any other catalog is a Unity
# Catalog catalog this PC doesn't hold, so a name in it is refused by name rather than read from somewhere else.
SESSION_CATALOGS = ("main", "workspace", "hive_metastore", "spark_catalog")
_DUCKDB_CATALOGS = {"system", "temp", "memory"}  # USE x in DuckDB would switch to one of its own catalogs


def _catalog_refusal(name: str, what: str | None = None) -> ValueError:
    others = SESSION_CATALOGS[1:]
    kind = ("a catalog of this PC's own engine, not one of the session's" if name.lower() in _DUCKDB_CATALOGS
            else "a Unity Catalog catalog")
    return _statement_refusal(what or f"A table in the catalog {name}",
                              f"{name} is {kind}, and this session holds only its own tables, in "
                              f"the catalog main ({', '.join(others[:-1])} and {others[-1]} name it too)",
                              "name the table as main.schema.table, schema.table or table")


def _main_schema_refusal(what: str) -> ValueError:
    """A schema named main: DuckDB's own name for the schema this session shows as default, so it can't be
    another schema here, and reading it as default would answer where Databricks finds no such schema."""
    return _statement_refusal(what, "this PC's engine already uses the name main for the schema shown as default",
                              "use default or another schema name")


def _default_schema(identifier: exp.Identifier | None) -> exp.Identifier | None:
    if identifier is not None and identifier.name.lower() == "default":
        return exp.to_identifier("main")
    return identifier


def _current_schema() -> exp.Expression:
    """Databricks' current_schema() (and current_database(), the same thing there): default for DuckDB's main."""
    return exp.Case(this=exp.CurrentSchema(), ifs=[exp.If(this=exp.Literal.string("main"),
                                                          true=exp.Literal.string("default"))],
                    default=exp.CurrentSchema())


def unity_names(statement: exp.Expression) -> list[exp.Expression]:
    """``statement`` with Unity Catalog names read as Databricks reads them: catalog.schema.table in the session's
    catalog, the schema default, current_catalog(), current_schema() and current_database(), and USE CATALOG,
    USE SCHEMA, USE DATABASE and USE. A name in another catalog is refused by name."""
    if isinstance(statement, exp.Use):
        return _use(statement)
    for table in list(statement.find_all(exp.Table)):
        if table.args.get("catalog") is not None:
            catalog = table.catalog.lower()
            if catalog == "system" and table.db.lower() == "information_schema":
                pass  # the session's own information_schema
            elif catalog in SESSION_CATALOGS:
                table.set("catalog", None)
            else:
                raise _catalog_refusal(table.catalog)
        if table.args.get("db") is not None and table.db.lower() == "main":
            raise _main_schema_refusal(f"The schema main in {'.'.join(p.name for p in table.parts)}")
        table.set("db", _default_schema(table.args.get("db")))
    for column in list(statement.find_all(exp.Column)):
        # main.default.t.id: the session's catalog and schema in front of a table's name. Only those are touched:
        # any other leading parts may be a table, an alias or a struct's fields (t.s.a.b), so they stay as written.
        column_catalog = column.args.get("catalog")
        if column_catalog is not None and column_catalog.name.lower() in SESSION_CATALOGS:
            column.set("catalog", None)
            column.set("db", _default_schema(column.args.get("db")))
        elif column_catalog is None and column.args.get("db") is not None and column.args["db"].name.lower() == "default":
            column.set("db", _default_schema(column.args.get("db")))
    for node in list(statement.find_all(exp.CurrentSchema, exp.CurrentDatabase, exp.CurrentCatalog)):
        node.replace(exp.Literal.string("main") if isinstance(node, exp.CurrentCatalog) else _current_schema())
    return [statement]


def _use(statement: exp.Use) -> list[exp.Expression]:
    """USE CATALOG main (or another name for this session's catalog) makes default the current schema, as on
    Databricks. USE [SCHEMA | DATABASE] [catalog.]schema makes it current for the cells after it, and a schema
    the session doesn't have stops the cell with Databricks' SCHEMA_NOT_FOUND."""
    kind = str(statement.args.get("kind") or "").upper()
    target = statement.this
    parts = [p for p in (target.args.get("catalog"), target.args.get("db"), target.this) if p is not None] \
        if isinstance(target, exp.Table) else [target]
    names = [p.name for p in parts]
    said = f"USE {kind + ' ' if kind else ''}{'.'.join(names)}"
    if kind == "CATALOG":
        if len(names) != 1:
            raise ValueError(f"[PARSE_SYNTAX_ERROR] {said}: USE CATALOG takes one catalog name.")
        if names[0].lower() not in SESSION_CATALOGS:
            raise _catalog_refusal(names[0], said)
        schema = "main"
    else:
        if len(names) > 2:
            raise ValueError(f"[PARSE_SYNTAX_ERROR] {said}: a schema is named as schema or catalog.schema.")
        if len(names) == 2 and names[0].lower() not in SESSION_CATALOGS:
            raise _catalog_refusal(names[0], said)
        if names[-1].lower() == "main":  # on Databricks USE main is USE SCHEMA main, not the catalog
            raise _main_schema_refusal(said)
        schema = "main" if names[-1].lower() == "default" else names[-1]
        if schema.lower() in _DUCKDB_CATALOGS:
            raise _statement_refusal(said, f"DuckDB keeps the name {schema} for one of its own catalogs",
                                     "give the schema another name")
    shown = "default" if schema == "main" else schema
    check = cast(exp.Expression, parse_one(
        "SELECT error(" + _quoted(f"[SCHEMA_NOT_FOUND] The schema `main`.`{shown}` cannot be found. Verify the "
                                  "spelling and correctness of the schema and catalog.") + ") "
        "WHERE NOT EXISTS (SELECT 1 FROM duckdb_schemas() WHERE database_name = current_database() "
        f"AND lower(schema_name) = lower({_quoted(schema)}))", read="duckdb"))
    return [check, exp.Use(this=exp.Table(this=exp.to_identifier(schema, quoted=True)))]
